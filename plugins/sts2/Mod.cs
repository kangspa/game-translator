using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;
using Godot;
using HarmonyLib;
using MegaCrit.Sts2.addons.mega_text;
using MegaCrit.Sts2.Core.Localization;
using MegaCrit.Sts2.Core.Logging;
using MegaCrit.Sts2.Core.Modding;
using SmartFormat;

namespace GameTranslator;

/// <summary>Connects the game's localization system and UI to the translations.</summary>
[ModInitializer(nameof(Start))]
public static class Mod
{
    private static readonly Dictionary<string, string> _gameLanguages = new()
    {
        ["ko"] = "kor", ["en"] = "eng", ["ja"] = "jpn", ["zh"] = "zhs",
    };

    private static readonly Assembly _game = typeof(LocManager).Assembly;
    private static readonly Assembly _godot = typeof(Label).Assembly;
    private static readonly ConcurrentDictionary<string, Dictionary<string, string>> _official = new();
    private static readonly ConcurrentDictionary<(string Table, string Key), (string Raw, string? Source)> _sources = new();
    private static Translations _translations = null!;
    private static AccessTools.FieldRef<SmartFormatter> _formatter = null!;
    private static string _gameLanguage = "";
    // The game has translations for these labels, but its code never sets them: they show the English of the scene files.
    private static readonly (string Table, string Key)[] _sceneTexts =
        [("settings_ui", "MODDING"), ("main_menu_ui", "DREAD_ROTATION_TICKBOX")];
    private static readonly StringName _text = "text";
    private static int _problems;
    [ThreadStatic] private static bool _readsOriginal;

    public static void Start()
    {
        // The installer writes this file. It is not JSON because the game reads every .json here as a mod.
        string config = Path.Combine(Path.GetDirectoryName(typeof(Mod).Assembly.Location)!, "config.txt");
        Dictionary<string, string> settings = File.ReadLines(config)
            .Select(line => line.Split('=', 2)).Where(pair => pair.Length == 2)
            .ToDictionary(pair => pair[0].Trim(), pair => pair[1].Trim());
        string target = settings["target"];
        _gameLanguage = _gameLanguages[target];
        _translations = new Translations(new Screen(), target, int.Parse(settings["port"]));

        const string loc = "MegaCrit.Sts2.Core.Localization.", mega = "MegaCrit.Sts2.addons.mega_text.";
        Type[] text = [typeof(string)];
        var harmony = new Harmony("GameTranslator");
        bool[] patched =
        [
            // Not LocManager.SmartFormat, which does the work: Harmony cannot patch methods with exception filters.
            Patch(harmony, _game, loc + "LocString", "GetFormattedText", [], nameof(BeforeFormat), nameof(AfterFormat)),
            Patch(harmony, _game, loc + "LocString", "GetRawText", [], null, nameof(AfterRawText)),
            Patch(harmony, _game, mega + "MegaLabel", "SetTextAutoSize", text, nameof(BeforeText)),
            Patch(harmony, _game, mega + "MegaRichTextLabel", "SetTextAutoSize", text, nameof(BeforeText)),
            Patch(harmony, _game, mega + "MegaRichTextLabel", "_Ready", [], null, nameof(AfterReady)),
            Patch(harmony, _godot, "Godot.Label", "SetText", text, nameof(BeforeText)),
            Patch(harmony, _godot, "Godot.RichTextLabel", "SetText", text, nameof(BeforeText)),
            Patch(harmony, _godot, "Godot.Button", "SetText", text, nameof(BeforeText)),
            // The same by the property's name, as some mods do.
            Patch(harmony, _godot, "Godot.GodotObject", "Set", [typeof(StringName), typeof(Variant)], nameof(BeforeSet)),
            Patch(harmony, _godot, "Godot.OptionButton", "AddItem", [typeof(string), typeof(int)], nameof(BeforeText)),
            Patch(harmony, _godot, "Godot.Control", "SetTooltipText", text, nameof(BeforeTooltip)),
            // Only the hint of an empty input box, never what the player types.
            Patch(harmony, _godot, "Godot.LineEdit", "SetPlaceholder", text, nameof(BeforeText)),
            Patch(harmony, _godot, "Godot.TextEdit", "SetPlaceholder", text, nameof(BeforeText)),
            // Mods have UI elements that draw all their texts themselves, after measuring them.
            PatchLongest(harmony, typeof(CanvasItem), "DrawString", nameof(BeforeDraw)),
            PatchLongest(harmony, typeof(CanvasItem), "DrawStringOutline", nameof(BeforeDraw)),
            PatchLongest(harmony, typeof(CanvasItem), "DrawMultilineString", nameof(BeforeDrawLines)),
            PatchLongest(harmony, typeof(CanvasItem), "DrawMultilineStringOutline", nameof(BeforeDrawLines)),
            PatchLongest(harmony, typeof(Font), "GetStringSize", nameof(BeforeMeasure)),
            PatchLongest(harmony, typeof(Font), "GetMultilineStringSize", nameof(BeforeMeasure)),
        ];
        // The game's language list, where every language has its own name.
        foreach (string language in new[] { "한국어", "日本語", "中文", "繁體中文" })
        {
            _translations.Know(language, null);
            _translations.AddLastingPiece(language, insideOthers: true);
        }
        AddModTexts();
        ((SceneTree)Engine.GetMainLoop()).ProcessFrame += EveryFrame;
        Write($"ready: target={target} port={settings["port"]} patches={patched.Count(done => done)}/{patched.Length}");
    }

