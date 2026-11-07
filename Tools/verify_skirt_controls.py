"""Do the skirt controls do what their names say?

    blender -b --factory-startup -P Tools/verify_skirt_controls.py -- <file.pmx> <out.txt>

Three controls, all measured on the hem's world position and on what each link is allowed to take, rather than on
the wiring alone:

    gain (the master's scale) 0.5 / 1.0 / 2.0   how much, and past the influence cap through the extra slot
    Links 0 (the model's own) against 6         the hinge count the bend is a sum over
    top / step                                  where along the chain the bend goes - the curl's shape
    sectors 0 and 4                             the ring cut in four: the front lifts without the back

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
               if any("scale" in str(variable.targets[0].data_path)
                      for variable in curve.driver.variables if variable.targets)]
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
say("Shape - where along the chain the bend happens (master turned 10 deg)")
arm = load()
bpy.ops.uma.skirt_master_plain(Links=6)
panels = P.skirt_panels(arm)
master = arm.pose.bones[P.NUMBERS.SKIRT_MASTER_NAME]
hem = panels[0][1]
chain = list(panels[0][2])
check("the shape settings are on the master bone",
      P.TOP_PROP in master.keys() and P.STEP_PROP in master.keys(),
      f"top={master[P.TOP_PROP]:.2f} step={master[P.STEP_PROP]:+.2f}"
      if P.TOP_PROP in master.keys() else "missing")


def slots_of(name):
    """The **transfer** slots on one bone: the copies that turn the panel, not the lift channel beside them.

    The root carries both channels and an above-1 slot for each, so summing every constraint named for the master
    would count the lift twice and read 2.0 for a link that takes exactly one. The sector slot is excluded too: it
    is at influence 1 by design, and the sector's own rotation is the setting, not a share of the master.
    """
    return [c for c in arm.pose.bones[name].constraints
            if c.name.startswith("UMA_skirt") and c.type == 'COPY_ROTATION'
            and c.name != P.QUADRANT_CONSTRAINT]


def levels(step, top=1.0, amount=1.0):
    """How much of the master each link of the first chain takes, root first, as a pose, plus the hem's travel."""
    master[P.TOP_PROP] = top
    master[P.STEP_PROP] = step
    rest = pose(amount=amount)
    moved = (pose(amount=amount, turn=10.0) - rest).length * 1000
    taken = [round(sum(c.influence for c in slots_of(name)), 3) for name in chain]
    return taken, moved


flat, flat_mm = levels(0.0)
loose, loose_mm = levels(-0.15)
looser, looser_mm = levels(-0.3)
stiff, stiff_mm = levels(0.15)
say("  step  0.00: %s  (%6.1f mm)" % (flat, flat_mm))
say("  step -0.15: %s  (%6.1f mm)" % (loose, loose_mm))
say("  step -0.30: %s  (%6.1f mm)" % (looser, looser_mm))
say("  step +0.15: %s  (%6.1f mm)" % (stiff, stiff_mm))
check("step 0 gives every link the whole master", [round(t, 3) for t in flat] == [1.0] * len(chain), str(flat))
check("a negative step takes less from each link below the root",
      all(a > b for a, b in zip(loose, loose[1:])) and loose[0] > 0.99, str(loose))
check("a positive step cannot take more than the whole master",
      max(stiff) <= 1.0 and min(stiff) > 0.99, str(stiff))
check("the shape moves the hem, not only the wiring", abs(looser_mm - flat_mm) > 3.0,
      f"{looser_mm:.1f} mm at step -0.30 against {flat_mm:.1f} mm at step 0")

half, half_mm = levels(0.0, top=0.5)
say("  top   0.50: %s  (%6.1f mm)" % (half, half_mm))
check("top asks every link for half of the master",
      all(abs(t - 0.5) < 0.01 for t in half), str(half))
check("and the hem answers with less bend",
      0.15 * flat_mm < half_mm < 0.8 * flat_mm, f"{half_mm:.1f} mm of {flat_mm:.1f}")

shaped, shaped_mm = levels(0.0, top=0.75, amount=2.0)
plain, plain_mm = levels(0.0, top=1.0, amount=1.0)
say("  top 0.75 at gain 2: %s  (%6.1f mm) against %s (%6.1f mm)"
    % (shaped, shaped_mm, flat, plain_mm))
check("the shape and the gain compose instead of multiplying each other",
      abs(shaped[0] - 1.5) < 0.02 and shaped_mm > 1.25 * plain_mm,
      f"top 0.75 * gain 2 = {shaped[0]:.2f}, {shaped_mm:.1f} mm against {plain_mm:.1f}")

master[P.TOP_PROP] = 1.0
master[P.STEP_PROP] = 0.0

say("")
say("Sectors - the ring cut in four, so the front can lift without the back")
arm = load()
bpy.ops.uma.skirt_master_plain(Links=0, Quadrants=4)
panels = P.skirt_panels(arm)
master = arm.pose.bones[P.NUMBERS.SKIRT_MASTER_NAME]
hem_of = {root: hem for root, hem, _chain in panels}
sector_of = {root: next((c.subtarget for c in arm.pose.bones[root].constraints
                         if c.name == P.QUADRANT_CONSTRAINT), "")
             for root, _hem, _chain in panels}
