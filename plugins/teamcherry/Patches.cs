using System;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Reflection;
using System.Runtime.CompilerServices;
using HarmonyLib;
using TeamCherry.Localization;
using TMProOld;

namespace GameTranslator;

/// <summary>Learns the entries of the language files as the game reads them. Their text stays as it is here, because
/// menus made with UGUI get it too, and XUnity.AutoTranslator translates those.</summary>
internal static class EntryPatch
{
    private static LanguageCode _target;

    public static void Apply(Harmony harmony, string target)
    {
        _target = (LanguageCode)Enum.Parse(typeof(LanguageCode), target.ToUpperInvariant());
        MethodInfo get = Plugin.Find(typeof(Language), nameof(Language.Get), typeof(string), typeof(string));
        harmony.Patch(get, postfix: new HarmonyMethod(typeof(EntryPatch), nameof(AfterGet)));
    }

    private static void AfterGet(string __result)
    {
        try
        {
            // The game returns #!#key#!# for a missing entry.
            if (Plugin.OnMainThread && Language.CurrentLanguage() != _target
                && !__result.StartsWith("#!#", StringComparison.Ordinal))
            {
                Plugin.Translations.AddEntry(__result);
            }
        }
        catch (Exception error)
        {
            Plugin.Report(error);
        }
    }
}

internal static class TextPatch
{
    /// <summary>Whether the text belongs to a conversation, which is translated as a whole.</summary>
    public static Func<TMP_Text, bool>? IsDialogue;

    public static void Apply(Harmony harmony)
    {
        MethodInfo setText = Plugin.Find(typeof(TMP_Text), "set_text", typeof(string));
        harmony.Patch(setText, new HarmonyMethod(typeof(TextPatch), nameof(BeforeText)));
    }

    private static void BeforeText(TMP_Text __instance, ref string value)
    {
        try
        {
            if (Plugin.OnMainThread && IsDialogue?.Invoke(__instance) != true)
            {
                value = Plugin.Translations.Show(__instance, value);
            }
        }
        catch (Exception error)
        {
            Plugin.Report(error);
        }
    }
}

/// <summary>Translates conversations before the game cuts them into pages, so that their page tags still count.</summary>
internal static class DialoguePatch
{
    private static AccessTools.FieldRef<DialogueBox> _box = null!;
    private static AccessTools.FieldRef<DialogueBox, TextMeshPro> _mesh = null!;
    private static FieldInfo _lineIndex = null!;
    private static FieldInfo _line = null!;
    private static Conversation? _current;
    private static bool _isParsing;

    public static void Apply(Harmony harmony)
    {
        _box = AccessTools.StaticFieldRefAccess<DialogueBox>(AccessTools.DeclaredField(typeof(DialogueBox), "_instance"));
        _mesh = AccessTools.FieldRefAccess<DialogueBox, TextMeshPro>("textMesh");
        MethodInfo run = Plugin.Find(
            typeof(DialogueBox), "RunDialogue", typeof(List<DialogueBox.DialogueLine>), typeof(bool), typeof(Action), typeof(int));
        Type coroutine = run.GetCustomAttribute<IteratorStateMachineAttribute>().StateMachineType;
        _lineIndex = Local("lineIndex");
        _line = Local("line");
        harmony.Patch(run, postfix: new HarmonyMethod(typeof(DialoguePatch), nameof(AfterRun)));
        harmony.Patch(
            Plugin.Find(typeof(DialogueBox), nameof(DialogueBox.ParseTextForDialogueLines), typeof(string)),
            new HarmonyMethod(typeof(DialoguePatch), nameof(BeforeParse)),
            new HarmonyMethod(typeof(DialoguePatch), nameof(AfterParse)));
        TextPatch.IsDialogue = IsDialogue;

        // The compiler keeps the local variables of a coroutine in fields such as <line>5__4.
        FieldInfo Local(string name) => AccessTools.GetDeclaredFields(coroutine).Find(field => field.Name.StartsWith($"<{name}>"))
            ?? throw new MissingFieldException(coroutine.Name, name);
    }

    private static bool IsDialogue(TMP_Text element)
    {
        DialogueBox box = _box();
        return box != null && ReferenceEquals(element, _mesh(box));
    }

    private static void BeforeParse(ref string text, out Conversation? __state)
    {
        __state = null;
        if (_isParsing || string.IsNullOrEmpty(text))
        {
            return;
        }
        try
        {
            __state = _current = new Conversation();
            _current.Text = text = Plugin.Translations.Show(_current, text);
        }
        catch (Exception error)
        {
            Plugin.Report(error);
        }
    }

    private static void AfterParse(List<DialogueBox.DialogueLine> __result, Conversation? __state)
    {
        if (__state != null)
        {
            __state.Pages = __result;
        }
    }

    private static void AfterRun(List<DialogueBox.DialogueLine> lines, IEnumerator __result)
    {
        if (_current != null && _current.Pages == lines)
        {
            _current.Coroutine = __result;
        }
    }

    private sealed class Conversation : IElement
    {
        private string? _text;

