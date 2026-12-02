using System.IO;
using UnityEditor;
using UnityEngine;

/// <summary>
/// The editor-side switches for the export options that change what a pmx contains: `Config.PmxOutlineNormals`
/// (opt-in until 3.6-dev.3) and `Config.PmxDropDuplicateSubmeshes` (on by default). Both are otherwise reachable only
/// from the command line (`-umaOutlineNormals`, `-umaDropDuplicates` and their `No` twins, through
/// `Tools/headless_export.ps1`).
///
/// Why menu items and not settings rows: the settings panel's toggles are hand-wired serialized fields in
/// `Assets/Scenes/Version2.unity`, so adding a row there is a scene edit, and these switches are decisions about the
/// *next export* rather than viewer preferences. A menu item needs no scene at all, and it writes the same
/// `Config.json` the exporter already reads, so the two routes cannot disagree.
///
/// What turning them on changes: `ModelExporter` writes the game's outline normal set into a fourth spare UV
/// (`ExtraUvNumber` 3 -> 4), and writes a surface once when a mesh carries it twice. Off is the old behaviour, byte
/// for byte. `docs/BODY_MESH_DUPLICATION.md` and the add-on's `docs/OUTLINES.md` have the measurements;
/// `Tools/verify_outline_normals_menu.ps1` is the gate.
/// </summary>
public static class UmaPmxExportMenu
{
    private const string MenuPath = "Tools/Uma PMX Export/Outline normals in a fourth UV";
    private const string DropPath = "Tools/Uma PMX Export/Drop duplicate submeshes";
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

    [MenuItem(DropPath)]
    private static void ToggleDrop()
    {
        SetDrop(!StoredDrop());
    }

    [MenuItem(DropPath, true)]
    private static bool ToggleDropValidate()
    {
        Menu.SetChecked(DropPath, StoredDrop());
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

    /// <summary>The duplicate trim as the exporter will see it: from the loaded config, or from the file if nothing loaded it.</summary>
    public static bool StoredDrop()
    {
        if (Config.Instance != null) return Config.Instance.PmxDropDuplicateSubmeshes;
        string path = Config.configPath;
        if (!File.Exists(path)) return true;  // the exporter's own default when nothing is stored
        return !File.ReadAllText(path).Contains("\"PmxDropDuplicateSubmeshes\": false");
    }

    /// <summary>Turn the duplicate trim on or off and persist it. Returns the value it now holds.</summary>
    public static bool SetDrop(bool on)
    {
        Config config = Config.Instance != null ? Config.Instance : Config.Ensure();
        config.PmxDropDuplicateSubmeshes = on;
        config.UpdateConfig(false);
        Debug.Log($"{Tag} duplicate submeshes {(on ? "dropped" : "kept")} - the next model export "
                  + $"{(on ? "writes each repeated surface once" : "writes a surface twice when a mesh carries it twice")}"
                  + $"; stored in {Path.GetFullPath(Config.configPath)}");
        return config.PmxDropDuplicateSubmeshes;
    }

    public static void SetDropDuplicatesOn() => SetDrop(true);

    public static void SetDropDuplicatesOff() => SetDrop(false);

    public static void ReportDropDuplicates()
    {
        Debug.Log($"{Tag} stored duplicate submeshes dropped = {StoredDrop()}");
    }
}
