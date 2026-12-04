"""Can a shader's settings panel be derived from its own node groups, and does the derivation say what it did?

    python Tools/verify_setting_derivation.py --selftest
    python Tools/verify_setting_derivation.py --interfaces <dump.json>

`ShaderManifest.derive_settings()` turns a group's interface into settings rows: every socket the material does not feed,
of a type a panel can drive, becomes one control. The rules are the interesting part and each is a case below - a fed
socket is not a knob, one key is one control however many roles declare it, a stated row wins field by field and may
force a socket, an ignore list reports what it stopped matching, and a row that targets a node inside the material is
passed through because no interface can describe it.

`--selftest` runs those rules on synthetic interfaces and needs no Blender at all: the function is pure, so a mistake in
the rule and a mistake in the plumbing cannot look the same. `--interfaces` takes the dump
`Tools/probe_setting_derivation.py --dump` writes from the shipped libraries and asks the question the migration needs:
**is every settings row a shader states either derived from its groups or passed through as an inner target?**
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


def against_shipped(module, dump_path):
    """Every stated row is either derived from a group or passed through as an inner target."""
    with open(dump_path, encoding="utf-8") as handle:
        dumped = json.load(handle)
    for shader_id, data in sorted(dumped.items()):
        prefix = data.get("prefix") or ""
        roles = [(role, interface, set(fed)) for role, interface, fed in data.get("roles") or []]
        stated = data.get("stated") or []
        rows, summary = module.derive_settings(roles, stated=stated, prefix=prefix,
                                             default_section=data.get("name") or shader_id)
        derived = {row.get("key") for row in rows if not row.get("target")}
        inner = [row for row in rows if row.get("target")]
        say("")
        say("== %s: %d stated row(s)" % (shader_id, len(stated)))
        say("   %d control(s): %d from a socket, %d stated into a socket, %d forced, %d inner target(s), %d unmatched"
            % (summary["controls"], summary["from_sockets"], summary["from_stated"], summary["forced"],
               summary["passed_through"], len(summary["overrides_unmatched"])))
        if summary["collisions"]:
            say("   collisions: %s" % summary["collisions"])
        check("%s loses no stated row" % shader_id, not summary["overrides_unmatched"],
              "%s" % summary["overrides_unmatched"])
        reconstructed = summary["from_stated"] + summary["passed_through"] + summary["forced"]
        check("%s accounts for every stated row" % shader_id, reconstructed >= len(stated),
              "%d reconstructed against %d stated" % (reconstructed, len(stated)))
        say("   %d control(s) with no stated row behind them - a shader's own sockets, now visible"
            % len(derived - {row.get("key") for row in stated}))
        for row in inner:
            say("     stays authored: %s -> %s.%s" % (row.get("key"), (row.get("target") or {}).get("node")
                                                      or (row.get("target") or {}).get("group"),
                                                      (row.get("target") or {}).get("socket")))
    return report()


def report():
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
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    module = manifest_module(options.addon)
    if options.interfaces:
        return against_shipped(module, options.interfaces)
    return selftest(module)


if __name__ == "__main__":
    sys.exit(main())
