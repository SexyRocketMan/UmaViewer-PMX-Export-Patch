# Releasing, from either repository

Two GitHub repositories ship from this checkout, and a release of each is a tag plus a release object with one
archive attached. `Tools/release.py` is the instrument: it reads what the tree already says, checks it against every
defect that has shipped wrong here before, and then hands the one write to `gh`.

**The release is created only when a person says so.** `--check` and `--notes` never touch the network,
`--publish --dry-run` prints the exact `gh` command, and `--publish` refuses without `--confirm <tag>` matching the
version the tree reports. There is no `--force`: a published release is something people have already downloaded.

## The order

1. **Bump the version** - the only place it is stored, per repository:

   | repository | the version lives in | what reads it |
   |---|---|---|
   | viewer | `ProjectSettings/ProjectSettings.asset` → `bundleVersion` | `Application.version`: `Config.json`, the CLI's `--about`, exported PMX comments, every saved pose |
   | add-on | `blender_manifest.toml` at the repository root (the extension root) | Blender's extension loader, and the panel's own version line |

   `X.Y` for a release, `X.Y-dev.N` for a pre-release. Anything handed to anyone gets its own number.

2. **Build both archives.** The exact commands are recorded in each release document and should be copied from the
   previous one rather than re-invented:

   * viewer: `Unity -batchmode -projectPath . -executeMethod UmaBuildPlayer.BuildWindows -umaBuildOut BuildDev\uma-X.Y.Z -logFile …`
     then the packaging recipe in [`RELEASE_3.6_DEV_4.md`](RELEASE_3.6_DEV_4.md);
   * add-on: stage the extension root (without `docs/`, `.git`, `*.blend1`, `__pycache__`), then
     `blender --command extension build --source-dir <staged> --output-dir <BuildDev>` and `--command extension validate`.
     The add-on's archive is written into **this** repository's `BuildDev/`, beside the viewer's.

3. **Install-test the archive**: extract into an empty folder and run `--about` from it (viewer), or install the zip
   into a clean Blender and run one Fix mini / Outlines / Shading pass (add-on).

4. **Run the gates** and record the counts in the release document, including any that are red.

5. **Write `docs/RELEASE_<version>.md`** in the repository being released: the command, the archive's **SHA256**, the
   gate counts, and what a tester should look at - by name. `--check` reads this file: it must name the version, and
   any 64-character hash in it is compared against the archive on disk, so a doc written before a rebuild fails.

6. **`python Tools/release.py --check`** - for the viewer, and `--repo addon --check` for the add-on. Every failure it
   reports is a defect that has shipped here before:

   | check | what it caught |
   |---|---|
   | the tree reports a version a tag can be built from | a `bundleVersion` that never got bumped |
   | the tree is not mid-change | a release tagged over staged work |
   | the tag does not exist yet | a second release of the same number |
   | every file that states the version agrees | the add-on's two manifests drifting apart |
   | the release notes exist and name the version | a release whose notes are the previous one's |
   | the archive carries the version | `AgemaViewer-3.6-dev.3-scratch-…zip`, built as `3.6-dev.4` |
   | the SHA256 in the release doc is the file's | a doc written before the last rebuild |

7. **Publish**, after the person who owns the release says go:

       python Tools/release.py --publish --dry-run --confirm v3.6-dev.5     # read the command first
       python Tools/release.py --publish --confirm v3.6-dev.5               # then run it

   `gh` does the write: `gh release create <tag> <archive> --notes-file … --target <commit> --repo <slug>`, with
   `--prerelease` for a `-dev` version. The tag is created on GitHub at the commit `--check` recorded, so the release
   names the exact revision it was built from; `git fetch --tags` brings it back into the clone afterwards.

## `gh` and the token

`gh` is installed with `scoop install gh` (user scope, no elevation, no UAC prompt) and authenticated **once**:

    gh auth login                      # interactive, in a terminal - the usual way
    gh auth login --with-token < file  # or a token with `repo` scope, e.g. via --token-file

The token lives in `gh`'s own store, never in this repository and never in a script. `Tools/release.py` prints no
token and writes none. With `gh auth login` the token is kept in the **Windows keyring**: `%APPDATA%\GitHub CLI\hosts.yml`
exists but carries no plaintext token, which is worth checking rather than assuming if this ever moves to a machine
without a keyring.

**Scoop puts its shims on the *user* PATH, which a process started before the install does not see.** A shell that
reports `gh: not recognized` while `~/scoop/shims/gh.exe` exists is that, not a broken install - prepend
`$env:USERPROFILE\scoop\shims` for that session. `Tools/release.py` does not depend on PATH: it looks `gh` up and then
falls back to the scoop shim path itself.

## Where the record is

* the release itself: the GitHub release, its notes taken from `docs/RELEASE_<version>.md`;
* the tree: `docs/STATE.md` (what shipped, and what is still open) updated with each build;
* this document is the procedure; if a step changes, it changes here and in `AGENTS.md`'s *Preparing a release*.
