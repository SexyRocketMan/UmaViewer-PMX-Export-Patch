using System;
using UnityEngine;

/// <summary>
/// The player's way into the command line: when the viewer is started with flags the CLI understands, this takes
/// over before the user interface is ever clicked, runs one job, and quits with that job's exit code.
///
/// It is the reason the runner was moved out of `Assets/Editor/`: the same code now runs in a build, so a user
/// with `AgemaViewer.exe` and no Unity install can export a model, record a motion or dump the props the way the
/// editor can. Nothing here decides *what* to do - that is <see cref="UmaHeadlessExport"/>, unchanged; this only
/// detects the flags, keeps a driver object alive to deliver frames, and makes the window not matter.
/// </summary>
public static class UmaCliBootstrap
{
    /// <summary>True once a CLI run has taken the process over, so nothing else tries to.</summary>
    public static bool Engaged { get; private set; }

    /// <summary>
    /// Runs after the first scene loads: the last moment before the viewer's own scripts would start presenting
    /// themselves, and the first moment this code can see a loaded scene.
    /// </summary>
    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    private static void Boot()
    {
        if (Engaged) return;

        // This fires in the editor as well, because the editor also runs runtime initialisation when it enters
        // play mode - and an editor run already has its own entry point (`-executeMethod Run`, which opens the
        // scene and arms the runner). Engaging here too would run the whole pipeline twice, disable the canvases
        // the editor run may want, and leave two drivers ticking one state machine. Measured: it did exactly
        // that, and the run then hung until its timeout.
        if (CliHost.IsEditor) return;

        string[] argv = Environment.GetCommandLineArgs();
        if (!UmaHeadlessExport.LooksLikeCommandLine(argv)) return;
        if (!Application.isPlaying) return;

        Engaged = true;
        // before the first log line, so the run is readable in the shell that started it and not only in Player.log
        CliConsole.Engage();
        MakeHeadless();
        Debug.Log($"[AgemaViewer] command line mode: {argv.Length} argument(s), "
                  + $"{Application.productName} {Application.version}");
        if (!string.IsNullOrEmpty(CliConsole.LogPath))
        {
            Debug.Log($"[AgemaViewer] this run's log: {CliConsole.LogPath}");
        }

        // the driver has to outlive the scene: a run crosses several scene loads' worth of waiting
        var host = CliHost.KeepAlive("UmaCliDriver");
        host.AddComponent<UmaCliDriver>();

        UmaHeadlessExport.Begin(argv);
    }

    /// <summary>
    /// Hides what a run has no one to look at. The UI stays *alive* - a prop's texture-set rows are built into the
    /// materials panel, and `--variant` drives them - but nothing is drawn, the cursor is released, and the window
    /// is not asked to be interactive.
    /// </summary>
    private static void MakeHeadless()
    {
        foreach (var canvas in UnityEngine.Object.FindObjectsOfType<Canvas>(true))
        {
            if (!canvas) continue;
            canvas.enabled = false;      // stops drawing; the objects and their scripts stay
        }
        foreach (var camera in UnityEngine.Object.FindObjectsOfType<Camera>(true))
        {
            // nothing to look at, and the run drives its own camera when it needs one: do not spend a render on it
            if (camera && camera.targetTexture == null) camera.enabled = false;
        }
        // The orbit controller is the viewer's mouse-driven camera, and it reads the user interface's camera settings
        // every frame. With the canvases off that reference is gone, so it raised a NullReferenceException per frame -
        // measured at 971 in one 40 s run, which buried every useful line in the log and cost the run real time. It has
        // nothing to do here: a screenshot sets the camera's transform directly.
        int orbits = 0;
        foreach (var orbit in UnityEngine.Object.FindObjectsOfType<CameraOrbit>(true))
        {
            if (!orbit) continue;
            orbit.enabled = false;
            orbits++;
        }
        if (orbits > 0) Debug.Log($"[AgemaViewer] headless: {orbits} orbit controller(s) switched off");

        Cursor.visible = false;
        Cursor.lockState = CursorLockMode.Locked;
        Application.targetFrameRate = 60;
        Screen.sleepTimeout = SleepTimeout.NeverSleep;
    }
}

/// <summary>
/// Delivers one frame per <c>Update</c> to the run. The editor gets its frames from
/// `EditorApplication.update`; a player has only this.
/// </summary>
public class UmaCliDriver : MonoBehaviour
{
    private void Awake() => DontDestroyOnLoad(gameObject);

    private void Update() => CliHost.Tick();

    // Draws the run's one status line. IMGUI, because a run disables every canvas and so draws nothing else.
    private void OnGUI() => CliStatus.Draw();
}
