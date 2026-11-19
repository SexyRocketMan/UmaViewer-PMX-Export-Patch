"""The comparison's two passes are really two passes: beauty and the line, both on white.

    blender --background <file.blend> --python Tools/verify_outline_passes.py -- [<out.txt>] [--selftest]

The protocol renders through the inspection file's own compositor: an `outline` **AOV** drives a mix between white and
black, and a mix labelled `Toggle Outline Pass` chooses between that line image and the beauty render. Everything
downstream is measured from those two images, so if the compositor is off - or the switch is not found - the two
"passes" come back identical and every number afterwards is a measurement of one picture against itself. Nothing
raises. That is the failure this gate exists for, and it is the same shape as the one that cost an hour the first time
round: `use_compositing` off made the alpha opaque, the camera fit read "1.000 of the frame", and the tool walked the
camera into the model.

The checks, and the last two are about the gate and the composer rather than the render:

1. **The switch is found** - by its label first, then by structure, on this file's graph.
2. **The two passes differ** - factor 0 and factor 1 must produce visibly different pictures. Measured on this file at
   a quarter resolution: they differ in well over half their pixels.
3. **The line pass is a line** - mostly paper, some ink: a line image that is almost all dark would be the beauty
   render wearing the wrong factor, which is the mix-up this check can catch.
4. **It can fail** - the same two renders with the compositor switched off come back *identical*, which is what makes
   check 2 meaningful rather than a coincidence of two renders looking different.
5. **The composer does not invent ink** (`--selftest`) - `Tools/compose_outline_pass.py` given the same frame twice
   writes an empty line pass, so a difference of zero is reported as zero.
"""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
RESOLUTION = 270
#: The composer is a *host* python tool (numpy and PIL). Blender's own interpreter is what `sys.executable` points at
#: inside a `--python` script, and it has numpy but no PIL, so running the composer with it fails on the import - which
#: is how this line came to exist. `UMA_PYTHON` overrides the search for a machine where `python` means something else.
PYTHON = (os.environ.get("UMA_PYTHON") or shutil.which("python") or shutil.which("python3")
          or shutil.which("py") or sys.executable)


def load(path, name, argv_tail=()):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    saved = sys.argv
    sys.argv = [saved[0], "--"] + list(argv_tail)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.argv = saved
    return module


def luma_of(path):
    image = bpy.data.images.load(path, check_existing=False)
    try:
        pixels = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(pixels)
        width, height = image.size
        data = pixels.reshape(height, width, 4)[:, :, :3]
    finally:
        bpy.data.images.remove(image)
    return data.mean(axis=2), data


def render_two(scene, render, toggle, socket, folder, label):
    """The same frame twice through the switch, at a resolution that answers the question and no more."""
    scene.render.resolution_x = scene.render.resolution_y = RESOLUTION
    scene.render.resolution_percentage = 100
    paths = []
    for fraction, suffix in ((0.0, "beauty"), (1.0, "outline")):
        render.set_toggle(toggle, socket, fraction)
        path = os.path.join(folder, "%s_%s.png" % (label, suffix))
        result, why = render.render(scene, path)
        if result is None:
            print("RENDER FAILED %s (%s)" % (path, why))
            return None
        paths.append(path)
    return paths


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = argv[0] if argv and not argv[0].startswith("--") else None
    selftest = "--selftest" in argv
    report = []

    def say(line):
        print(line)
        report.append(line)

    def finish(checks):
        for name, passed, detail in checks:
            say("CHECK %-62s %s   %s" % (name, "PASS" if passed else "FAIL", detail))
        if out:
            with open(out, "w", encoding="utf-8") as handle:
                handle.write("\n".join(report) + "\n")
        return 0 if all(passed for _, passed, _ in checks) else 1

    render = load(os.path.join(HERE, "render_outline_views.py"), "uma_render_outline_views", ("spec.json", "out"))
    scene = bpy.context.scene
    folder = tempfile.mkdtemp(prefix="uma_outline_passes_")

    toggle, socket = render.toggle_node(scene)
    checks = [("the compositor's switch is found",
               toggle is not None,
               ("%r, label %r, factor now %.1f" % (toggle.name, toggle.label, socket.default_value)
                if toggle is not None else "no mix feeding the group output was found"))]
    if toggle is None:
        return finish(checks)
    say("TOGGLE %r (label %r) drives the group output" % (toggle.name, toggle.label))

    # ---- 4 first, because it is the control: with the compositor off the two renders must be identical ------------
    scene.render.use_compositing = False
    scene.render.film_transparent = True
    off = render_two(scene, render, toggle, socket, folder, "off")
    if off is None:
        checks.append(("the compositor-off control rendered", False, "a render failed; see above"))
        return finish(checks)
    off_luma_a, off_pixels_a = luma_of(off[0])
    off_luma_b, off_pixels_b = luma_of(off[1])
    off_gap = float(np.abs(off_pixels_a - off_pixels_b).mean())

    # ---- 2 and 3: with it on, the two passes must be different, and the line pass must look like a line -----------
    scene.render.use_compositing = True
    scene.render.film_transparent = False
    on = render_two(scene, render, toggle, socket, folder, "on")
    if on is None:
        checks.append(("the composited passes rendered", False, "a render failed; see above"))
        return finish(checks)
    beauty_luma, beauty_pixels = luma_of(on[0])
    line_luma, line_pixels = luma_of(on[1])
    difference = float(np.abs(beauty_pixels - line_pixels).max(axis=2).mean())
    differ_share = float((np.abs(beauty_pixels - line_pixels).max(axis=2) > 0.05).mean())
    ink_share = float((line_luma < 0.5).mean())
    say("PASSES with the compositor on: the two frames differ in %.1f%% of their pixels (mean %.4f); the line pass is "
        "%.1f%% ink" % (100.0 * differ_share, difference, 100.0 * ink_share))
    say("CONTROL with it off: mean |delta| %.6f over the same two renders" % off_gap)

    checks += [
        ("the compositor produces two different passes",
         differ_share > 0.25 and difference > 0.02,
         "%.1f%% of pixels differ by more than 0.05 (mean %.4f), so the switch is not a no-op"
         % (100.0 * differ_share, difference)),
        ("the line pass is a line, not the beauty render",
         0.0 < ink_share < 0.45,
         "%.1f%% of the line pass is dark; a beauty render would be far more, an empty one zero" % (100.0 * ink_share)),
        ("with the compositor off the two passes are identical",
         off_gap < 0.002,
         "mean |delta| %.6f, which is what makes the check above meaningful" % off_gap),
    ]

    if selftest:
        # the composer, given one frame twice: a difference of nothing has to come back as nothing
        same = on[0]
        composed = os.path.join(folder, "empty_line.png")
        result = subprocess.run([PYTHON, os.path.join(HERE, "compose_outline_pass.py"),
                                 "--beauty", same, "--noline", same, "--out", composed],
                                capture_output=True, text=True)
        composer_ok = False
        detail = "the composer did not run"
        if result.returncode == 0 and os.path.exists(composed):
            empty_luma, _ = luma_of(composed)
            empty_ink = float((empty_luma < 0.5).mean())
            composer_ok = empty_ink < 0.001
            detail = "the same frame twice composes %.4f%% of ink" % (100.0 * empty_ink)
            say("SELFTEST composer: %s" % (result.stdout.strip().splitlines() or ["no output"])[0])
        else:
            detail = "the composer failed: %s" % (result.stderr.strip()[:200] or result.stdout.strip()[:200])
        checks.append(("the composer does not invent ink where nothing changed", composer_ok, detail))

    return finish(checks)


if __name__ == "__main__":
    sys.exit(main())
