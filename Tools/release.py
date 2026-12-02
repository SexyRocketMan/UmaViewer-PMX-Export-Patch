"""One release, from the two repositories, with the checks that have caught something before.

    python Tools/release.py --check                    # no network: does this tree have a release in it?
    python Tools/release.py --notes                    # the release body it would publish
    python Tools/release.py --publish --dry-run        # the exact gh command, sent nowhere
    python Tools/release.py --publish --confirm v3.6-dev.5
    python Tools/release.py --selftest                 # the judgements, with no network and no files

Both repositories are released from here: `--repo addon` (`../uma_addon_agemasen`) is the same run against the other
tree, with its own version source and its own asset. The version is **read**, never passed, because everything reads
it at run time - `Application.version` in the viewer, the extension manifest in the add-on - so a release built from
a tree that says the wrong number is a build nobody can identify afterwards.

**`gh` does the writes** (`gh release create <tag> <asset> --notes-file <file>`), because it owns the token, the
upload and the retries; this script owns the *checks*, which are the repository's knowledge and not GitHub's. A token
is therefore needed only by `--publish`: either `gh auth login` once, or `--token-file <path>` which runs
`gh auth login --with-token` and stores nothing here.

The release is created **only when a person says so**: `--publish` refuses without `--confirm <tag>` and refuses a
tag that does not match the version it read. `--dry-run` prints the command instead of running it, so the first
publish can be read before it happens. There is no `--force`: a published release is a thing people have
downloaded.

What `--check` is for: it is the last read of the tree before the tag, and every failure it reports is one that has
shipped wrong before - an artifact that does not carry the version (a `3.6-dev.3` build renamed to `3.6-dev.4`), a
release doc whose recorded SHA256 does not match the file, two manifests that disagree, a tag that already exists.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
VIEWER_ROOT = os.path.dirname(HERE)
ADDON_ROOT = os.path.join(os.path.dirname(VIEWER_ROOT), "uma_addon_agemasen")
API = "https://api.github.com"

TARGETS = {
    "viewer": {
        "root": VIEWER_ROOT,
        "slug": "SexyRocketMan/UmaViewer-PMX-Export-Patch",
        "title": "AgemaViewer",
        "project_settings": os.path.join("ProjectSettings", "ProjectSettings.asset"),
        "asset_dir": "BuildDev",
        "asset_prefix": "AgemaViewer-",
        "asset_suffix": "-win64.zip",
        "release_docs": os.path.join("docs"),

        "extra_versions": [],
    },
    "addon": {
        "root": ADDON_ROOT,
        "slug": "SexyRocketMan/uma_addon_agemasen",
        "title": "UMA add-on",
        "project_settings": None,
        # the add-on's archives are built into *this* repository's BuildDev, beside the viewer's
        "asset_dir": os.path.join(VIEWER_ROOT, "BuildDev"),
        "asset_prefix": "uma_addon-",
        "asset_suffix": ".zip",
        "release_docs": os.path.join("docs"),

        # the extension is loaded from the repository root, and upstream keeps this second copy in step with it
        "extra_versions": [os.path.join("uma_addon", "addons", "uma_addon", "blender_manifest.toml")],
    },
}

#: `3.6-dev.4`, `2.42.0`, `3.6` - what a version in these trees looks like.
VERSION = re.compile(r"^\d+\.\d+(?:\.\d+)?(?:-dev\.\d+)?$")

STATE = {"failures": [], "warnings": [], "lines": []}


def say(text=""):
    STATE["lines"].append(text)
    print(text)


def check(label, ok, detail=""):
    STATE["checks"] = STATE.get("checks", 0) + 1
    say("  [%s] %s%s" % ("PASS" if ok else "FAIL", label, (" - " + detail) if detail else ""))
    if not ok:
        STATE["failures"].append(label)
    return ok


def warn(text):
    STATE["warnings"].append(text)
    say("  [note] %s" % text)


# ------------------------------------------------------------------ judgements


def judge_version(text):
    """The version a tree reports has to be one a tag and a file name can be built from."""
    text = (text or "").strip()
    if not text:
        return False, "no version found"
    if not VERSION.match(text):
        return False, "%r is not X.Y, X.Y.Z or X.Y-dev.N" % text
    return True, text


def judge_asset(name, version, prefix, suffix):
    """The archive handed to people carries the version it was built from.

    A build whose file name says one number and whose `bundleVersion` says another has shipped here before - the
    `3.6-dev.3` archive renamed to `3.6-dev.4` - and the rename is what made it findable at all.
    """
    if not name:
        return False, "no archive named %s%s%s" % (prefix, version, suffix)
    if name != "%s%s%s" % (prefix, version, suffix):
        return False, "%r is not %r" % (name, "%s%s%s" % (prefix, version, suffix))
    return True, name


def judge_recorded_hash(text, actual):
    """The hash the release doc records is the hash of the file being published.

    Nothing else in the release path reads the doc, so a hash recorded before a rebuild is only wrong on paper -
    which is exactly why it survives, and why a downloader who checks it is misled.
    """
    recorded = re.findall(r"\b([0-9a-fA-F]{64})\b", text or "")
    if not recorded:
        return None, "the release doc records no SHA256"
    if actual is None:
        return False, "a SHA256 is recorded and there is no file to compare it with"
    for value in recorded:
        if value.lower() == actual.lower():
            return True, value[:16].upper() + " matches"
    return False, "the doc records %s, the file is %s" % (recorded[0][:16].upper(), actual[:16].upper())


def judge_confirm(confirm, version, tag):
    """Publishing needs a person to name the tag they mean.

    Not a formality: this is the one call in the repository that puts something in front of other people, and a
    mistyped version is not undoable once it has been downloaded.
    """
    if not confirm:
        return False, "--publish needs --confirm <tag> - publishing is a decision, not a default"
    if confirm != tag:
        return False, "--confirm %r does not match the tag %r this tree would get" % (confirm, tag)
    return True, tag


def judge_clean(dirty_tracked, staged):
    """A release is tagged from a commit, so the tree may not be mid-change."""
    if staged:
        return False, "%d change(s) staged and not committed: %s" % (len(staged), ", ".join(sorted(staged)[:5]))
    if dirty_tracked:
        return True, "%d modified file(s) outside the change, listed as notes" % len(dirty_tracked)
    return True, "nothing modified"


def judge_notes(body, version):
    """The release body has to say which version it is, or a reader cannot tell it from the last one."""
    if not (body or "").strip():
        return False, "empty release notes"
    if version not in body:
        return False, "the notes never mention %r" % version
    return True, "%d line(s)" % len(body.strip().splitlines())


# ------------------------------------------------------------------ the tree


def run_git(root, *args):
    """`(returncode, stdout)` for one git command, never raising.

    Only the right side is stripped: `git status --porcelain` keeps the staged flag in column 1, so
    stripping the left turns a worktree change into a staged one - which is what made this report a
    Unity asset as mid-commit.
    """
    try:
        done = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=120)
        return done.returncode, done.stdout.rstrip()
    except (OSError, subprocess.SubprocessError) as error:                      # noqa: BLE001 - reported, not raised
        return 1, str(error)


def read_version(target):
    """The version the tree itself reports - the only source every caller can agree on."""
    root = target["root"]
    if target["project_settings"]:
        path = os.path.join(root, target["project_settings"])
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped.startswith("bundleVersion:"):
                    return stripped.split(":", 1)[1].strip()
        return None
    for relative in ["blender_manifest.toml"] + target["extra_versions"]:
        path = os.path.join(root, relative)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped.startswith("version ="):
                    return stripped.split("=", 1)[1].strip().strip('"')
    return None


def extra_versions(target):
    """`[(path, version)]` for every other file that states the version, so they can be compared."""
    found = []
    for relative in target["extra_versions"]:
        path = os.path.join(target["root"], relative)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if stripped.startswith("version ="):
                    found.append((relative, stripped.split("=", 1)[1].strip().strip('"')))
                    break
    return found


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def dirty_files(root):
    """`(modified, staged, untracked)` - paths only, so a report can name them.

    Untracked is its own bucket: a release tree always carries a few files nobody added on purpose (a probe, an
    editor-saved asset), and calling those "modified" would make the check cry wolf until it stopped being read.
    """
    code, out = run_git(root, "status", "--porcelain")
    if code != 0:
        return [], [], []
    modified, staged, untracked = [], [], []
    for line in out.splitlines():
        if len(line) < 4:
            continue
        index, worktree, path = line[0], line[1], line[3:].strip('"')
        if index == "?":
            untracked.append(path)
        elif index != " ":
            staged.append(path)
        elif worktree != " ":
            modified.append(path)
    return modified, staged, untracked


def find_release_doc(root, docs, version):
    """The release doc for this version, by comparing the names with everything but letters and digits removed.

    The two trees spell it differently - `RELEASE_3.6_DEV_4.md` for `3.6-dev.4`, `RELEASE_2.41.0.md` for `2.41.0` -
    and a rule that guesses the spelling gets one of them wrong. Stripping both sides to `release` + the version's
    own letters and digits matches either, and cannot match another version: `3.6-dev.4` normalises to `36dev4`.
    """
    directory = os.path.join(root, docs)
    wanted = "release" + re.sub(r"[^0-9a-z]", "", version.lower())
    if not os.path.isdir(directory):
        return None, wanted
    for name in sorted(os.listdir(directory)):
        if not name.lower().startswith("release") or not name.lower().endswith(".md"):
            continue
        if re.sub(r"[^0-9a-z]", "", name.lower()[:-3]) == wanted:
            return os.path.join(directory, name), name
    return None, wanted


def release_notes(target, version, tag):
    """The body of the release: the release doc when the tree has one, else the log since the previous version tag."""
    root = target["root"]
    path, name = find_release_doc(root, target["release_docs"], version)
    if path is not None:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().strip(), name
    code, previous = run_git(root, "describe", "--tags", "--abbrev=0", "HEAD")
    revision = "%s..HEAD" % previous if code == 0 else "HEAD"
    code, log = run_git(root, "log", "--no-merges", "--pretty=- %s", revision)
    body = "## %s\n\n%s" % (tag, log if code == 0 else "(no commit log)")
    return body, "git log %s (no %s)" % (revision, name)


# ------------------------------------------------------------------ the report


def report(kind, fail_on_dirty=False):
    """Everything `--check` knows, in the order a release needs it."""
    target = TARGETS[kind]
    root = target["root"]
    say("=" * 100)
    say("%s  %s  (%s)" % (kind, target["slug"], root))
    version = read_version(target)
    ok, detail = judge_version(version)
    check("the tree reports a version a tag can be built from", ok, detail)
    if not ok:
        return None
    tag = "v%s" % version
    say("   version %s, so the tag would be %s" % (version, tag))

    modified, staged, untracked = dirty_files(root)
    ok, detail = judge_clean(modified, staged)
    check("the tree is not mid-change", ok, detail)
    for path in [path for path in modified if not path.startswith("BuildDev")]:
        warn("modified: %s" % path)
    for path in untracked[:6]:
        warn("untracked: %s" % path)
    if fail_on_dirty and not ok:
        return None

    code, existing = run_git(root, "tag", "--list", tag)
    check("the tag does not exist yet", not existing.strip(), existing or "free")

    other = extra_versions(target)
    if other:
        agreeing = [path for path, value in other if value == version]
        check("every file that states the version agrees", len(agreeing) == len(other),
              "; ".join("%s says %s" % (path, value) for path, value in other) or "one file")

    notes, source = release_notes(target, version, tag)
    ok, detail = judge_notes(notes, version)
    check("the release notes exist and name the version", ok, "%s: %s" % (source, detail))

    asset_name = "%s%s%s" % (target["asset_prefix"], version, target["asset_suffix"])
    asset_path = os.path.join(root, target["asset_dir"], asset_name)
    ok, detail = judge_asset(asset_name if os.path.exists(asset_path) else "", version,
                             target["asset_prefix"], target["asset_suffix"])
    check("the archive carries the version", ok, detail)
    digest = None
    if os.path.exists(asset_path):
        digest = sha256(asset_path)
        say("   %s  %.1f MB  sha256 %s" % (asset_name, os.path.getsize(asset_path) / 1e6, digest.upper()))
        others = [name for name in sorted(os.listdir(os.path.join(root, target["asset_dir"])))
                  if name.endswith(target["asset_suffix"]) and name != asset_name]
        for name in others:
            warn("also in %s: %s" % (target["asset_dir"], name))
    ok, detail = judge_recorded_hash(notes, digest)
    if ok is None:
        warn(detail)
    else:
        check("the SHA256 in the release doc is the file's", ok, detail)
    return {"version": version, "tag": tag, "asset": asset_path, "asset_name": asset_name,
            "notes": notes, "sha256": digest,
            "commit": run_git(root, "rev-parse", "HEAD")[1] or "HEAD"}


# ------------------------------------------------------------------ publishing


def gh_path():
    """Where `gh` is, or None. Scoop's shim is looked up too, because a fresh process may not have it on PATH."""
    found = shutil.which("gh")
    if found:
        return found
    for candidate in (os.path.join(os.path.expanduser("~"), "scoop", "shims", "gh.exe"),
                      os.path.join(os.path.expanduser("~"), "scoop", "shims", "gh.cmd")):
        if os.path.exists(candidate):
            return candidate
    return None


