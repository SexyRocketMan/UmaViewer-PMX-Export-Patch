"""Can a shader's settings panel be derived from its own node groups, and does the derivation say what it did?

    python Tools/verify_setting_derivation.py --selftest
    python Tools/verify_setting_derivation.py --interfaces <dump.json>

`ShaderManifest.derive_settings()` turns a group's interface into settings rows: every socket the material does not feed,
of a type a panel can drive, becomes one control. The rules are the interesting part and each is a case below - a fed
socket is not a knob, one key is one control however many roles declare it, a stated row wins field by field and may
force a socket, an ignore list reports what it stopped matching, and a row that targets a node inside the material is
passed through because no interface can describe it.

`--selftest` runs those rules on synthetic interfaces and needs no Blender at all: the function is pure, so a mistake in
the rule and a mistake in the plumbing cannot look the same. Two of the cases are the ones a wired-up panel turns on:
a socket the manifest **sets itself** per part or per texture rule is never a per-character knob, and a table that came
out empty or unanswered **reports** rather than drawing a page of sliders no node reads.

`--interfaces` takes the dump `Tools/probe_setting_derivation.py --dump` writes from the shipped libraries and asks the
questions the migration needs: **is every settings row a shader states either derived from its groups or passed
through as an inner target**, and **does the panel's own `derive_table` keep those rows, in the file's order, while
reporting nothing** - a derived panel that reorders or renames is a panel the user has to relearn, and one that reports
a fault is a panel they would be right not to trust.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADDON = os.path.join(HERE, os.pardir, os.pardir, "uma_addon_agemasen")
STATE = {"checks": 0, "failures": []}


def say(*parts):
    print(" ".join(str(part) for part in parts), flush=True)


def check(label, ok, detail=""):
    STATE["checks"] += 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + str(detail)) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


def manifest_module(addon):
    operators = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators")
    if operators not in sys.path:
        sys.path.insert(0, operators)
    import importlib
    return importlib.import_module("ShaderManifest")


# ------------------------------------------------------------------ judgements


def judge_fed_skipped(rows, report):
    """A socket the material feeds is a map, not a knob - and it is skipped without being named anywhere."""
    if rows:
        return False, "a fed socket produced %d row(s): %s" % (len(rows), [row.get("input") for row in rows])
    return True, "no row, and nothing had to name the socket to keep it out"


def judge_row(row, expected):
    """One derived row against what the interface said."""
    problems = ["%s is %r, not %r" % (field, (row or {}).get(field), value)
                for field, value in expected.items() if (row or {}).get(field) != value]
    return (not problems), "; ".join(problems) or ", ".join("%s=%r" % item for item in expected.items())


def judge_one_key(rows, report, key):
    """One key is one control: the same socket in two roles must not draw two rows."""
    matching = [row for row in rows if row.get("key") == key]
    if len(matching) != 1:
        return False, "%d row(s) carry the key %r" % (len(matching), key)
    if not report.get("collisions"):
        return False, "one row, but the collision was not reported - the second role vanished in silence"
    return True, "one row, and the collision is reported: %s" % report["collisions"][0]


def judge_ignored(rows, report, name):
    """An ignore entry both keeps the control out and says it matched."""
    if any(row.get("input") == name for row in rows):
        return False, "%r is still a control" % name
    if not report.get("ignored_hit"):
        return False, "%r is not a control, but nothing reports the ignore as matched" % name
    return True, "kept out and reported as matched"


def judge_ignored_missing(report, name):
    """An ignore entry that matches nothing is reported: a stale one silently lets a control back in."""
    return (name in report.get("ignored_missing", [])), "ignored_missing %s" % (report.get("ignored_missing"),)


def judge_unmatched(report, key):
    """A stated row naming nothing is not dropped - it is passed through and reported."""
    return (key in report.get("overrides_unmatched", [])), "unmatched %s" % (report.get("overrides_unmatched"),)


def judge_per_part(rows, report, names):
    """A socket the manifest sets per part is held back, and the report says which rule held it."""
    still = sorted(row.get("input") for row in rows if row.get("input") in names)
    if still:
        return False, "still a control: %s" % (still,)
    matched = {entry.split(" (")[0] for entry in report.get("ignored_hit") or []}
    missing = sorted(set(names) - matched)
    return (not missing), ("held back and reported: %s" % sorted(matched) if not missing
                           else "unreported: %s" % (missing,))


def judge_reports(problems, want):
    """Whether a report says what it has to - a report that stays quiet is the failure being tested."""
    text = " | ".join(problems or [])
    missing = [fragment for fragment in want if fragment not in text]
    return (not missing), "said %r" % (text or "nothing",)


# --------------------------------------------------------------------- selftest


def selftest(module):
    say("=" * 100)
    say("selftest: the derivation rules on synthetic interfaces")
    float_socket = {"type": "NodeSocketFloat", "default": 0.5, "min": 0.0, "max": 2.0, "description": "how much",
                    "panel": "Body"}
    colour_socket = {"type": "NodeSocketColor", "default": [1.0, 0.5, 0.25, 1.0], "min": None, "max": None,
                     "description": "", "panel": ""}
    bool_socket = {"type": "NodeSocketBool", "default": True, "min": None, "max": None, "description": "", "panel": ""}
    vector_socket = {"type": "NodeSocketVector", "default": [0.0, 0.0, 0.0], "min": None, "max": None,
                     "description": "", "panel": ""}

    rows, report = module.derive_settings([("default", {"Diffuse": colour_socket}, {"Diffuse"})])
    ok, detail = judge_fed_skipped(rows, report)
    check("a socket the material feeds is not a control", ok, detail)

    roles = [("default", {"Exposure": float_socket, "Diffuse": colour_socket}, {"Diffuse"})]
    rows, report = module.derive_settings(roles, prefix="example_", default_section="Shader")
    ok, detail = judge_row(rows[0], {"key": "example_exposure", "input": "Exposure", "kind": "number",
                                     "default": 0.5, "min": 0.0, "max": 2.0, "section": "Body",
                                     "description": "how much"})
    check("an unconnected float becomes one number control", ok, detail)
    check("...and its key carries the shader's prefix", rows[0]["key"] == "example_exposure", rows[0]["key"])

    rows, report = module.derive_settings([("default", {"Flag": bool_socket, "Tint": colour_socket}, set())])
    kinds = {row["input"]: row["kind"] for row in rows}
    check("a bool is a toggle and a colour is a colour", kinds.get("Flag") == "toggle" and kinds.get("Tint") == "colour",
          kinds)
    check("a socket type a panel cannot drive is not a control",
          not module.derive_settings([("default", {"Direction": vector_socket}, set())])[0])

    # An interface that set no range reports the whole float type, and `ensure_properties` writes that straight into the
    # property's slider - a control nobody can hit a value on. A promoted control is the case that produces one.
    floor_socket = {"type": "NodeSocketFloat", "default": 0.0, "min": -3.4028234663852886e+38,
                    "max": 3.4028234663852886e+38, "description": "", "panel": ""}
    rows, _report = module.derive_settings([("default", {"Unranged": floor_socket}, set())])
    check("a socket that set no range of its own does not become the float type's",
          "min" not in rows[0] and "max" not in rows[0], rows[0])

    rows, report = module.derive_settings([("default", {"Exposure": float_socket}, set()),
                                          ("eye", {"Exposure": float_socket}, set())])
    ok, detail = judge_one_key(rows, report, "exposure")
    check("the same socket in two roles is one control", ok, detail)

    rows, report = module.derive_settings(
        [("default", {"Exposure": float_socket, "Diffuse": colour_socket}, {"Diffuse"})],
        stated=[{"input": "Exposure", "name": "Brightness", "description": "hand-written"}])
    ok, detail = judge_row(rows[0], {"name": "Brightness", "description": "hand-written", "default": 0.5})
    check("a stated row wins field by field", ok, detail)

    rows, report = module.derive_settings(
        [("default", {"Exposure": float_socket}, set())],
        stated=[{"input": "Exposure", "key": "custom_name"}])
    check("a stated row may rename the property", rows[0]["key"] == "custom_name", rows[0]["key"])

    rows, report = module.derive_settings([("default", {"Exposure": float_socket}, set())], ignored=["Exposure"])
    ok, detail = judge_ignored(rows, report, "Exposure")
    check("an ignored socket is not a control, and the ignore is reported", ok, detail)
    _rows, report2 = module.derive_settings([("default", {"Exposure": float_socket}, set())],
                                           ignored=["NotASocket"])
    ok, detail = judge_ignored_missing(report2, "NotASocket")
    check("an ignore entry that matches nothing is named, so a stale one cannot hide", ok, detail)

    rows, report = module.derive_settings(
        [("default", {"Diffuse": colour_socket}, {"Diffuse"})],
        stated=[{"input": "Diffuse", "kind": "colour", "default": [1.0, 1.0, 1.0, 1.0], "name": "Tint"}])
    check("a stated row may force a socket the material feeds", len(rows) == 1 and rows[0]["input"] == "Diffuse",
          "%d row(s)" % len(rows))
    check("...and that is reported as forced", report.get("forced") == 1, "%r" % report.get("forced"))

    rows, report = module.derive_settings(
        [("default", {"Exposure": float_socket}, set())],
        stated=[{"input": "Cry Switch", "target": {"node": "Cry Switch", "socket": "Value"}, "kind": "number",
                 "default": 0.0, "key": "eye_cry", "section": "Eye highlights"}])
    passed = [row for row in rows if row.get("target")]
    check("a row targeting a node inside the material is passed through", len(passed) == 1,
          "%d passed through" % report.get("passed_through"))
    check("...untouched", passed and passed[0]["target"]["node"] == "Cry Switch", passed[0].get("target") if passed else "")

    rows, report = module.derive_settings([("default", {}, set())],
                                         stated=[{"input": "Nothing", "key": "nothing", "kind": "number",
                                                  "default": 1.0}])
    ok, detail = judge_unmatched(report, "nothing")
    check("a stated row naming nothing is reported and kept", ok and len(rows) == 1, detail)
    rows, report = module.derive_settings([("default", {}, set())], stated=[{"input": "Gone", "key": "gone"}])
    check("a restatement that names no socket is reported and not drawn",
          not rows and report.get("overrides_unmatched") == ["gone"],
          "%d row(s), %s" % (len(rows), report.get("overrides_unmatched")))

    # A socket the manifest sets *itself*, per part or per texture rule, is not a per-character knob: `Toggle If Face`
    # is 1 on the face and 0 on the body, and one value on the root empty drives both copies to the same number.
    per_part = {"part_inputs": [{"part": "face", "input": "Toggle If Face", "value": 1}],
                "textures": {"default": [{"node": "Emi Map",
                                          "set_inputs": [{"group": "Uma Shader", "input": "Emi Toggle", "value": 1}]}]}}
    names = module.per_part_sockets(per_part)
    check("a manifest's per-part sockets are read out of its own rules", names == {"Toggle If Face", "Emi Toggle"},
          names)
    rows, report = module.derive_settings(
        [("default", {"Toggle If Face": float_socket, "Emi Toggle": float_socket, "Exposure": float_socket}, set())],
        ignored=names)
    ok, detail = judge_per_part(rows, report, names)
    check("...and neither of them becomes a control", ok, detail)
    check("...while the socket beside them still does", [row["key"] for row in rows] == ["exposure"],
          [row["key"] for row in rows])

    # A table nobody can believe is the expensive failure - it looks like a panel and drives nothing - so it reports.
    stated_row = {"input": "Exposure", "key": "exposure", "kind": "number", "default": 0.5, "section": "Body"}
    healthy, healthy_report = module.derive_settings([("default", {"Exposure": float_socket}, set())],
                                                    stated=[stated_row])
    quiet = module.derivation_problems({"settings": [stated_row]}, [("default", {"Exposure": float_socket}, set())],
                                       healthy, healthy_report)
    check("a table that derives cleanly reports nothing", quiet == [], quiet)
    silent = module.derivation_problems({"settings": [stated_row]}, [], healthy, healthy_report)
    ok, detail = judge_reports(silent, ["no shader group node"])
    check("a table derived from no role reports instead of rendering", ok, detail)
    gone, gone_report = module.derive_settings(
        [("default", {}, set())],
        stated=[{"input": "Gone", "key": "gone", "kind": "number", "default": 1.0}])
    unmatched = module.derivation_problems({"settings": [{"input": "Gone", "key": "gone"}]},
                                           [("default", {}, set())], gone, gone_report)
    ok, detail = judge_reports(unmatched, ["no group offers"])
    check("a stated row no group offers is reported rather than passed over", ok, detail)
    # A role the manifest maps to a group of its own is a claim about the library. If no material of that role wears the
    # group, that role's controls are simply not in the panel - and nothing else says so.
    declared = {"settings": [stated_row], "groups": {"eye": "Eye Controls"}}
    lost = module.derivation_problems(declared, [("default", {"Exposure": float_socket}, set())], healthy,
                                      healthy_report)
    ok, detail = judge_reports(lost, ["no eye material wears it"])
    check("a role whose declared group is not worn is reported", ok, detail)
    kept = module.derivation_problems(declared, [("default", {"Exposure": float_socket}, set()),
                                                 ("eye", {"Exposure": float_socket}, set())], healthy, healthy_report)
    check("...and one that is worn says nothing", not kept, "%s" % (kept,))

    # A role may wear more than one group: the eye's cry controls are on one graph and its highlight colours on another.
    # Two rules make that one interface, and both are silent when wrong - the panel simply loses a knob.
    per_role = module.groups_by_role({"groups": {"eye": "Cry system", "decal": ["Decal Shader", "NodeGroup"]}})
    check("a role's groups are read as a list, a bare name being one of them",
          per_role == {"eye": ("Cry system",), "decal": ("Decal Shader", "NodeGroup")}, per_role)
    check("...and an entry that names no group is dropped rather than trusted",
          module.groups_by_role({"groups": {"eye": "", "decal": ["", 3, "Decal Shader"]}})
          == {"decal": ("Decal Shader",)}, module.groups_by_role({"groups": {"eye": "", "decal": ["", 3, "Decal Shader"]}}))

    first = {"Threshold": dict(float_socket, panel="Eye highlights"), "Cry": float_socket}
    second = {"Threshold": dict(float_socket, panel="Highlight values"), "Hi0": colour_socket}
    interface, fed = module.merge_interfaces([(first, {"Threshold"}), (second, set())])
    check("two groups are one interface, in the order the manifest declares them",
          list(interface) == ["Threshold", "Cry", "Hi0"], list(interface))
    check("...and the first group supplies what a name they share says",
          interface["Threshold"]["panel"] == "Eye highlights", interface["Threshold"])
    check("a socket one group links and the other leaves free is still a knob", fed == set(), fed)
    check("...while a socket every group links is not", module.merge_interfaces(
        [(first, {"Threshold"}), (second, {"Threshold"})])[1] == {"Threshold"},
          module.merge_interfaces([(first, {"Threshold"}), (second, {"Threshold"})])[1])
    merged_rows, _report = module.derive_settings(
        [("eye",) + module.merge_interfaces([(first, {"Threshold"}), (second, set())])])
    keys = [row["key"] for row in merged_rows]
    check("...so a control the free group offers survives the merge", keys == ["threshold", "cry", "hi0"], keys)

    # Whose copy is this? Two libraries can carry a group of the same name - both shipped ones carried `Eye Controls`
    # before the reshape - so a name cannot decide which shader a material was made from. The tag does, and a copy from
    # before the tag existed still answers for whatever asks.
    spork = {"id": "spork-1.0"}
    looper = {"id": "umashader-0.2.6"}
    tagged = {"uma_shader_source": "spork-1.0"}
    check("a copy belongs to the shader its tag names", module.belongs_to(tagged, spork), "spork copy, spork manifest")
    check("...and not to another one", not module.belongs_to(tagged, looper), "spork copy, Looper manifest")
    check("an untagged copy belongs to whichever shader asks",
          module.belongs_to({}, spork) and module.belongs_to({}, looper), "a file from before the tag")
    check("nothing is nobody's copy", not module.belongs_to(None, spork), "None")

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("all rules held, and each case that should be excluded was excluded")
    return 0


# ------------------------------------------------------------------- real mode


def flat(value):
    """A row's value in the shape the baseline file holds it: a list of floats, a float, or the value itself."""
    try:
        return [round(float(component), 6) for component in value]
    except TypeError:
        pass
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return value


