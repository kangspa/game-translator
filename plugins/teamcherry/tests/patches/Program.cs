using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Runtime.Serialization;
using System.Text;
using System.Threading;
using BepInEx.Logging;
using GameTranslator;
using HarmonyLib;
using TeamCherry.Localization;
using TMProOld;
using UnityEngine;

// The game's own dialogue code runs here one step at a time, without the engine: its objects are empty, and its waits,
// animations and text layout do nothing. Entries and their translations are in run_patches.py.
internal static class Program
{
    private static readonly DialogueBox Box = Create<DialogueBox>();
    private static readonly TextMeshPro Mesh = CreateText();
    private static string _measured = "";
    private static int _problems;

    private static int Main(string[] args)
    {
        // Mono's own writer can start with a byte order mark.
        Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
        try
        {
            Run(int.Parse(args[args.Length - 1]));
        }
        catch (Exception error)
        {
            Console.WriteLine($"FAILED: {error}");
            return 1;
        }
        return _problems;
    }

    private static void Run(int port)
    {
        Plugin.Log = new ManualLogSource("test");
        Plugin.Log.LogEvent += (_, log) => Check(log.Level.ToString(), "Info", log.Data.ToString());
        Set(null, typeof(Plugin), "_mainThread", Thread.CurrentThread.ManagedThreadId);
        Plugin.Translations = new Translations(new Screen(), "ko", port);
        var harmony = new Harmony("test");
        TextPatch.Apply(harmony);
        DialoguePatch.Apply(harmony);
        FontPatch.Apply(harmony, "ko");
        foreach (MethodInfo method in new[]
        {
            AccessTools.Method(typeof(ToolItemManager), nameof(ToolItemManager.HideAttackToolReminder)),
            AccessTools.Method(typeof(HeroTalkAnimation), nameof(HeroTalkAnimation.SetTalking)),
            AccessTools.Method(typeof(EventRegister), nameof(EventRegister.SendEvent), [typeof(string), typeof(GameObject)]),
            AccessTools.Method(typeof(Animator), nameof(Animator.Play), [typeof(string)]),
            AccessTools.Method(typeof(MonoBehaviour), nameof(MonoBehaviour.StartCoroutine), [typeof(IEnumerator)]),
        })
        {
            harmony.Patch(method, new HarmonyMethod(typeof(Program), nameof(Skip)));
        }
        harmony.Patch(
            AccessTools.Method(typeof(TextMeshPro), nameof(TextMeshPro.GetTextInfo)),
            new HarmonyMethod(typeof(Program), nameof(OnePage)));
        Set(null, typeof(DialogueBox), "_instance", Box);
        Set(Box, typeof(DialogueBox), "textMesh", Mesh);
        Set(Box, typeof(DialogueBox), "animator", Create<Animator>());
        Set(Box, typeof(DialogueBox), "instigator", Create<Npc>());
        Tell("start");
        Tell("connect");

        // An element of a menu.
        Plugin.Translations.AddEntry("Bone Bottom");
        TextMeshPro element = CreateText();
        element.text = "Bone Bottom";
        Check(element.text, "Bone Bottom", "the original first");
        Pump();
        Check(element.text, "뼈바닥", "the answer");

        // The box is open from the conversation before, and closes first because somebody else speaks now.
        Talks("<hpage>Who are you?<page=S>A bug.<page>Bye.", "", "H:누구? | S:벌레. | N:안녕.");
        Talks("Other pages<page>two", "", "N:한 쪽");
        Talks("One page", "", "N:첫 쪽 | H:다음 쪽");
        // The answer comes while the first page is on screen.
        Talks("Now<page>two pages", "Now", "N:Now | N:이제 한 쪽");
        Talks("Also<hpage>me", "Also", "N:Also | N:또한 | H:나");
        // The answer comes while the box closes between two speakers.
        Talks("Before<hpage>after", "Before...", "N:Before | H:뒤");
        Talks("Too late<hpage>for this", "Too late...", "N:Too late | H:for this");
        // Known by now.
        Talks("Other pages<page>two", "", "N:한 쪽");

        // The game lists the Korean font after a Chinese one that has some of its letters.
        TMP_FontAsset own = Create<TMP_FontAsset>(), korean = Create<TMP_FontAsset>(), chinese = Create<TMP_FontAsset>();
        own.fallbackFontAssets = [chinese, korean];
        Type type = AccessTools.Inner(typeof(TextMeshProFontFallback), "Fallback");
        object fallback = Activator.CreateInstance(type);
        Set(fallback, type, "language", GlobalEnums.SupportedLanguages.KO);
        Set(fallback, type, "fallbackFonts", new List<TMP_FontAsset> { korean, chinese });
        var fallbacks = (IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(type));
        fallbacks.Add(fallback);
        TextMeshProFontFallback helper = Create<TextMeshProFontFallback>();
        helper.font = own;
        Set(helper, typeof(TextMeshProFontFallback), "languageFallbacks", fallbacks);
        FieldInfo known = AccessTools.Field(typeof(TextMeshProFontFallback), "fallbacks");
        known.SetValue(helper, Activator.CreateInstance(known.FieldType));
        TMP_Settings settings = Create<TMP_Settings>();
        Set(settings, typeof(TMP_Settings), "m_fallbackFontAssets", new List<TMP_FontAsset>());
        Set(null, typeof(TMP_Settings), "s_Instance", settings);
        helper.OnChangedLanguage(LanguageCode.EN);
        Check(own.fallbackFontAssets.IndexOf(korean) + "/" + own.fallbackFontAssets.Count, "0/2", "the Korean font is first");
        Tell("done");
    }