        /// <summary>The list the game reads every page from when it is its turn.</summary>
        public List<DialogueBox.DialogueLine> Pages = [];
        public IEnumerator? Coroutine;

        public string? Text
        {
            get => this == _current && _box() != null ? _text : null;
            set => _text = value;
        }

        public void Write(string text)
        {
            List<DialogueBox.DialogueLine> pages;
            _isParsing = true;
            try
            {
                pages = DialogueBox.ParseTextForDialogueLines(text);
            }
            finally
            {
                _isParsing = false;
            }
            // The game copies a page when its turn comes, and can close and open the box before it shows the copy.
            if (Coroutine != null && _line.GetValue(Coroutine) is DialogueBox.DialogueLine { Text: not null } copy)
            {
                // Some official translations have other pages, which is too late once the first one is over.
                int current = (int)_lineIndex.GetValue(Coroutine);
                bool hasSamePages = pages.Select(page => page.IsPlayer).SequenceEqual(Pages.Select(page => page.IsPlayer));
                if (current > 0 && !hasSamePages)
                {
                    return;
                }
                TextMeshPro mesh = _mesh(_box());
                bool isOnScreen = mesh.text == copy.Text;
                if (!isOnScreen || (!DialogueBox.IsSpeakerDifferent(copy, pages[current]) && Fits(mesh, pages[current].Text)))
                {
                    _line.SetValue(Coroutine, pages[current]);
                    if (isOnScreen)
                    {
                        mesh.text = pages[current].Text;
                    }
                }
                else if (!hasSamePages)
                {
                    return;
                }
            }
            Pages.Clear();
            Pages.AddRange(pages);
            _text = text;
        }

        /// <summary>Whether a page can replace the one on screen. A page too long for the box is shown in parts, which
        /// the game counted before it started to type.</summary>
        private static bool Fits(TextMeshPro mesh, string text)
        {
            if (mesh.textInfo.pageCount > 1)
            {
                return false;
            }
            if (mesh.GetTextInfo(text).pageCount <= 1)
            {
                return true;
            }
            mesh.GetTextInfo(mesh.text);
            return false;
        }
    }
}

/// <summary>Puts the font the game uses for the target language before the fonts of other languages, some of which have
/// a few of its letters. The font of a text stays first, so letters it has look as before.</summary>
internal static class FontPatch
{
    private static readonly HashSet<TMP_FontAsset> _fonts = [];
    private static FieldInfo _fallbacks = null!;
    private static FieldInfo _language = null!;
    private static FieldInfo _fallbackFonts = null!;
    private static LanguageCode _target;

    public static void Apply(Harmony harmony, string target)
    {
        Type helper = typeof(TextMeshProFontFallback);
        Type fallback = AccessTools.Inner(helper, "Fallback");
        _fallbacks = AccessTools.DeclaredField(helper, "languageFallbacks");
        _language = AccessTools.DeclaredField(fallback, "language");
        _fallbackFonts = AccessTools.DeclaredField(fallback, "fallbackFonts");
        if (_fallbacks == null || _language == null || _fallbackFonts == null)
        {
            throw new MissingFieldException(helper.Name, "languageFallbacks");
        }
        _target = (LanguageCode)Enum.Parse(typeof(LanguageCode), target.ToUpperInvariant());
        MethodInfo changed = Plugin.Find(helper, nameof(TextMeshProFontFallback.OnChangedLanguage), typeof(LanguageCode));
        harmony.Patch(changed, postfix: new HarmonyMethod(typeof(FontPatch), nameof(AfterChangedLanguage)));
    }

    /// <summary>The fonts are fixed images, and the Korean one has only the 1136 syllables of the official texts.</summary>
    public static bool CanDraw(string text) =>
        _fonts.Count == 0
        || text.All(c => c < '\u2e80' || !char.IsLetter(c) || _fonts.Any(font => font.characterDictionary.ContainsKey(c)));

    private static void AfterChangedLanguage(TextMeshProFontFallback __instance)
    {
        try
        {
            foreach (object fallback in (IEnumerable)_fallbacks.GetValue(__instance))
            {
                if ((int)_language.GetValue(fallback) != (int)_target)
                {
                    continue;
                }
                List<TMP_FontAsset> fonts = ((List<TMP_FontAsset>)_fallbackFonts.GetValue(fallback)).FindAll(font => font != null);
                if (fonts.Count == 0)
                {
                    continue;
                }
                _fonts.UnionWith(fonts);
                List<TMP_FontAsset> used = __instance.font.fallbackFontAssets ??= [];
                used.Remove(fonts[0]);
                used.Insert(0, fonts[0]);
                Plugin.Log.LogInfo($"font {fonts[0].name} added to {__instance.font.name}");
                // For texts whose own font has no list, such as the Japanese and Chinese ones.
                if (!TMP_Settings.fallbackFontAssets.Contains(fonts[0]))
                {
                    TMP_Settings.fallbackFontAssets.Add(fonts[0]);
                }
            }
        }
        catch (Exception error)
        {
            Plugin.Report(error);
        }
    }
}