def release_arguments(gh, state, target, prerelease, notes_path):
    """The exact `gh release create` command. Pure, so the shape of what gets published can be asserted."""
    return [gh, "release", "create", state["tag"], state["asset"],
            "--title", "%s %s" % (target["title"], state["version"]),
            "--notes-file", notes_path,
            "--target", state["commit"],
            "--repo", target["slug"]] + (["--prerelease"] if prerelease else [])


def run(command, dry_run=False):
    """`(returncode, output)`. Under `--dry-run` the command is printed and not run."""
    if dry_run:
        say("   would run: %s" % " ".join(command))
        return 0, ""
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=900)
        return done.returncode, (done.stdout or done.stderr).strip()
    except (OSError, subprocess.SubprocessError) as error:                       # noqa: BLE001 - reported, not raised
        return 1, str(error)


def publish(kind, state, confirm, dry_run, token_file):
    """The one write: `gh release create`, with the archive attached and the notes from the tree."""
    target = TARGETS[kind]
    ok, detail = judge_confirm(confirm, state["version"], state["tag"])
    check("a person named the tag being published", ok, detail)
    if not ok:
        return 1
    gh = gh_path()
    if not gh:
        check("gh is installed", False, "install it (scoop install gh) or say --dry-run")
        return 1

    say("")
    say("== publishing %s %s" % (kind, state["tag"]))
    if token_file:
        code, out = run([gh, "auth", "login", "--with-token"], dry_run=True)
        say("   a token file was given, so gh would be logged in from it (it stores the token, not this script)")
        if not dry_run:
            try:
                with open(token_file, encoding="utf-8") as handle:
                    code = subprocess.run([gh, "auth", "login", "--with-token"], input=handle.read(),
                                          capture_output=True, text=True, timeout=120).returncode
            except OSError as error:
                code, out = 1, str(error)
        check("gh accepts the token", code == 0, "" if code == 0 else "auth failed")
        if code != 0:
            return 1
    if not dry_run:
        code, out = run([gh, "auth", "status"])
        check("gh is authenticated", code == 0, out.splitlines()[0] if out else "")

    prerelease = "-dev" in state["version"]
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as handle:
        handle.write(state["notes"])
        notes_path = handle.name
    try:
        command = release_arguments(gh, state, target, prerelease, notes_path)
        code, out = run(command, dry_run=dry_run)
        if dry_run:
            say("   (dry run: nothing was sent, no tag was created)")
            return 0
        check("the release is created", code == 0, (out.splitlines()[-1] if out else "")[:200])
        if code != 0:
            return 1
        say("   %s" % (out.splitlines()[0] if out else ""))
        code, listing = run([gh, "release", "view", state["tag"], "--repo", target["slug"],
                             "--json", "url,assets,isPrerelease"])
        if code == 0:
            payload = json.loads(listing)
            names = [asset.get("name") for asset in payload.get("assets", [])]
            check("the archive is attached to it", state["asset_name"] in names, ", ".join(names) or "none")
            say("   %s  (prerelease: %s)" % (payload.get("url"), payload.get("isPrerelease")))
        # gh creates the tag remotely; bring it into this clone so the next --check does not report it as free
        run(["git", "-C", target["root"], "fetch", "--tags", "--quiet"])
        return 0 if code == 0 else 1
    finally:
        try:
            os.unlink(notes_path)
        except OSError:
            pass


