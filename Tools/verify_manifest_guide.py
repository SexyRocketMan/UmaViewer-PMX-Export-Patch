"""Does the manifest guide still describe the loader, and does its example still load?

    python Tools/verify_manifest_guide.py [--guide <file>] [--template <file>] [--addon <repo>] [--selftest]

`docs/MANIFEST_FORMAT.md` is the contract for someone writing a shader, and it has two ways to go quietly wrong: the
loader grows a key the page never mentions, or the page's example stops loading because the loader tightened something.
Neither is noticed by reading, and both are cheap to ask.

Three questions:

1. **the guide's example loads.** Its first `toml` block is staged as a shader directory - the block itself, a stub
   `.blend` beside it and the shipped shared half - and loaded through the real loader. A page whose example does not
   load is worse than no page.
2. **the template loads**, the same way. It is what an author copies.
3. **every key an author writes is documented.** The loader's `KNOWN_KEYS` against the keys the guide's table lists;
   `id`, `blend`, `collection` and `sun` are exempt because they are derived from the folder or inherited through
   `extends`, and the guide says so in prose instead.

`--selftest` proves each can fail: a copy of the guide with a key's row deleted must fail the third question, and a copy
of the template with a broken value must fail the second. A check that has never been red is a comment.
"""
import argparse
import os
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ADDON = os.path.join(HERE, os.pardir, os.pardir, "uma_addon_agemasen")
DEFAULT_GUIDE = os.path.join(HERE, os.pardir, "docs", "MANIFEST_FORMAT.md")
DEFAULT_TEMPLATE = os.path.join(HERE, os.pardir, "docs", "manifest_template.toml")

#: Keys an author does not write: the first two come from the folder, the last two from `extends`.
DERIVED = ("id", "blend", "collection", "sun")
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
    import importlib
    operators = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators")
    if operators not in sys.path:
        sys.path.insert(0, operators)
    return importlib.import_module("ShaderManifest")


def example_block(guide_text, index=0):
    """The `index`-th fenced toml block of a markdown page, or None."""
    blocks = re.findall(r"```toml\n(.*?)```", guide_text, re.S)
    return blocks[index] if len(blocks) > index else None


def documented_keys(guide_text):
    """The keys the guide's **key table** lists.

    Scoped to the `## Keys` section on purpose: the page also carries a table of texture-rule fields (`node`, `replace`,
    `colorspace`, …), which are not manifest keys, and an earlier version of this function read them as if they were.
    """
    start = guide_text.find("\n## Keys")
    if start < 0:
        return set()
    section = guide_text[start:]
    end = section.find("\n## ", 1)
    if end > 0:
        section = section[:end]
    return set(re.findall(r"^\| `([a-z_]+)`", section, re.M))


def stage_and_load(module, text, base_path, scratch):
    """Write `text` as a shader's manifest beside a stub library and the shared half, then load it."""
    folder = os.path.join(scratch, "probe-1.0")
    shutil.rmtree(scratch, ignore_errors=True)
    os.makedirs(folder)
    with open(os.path.join(folder, "manifest.toml"), "w", encoding="utf-8") as handle:
        handle.write(text)
    open(os.path.join(folder, "ProbeShaders.blend"), "wb").close()     # a name is all the loader needs
    shutil.copy(base_path, scratch)
    module.DIRECTORY = scratch
    module._LOADED.clear()
    return module.load("probe-1.0")


def base_interface_path(addon, guide_path):
    shipped = os.path.join(addon, "uma_addon", "addons", "uma_addon", "operators", "shaders")
    for name in ("uma-shader.interface.toml", "uma-shader.interface.json"):
        candidate = os.path.join(shipped, name)
        if os.path.exists(candidate):
            return candidate
    return None


def run(module, guide_path, template_path, base_path):
    say("=" * 100)
    say("the manifest guide")
    guide_text = open(guide_path, encoding="utf-8").read()
    template_text = open(template_path, encoding="utf-8").read()
    scratch = os.path.join(tempfile.mkdtemp(prefix="guide_"), "shaders")

    block = example_block(guide_text)
    if check("the guide holds an example a reader can copy", block is not None, guide_path):
        manifest, problems = stage_and_load(module, block, base_path, scratch)
        check("...and it loads through the real loader", not problems, "; ".join(problems) or "clean")
        if manifest:
            say("     id %r, %d role(s), %d part(s), %d texture recipe(s)"
                % (manifest.get("id"), len(manifest.get("role_materials") or {}), len(manifest.get("bodyparts") or []),
                   len(manifest.get("maps") or {})))

    manifest, problems = stage_and_load(module, template_text, base_path, scratch)
    check("the template an author copies loads", not problems, "; ".join(problems) or "clean")

    documented = documented_keys(guide_text)
    known = set(module.KNOWN_KEYS) - set(DERIVED)
    missing = sorted(known - documented)
    extra = sorted(documented - set(module.KNOWN_KEYS))
    check("every key an author writes is in the guide's table", not missing, "undocumented: %s" % (missing,))
    check("the guide documents no key the loader dropped", not extra, "no longer read: %s" % (extra,))
    shutil.rmtree(os.path.dirname(scratch), ignore_errors=True)


def selftest(module, guide_path, template_path, base_path):
    """The same three questions on copies that have been broken on purpose, which must go red."""
    say("=" * 100)
    say("selftest: each check can fail")
    scratch = tempfile.mkdtemp(prefix="guide_selftest_")
    guide_text = open(guide_path, encoding="utf-8").read()
    template_text = open(template_path, encoding="utf-8").read()

    # a guide with one key's row deleted must fail the coverage question
    row = re.search(r"^\| `shader_group`.*\n", guide_text, re.M)
    if check("the guide has a row to delete", row is not None):
        broken = os.path.join(scratch, "guide_missing_key.md")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write(guide_text.replace(row.group(0), "", 1))
        missing = sorted((set(module.KNOWN_KEYS) - set(DERIVED)) - documented_keys(open(broken, encoding="utf-8").read()))
        check("...and deleting it is reported as undocumented", "shader_group" in missing, "%s" % (missing,))

    # a template with a value the loader refuses must fail the load question
    broken = os.path.join(scratch, "template_broken.toml")
    with open(broken, "w", encoding="utf-8") as handle:
        handle.write(template_text.replace('uma_types = ["full-size"]', 'uma_types = ["chibi", "full-size"]', 1))
    staged = os.path.join(scratch, "shaders")
    _manifest, problems = stage_and_load(module, open(broken, encoding="utf-8").read(), base_path, staged)
    check("...and a class no shader may claim is reported", bool(problems), "%s" % (problems,))
    shutil.rmtree(scratch, ignore_errors=True)

    say("")
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("each question held, and each case that should be red was red")
    return 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--addon", default=DEFAULT_ADDON)
    parser.add_argument("--guide", default=DEFAULT_GUIDE)
    parser.add_argument("--template", default=DEFAULT_TEMPLATE)
    parser.add_argument("--selftest", action="store_true")
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:])
    module = manifest_module(options.addon)
    base_path = base_interface_path(options.addon, options.guide)
    if base_path is None:
        say("no shared half in %s" % options.addon)
        return 2
    if options.selftest:
        return selftest(module, options.guide, options.template, base_path)
    run(module, options.guide, options.template, base_path)
    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), STATE["checks"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("RESULT: PASS - %d check(s), 0 failure(s)" % STATE["checks"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
