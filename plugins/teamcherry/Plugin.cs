using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using BepInEx;
using BepInEx.Logging;
using HarmonyLib;
using TMProOld;
using UnityEngine;

namespace GameTranslator;

/// <summary>Something other than a text element whose text the translations can replace.</summary>
internal interface IElement
{
    string? Text { get; }

    void Write(string text);
}

/// <summary>Connects the game's language files, text elements and fonts to the translations.</summary>
[BepInPlugin("GameTranslator", "Game Translator", "1.0.0")]
public sealed class Plugin : BaseUnityPlugin, IScreen
{
    internal static Translations Translations = null!;
    internal static ManualLogSource Log = null!;
    private static int _mainThread;
    private static int _problems;

    internal static bool OnMainThread => Thread.CurrentThread.ManagedThreadId == _mainThread;

    // Not Awake: patching Language.Get makes Mono run the static constructor of Language, which reads the player's
    // language, and that works only after the game has set up its Platform before the first scene.
    private void Start()
    {
        Log = Logger;
        _mainThread = Thread.CurrentThread.ManagedThreadId;
        // The installer writes this file.
        string config = Path.Combine(Path.GetDirectoryName(Info.Location)!, "config.txt");
        Dictionary<string, string> settings = File.ReadLines(config)
            .Select(line => line.Split('=', 2)).Where(pair => pair.Length == 2)
            .ToDictionary(pair => pair[0].Trim(), pair => pair[1].Trim());
        string target = settings["target"];
        Translations = new Translations(this, target, int.Parse(settings["port"]));

        var harmony = new Harmony("GameTranslator");
        // Lambdas, so that a type missing from another version of the game costs only its own patch.
        bool[] patched =
        [
            Patch("Language.Get", () => EntryPatch.Apply(harmony, target)),
            Patch("TMP_Text.text", () => TextPatch.Apply(harmony)),
            Patch("DialogueBox.ParseTextForDialogueLines", () => DialoguePatch.Apply(harmony)),
            Patch("TextMeshProFontFallback.OnChangedLanguage", () => FontPatch.Apply(harmony, target)),
        ];
        Log.LogInfo($"ready: target={target} port={settings["port"]} patches={patched.Count(done => done)}/{patched.Length}");
    }

    private void Update()
    {
        try
        {
            Translations?.Pump();
        }
        catch (Exception error)
        {
            Report(error);
        }
    }

    private static bool Patch(string name, Action apply)
    {
        try
        {
            apply();
            return true;
        }
        catch (Exception error)
        {
            Log.LogWarning($"skipped patch {name}: {error.GetType().Name}: {error.Message}");
            return false;
        }
    }

    /// <summary>Returns a method of the game, or throws if this version of the game does not have it.</summary>
    internal static MethodInfo Find(Type type, string method, params Type[] arguments) =>
        AccessTools.DeclaredMethod(type, method, arguments) ?? throw new MissingMethodException(type.Name, method);

    /// <summary>An error in here must not stop the game's own code, or fill its log.</summary>
    internal static void Report(Exception error)
    {
        if (++_problems <= 5)
        {
            Log.LogError(error);
        }
    }

    bool IScreen.IsVisible(object target)
    {
        if (target is not TMP_Text element)
        {
            return true;
        }
        if (!element.isActiveAndEnabled)
        {
            return false;
        }
        Renderer renderer = element.GetComponent<Renderer>();
        return renderer == null || renderer.isVisible;
    }

    string? IScreen.Read(object target)
    {
        if (target is IElement other)
        {
            return other.Text;
        }
        var element = (TMP_Text)target;
        return element == null ? null : element.text;
    }

    void IScreen.Write(object target, string text)
    {
        if (target is IElement other)
        {
            other.Write(text);
        }
        else
        {
            ((TMP_Text)target).text = text;
        }
    }

    bool IScreen.CanDraw(string text) => FontPatch.CanDraw(text);

    void IScreen.Log(string message) => Log.LogInfo(message);
}
