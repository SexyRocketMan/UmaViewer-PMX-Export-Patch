using System;
using System.IO;
using System.Runtime.InteropServices;
using UnityEngine;

/// <summary>
/// Makes a player run readable from the shell that started it.
///
/// A Unity player's <c>Debug.Log</c> goes to `Player.log` under `AppData\LocalLow`, never to the terminal that launched
/// it - so a command line run printed nothing at all where a user was looking, and the run read as a hang. This
/// attaches the process to its parent console (the shell window) and mirrors every log line there. Started from a
/// double-click, or from a shell that has already exited, there is no console to attach to and every call here is a
/// no-op; nothing else about the run changes.
///
/// Editor runs are untouched: the editor's console already works, and `-executeMethod` writes to it.
/// </summary>
public static class CliConsole
{
    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AttachConsole(int processId);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr GetStdHandle(int handle);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool FreeConsole();

    private const int AttachParentProcess = -1;
    private const int StdOutputHandle = -11;

    /// <summary>True once log lines are reaching a terminal.</summary>
    public static bool Engaged { get; private set; }

    /// <summary>Where this run's log is, or empty when no file could be opened. Always set for a player run.</summary>
    public static string LogPath { get; private set; } = "";

    private static StreamWriter _file;

    /// <summary>
    /// Attaches to the parent console when there is one, and opens a log file beside the executable either way.
    ///
    /// The file is the channel that always works: `AttachConsole` needs a shell that is still there and hands its
    /// console to us, which a shortcut, a double-click, or a launcher that pipes output does not have. A user who sees
    /// nothing in the window can therefore read `logs/AgemaViewer-cli.log`, and the path is printed at the start of
    /// every run.
    /// </summary>
    public static void Engage()
    {
        if (Engaged || !string.IsNullOrEmpty(LogPath)) return;
#if UNITY_EDITOR
        return;
#else
        if (!Application.isPlaying) return;
        OpenLogFile();
        try
        {
            if (!AttachConsole(AttachParentProcess)) return;
            var handle = GetStdHandle(StdOutputHandle);
            if (handle == IntPtr.Zero || handle == new IntPtr(-1)) return;
            Console.SetOut(new StreamWriter(Console.OpenStandardOutput()) { AutoFlush = true });
            Engaged = true;
        }
        catch (Exception error)
        {
            // a console that cannot be opened must not take the run down; the file still has everything
            Debug.Log($"[AgemaViewer] no console to write to ({error.GetType().Name}: {error.Message})");
        }
#endif
    }

    /// <summary>
    /// Opens `logs/AgemaViewer-cli.log` beside the executable, keeping the previous run as `AgemaViewer-cli.prev.log`.
    ///
    /// It used to truncate, which threw away the only record of a run that failed - a first-run defect was reported with
    /// no evidence left to read. The previous log now survives one run.
    /// </summary>
    private static void OpenLogFile()
    {
        try
        {
            string folder = Path.Combine(Path.GetDirectoryName(Application.dataPath) ?? ".", "logs");
            Directory.CreateDirectory(folder);
            LogPath = Path.Combine(folder, "AgemaViewer-cli.log");
            string previous = Path.Combine(folder, "AgemaViewer-cli.prev.log");
            try
            {
                if (File.Exists(LogPath)) File.Copy(LogPath, previous, true);
            }
            catch { /* a locked previous log is not worth failing a run over */ }
            _file = new StreamWriter(new FileStream(LogPath, FileMode.Create, FileAccess.Write, FileShare.ReadWrite))
            {
                AutoFlush = true
            };
            // one subscription for both channels: `Line` only logs, and this mirrors every line to the file and the
            // console exactly once. Two subscriptions wrote each line twice, which is what a first run showed.
            // The stack trace comes along: an exception with its frames is the difference between a bug report and a
            // shrug, and dropping them is what made the first failed run unreadable.
            Application.logMessageReceived += (message, stackTrace, type) =>
                Write(string.IsNullOrEmpty(stackTrace) ? message : message + Environment.NewLine + stackTrace);
        }
        catch (Exception error)
        {
            LogPath = "";
            Debug.Log($"[AgemaViewer] could not open a log file ({error.GetType().Name}: {error.Message})");
        }
    }

    /// <summary>Logs one line; the subscription opened by `Engage` mirrors it to the file and the console.</summary>
    public static void Line(string message) => Debug.Log(message);

    /// <summary>
    /// Flushes and releases everything this opened, just before the process ends.
    ///
    /// Both halves matter. The log file is the record of the run and has to be complete on disk; the console is the
    /// other way round - a process that leaves itself attached to the shell it borrowed can leave that shell waiting on
    /// it, which is what "the app closed but the prompt never came back" is. `FreeConsole` gives the console back.
    /// </summary>
    public static void Shutdown()
    {
        try { if (_file != null) { _file.Flush(); _file.Dispose(); } } catch { /* a full disk is not worth a hang */ }
        _file = null;
        if (!Engaged) return;
        try { Console.Out.Flush(); } catch { /* as above */ }
        try { FreeConsole(); } catch { /* the console may already be gone */ }
        Engaged = false;
    }

    private static void Write(string message)
    {
        if (_file != null)
        {
            try { _file.WriteLine(message); } catch { /* a closed file is not the run's problem */ }
        }
        if (!Engaged) return;
        try { Console.Out.WriteLine(message); } catch { /* the console can close mid-run */ }
    }

}
