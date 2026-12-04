"""Can a driver read a value out of a nested IDPropertyGroup, or does it silently read zero?

    blender --background --factory-startup --python Tools/verify_id_driver_paths.py

The settings a shader stores on a character root are read by drivers. Storing them in one group
(`root["uma_shader"]["values"]["exposure"]`) is tidier than 27 loose properties, but only if a `SINGLE_PROP` driver
variable can follow the nested path - a driver with a path it cannot resolve does not raise, it reads 0.0 and says
"Invalid path" in a panel nobody opens. That is the same silent-failure shape as the rest of this add-on's history, so it
is measured rather than assumed.

Three questions: does a nested path resolve at all, does a write to it reach the driven value, and does the flat form it
replaces behave the same way (so a comparison is possible rather than a single reading).
"""
import bpy

failures = []


def check(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        failures.append(label)


def fresh():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)


def driven_by(source, data_path):
    """A second object whose `probe` property is driven by `source` at `data_path`."""
    target = bpy.data.objects.new("Target", None)
    bpy.context.scene.collection.objects.link(target)
    target["probe"] = -999.0
    curve = target.driver_add('["probe"]')
    driver = curve.driver
    driver.type = 'AVERAGE'
    variable = driver.variables.new()
    variable.name = "v"
    variable.type = 'SINGLE_PROP'
    variable.targets[0].id = source
    variable.targets[0].data_path = data_path
    bpy.context.view_layer.update()
    return target, driver


def write(source, setter, tag=True):
    """Set a property and let the depsgraph notice, the way the UI's own edit does.

    Setting an ID property from Python does not tag the datablock that owns it, so a driven value can sit stale on a
    perfectly good path. The UI tags on every edit; anything scripted - a reset, a copy between characters, an operator -
    has to do it itself, which is exactly the rule this probe is here to pin down.
    """
    setter()
    if tag:
        source.update_tag()
    bpy.context.view_layer.update()


def main():
    print("== nested IDPropertyGroup through a SINGLE_PROP driver")
    fresh()
    source = bpy.data.objects.new("Source", None)
    bpy.context.scene.collection.objects.link(source)
    source["umashader"] = {"values": {"eye_cry": 1.0, "exposure": 0.5}, "id": "umashader-0.2.6"}
    check("the group is an IDPropertyGroup", type(source["umashader"]).__name__ == "IDPropertyGroup",
          "%s with keys %s" % (type(source["umashader"]).__name__, list(source["umashader"].keys())))
    check("its sub-table is one too", type(source["umashader"]["values"]).__name__ == "IDPropertyGroup")
    check("it is visible as a custom property", "umashader" in source.keys(),
          "custom properties: %s" % [key for key in source.keys()])

    target, driver = driven_by(source, '["umashader"]["values"]["eye_cry"]')
    check("the nested path resolves and reads the value", abs(target["probe"] - 1.0) < 1e-6,
          "read %r, driver valid %s" % (target["probe"], driver.is_valid))
    check("the driver reports itself valid", driver.is_valid)

    write(source, lambda: source["umashader"]["values"].__setitem__("eye_cry", 2.75))
    check("a write through the nested path reaches the driven value", abs(target["probe"] - 2.75) < 1e-6,
          "read %r" % (target["probe"],))

    write(source, lambda: source["umashader"]["values"].__setitem__("eye_cry", 0.125))
    check("and it follows a second write", abs(target["probe"] - 0.125) < 1e-6, "read %r" % (target["probe"],))

    target2, _driver2 = driven_by(source, '["umashader"]["id"]')
    check("a string sub-property is not driveable and reads zero", target2["probe"] == 0.0,
          "read %r - so metadata and values want separate keys, not one table" % (target2["probe"],))

    print("== the flat property this would replace, for comparison")
    fresh()
    source = bpy.data.objects.new("Source", None)
    bpy.context.scene.collection.objects.link(source)
    source["umashader_eye_cry"] = 3.5
    target, driver = driven_by(source, '["umashader_eye_cry"]')
    check("a flat path resolves and reads the value", abs(target["probe"] - 3.5) < 1e-6,
          "read %r, driver valid %s" % (target["probe"], driver.is_valid))
    write(source, lambda: source.__setitem__("umashader_eye_cry", 4.5))
    check("a flat write reaches the driven value too", abs(target["probe"] - 4.5) < 1e-6,
          "read %r" % (target["probe"],))

    print("== without the tag, so the difference has a shape")
    fresh()
    source = bpy.data.objects.new("Source", None)
    bpy.context.scene.collection.objects.link(source)
    source["umashader"] = {"values": {"eye_cry": 1.0}}
    target, driver = driven_by(source, '["umashader"]["values"]["eye_cry"]')
    write(source, lambda: source["umashader"]["values"].__setitem__("eye_cry", 9.0), tag=False)
    check("an untagged nested write leaves the driver stale", abs(target["probe"] - 1.0) < 1e-6,
          "read %r after writing 9.0" % (target["probe"],))

    fresh()
    source = bpy.data.objects.new("Source", None)
    bpy.context.scene.collection.objects.link(source)
    source["umashader_eye_cry"] = 1.0
    target, driver = driven_by(source, '["umashader_eye_cry"]')
    write(source, lambda: source.__setitem__("umashader_eye_cry", 9.0), tag=False)
    nested_is_no_worse = abs(target["probe"] - 1.0) < 1e-6
    check("and so does an untagged flat write, so the rule is not new", nested_is_no_worse,
          "flat read %r after writing 9.0 - %s" % (
              target["probe"], "the tag is required either way" if nested_is_no_worse
              else "flat is tagged by Blender itself, so a group would add a rule"))

    print("")
    if failures:
        print("RESULT: FAIL - %d check(s) failed:" % len(failures))
        for label in failures:
            print("  - %s" % label)
        return 1
    print("RESULT: PASS - a nested IDPropertyGroup drives exactly as a flat property does")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
