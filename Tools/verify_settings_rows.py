"""Every setting the Model tab shows is wired, and every handler it carries has a row.

    python Tools/verify_settings_rows.py [--selftest]

What this is for. `UISettingsModel` holds one `[SerializeField] private Toggle` per row on
the Model tab, and a null one is a no-op by design: the read-back in `ApplySettings` is
guarded (`if (_outlineNormals != null)`) so a missing row cannot raise, and the setting keeps
its value from `Config.json` while the UI shows nothing. That is how `PmxOutlineNormals`
lived for a whole build: the field, the `EnableOutlineNormals` handler and the read-back were
all in place, and `Version2.unity` had no control calling it, so the option was reachable only
from the command line and the editor menu. Nothing failed, nothing warned, and the switch a
tester was asked to try was not on screen.

Two checks, both against `Assets/Scenes/Version2.unity`:

1. **every control is assigned** - no `Toggle`, `Slider`, `TMP_Dropdown`, `TMP_InputField`
   or `Button` on `UISettingsModel` has `{fileID: 0}` in the scene. A `TextMeshProUGUI`
   label is reported but not failed: a label draws nothing the user can operate, and the
   dropdown beside it already shows the mode it would repeat;
2. **every `EnableXxx(bool)` handler is called, with the switch's own state** - the method
   name appears as an `m_MethodName:` in the scene's persistent calls, and its call is
   `m_Mode: 0` (`PersistentListenerMode.EventDefined`) rather than one of the constant modes.
   A call registered with a baked argument - `UnityEventTools.AddBoolPersistentListener`
   writes `m_Mode: 6` and a fixed `m_BoolArgument` - looks wired, is assigned, opens and
   closes on screen, and calls the handler with the same value every time. That is how the
   outline-normal row shipped: `EnableOutlineNormals(false)` on every flip, so both positions
   of the switch wrote the setting off and every export came out without the fourth spare UV.

`--selftest` runs both checks over synthetic scenes whose verdict is known - an all-wired
one that has to pass, and one tampered each way - so "it passed" and "it crashed" cannot look
alike.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
SCENE = os.path.join(ROOT, "Assets", "Scenes", "Version2.unity")
MODEL = os.path.join(ROOT, "Assets", "Scripts", "Settings", "UISettingsModel.cs")
MODEL_META = MODEL + ".meta"

FIELD = re.compile(r"\[SerializeField\]\s+private\s+(Toggle|Slider|TMP_Dropdown|"
                   r"TextMeshProUGUI|TMP_InputField|Button)\s+(_\w+)\s*;")
#: The kinds the user operates. A label is decoration: the dropdown beside it already shows the
#: value, so a null one changes nothing on screen and does not fail the gate.
LABELS = {"TextMeshProUGUI"}
HANDLER = re.compile(r"public\s+void\s+(Enable\w+)\s*\(\s*bool\b")
GUID = re.compile(r"^guid:\s*([0-9a-f]{32})\s*$", re.M)
ASSIGNED = re.compile(r"^\s+(_\w+):\s*\{fileID:\s*(-?\d+)\}", re.M)
METHOD = re.compile(r"m_MethodName:\s*(\w+)")
#: `m_MethodName` and the `m_Mode` that follows it: `PersistentListenerMode.EventDefined` is 0,
#: and every other mode supplies a constant instead of the event's own argument.
CALL = re.compile(r"m_MethodName:\s*(\w+)\s*\n\s*m_Mode:\s*(\d+)")
EVENT_DEFINED = 0
DOCUMENT = re.compile(r"^--- !u!\d+ &(-?\d+).*?$", re.M)


def serialized_fields(source):
    """`[(type, name)]` for the rows `UISettingsModel` serialises."""
    return [(match.group(1), match.group(2)) for match in FIELD.finditer(source)]


def handlers(source):
    """`[name]` for the `EnableXxx(bool)` methods the Model tab's toggles call."""
    return [match.group(1) for match in HANDLER.finditer(source)]


def settings_block(scene_text, guid):
    """The `MonoBehaviour` document in the scene whose script is this guid, or None."""
    headers = list(DOCUMENT.finditer(scene_text))
    for index, header in enumerate(headers):
        end = headers[index + 1].start() if index + 1 < len(headers) else len(scene_text)
        block = scene_text[header.start():end]
        if "MonoBehaviour" not in block.split("\n")[1]:
            continue
        script = re.search(r"m_Script:\s*\{fileID:\s*\d+,\s*guid:\s*([0-9a-f]{32})", block)
        if script and script.group(1) == guid:
            return block
    return None