#: The panel each shipped shader draws, recorded row by row. A baseline, not a derivation: what a row carried is
#: deleted with the row, so a tooltip that never reached the library cannot be recovered from the manifest afterwards.
BASELINE = os.path.join(HERE, "shader_panel_baselines.json")


def against_shipped(module, dump_path, baseline_path):
    """Does the derivation reproduce the panels the shipped shaders draw, and say when it cannot?

    The manifest no longer states the rows, so the question is no longer "does the derivation reproduce the file" but
    "does the panel still say what it said". `Tools/shader_panel_baselines.json` is that panel, recorded row by row -
    key, label, section, tooltip, default - and every check here compares against it. It is a baseline rather than a
    derivation of the manifest on purpose: what a row carried is *deleted* with the row, so a tooltip that fails to
    make it into the library cannot be recovered by reading the manifest afterwards.

    Per shader: every recorded control is still there, in the recorded order, saying the same thing; anything the
    shader has grown since is reported rather than failed; no socket the manifest sets per part becomes a control; a
    key invented from a socket is the socket's own name; and a table that derives cleanly reports nothing.
    """
    with open(dump_path, encoding="utf-8") as handle:
        dumped = json.load(handle)
    with open(baseline_path, encoding="utf-8") as handle:
        baselines = json.load(handle)
    for shader_id, data in sorted(dumped.items()):
        module._LOADED.clear()
        manifest, load_problems = module.load(shader_id)
        if not check("%s loads for the panel's own derivation" % shader_id, manifest is not None,
                     "; ".join(load_problems)):
            continue
        prefix = data.get("prefix") or ""
        roles = [(role, interface, set(fed)) for role, interface, fed in data.get("roles") or []]
        stated = data.get("stated") or []
        # `prefix` is read for the report only: the derivation stopped applying it when the values moved into a
        # `PropertyGroup`, whose own name is the namespace.
        table, report = module.derive_table(manifest, roles)
        expected = baselines.get(shader_id) or []
        say("")
        say("== %s: %d recorded row(s), %d stated, %d derived" % (shader_id, len(expected), len(stated), len(table)))

        keys = [row.get("key") for row in table]
        expected_keys = [row["key"] for row in expected]
        if expected:
            missing = [key for key in expected_keys if key not in keys]
            check("%s: every control the panel had is still there" % shader_id, not missing, "%s" % (missing,))
            check("%s: ...in the order it was in" % shader_id,
                  [key for key in keys if key in set(expected_keys)] == expected_keys,
                  "%s against %s" % (keys, expected_keys))
        else:
            check("%s: a shader with no recorded panel draws none" % shader_id, not keys, "%s" % (keys,))

        rows_by_key = {row.get("key"): row for row in table}
        for want in expected:
            row = rows_by_key.get(want["key"])
            if row is None:
                continue
            got = {"label": row.get("name") or row.get("input") or row.get("key"), "kind": row.get("kind"),
                   "section": row.get("section"), "description": row.get("description") or "",
                   "default": flat(row.get("default"))}
            delta = {field: (want[field], value) for field, value in got.items() if want.get(field) != value}
            check("%s / %s: label, kind, section, tooltip and default unchanged" % (shader_id, want["key"]),
                  not delta, "%s" % (delta,))

        grown = [row for row in table if row.get("key") not in set(expected_keys)]
        say("   %d row(s) the recorded panel did not have: %s"
            % (len(grown), [(row.get("key"), row.get("section")) for row in grown]))

        stated_keys = [row.get("key") for row in manifest.get("settings") or []]
        check("%s: every stated override names a control the panel draws" % shader_id,
              all(key in keys for key in stated_keys), "%s" % ([key for key in stated_keys if key not in keys],))
        invented = [row for row in table if row.get("derived")]
        say("   %d of those row(s) came from a socket no stated row mentions" % len(invented))
        # A control's property is the shader's prefix and its socket's name, and nothing else. The prefix is what keeps
        # two shaders' values apart on one character - it is the namespace, since a container cannot be one.
        check("%s: an invented row is the prefix plus its socket's name" % shader_id,
              all(row.get("key") == "%s%s" % (prefix, module.snake(row.get("input") or "")) for row in invented),
              "%s" % ([(row.get("key"), "%s%s" % (prefix, module.snake(row.get("input") or "")))
                       for row in invented
                       if row.get("key") != "%s%s" % (prefix, module.snake(row.get("input") or ""))],))
        # The one this rule exists for: a socket the manifest sets per part is a *part's* value, and a per-character
        # knob on it drives the face and the body to the same number.
        held = module.per_part_sockets(manifest)
        leaked = sorted({row.get("input") for row in table if row.get("derived")} & held)
        check("%s: no socket the manifest sets per part becomes a control" % shader_id, not leaked,
              "%s leaked past %s" % (leaked, sorted(held)))
        problems = module.derivation_problems(manifest, roles, table, report)
        check("%s: a table that derives cleanly reports nothing" % shader_id, not problems, "%s" % (problems,))
        # The failure this whole rule exists for: no group on the copies, and the panel has to say so.
        silent = module.derivation_problems(manifest, [], table, report)
        check("%s: with no group to derive from, the derivation says so" % shader_id, bool(silent), "%s" % (silent,))
    return report_summary()


def report_summary():
    """The verdict: the count, and every check that failed by name."""
    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), STATE["checks"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("RESULT: PASS - %d check(s), 0 failure(s)" % STATE["checks"])
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--addon", default=DEFAULT_ADDON)
    parser.add_argument("--interfaces", default=None)
    parser.add_argument("--baseline", default=BASELINE)
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    module = manifest_module(options.addon)
    if options.interfaces:
        return against_shipped(module, options.interfaces, options.baseline)
    return selftest(module)


if __name__ == "__main__":
    sys.exit(main())