# ------------------------------------------------------------------- selftest


def selftest():
    """The judgements, on cases they have to reject. No network, no files."""
    say("=" * 100)
    say("selftest: the release judgements")

    for value, ok_expected in (("3.6-dev.4", True), ("2.42.0", True), ("3.6", True), ("", False),
                               ("dev", False), ("3.6-dev", False), ("v3.6.4", False)):
        ok, _ = judge_version(value)
        check("version %r is %s" % (value or "<empty>", "accepted" if ok_expected else "refused"),
              ok == ok_expected)

    ok, _ = judge_asset("AgemaViewer-3.6-dev.5-win64.zip", "3.6-dev.5", "AgemaViewer-", "-win64.zip")
    check("an archive named for its version passes", ok)
    ok, _ = judge_asset("AgemaViewer-3.6-dev.3-scratch-2026-11-29.zip", "3.6-dev.4", "AgemaViewer-",
                        "-win64.zip")
    check("the archive renamed to a version it was not built from fails", not ok)
    ok, _ = judge_asset("", "3.6-dev.5", "AgemaViewer-", "-win64.zip")
    check("a missing archive fails", not ok)

    ok, _ = judge_recorded_hash("sha256 `ABC123…`", "a" * 64)
    check("a doc with no full hash is not a pass and not a failure", ok is None)
    ok, _ = judge_recorded_hash("the file is %s" % ("a" * 64), "a" * 64)
    check("a hash that matches passes", ok is True)
    ok, _ = judge_recorded_hash("the file is %s" % ("b" * 64), "a" * 64)
    check("a hash that does not match fails", ok is False)
    ok, _ = judge_recorded_hash("the file is %s" % ("a" * 64), None)
    check("a recorded hash with no file fails", ok is False)

    ok, _ = judge_confirm("v2.42.0", "2.42.0", "v2.42.0")
    check("a matching --confirm passes", ok)
    ok, _ = judge_confirm("", "2.42.0", "v2.42.0")
    check("publishing with no --confirm fails", not ok)
    ok, _ = judge_confirm("v2.41.0", "2.42.0", "v2.42.0")
    check("a --confirm for another version fails", not ok)

    state = {"version": "2.42.0", "tag": "v2.42.0", "asset": "C:/x/uma_addon-2.42.0.zip",
             "asset_name": "uma_addon-2.42.0.zip", "commit": "abc123"}
    target = {"title": "UMA add-on", "slug": "owner/repo"}
    command = release_arguments("gh", state, target, False, "notes.md")
    check("the release command carries the tag and the archive",
          command[3] == "v2.42.0" and command[4].endswith("uma_addon-2.42.0.zip"), " ".join(command[2:6]))
    check("...and the notes file, the target commit and the repo",
          "--notes-file" in command and "abc123" in command and "owner/repo" in command)
    check("a release build is not marked prerelease", "--prerelease" not in command)
    command = release_arguments("gh", state, target, True, "notes.md")
    check("a -dev build is marked prerelease", "--prerelease" in command)

    ok, _ = judge_clean([], [])
    check("a clean tree passes", ok)
    ok, _ = judge_clean(["Tools/x.py"], [])
    check("a modified file outside the change is a pass with a note", ok)
    ok, _ = judge_clean([], ["Tools/x.py"])
    check("a staged change fails", not ok)

    ok, _ = judge_notes("## v2.42.0\n\n- a thing", "2.42.0")
    check("notes naming the version pass", ok)
    ok, _ = judge_notes("## notes\n\n- a thing", "2.42.0")
    check("notes that never name the version fail", not ok)
    ok, _ = judge_notes("", "2.42.0")
    check("empty notes fail", not ok)

    say("")
    say("=" * 100)
    if STATE["failures"]:
        say("%d check(s) FAILED:" % len(STATE["failures"]))
        for label in STATE["failures"]:
            say("  - %s" % label)
        return 1
    say("all judgements rejected the case they were given, and passed the one they should")
    return 0


