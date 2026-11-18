using System.IO;
using UnityEditor;
using UnityEngine;

/// <summary>
/// The editor-side switch for `Config.PmxOutlineNormals`, which is opt-in and otherwise only reachable from the
/// command line (`-umaOutlineNormals` / `Tools/headless_export.ps1 -OutlineNormals`).
///
/// Why a menu item and not a settings row: the settings panel's toggles are hand-wired serialized fields in
/// `Assets/Scenes/Version2.unity`, so adding a row there is a scene edit, and this switch is a decision about the
/// *next export* rather than a viewer preference. A menu item needs no scene at all, and it writes the same
/// `Config.json` the exporter already reads, so the two routes cannot disagree.
///
/// What turning it on changes: `ModelExporter` writes the game's outline normal set into a fourth spare UV
/// (`ExtraUvNumber` 3 -> 4), measured and documented in the add-on's `docs/OUTLINES.md`. Off is the old behaviour,
/// byte for byte. `Tools/verify_outline_normals_menu.py` is the gate.
/// </summary>
public static class UmaPmxExportMenu
{
    private const string MenuPath = "Tools/Uma PMX Export/Outline normals in a fourth UV";
    private const string Tag = "[pmxexport]";

    [MenuItem(MenuPath)]
    private static void Toggle()
    {
        Set(!Stored());
    }

    [MenuItem(MenuPath, true)]
    private static bool ToggleValidate()
    {
        Menu.SetChecked(MenuPath, Stored());
        return true;
    }

    /// <summary>The flag as the exporter will see it: from the loaded config, or from the file if nothing loaded it.</summary>
    public static bool Stored()
    {
        if (Config.Instance != null) return Config.Instance.PmxOutlineNormals;
        string path = Config.configPath;
        if (!File.Exists(path)) return false;
        // read as text on purpose: constructing a Config rewrites the file, and a menu that does that on every
        // redraw would be a side effect nobody asked for
        return File.ReadAllText(path).Contains("\"PmxOutlineNormals\": true");
    }

    /// <summary>Turn the flag on or off and persist it. Returns the value it now holds.</summary>
    public static bool Set(bool on)
    {
        Config config = Config.Instance != null ? Config.Instance : Config.Ensure();
        config.PmxOutlineNormals = on;
        // false: the flag is read when an export runs, so nothing has to be restarted for it to take effect
        config.UpdateConfig(false);
        Debug.Log($"{Tag} outline normals {(on ? "on" : "off")} - the next model export "
                  + $"{(on ? "writes the game's set into UV4" : "carries three spare UVs again")}; stored in "
                  + $"{Path.GetFullPath(Config.configPath)}");
        return config.PmxOutlineNormals;
    }

    // Batch-mode entry points, for Tools/verify_outline_normals_menu.py: `-executeMethod` takes no arguments.

    public static void SetOutlineNormalsOn() => Set(true);

    public static void SetOutlineNormalsOff() => Set(false);

    public static void ReportOutlineNormals()
    {
        Debug.Log($"{Tag} stored outline normals = {Stored()}");
    }
}
