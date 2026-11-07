"""Do the skirt controls do what their names say?

    blender -b --factory-startup -P Tools/verify_skirt_controls.py -- <file.pmx> <out.txt>

Two controls, both measured on the hem's world position rather than on the wiring:

    gain (the master's scale) 0.5 / 1.0 / 1.5 / 2.0   the bend, and past the influence cap through the extra slot
    Links 0 (the model's own) against 6               the hinge count the bend is a sum over

The constant-flare offset bone is retired (2.35.32) - the master's own Z travel moves the panels and the scale scales
them - so the only thing checked about it is that a re-run leaves nothing of it behind.

Exit 1 on a failure.
"""
import math
import sys

import bpy

ADDON = "bl_ext.user_default.uma_addon"
argv = sys.argv[sys.argv.index("--") + 1:]
pmx_path, out_path = argv[0], argv[1]
lines, failures = [], []


def say(text=""):
    lines.append(text)
    print(text)


def check(label, ok, detail=""):
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        failures.append(label)
    return ok


def load():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.preferences.addon_enable(module="bl_ext.blender_org.mmd_tools")
    bpy.ops.preferences.addon_enable(module=ADDON)
    bpy.ops.mmd_tools.import_model(filepath=pmx_path, scale=0.08, types={'MESH', 'ARMATURE', 'MORPHS'})
    arm = next(obj for obj in bpy.context.scene.objects if obj.type == 'ARMATURE')
    for obj in bpy.context.scene.objects:
        obj.select_set(False)
    arm.select_set(True)
    bpy.context.view_layer.objects.active = arm
    return arm


arm = load()
from bl_ext.user_default.uma_addon.uma_addon.addons.uma_addon.operators import (  # noqa: E402
    SkirtMasterPlain as P)

result = bpy.ops.uma.skirt_master_plain()
panels = P.skirt_panels(arm)
master = arm.pose.bones[P.NUMBERS.SKIRT_MASTER_NAME]
hem = panels[0][1]
drivers = len(arm.animation_data.drivers) if arm.animation_data else 0

say("=" * 100)
say(f"skirt controls - {pmx_path}")
say(f"  operator {result}; {len(panels)} panel(s); {drivers} driver(s); "
    f"offset bone present: {'UMA_skirt_offset' in arm.data.bones}")
check("the offset control is retired (no bone)", "UMA_skirt_offset" not in arm.data.bones)
check("nothing named for the offset is left on a panel root",
      not [root for root, _hem, _chain in panels
           if arm.pose.bones[root].constraints.get("UMA_skirt_master_offset")])
gain_driver = [curve for curve in (arm.animation_data.drivers if arm.animation_data else [])
               if curve.driver.variables
               and "scale" in str(curve.driver.variables[0].targets[0].data_path)]
check("the gain is the master's scale", bool(gain_driver), f"{len(gain_driver)} driver(s) read scale")


def pose(amount=1.0, turn=0.0, lift=0.0):
    master.scale = (float(amount), float(amount), float(amount))
    master.rotation_mode = 'XYZ'
    master.rotation_euler = (0.0, 0.0, math.radians(turn))
    master.location = (0.0, 0.0, lift)
    arm.update_tag()
    bpy.context.view_layer.update()
    return arm.pose.bones[hem].tail.copy()


rest = pose()
say("")
say("Gain (the master's scale) - the hem's displacement, master turned 10 deg")
full = (pose(turn=10.0) - rest).length * 1000
half = (pose(amount=0.5, turn=10.0) - rest).length * 1000
none = (pose(amount=0.0, turn=10.0) - rest).length * 1000
doubled = (pose(amount=2.0, turn=10.0) - rest).length * 1000
lifted = (pose(lift=0.05) - rest).length * 1000
lifted_off = (pose(amount=0.0, lift=0.05) - rest).length * 1000
say("  gain 1.0: %6.1f mm   gain 0.5: %6.1f mm   gain 0.0: %5.2f mm   gain 2.0: %6.1f mm"
    % (full, half, none, doubled))
say("  lift +5 cm: gain 1.0 %6.1f mm, gain 0.0 %5.2f mm" % (lifted, lifted_off))
check("gain 1.0 bends the panel", full > 5.0, f"{full:.1f} mm")
check("gain 0.0 silences the master", none < 0.5 and lifted_off < 0.5, f"{none:.2f} / {lifted_off:.2f} mm")
check("gain 0.5 lands between", 0.15 * full < half < 0.9 * full, f"{half:.1f} mm of {full:.1f}")
check("gain 2.0 goes past the cap through the extra slot", doubled > 1.4 * full,
      f"{doubled:.1f} mm against {full:.1f}")

# the lift channel has its own above-1 slot: the gain has to scale the flare too, not only the transfer
lifted_doubled = (pose(amount=2.0, lift=0.05) - rest).length * 1000
say("  lift +5 cm: gain 2.0 %6.1f mm against %6.1f at gain 1" % (lifted_doubled, lifted))
check("gain 2.0 doubles the lift as well", lifted_doubled > 1.4 * lifted,
      f"{lifted_doubled:.1f} mm against {lifted:.1f}")

say("")
say("Links - the hinge count the bend is a sum over")
counts, bend = {}, {}
for links in (0, 6):
    arm = load()
    bpy.ops.uma.skirt_master_plain(Links=links)
    panels = P.skirt_panels(arm)
    counts[links] = sorted({len(chain) for _root, _hem, chain in panels})
    master = arm.pose.bones[P.NUMBERS.SKIRT_MASTER_NAME]
    hem = panels[0][1]
    rest = pose()
    bend[links] = (pose(turn=10.0) - rest).length * 1000
say("  Links=0 -> %s (%.1f mm at 10 deg)   Links=6 -> %s (%.1f mm at 10 deg)"
    % (counts[0], bend[0], counts[6], bend[6]))
check("Links=0 leaves the chains the model has alone", counts[0] and max(counts[0]) <= 4, str(counts[0]))
check("Links=6 really gives six hinges per panel", counts[6] == [6], str(counts[6]))
check("more hinges is more bend", bend[6] > bend[0] * 1.2, f"{bend[6]:.1f} mm against {bend[0]:.1f}")

say("")
say("=" * 100)
say("FAILURES: " + (", ".join(failures) if failures else "none"))
with open(out_path, "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
sys.exit(1 if failures else 0)