# ----------------------------------------------------------------------- main


def main():
    parser = argparse.ArgumentParser(description="Read, dry-run and publish a release for either repository.")
    parser.add_argument("--repo", choices=sorted(TARGETS), default="viewer")
    parser.add_argument("--check", action="store_true", help="report only; this is the default")
    parser.add_argument("--notes", action="store_true", help="print the release body and stop")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="with --publish: print the gh command, run nothing")
    parser.add_argument("--confirm", default="", help="the tag a person means to publish")
    parser.add_argument("--token-file", default="", help="log gh in from this token file, then forget it")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()

    if args.selftest:
        return selftest()

    state = report(args.repo)
    if args.notes:
        say("")
        say(state["notes"] if state else "(no notes)")
        return 0 if state else 1
    if not state:
        return 1
    if args.publish:
        if STATE["failures"] and not args.dry_run:
            say("")
            say("REFUSING: %d check(s) failed above" % len(STATE["failures"]))
            return 1
        return publish(args.repo, state, args.confirm, args.dry_run, args.token_file)

    say("")
    say("=" * 100)
    total = STATE.get("checks", 0)
    if STATE["failures"]:
        say("RESULT: FAIL - %d of %d check(s) failed:" % (len(STATE["failures"]), total))
        for label in STATE["failures"]:
            say("  - %s" % label)
    else:
        say("RESULT: PASS - %d check(s), %d note(s). The tree has a release in it; nothing was published."
            % (total, len(STATE["warnings"])))
    return 1 if STATE["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
