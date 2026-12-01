# Screenshots, GIFs and PNG sequences

Three recorders, one rule: **a recording has to be able to end.** Each of them writes frames for as long as a
clip runs, borrows settings from the viewer while it does, and has to hand everything back — including after
something outside it goes wrong.

## Where the files go

| what | default location | can the user choose |
|---|---|---|
| screenshot (`TakeScreenshot`) | `<app>/Screenshots/UmaViewer_<timestamp>.png` | no |
| GIF (`BeginRecordGif`) | held in memory, then saved through its own dialog | yes |
| **PNG sequence** (`BeginRecordImageSequence`) | asks for a folder, then writes `<picked>/UmaViewer_<timestamp>/000.png…` | **yes** — a folder browser, the same idea as the VMD save dialog |

The sequence's dialog opens where the last sequence went (`Config.LastSequenceFolder`), exactly as the model
and VMD dialogs reopen where their last file went; the first run falls back to the `Screenshots` folder beside
the app. Each recording gets its own `UmaViewer_<timestamp>` folder inside the one that was picked, so two
takes never overwrite each other and one take's frames stay together.

*(On Android there is no folder browser, so the sequence writes to `persistentDataPath/Screenshots` and the
dialog step is skipped. The old code wrote to `persistentDataPath/../Screenshots`, i.e. outside the app's own
`files` directory — which is not writable on current Android; this is the one behaviour change on that
platform.)*

## Why the button used to stop working: "Hide UI"

Reported as *"Record PNG Sequence stops working after using the Hide UI button"*, without a reproduction. It
is real, and the mechanism is one sentence: **the recorders ran as coroutines on the `Screenshot` component,
and the Hide UI button switches off the object that component lives under.**

```
Canvas
└── UI                     ← the object the Hide UI button toggles (ToggleUIPanel, its own ancestor)
    └── Panels
        └── Settings
            └── Viewport/Content
                └── Screenshot   ← the component whose coroutines recorded the frames
```

A coroutine does not run while its GameObject is inactive. So hiding the UI mid-recording stopped the loop
where it stood: no more frames were written, `recording` stayed `true`, and the button stayed
`interactable = false` — from then on every press returned on the first line. Nothing was logged, because
nothing threw.

Measured in this project's own scene (`UMA_HIDEUI_PROBE=1`), with two identical counters started either side
of the boundary and the UI switched off between them:

| host | ticks while the UI is hidden |
|---|---|
| `Screenshot` component (under `Canvas/UI`) | **0** — it never ran at all, because the panel it lives in starts closed |
| `ViewerMain` (a root object) | **3** |

That is the whole diagnosis, and it also explains why it is awkward to reproduce: the recording has to be
running when the UI is hidden, and the counter shows the coroutine was already not running whenever the
settings panel was closed.

### The fix, in three parts

1. **A host the UI cannot switch off.** Both recorders start through `Screenshot.Host`, which resolves to
   `UmaViewerMain` (the `ViewerMain` root object) and falls back to the component only if the viewer is not
   there. `Tools/verify_hide_ui.py` fails if a recorder goes back to `StartCoroutine` on the component.
2. **A `finally` around every recording.** `recording`, the button's `interactable`, the animator speed, the
   progress slider, the post-processing layer and the button's caption are all restored there — so finishing,
   cancelling, a clip that turns out to be null, or a coroutine dying still leaves the recorder usable. This
   also fixes a second, quieter instance of the same bug: `if (animator == null) yield break;` used to leave
   `recording` true as well.
3. **A caption lookup that survives being hidden.** The button's `TMP_Text` was fetched with
   `GetComponentInChildren<TMP_Text>()`, which skips inactive children — null while the UI is hidden, so the
   write threw and killed the coroutine. The lookup now includes inactive objects.

A missing motion is also reported now instead of throwing on a null `clip_2`: "No motion is loaded, so there
is no clip to record".

## Checking it

```powershell
python Tools/verify_hide_ui.py --selftest    # six synthetic cases, no editor needed
python Tools/verify_hide_ui.py --scan        # one editor boot, then every check
python Tools/verify_hide_ui.py --log Logs/headless_export_20261114_142047.log
```

It checks three things: the measurement above (a UI-tree coroutine must not advance while the root one does);
that both recorders start through `Host` and restore in a `finally`; and that the sequence really asks for a
folder and remembers it in `Config.LastSequenceFolder`. Run against the source from before the fix it reports
all four of those as failures, which is how it was checked.

## Not covered

* **No recording is actually run.** A batch run cannot press the button, and the folder browser is a native
  dialog that would block one — so what is checked is the mechanism and the code shape, not a real take
  landing on disk.
* **The GIF path's dialog** is unchanged; only its host and its state restoration moved.
* **Interrupting by closing the app** is not a case any of this can help with.

## Where the code is

| file | what changed |
|---|---|
| `Assets/Scripts/Screenshot.cs` | `Host`, the `finally` blocks, `SequenceLabel`, `PickSequenceFolder`/`DefaultSequenceFolder`, `RecordSequence(parentFolder, …)` |
| `Assets/Scripts/Config.cs` | `LastSequenceFolder` and `SequenceSaveFolder`/`RememberSequenceFolder` |
| `Assets/Scripts/Cli/UmaHeadlessExport.cs` | `UMA_HIDEUI_PROBE=1`, the two-counter measurement |
| `Tools/verify_hide_ui.py` | the gate |