    private static bool Patch(
        Harmony harmony, Assembly assembly, string type, string method, Type[] arguments, string? before,
        string? after = null)
    {
        try
        {
            MethodInfo? target = assembly.GetType(type)?.GetMethod(method, AccessTools.all, arguments);
            if (target == null)
            {
                Write($"skipped patch {type}.{method}: not in this game version");
                return false;
            }
            if (before == nameof(BeforeFormat))
            {
                _formatter = AccessTools.StaticFieldRefAccess<SmartFormatter>(
                    AccessTools.Field(typeof(LocManager), "_smartFormatter"));
            }
            harmony.Patch(
                target,
                before == null ? null : new HarmonyMethod(typeof(Mod), before),
                after == null ? null : new HarmonyMethod(typeof(Mod), after));
            return true;
        }
        catch (Exception error)
        {
            Write($"skipped patch {type}.{method}: {error.Message}");
            return false;
        }
    }

    /// <summary>Patches a method of which Godot also keeps the shorter parameter lists of its older versions.</summary>
    private static bool PatchLongest(Harmony harmony, Type type, string method, string before)
    {
        Type[] arguments = type.GetMethods().Where(other => other.Name == method)
            .Select(other => other.GetParameters().Select(parameter => parameter.ParameterType).ToArray())
            .MaxBy(types => types.Length) ?? [];
        return Patch(harmony, _godot, type.FullName!, method, arguments, before);
    }

