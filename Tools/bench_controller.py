"""Time `bpy.ops.uma.rigify_chains` for real, and say where the seconds went.

    blender --background --factory-startup --python Tools/bench_controller.py -- <chibi.pmx> [options]

Options (after the `--`):

    --big <pmx>       also import this model into the same file, before the run
    --second <pmx>    after the runs below, import this model and run once on it (a second character in the
                      same session - the case `RigifyCopyBatch.py`'s docstring quotes at 63.89s -> 36.34s)
    --runs N          how many times to press the button on the same model (default 1)
    --batch off       pass `Batch_Rigify_Copies=False` (the comparison the docstring claims)
    --label TEXT      a name for this scenario, printed with every line
    --json <path>     write the whole result as JSON here

Every run reports, on one `BENCH|` line:

    wall       seconds measured in Python around `bpy.ops.uma.rigify_chains`
    steps      the operator's own `Progress.Steps` (label, seconds) - the phase breakdown it prints
    mmr        the whole `uma.mmr_rig` call, from the operator's own `timings:` line
    insert     how much of that call was the operator's own metarig work
    copy_batch the batcher's own line: copies batched, property passes, mode switches avoided
    mode_set   an *independent* count of `bpy.ops.object.mode_set` calls during the run, taken by a proxy this
               script puts under the operator's own (it wraps `bpy.ops` itself during the run, so this one sits
               beneath it and still sees every call) - the number the batcher exists to reduce
    trace      the full text of the run's `uma_rigify_chains_trace.txt` block

Real imports, a real rig, and the operator's own numbers: nothing here is estimated.
"""
import contextlib
import io
import json
import os
import sys
import time
import traceback

import bpy

ADDON = "bl_ext.user_default.uma_addon"
OPERATORS = "uma_addon.addons.uma_addon.operators"
TRACE_TEXT = "uma_rigify_chains_trace.txt"
IMPORT_SCALE = 0.08


# ------------------------------------------------------------------ setup helpers


def say(text=""):
    print(text)
    sys.stdout.flush()


def enable(name):
    import addon_utils
    addon_utils.enable(name, default_set=True, persistent=False)


def setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    enable("bl_ext.blender_org.mmd_tools")
    enable(ADDON)
    enable("rigify")                       # the operator enables it too; doing it here keeps a first press honest


def import_model(path):
    """Import one `.pmx` and return the armature it produced (the new one, with the most bones)."""
    before = {obj.name for obj in bpy.data.objects if obj.type == 'ARMATURE'}
    bpy.ops.mmd_tools.import_model(filepath=path, scale=IMPORT_SCALE, types={'MESH', 'ARMATURE'},
                                   log_level='ERROR')
    fresh = [obj for obj in bpy.data.objects if obj.type == 'ARMATURE' and obj.name not in before]
    if not fresh:
        raise RuntimeError("%s imported no armature" % os.path.basename(path))
    return max(fresh, key=lambda obj: len(obj.data.bones))


def activate(armature):
    """What the button's own poll asks for: this armature active, everything else deselected."""
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    if armature.hide_get():
        armature.hide_set(False)
    if armature.hide_viewport:
        armature.hide_viewport = False
    armature.select_set(True)
    bpy.context.view_layer.objects.active = armature
    bpy.context.view_layer.update()


# ------------------------------------------------------------- the mode_set counter
#
# An independent count of the thing the batcher exists to remove. The operator installs its own proxy over
# `bpy.ops` for the duration of the run; this one is put in place first, so the operator's proxy wraps this one and
# every `object.mode_set` call passes through both. Counting is all it does - it never changes a result.


HERE = os.path.abspath(__file__)


def caller_key():
    """`file:line in function` of the first frame that is neither this script nor the add-on's own proxy.

    Attribution is the whole point: the batcher removes rigify's per-bone switches, so a run that is still slow has
    to say *whose* switches are left. The batcher puts its own proxy over `bpy.ops` for the run, so its
    `_WrappedOperator.__call__` sits between this proxy and every real caller - that frame is skipped, or every call
    would be attributed to `RigifyCopyBatch.py` and the breakdown would say nothing.
    """
    skip = (HERE.lower(), "rigifycopybatch.py")
    frame = sys._getframe(2)
    while frame is not None:
        filename = frame.f_code.co_filename
        lowered = os.path.abspath(filename).lower()
        if not any(lowered.endswith(mark) for mark in skip):
            parts = filename.replace("\\", "/").split("/")
            short = "/".join(parts[-2:])
            return "%s:%d in %s" % (short, frame.f_lineno, frame.f_code.co_name)
        frame = frame.f_back
    return "<unknown>"