sector_bones = sorted(bone.name for bone in arm.data.bones if bone.name.startswith(P.QUADRANT_PREFIX))
say("  %d sector bone(s): %s" % (len(sector_bones), ", ".join(sector_bones)))
say("  " + ", ".join("%s -> %s" % (root, (sector or "-").rsplit("_", 1)[-1])
                     for root, sector in sector_of.items()))
check("the ring has four sector controls", len(sector_bones) == 4, str(len(sector_bones)))
check("every panel root follows a sector", all(sector_of.values()),
      "%d of %d panels" % (sum(1 for value in sector_of.values() if value), len(panels)))
in_use = sorted({sector.rsplit("_", 1)[-1] for sector in sector_of.values() if sector})
check("no sector is left with nothing to move", len(in_use) == 4, str(in_use))


def clear_pose():
    """Rest pose for every control this gate touches, master and sectors alike."""
    for bone in arm.pose.bones:
        if bone.name == P.NUMBERS.SKIRT_MASTER_NAME or bone.name.startswith(P.QUADRANT_PREFIX):
            bone.rotation_mode = 'XYZ'
            bone.rotation_euler = (0.0, 0.0, 0.0)
            bone.location = (0.0, 0.0, 0.0)
            bone.scale = (1.0, 1.0, 1.0)
    arm.update_tag()
    bpy.context.view_layer.update()


def hems():
    return {root: arm.pose.bones[hem].tail.copy() for root, hem in hem_of.items()}


def travel(bone_name, euler):
    """Hem displacement per panel after turning one control, from the rest pose."""
    clear_pose()
    rest = hems()
    bone = arm.pose.bones[bone_name]
    bone.rotation_mode = 'XYZ'
    bone.rotation_euler = euler
    arm.update_tag()
    bpy.context.view_layer.update()
    return {root: (arm.pose.bones[hem].tail - rest[root]).length * 1000 for root, hem in hem_of.items()}


front_panels = [root for root, sector in sector_of.items() if sector.endswith("_F")]
others = [root for root in hem_of if root not in front_panels]
front = travel(P.QUADRANT_PREFIX + "F", (math.radians(10.0), 0.0, 0.0))
say("  front sector 10 deg: its panels %s mm, the rest %s mm"
    % ([round(front[root], 1) for root in front_panels], [round(front[root], 2) for root in others]))
check("a sector moves its own panels", min(front[root] for root in front_panels) > 5.0,
      "%.1f mm" % min(front[root] for root in front_panels))
check("and leaves the other sectors alone", max(front[root] for root in others) < 0.5,
      "%.2f mm" % max(front[root] for root in others))

# the sector is a copy, not an amplifier: turning it 10 deg has to do what turning the panel's own root 10 deg does
root = front_panels[0]
direct = travel(root, (math.radians(10.0), 0.0, 0.0))[root]
say("  the same 10 deg on %s itself: %.1f mm" % (root, direct))
check("a sector delivers the angle it is given", abs(front[root] - direct) < 0.15 * max(direct, 1.0),
      f"{front[root]:.1f} mm against {direct:.1f} mm")

clear_pose()
rest = hems()
master.rotation_mode = 'XYZ'
master.rotation_euler = (0.0, 0.0, math.radians(10.0))
arm.update_tag()
bpy.context.view_layer.update()
master_only = {root: (arm.pose.bones[hem].tail - rest[root]).length * 1000 for root, hem in hem_of.items()}
arm.pose.bones[P.QUADRANT_PREFIX + "F"].rotation_euler = (math.radians(10.0), 0.0, 0.0)
arm.update_tag()
bpy.context.view_layer.update()
both = {root: (arm.pose.bones[hem].tail - rest[root]).length * 1000 for root, hem in hem_of.items()}
say("  master 10 deg alone: front %s mm, back %s mm"
    % (round(master_only[front_panels[0]], 1), round(master_only[others[0]], 1)))
say("  master + front sector: front %s mm, back %s mm"
    % (round(both[front_panels[0]], 1), round(both[others[0]], 1)))
check("a sector adds to the master instead of replacing it", both[front_panels[0]] > master_only[front_panels[0]] * 1.2,
      f"{both[front_panels[0]]:.1f} mm against {master_only[front_panels[0]]:.1f}")
check("and the sectors the master alone drives do not move",
      abs(both[others[0]] - master_only[others[0]]) < 0.5,
      f"{both[others[0]]:.2f} mm against {master_only[others[0]]:.2f}")

clear_pose()
bpy.ops.uma.skirt_master_plain(Links=0, Quadrants=0)
left_bones = [bone.name for bone in arm.data.bones if bone.name.startswith(P.QUADRANT_PREFIX)]
left_links = [panel for panel in hem_of
              if arm.pose.bones[panel].constraints.get(P.QUADRANT_CONSTRAINT)]
check("sectors off removes the controls", not left_bones and not left_links,
      "%d bone(s), %d link(s) left" % (len(left_bones), len(left_links)))

say("")
say("=" * 100)
say("FAILURES: " + (", ".join(failures) if failures else "none"))
with open(out_path, "w", encoding="utf-8") as handle:
    handle.write("\n".join(lines) + "\n")
sys.exit(1 if failures else 0)