    /// <summary>Runs a conversation to its end. The answer comes while the given text is on screen, or with "..." after it
    /// was, while the box is closed. "" is the start of the conversation.</summary>
    private static void Talks(string entry, string answered, string expected)
    {
        Plugin.Translations.AddEntry(entry);
        Set(Box, typeof(DialogueBox), "isBoxOpen", true);
        // Whoever spoke last. The same speaker goes on when the first page has to be there at once.
        bool isSame = answered.Length > 0;
        Set(Box, typeof(DialogueBox), "currentLine", new DialogueBox.DialogueLine { Event = isSame ? null : "other" });
        List<DialogueBox.DialogueLine> lines = DialogueBox.ParseTextForDialogueLines(entry);
        var run = (IEnumerator)AccessTools.Method(typeof(DialogueBox), "RunDialogue").Invoke(Box, [lines, false, null, 1]);
        var shown = new List<string>();
        string last = "";
        while (run.MoveNext())
        {
            if (Mesh.text != last && Mesh.text.Length > 0)
            {
                Check(_measured, Mesh.text, "the text whose letters the game counts");
            }
            Note();
            if (answered == Mesh.text || (Mesh.text.Length == 0 && answered == last + "..."))
            {
                Pump();
                Note();
            }
        }
        Check(string.Join(" | ", shown), expected, entry);

        void Note()
        {
            if (Mesh.text.Length > 0 && Mesh.text != last)
            {
                last = Mesh.text;
                var line = (DialogueBox.DialogueLine)AccessTools.Field(typeof(DialogueBox), "currentLine").GetValue(Box);
                shown.Add($"{(line.IsPlayer ? "H" : line.Event ?? "N")}:{last}");
            }
        }
    }

    private static void Pump()
    {
        for (int i = 0; i < 40; i++)
        {
            Plugin.Translations.Pump();
            Thread.Sleep(5);
        }
    }

    private static void Check(string actual, string expected, string what)
    {
        if (actual != expected)
        {
            Console.WriteLine($"FAILED: {what}: '{actual}', not '{expected}'");
            _problems++;
        }
    }

    private static void Tell(string what)
    {
        Console.WriteLine(what);
        Console.ReadLine();
    }

    private static bool Skip() => false;

    private static bool OnePage(TMP_Text __instance, string text, ref TMP_TextInfo __result)
    {
        _measured = text;
        __result = __instance.textInfo;
        return false;
    }

    private static void Set(object? target, Type type, string field, object? value) =>
        AccessTools.Field(type, field).SetValue(target, value);

    /// <summary>Returns an object that Unity takes for a living one.</summary>
    private static T Create<T>()
    {
        object created = FormatterServices.GetUninitializedObject(typeof(T));
        Set(created, typeof(UnityEngine.Object), "m_CachedPtr", new IntPtr(1));
        return (T)created;
    }

    private static TextMeshPro CreateText()
    {
        TextMeshPro text = Create<TextMeshPro>();
        Set(text, typeof(TMP_Text), "m_textInfo", new TMP_TextInfo { pageCount = 1 });
        // Otherwise it registers itself for the next frame.
        Set(text, typeof(TMP_Text), "m_verticesAlreadyDirty", true);
        Set(text, typeof(TMP_Text), "m_layoutAlreadyDirty", true);
        return text;
    }

    private sealed class Npc : NPCControlBase
    {
    }

    private sealed class Screen : IScreen
    {
        public bool IsVisible(object target) => true;

        public string? Read(object target) => target is IElement element ? element.Text : ((TMP_Text)target).text;

        public void Write(object target, string text)
        {
            if (target is IElement element)
            {
                element.Write(text);
            }
            else
            {
                ((TMP_Text)target).text = text;
            }
        }

        public bool CanDraw(string text) => FontPatch.CanDraw(text);

        public void Log(string message)
        {
        }
    }
}