class _CountingOperator(object):
    def __init__(self, real, counter):
        self._real = real
        self._counter = counter

    def __call__(self, *args, **kwargs):
        who = caller_key()
        began = time.perf_counter()
        try:
            return self._real(*args, **kwargs)
        finally:
            spent = time.perf_counter() - began
            mode = kwargs.get("mode", args[0] if args else "?")
            self._counter["calls"] += 1
            self._counter["seconds"] += spent
            self._counter["modes"][str(mode)] = self._counter["modes"].get(str(mode), 0) + 1
            where = self._counter["callers"].setdefault(who, [0, 0.0])
            where[0] += 1
            where[1] += spent
            self._counter["each"].append(round(spent, 6))

    def __getattr__(self, name):
        return getattr(self._real, name)


class _OpModule(object):
    def __init__(self, real, counter, operator_name):
        self._real = real
        self._counter = counter
        self._operator_name = operator_name

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == self._operator_name:
            return _CountingOperator(target, self._counter)
        return target

    def __dir__(self):
        return dir(self._real)


class _OpsRoot(object):
    def __init__(self, real, counter, module_name, operator_name):
        self._real = real
        self._counter = counter
        self._module_name = module_name
        self._operator_name = operator_name

    def __getattr__(self, name):
        target = getattr(self._real, name)
        if name == self._module_name:
            return _OpModule(target, self._counter, self._operator_name)
        return target

    def __dir__(self):
        return dir(self._real)


def install_counter():
    counter = {"calls": 0, "seconds": 0.0, "modes": {}, "each": [], "callers": {}}
    real = bpy.ops
    setattr(bpy, "ops", _OpsRoot(real, counter, "object", "mode_set"))
    if getattr(bpy, "ops", None) is real:
        return counter, None
    return counter, real


def remove_counter(original):
    if original is not None:
        setattr(bpy, "ops", original)


# --------------------------------------------------------------------- one press


def trace_text():
    text = bpy.data.texts.get(TRACE_TEXT)
    return text.as_string() if text is not None else ""


def parse_timings(trace):
    """The lines of a run's trace that carry a number: `timings:`, the MMR line, the batcher line."""
    wanted = ("timings:", "copy-batch", "MMR call", "done in", "scene:", "chains ")
    return [line.strip() for line in trace.splitlines() if any(mark in line for mark in wanted)]


def press(batch=True):
    """One full press, with its own stdout captured, timed in Python around the call."""
    captured = io.StringIO()
    status, error = None, ""
    began = time.perf_counter()
    try:
        with contextlib.redirect_stdout(captured):
            if batch:
                status = bpy.ops.uma.rigify_chains(Step='FULL', Debug=False)
            else:
                status = bpy.ops.uma.rigify_chains(Step='FULL', Debug=False, Batch_Rigify_Copies=False)
    except Exception as raised:                       # noqa: BLE001 - a raise is a result, and is reported
        error = traceback.format_exc()
        status = None
    wall = time.perf_counter() - began
    return {"wall": wall, "status": sorted(status or []), "error": error,
            "stdout": captured.getvalue().splitlines()}


def progress_steps():
    """The operator's own `Progress.LAST`, if the module is importable."""
    try:
        progress = sys.modules.get(ADDON + "." + OPERATORS + ".Progress")
        if progress is None:
            import importlib
            progress = importlib.import_module(ADDON + "." + OPERATORS + ".Progress")
        last = dict(progress.LAST)
    except Exception as error:                        # noqa: BLE001
        return {"error": "%s: %s" % (type(error).__name__, error)}
    return {"title": last.get("title"),
            "steps": [[label, round(seconds, 3)] for label, seconds, _nested in last.get("steps", [])],
            "total": round(last.get("total", 0.0), 3)}


