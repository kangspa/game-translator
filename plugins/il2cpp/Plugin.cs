using System;
using BepInEx;
using BepInEx.Unity.IL2CPP;
using HarmonyLib;
using XUnity.Common.Constants;

namespace GameTranslator;

/// <summary>Loads the Windows font in games that were built without Resources.Load(string). XUnity.AutoTranslator
/// cannot run its own method for that in such a game, and falls back to one that only knows font files.</summary>
[BepInPlugin("game-translator.font", "Game Translator", "1.0.0")]
[BepInDependency("gravydevsupreme.xunity.autotranslator")]
public sealed class Plugin : BasePlugin
{
    public override void Load() => new Harmony("game-translator.font").Patch(
        AccessTools.Method(
            Type.GetType("XUnity.AutoTranslator.Plugin.Core.Fonts.FontHelper, XUnity.AutoTranslator.Plugin.Core"),
            "GetTextMeshProFontByCustomProxies"),
        prefix: new HarmonyMethod(typeof(Plugin), nameof(LoadWindowsFont)));

    private static bool LoadWindowsFont(string assetBundle, ref UnityEngine.Object __result)
    {
        const int size = 90;  // As in XUnity.AutoTranslator.
        __result = (UnityEngine.Object)UnityTypes.TMP_FontAsset_Methods.CreateFontAsset?.Invoke(null, [assetBundle, "", size]);
        if (__result == null)
        {
            return true;
        }
        UnityEngine.Object.DontDestroyOnLoad(__result);
        return false;
    }
}