def run(scene_text, guid, fields, handler_names, label=""):
    """The two checks over one scene text. Returns (failures, notes, per-check counts)."""
    failures = []
    notes = []
    block = settings_block(scene_text, guid)
    if block is None:
        return (["%sno MonoBehaviour in the scene wears UISettingsModel's script guid %s"
                 % (label, guid)], notes, (0, 0))

    assigned = {name: int(value) for name, value in ASSIGNED.findall(block)}
    modes = {}
    for name, mode in CALL.findall(scene_text):
        modes.setdefault(name, set()).add(int(mode))

    rows = 0
    for kind, name in fields:
        if name not in assigned:
            failures.append("%s%s %s is not serialised in the scene at all" % (label, kind, name))
            continue
        if kind in LABELS:
            if assigned[name] == 0:
                notes.append("%sthe label %s is unassigned" % (label, name))
            continue
        rows += 1
        if assigned[name] == 0:
            failures.append("%s%s %s has no object assigned (fileID 0): the row is on no panel, "
                            "and its handler silently does nothing" % (label, kind, name))

    calls = 0
    for name in handler_names:
        seen = modes.get(name)
        if not seen:
            failures.append("%sthe handler %s is called by no control in the scene: the setting "
                            "is reachable only from the command line" % (label, name))
            continue
        calls += len(seen)
        constant = sorted(mode for mode in seen if mode != EVENT_DEFINED)
        if constant:
            failures.append("%sthe call to %s passes a constant (m_Mode %s, not 0/EventDefined): "
                            "the row moves on screen and the handler gets the same value either "
                            "way" % (label, name, ", ".join(str(mode) for mode in constant)))
    return failures, notes, (rows, calls)


def selftest(guid, fields, handler_names):
    """Both checks have to go red on a scene that is broken in each way, and green on a good one."""
    def scene(rows, methods, mode=EVENT_DEFINED):
        body = "\n".join("  %s: {fileID: %d}" % (name, value) for name, value in rows)
        calls = "\n".join("        m_MethodName: %s\n        m_Mode: %d" % (name, mode)
                          for name in methods)
        return ("--- !u!1 &1\nGameObject:\n  m_Name: Panel\n"
                "--- !u!114 &2\nMonoBehaviour:\n"
                "  m_Script: {fileID: 11500000, guid: %s, type: 3}\n%s\n"
                "  m_Calls:\n%s\n" % (guid, body, calls))

    good_rows = [(name, 100 + index) for index, (_kind, name) in enumerate(fields)]
    last_control = [name for kind, name in fields if kind not in LABELS][-1]
    first_label = [name for kind, name in fields if kind in LABELS]
    cases = [
        ("all wired", scene(good_rows, handler_names), 0),
        ("one control unassigned",
         scene([(name, 0) if name == last_control else (name, 100 + index)
                for index, (_kind, name) in enumerate(fields)], handler_names), 1),
        ("one handler unwired", scene(good_rows, handler_names[:-1]), 1),
        ("a call with a constant argument", scene(good_rows, handler_names, mode=6), 1),
        ("the settings object missing", "--- !u!1 &1\nGameObject:\n  m_Name: Panel\n", 1),
    ]
    if first_label:
        cases.append(("a label unassigned is not a failure",
                      scene([(name, 0) if name == first_label[0] else (name, 100 + index)
                             for index, (_kind, name) in enumerate(fields)], handler_names), 0))
    failed = 0
    for name, text, expected in cases:
        failures, _notes, _counts = run(text, guid, fields, handler_names, label="  ")
        if len(failures) < expected or (expected == 0 and failures):
            print("  selftest FAILED: %s -> %d failure(s), expected %d"
                  % (name, len(failures), expected))
            failed += 1
        else:
            print("  selftest ok: %-32s -> %d failure(s)" % (name, len(failures)))
    return failed


def main(argv):
    want_selftest = "--selftest" in argv

    with open(MODEL, encoding="utf-8") as handle:
        source = handle.read()
    fields = serialized_fields(source)
    handler_names = handlers(source)
    with open(MODEL_META, encoding="utf-8") as handle:
        guid = GUID.search(handle.read()).group(1)

    print("%d serialized rows, %d EnableXxx handlers on UISettingsModel"
          % (len(fields), len(handler_names)))
    print("script guid %s" % guid)

    if want_selftest:
        failed = selftest(guid, fields, handler_names)
        print("selftest: %s" % ("FAILED" if failed else "ok"))
        return 2 if failed else 0

    with open(SCENE, encoding="utf-8") as handle:
        scene_text = handle.read()
    failures, notes, (rows, called) = run(scene_text, guid, fields, handler_names)
    print("%s: %d controls assigned, %d handlers wired"
          % (os.path.relpath(SCENE, ROOT), rows, called))
    for note in notes:
        print("note " + note)
    for failure in failures:
        print("FAIL " + failure)
    print("%d failure(s)" % len(failures))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