def number_from(lines, mark):
    """The first float on the first line carrying `mark` - the operator's own second count."""
    import re
    for line in lines:
        if mark in line:
            found = re.search(r"(-?\d+\.\d+)", line)
            if found:
                return float(found.group(1))
    return None


def report(label, run_index, result, counter, steps):
    trace = trace_text()
    lines = parse_timings(trace)
    row = {
        "label": label,
        "run": run_index,
        "wall_seconds": round(result["wall"], 3),
        "status": result["status"],
        "error": result["error"],
        "steps": steps,
        "mode_set_calls": counter["calls"],
        "mode_set_seconds": round(counter["seconds"], 3),
        "mode_set_modes": counter["modes"],
        "mode_set_callers": [[who, count, round(seconds, 3)]
                             for who, (count, seconds) in
                             sorted(counter["callers"].items(), key=lambda item: -item[1][1])],
        "timings_lines": lines,
        "trace": trace,
        "stdout": result["stdout"],
    }
    steps_named = ", ".join("%s %.2fs" % (name, seconds)
                            for name, seconds in (steps.get("steps") or []))
    say("BENCH| %s | run %d | wall %.2fs | status %s | mode_set %d calls, %.3fs in them"
        % (label, run_index, result["wall"], ",".join(result["status"]) or "RAISED",
           counter["calls"], counter["seconds"]))
    say("BENCH|   phases: %s" % (steps_named or steps))
    for line in lines:
        say("BENCH|   trace: %s" % line[:400])
    for who, (count, seconds) in sorted(counter["callers"].items(), key=lambda item: -item[1][1])[:12]:
        say("BENCH|   mode_set caller: %-72s %4d call(s) %6.2fs" % (who, count, seconds))
    if result["error"]:
        say("BENCH|   RAISED:")
        for line in result["error"].splitlines():
            say("BENCH|     " + line)
    return row


# -------------------------------------------------------------------------- main


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    big = second = None
    runs = 1
    batch = True
    label = "run"
    out = None
    rest = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--big":
            big = argv[index + 1]
            index += 2
        elif item == "--second":
            second = argv[index + 1]
            index += 2
        elif item == "--runs":
            runs = int(argv[index + 1])
            index += 2
        elif item == "--batch":
            batch = argv[index + 1].lower() not in ("off", "no", "false", "0")
            index += 2
        elif item == "--label":
            label = argv[index + 1]
            index += 2
        elif item == "--json":
            out = argv[index + 1]
            index += 2
        else:
            rest.append(item)
            index += 1
    if not rest:
        say("no .pmx given")
        return 2
    chibi = rest[0]

    setup()
    rows = []
    say("=" * 100)
    say("scenario %r: %s%s, batch=%s, %d run(s)"
        % (label, os.path.basename(chibi), (" + " + os.path.basename(big)) if big else "", batch, runs))

    model = import_model(chibi)
    say("model armature %s: %d bones, %d vertex groups"
        % (model.name, len(model.data.bones), len(model.vertex_groups)))
    if big:
        other = import_model(big)
        say("second model %s: %d bones (in the file, not being rigged)" % (other.name, len(other.data.bones)))
    activate(model)

    for run_index in range(1, runs + 1):
        activate(model)
        counter, original = install_counter()
        try:
            result = press(batch)
        finally:
            remove_counter(original)
        steps = progress_steps()
        rows.append(report(label, run_index, result, counter, steps))
        if not result["status"] or "FINISHED" not in result["status"]:
            say("BENCH| run %d did not finish - stopping this scenario" % run_index)
            break

    if second:
        say("-" * 100)
        say("second character in the same session: %s" % os.path.basename(second))
        other = import_model(second)
        say("model armature %s: %d bones" % (other.name, len(other.data.bones)))
        activate(other)
        counter, original = install_counter()
        try:
            result = press(batch)
        finally:
            remove_counter(original)
        rows.append(report(label + "+second", 1, result, counter, progress_steps()))

    if out:
        with open(out, "w", encoding="utf-8") as handle:
            json.dump(rows, handle, indent=1)
        say("the numbers are in %s" % out)
    say("=" * 100)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:                                  # noqa: BLE001
        traceback.print_exc()
        sys.exit(1)