    /// <summary>The mod list shows these texts straight from the manifests, together with other text.</summary>
    private static void AddModTexts()
    {
        try
        {
            // Hard-coded in English in the game's own mod list.
            var inside = new List<string> { "[gold]Author[/gold]", "[gold]Version[/gold]" };
            foreach (ModManifest manifest in ModManager.Mods.Select(mod => mod.manifest).OfType<ModManifest>())
            {
                if (manifest.name is { } name && _translations.IsForeign(name))
                {
                    _translations.AddLastingPiece(name, insideOthers: false);
                }
                inside.Add(manifest.description ?? "");
            }
            foreach (string text in inside.Distinct().Where(_translations.IsForeign))
            {
                _translations.AddLastingPiece(text, insideOthers: true);
            }
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static void EveryFrame()
    {
        try
        {
            _translations.Pump();
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static bool BeforeFormat(LocString __instance, ref string __result, out string? __state)
    {
        __state = null;
        try
        {
            if (SourceOf(__instance, OriginalRawText(__instance)) is not { } source)
            {
                return true;
            }
            __state = source;
            if (_translations.Find(source) is { } translation && Format(__instance, source, translation) is { } text)
            {
                __state = null;
                __result = text;
                _translations.MarkTranslated(text, source);
                return false;
            }
        }
        catch (LocException)
        {
            // A missing key: the game reports it itself.
        }
        catch (Exception error)
        {
            Report(error);
        }
        return true;
    }

    // Last, because the UI gets the text with the changes other mods make here.
    [HarmonyPriority(Priority.Last)]
    private static void AfterFormat(LocString __instance, string __result, string? __state)
    {
        if (__state == null)
        {
            return;
        }
        try
        {
            string output = __result;
            if (output.Contains("[/img]") && Format(__instance, __state, __state) is { } own
                && GameText.WithoutImagePaths(own) == GameText.WithoutImagePaths(output))
            {
                // A mod changed only the icons, which the translations can find again.
                output = own;
            }
            _translations.AddPiece(output, __state, translation =>
                // Different values now: the game is about to show this text again anyway.
                Format(__instance, __state, __state) == output ? Format(__instance, __state, translation) : null);
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    /// <summary>Returns the text with the changes of other mods, but not its translation.</summary>
    private static string OriginalRawText(LocString text)
    {
        _readsOriginal = true;
        try
        {
            return text.GetRawText();
        }
        finally
        {
            _readsOriginal = false;
        }
    }

    private static void AfterRawText(LocString __instance, ref string __result)
    {
        try
        {
            // Templates are handled when they are formatted.
            if (_readsOriginal || __result.Contains('{') || SourceOf(__instance, __result) is not { } source)
            {
                return;
            }
            if (_translations.Find(source) is { } translation)
            {
                __result = translation;
                _translations.MarkTranslated(translation, source);
            }
            else
            {
                _translations.AddPiece(__result, source, translated => translated);
            }
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static void BeforeText(object __instance, ref string __0) => Show(__instance, Place.Text, ref __0);

    private static void BeforeSet(GodotObject __instance, StringName property, ref Variant value)
    {
        if (__instance is Label or RichTextLabel or Button && property == _text && value.VariantType == Variant.Type.String)
        {
            string text = value.AsString();
            string shown = text;
            Show(__instance, Place.Text, ref shown);
            if (shown != text)
            {
                value = shown;
            }
        }
    }

    private static void BeforeTooltip(object __instance, ref string __0) => Show(__instance, Place.Tooltip, ref __0);

    private static void BeforeDraw(CanvasItem __instance, Font font, ref string text, float width, int fontSize) =>
        Draw(__instance, ref text, whole => IsTooWide(whole, font, width, fontSize));

    private static void BeforeDrawLines(CanvasItem __instance, ref string text) => Draw(__instance, ref text, _ => false);

    private static void BeforeMeasure(ref string text)
    {
        try
        {
            text = _translations.Measure(text);
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static void AfterReady(MegaRichTextLabel __instance)
    {
        try
        {
            string text = __instance.Text;
            foreach ((string table, string key) in _sceneTexts)
            {
                if (Official("eng", table).GetValueOrDefault(key) == text
                    && Official(_gameLanguage, table).TryGetValue(key, out string? translation))
                {
                    __instance.SetTextAutoSize(translation);
                }
            }
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static void Draw(CanvasItem target, ref string text, Func<string, bool> isTooWide)
    {
        try
        {
            text = _translations.Draw(target, text, isTooWide);
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static bool IsTooWide(string text, Font font, float width, int fontSize)
    {
        // Godot cuts what is wider than this, so the translation of a text the mod had to cut fits too.
        if (width <= 0)
        {
            return false;
        }
        // Not Font.GetStringSize, which measures the translation.
        using var line = new TextLine();
        line.AddString(text, font, fontSize);
        return line.GetSize().X > width;
    }

    private static void Show(object target, Place place, ref string text)
    {
        try
        {
            text = _translations.Show(target, place, text);
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static string? Format(LocString text, string source, string template)
    {
        try
        {
            LocManager manager = LocManager.Instance;
            // The same choice as in the game: English fallback text gets English number and plural rules.
            bool local = manager.GetTable(text.LocTable).IsLocalKey(text.LocEntryKey);
            CultureInfo culture = local ? manager.CultureInfo : CultureInfo.GetCultureInfo("en");
            return _formatter().Format(culture, template, text.Variables);
        }
        catch (Exception error)
        {
            _translations.Reject(source, $"the game cannot format the translation ({error.GetType().Name})");
            return null;
        }
    }

    /// <summary>Returns what to ask the app for, or null when a text of the game's tables is fine as it is.</summary>
    private static string? SourceOf(LocString text, string raw)
    {
        if (_translations.IsInTargetLanguage(raw))
        {
            return null;
        }
        (string, string) id = (text.LocTable, text.LocEntryKey);
        if (_sources.TryGetValue(id, out var known) && known.Raw == raw)
        {
            return known.Source;
        }
        string? source = _translations.IsForeign(raw) ? raw : null;
        if (source != null && _translations.HasOwnScript(raw))
        {
            // The author of the mod wrote it, and "乳 카드" has its foreign word on purpose.
            _translations.Know(raw, null);
        }
        else if (source != null
            // A mod can add keys to any table and replace official texts, so the text has to match too.
            && Official(LocManager.Instance.Language, text.LocTable).GetValueOrDefault(text.LocEntryKey) == raw
            && Official(_gameLanguage, text.LocTable).TryGetValue(text.LocEntryKey, out string? translation))
        {
            _translations.Know(raw, translation == raw ? null : translation);
        }
        _sources[id] = (raw, source);
        return source;
    }

    private static Dictionary<string, string> Official(string language, string table)
    {
        return _official.GetOrAdd($"res://localization/{language}/{table}.json", path =>
        {
            using Godot.FileAccess? file = Godot.FileAccess.Open(path, Godot.FileAccess.ModeFlags.Read);
            return file == null ? [] : JsonSerializer.Deserialize<Dictionary<string, string>>(file.GetAsText()) ?? [];
        });
    }

    private static void Report(Exception error)
    {
        // An error that repeats every frame would fill the game's log.
        if (_problems++ < 10)
        {
            Write($"error: {error}");
        }
    }

    private static void Write(string message) => Log.Info($"[GameTranslator] {message}");

    private sealed class Screen : IScreen
    {
        private static readonly string? _gameFolder = Path.GetDirectoryName(_game.Location);
        private readonly ConcurrentDictionary<Assembly, bool> _isMod = new();

        public bool IsVisible(object target)
        {
            return target is Control control && control.IsVisibleInTree() && control.GetViewportRect().Intersects(
                control.GetGlobalTransformWithCanvas() * new Rect2(Vector2.Zero, control.Size), includeBorders: true);
        }

        public string? Read(object target, Place place)
        {
            if (!GodotObject.IsInstanceValid((GodotObject)target))
            {
                return null;
            }
            return target switch
            {
                _ when place == Place.Drawn => "",
                Control control when place == Place.Tooltip => control.TooltipText,
                Label label => label.Text,
                RichTextLabel label => label.Text,
                Button button => button.Text,
                LineEdit input => input.PlaceholderText,
                TextEdit input => input.PlaceholderText,
                _ => null,
            };
        }

        public void Write(object target, Place place, string text)
        {
            switch (target)
            {
                case CanvasItem canvas when place == Place.Drawn:
                    (canvas as Control)?.UpdateMinimumSize();
                    canvas.QueueRedraw();
                    break;
                case Control control when place == Place.Tooltip:
                    control.TooltipText = text;
                    break;
                case MegaLabel label:
                    label.SetTextAutoSize(text);
                    break;
                case MegaRichTextLabel label:
                    label.SetTextAutoSize(text);
                    break;
                case Label label:
                    label.Text = text;
                    break;
                case RichTextLabel label:
                    label.Text = text;
                    break;
                case Button button:
                    button.Text = text;
                    break;
                case LineEdit input:
                    input.PlaceholderText = text;
                    break;
                case TextEdit input:
                    input.PlaceholderText = text;
                    break;
            }
        }

        public bool CalledByMod()
        {
            return new StackTrace(false).GetFrames()
                .Select(frame => frame.GetMethod()?.DeclaringType?.Assembly)
                .Any(assembly => assembly != null && _isMod.GetOrAdd(assembly, IsMod));
        }

        public void Log(string message) => Mod.Write(message);

        // Mods load their assemblies from their own folders or from memory, the game from its data folder.
        private static bool IsMod(Assembly assembly)
        {
            return !assembly.IsDynamic && assembly != typeof(Mod).Assembly
                && Path.GetDirectoryName(assembly.Location) != _gameFolder;
        }
    }
}
