"""The outline normal set, out of the game's mesh and in front of you.

    python Tools/inspect_outline_normals.py                     # report on the default bundles
    python Tools/inspect_outline_normals.py --check             # the four assertions; exit 1 if any fails
    python Tools/inspect_outline_normals.py --selftest          # prove those assertions can fail (no game needed)
    python Tools/inspect_outline_normals.py --export <dir>      # write one .npz per mesh
    python Tools/inspect_outline_normals.py --render <dir>      # export, then render the comparison panels
    python Tools/inspect_outline_normals.py <bundle> [<bundle>] # any asset bundle with meshes in it

The finding this tool exists for: the character shader's `Outline` pass declares **TANGENT0** where its `Toon` pass
declares `NORMAL0`, and that `tangent` channel is not a tangent basis - it is a second, artist-adjusted **normal set**,
which is what Cygames' account of the pipeline describes and what PMX (no tangent channel) throws away on export. It
was missed for a long time because every probe read `mesh.uvN`: the payload is in a channel nobody looked inside.

The four assertions are what make that claim falsifiable, and each one would fail on a plausible wrong answer:

Three hold per mesh, and the fourth holds per character - which is where the data put it:

  1. **unit** - at least 95% of `tangent.xyz` are length 1 (a direction, not a UV or a scale). Measured: 100% on the
     body and hair, 97.0% on the face - the 46 exceptions are the same vertices that carry the eye patch's extra UVs,
     a separate population rather than a width encoded in the magnitude (correlation with the vertex colour is ~0);
  2. **tracks the normal** - the median angle to the shading normal stays under 60 degrees, so it is a normal set (a
     real tangent basis sits at 90, which assertion 3 states separately). Measured medians: 0.0 body, 15.5 hair,
     32.1 face;
  3. **not a tangent basis** - under a fifth of vertices are near-perpendicular to the normal. Measured: 6.0% body,
     3.3% hair, 8.9% face; a genuine tangent basis is 100%;
  4. **differs somewhere, on the character** - at least one mesh per character diverges by more than 45 degrees
     somewhere, so the set is *adjusted* and not a copy. It is deliberately not per mesh: `M_Cheek` and `M_Mayu`
     carry an identical copy of the shading normals, which is exactly right for parts with no outline to adjust
     (the cheek's material has `_OutlineWidth = 0`).

`--selftest` runs all four against synthetic data whose answers are known: a genuine tangent basis must fail 3, a copy
of the normals must fail 4, and a direction set that is neither must pass all four. That is the check that this
instrument is measuring something rather than agreeing with itself.
"""
import glob
import math
import os
import shutil
import struct
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import uma_game_assets                                                  # noqa: E402

BUNDLES = [
    "3d/chara/body/bdy1030_00/pfb_bdy1030_00",
    "3d/chara/head/chr1030_00/pfb_chr1030_00",
    "3d/chara/body/bdy1001_00/pfb_bdy1001_00",
]
WIDTHS = {0: ("f", 4), 1: ("e", 2), 2: ("B", 1), 3: ("b", 1), 4: ("H", 2), 5: ("h", 2),
          6: ("B", 1), 7: ("b", 1), 8: ("H", 2), 9: ("h", 2), 10: ("I", 4), 11: ("i", 4)}
#: angle bounds the assertions are phrased in, in degrees
UNIT_TOLERANCE = 1e-3
MEDIAN_AGREEMENT = 60.0          # a normal set stays within this of the shading normal; a tangent basis is 90
PERPENDICULAR_MAX = 20.0         # a tangent basis would be ~100% perpendicular
UNIT_FRACTION_MIN = 0.95         # the face keeps 3% of its vertices scaled differently (the eye patch)
DIVERGENT_MIN = 5.0              # and an adjusted set diverges somewhere


def channels(tree):
    """(vertex count, read(index)) over a mesh's declared vertex layout."""
    data = tree["m_VertexData"]
    blob = data["m_DataSize"]
    if isinstance(blob, list):
        blob = bytes(blob)
    count = data["m_VertexCount"]
    present, strides = {}, {}
    for index, channel in enumerate(data.get("m_Channels") or []):
        if channel.get("dimension", 0) <= 0 or channel.get("format", -1) < 0:
            continue
        present[index] = channel
        _, width = WIDTHS[channel["format"]]
        stream = channel.get("stream", 0)
        strides[stream] = max(strides.get(stream, 0), channel["offset"] + width * channel["dimension"])
    starts, cursor = {}, 0
    for stream in sorted(strides):
        starts[stream] = cursor
        cursor = ((cursor + strides[stream] * count + 15) & ~15)   # Unity pads each stream to 16 bytes

    def read(index):
        channel = present.get(index)
        if channel is None:
            return None
        fmt, width = WIDTHS[channel["format"]]
        dimension = channel["dimension"]
        stream = channel.get("stream", 0)
        out = []
        for vertex in range(count):
            base = starts[stream] + vertex * strides[stream] + channel["offset"]
            out.append(struct.unpack_from("<%d%s" % (dimension, fmt), blob, base))
        return out
    return count, read


def triangles_of(tree):
    data = tree["m_VertexData"]
    format_id = tree.get("m_IndexFormat", 0)
    dtype = "<u2" if format_id == 0 else "<u4"
    step = 2 if format_id == 0 else 4
    buffer = tree.get("m_IndexBuffer")
    if isinstance(buffer, list):
        buffer = bytes(buffer)
    if not buffer:
        return []
    count = len(buffer) // step
    indices = list(struct.unpack_from("<%d%s" % (count, "H" if step == 2 else "I"), buffer, 0))
    out = []
    for sub in tree.get("m_SubMeshes") or []:
        first = sub.get("firstByte", 0) // step
        number = sub.get("indexCount", 0)
        chunk = indices[first:first + number]
        if sub.get("topology", 0) != 0 or len(chunk) < 3:
            continue
        usable = len(chunk) - (len(chunk) % 3)
        out.extend(tuple(chunk[i:i + 3]) for i in range(0, usable, 3))
    return out


def unit(vectors):
    """The first three components, normalised - a direction. `w` is dropped, because a 4-component channel divided
    by a length that includes `w` is not a unit vector, and the outline set's `w` is 1.0 on every vertex anyway."""
    out = []
    for vector in vectors:
        length = math.sqrt(sum(component * component for component in vector[:3])) or 1.0
        out.append(tuple(component / length for component in vector[:3]))
    return out


def angles(shading, outline):
    """Per-vertex angle in degrees between the two sets, and the length of each outline vector."""
    result, lengths = [], []
    for normal, tangent in zip(shading, outline):
        lengths.append(math.sqrt(sum(component * component for component in tangent[:3])))
        unit_normal = math.sqrt(sum(component * component for component in normal)) or 1.0
        a = [component / unit_normal for component in normal]
        b = [component / (lengths[-1] or 1.0) for component in tangent[:3]]
        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
        result.append(math.degrees(math.acos(dot)))
    return result, lengths


def measure(shading, outline, w):
    """The four numbers the assertions read, from two equal-length lists."""
    angle, lengths = angles(shading, outline)
    ordered = sorted(angle)
    return {
        "vertices": len(angle),
        "unit_fraction": sum(1 for length in lengths if abs(length - 1.0) <= UNIT_TOLERANCE) / len(lengths),
        "length_range": (min(lengths), max(lengths)),
        "median": ordered[len(ordered) // 2],
        "perpendicular": 100.0 * sum(1 for value in angle if abs(value - 90.0) < 11.0) / len(angle),
        "divergent": 100.0 * sum(1 for value in angle if value > 45.0) / len(angle),
        "flipped": 100.0 * sum(1 for value in angle if value > 90.0) / len(angle),
        "mean": sum(angle) / len(angle),
        "max": ordered[-1],
        "w": sorted({round(value, 3) for value in w})[:4] if w else None,
    }


def assertions(stats):
    return [
        ("the vectors are directions, not UVs or a scale", stats["unit_fraction"] >= UNIT_FRACTION_MIN,
         "%.1f%% unit length (range %.2f..%.2f)" % (100.0 * stats["unit_fraction"],
                                                    stats["length_range"][0], stats["length_range"][1])),
        ("it tracks the shading normal (a normal set, not a UV)",
         stats["median"] <= MEDIAN_AGREEMENT, "median angle %.1f deg" % stats["median"]),
        ("it is not a tangent basis", stats["perpendicular"] <= PERPENDICULAR_MAX,
         "%.1f%% of vertices are near-perpendicular" % stats["perpendicular"]),
    ]


def corpus_assertion(found):
    """The fourth claim is about a character, not a mesh: something in it must be adjusted."""
    worst = max((stats["divergent"] for _, stats in found), default=0.0)
    return ("something in this character is adjusted, not copied",
            worst >= DIVERGENT_MIN,
            "the most-divergent mesh is %.1f%% beyond 45 deg (cheek and eyebrows are copies, which is right)" % worst)


def report(name, count, read):
    normals, tangents = read(1), read(2)
    if normals is None or tangents is None:
        print("  %-18s no normal and tangent pair" % name)
        return None
    w = [tangent[3] for tangent in tangents] if len(tangents[0]) > 3 else []
    stats = measure(unit(normals), tangents, w)
    print("  %-18s %5d verts | median %5.1f deg, mean %5.1f, max %5.1f | >45deg %4.1f%%, "
          "perpendicular %4.1f%%, flipped %4.1f%% | unit %4.1f%% (%.2f..%.2f), w %s"
          % (name, stats["vertices"], stats["median"], stats["mean"], stats["max"], stats["divergent"],
             stats["perpendicular"], stats["flipped"], 100.0 * stats["unit_fraction"],
             stats["length_range"][0], stats["length_range"][1], stats["w"]))
    return stats


def export(name, count, read, triangles, directory):
    """Write what a renderer needs: both sets, positions, UV0, triangles, and the angle."""
    import numpy as np
    ids = np.array(triangles, dtype=np.int64) if triangles else np.zeros((0, 3), dtype=np.int64)
    positions = np.array(read(0), dtype=np.float64)
    if len(ids):
        ids = ids[ids.max(axis=1) < len(positions)]
    uv = read(4)
    shading = np.array(unit(read(1)), dtype=np.float64)
    outline = np.array(unit(read(2)), dtype=np.float64)
    angle = np.degrees(np.arccos(np.clip((shading * outline).sum(axis=1), -1.0, 1.0)))
    path = os.path.join(directory, "%s.npz" % name)
    np.savez(path, positions=positions, shading=shading, outline=outline,
             uv=np.array(uv, dtype=np.float64) if uv else np.zeros((len(positions), 2)),
             triangles=ids, angle=angle)
    return path


def find_blender():
    """`BLENDER` wins; otherwise the newest Blender under Program Files."""
    explicit = os.environ.get("BLENDER")
    if explicit and os.path.exists(explicit):
        return explicit
    root = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Blender Foundation")
    candidates = sorted(glob.glob(os.path.join(root, "Blender *", "blender.exe")), reverse=True)
    return candidates[0] if candidates else None


def scan(bundles, directory=None, render=False):
    """Measure every mesh in every bundle; optionally export and render."""
    everything, problems = [], []
    for bundle in bundles:
        print("%s" % bundle)
        try:
            env = uma_game_assets.load(bundle)
        except SystemExit as error:
            print("  skipped: %s" % error)
            problems.append((bundle, str(error)))
            continue
        for obj in env.objects:
            if obj.type.name != 'Mesh':
                continue
            tree = obj.read_typetree()
            count, read = channels(tree)
            name = "%s_%s" % (os.path.basename(bundle), tree.get("m_Name"))
            stats = report(tree.get("m_Name"), count, read)
            if stats is None:
                continue
            everything.append((bundle, name, stats))
            if directory:
                export(name, count, read, triangles_of(tree), directory)
    if directory and render and everything:
        blender = find_blender()
        if blender is None:
            print("\nno Blender found: set BLENDER, or run")
            print("  blender --background --factory-startup --python Tools/render_outline_normals.py -- %s"
                  % directory)
        else:
            script = os.path.join(HERE, "render_outline_normals.py")
            print("\nrendering with %s" % blender)
            subprocess.run([blender, "--background", "--factory-startup", "--python", script, "--", directory],
                           check=False)
    return everything, problems


def selftest():
    """Prove the four assertions can fail, on data whose answer is known."""
    import random
    random.seed(7)
    normals = []
    for _ in range(400):
        x, y, z = (random.uniform(-1, 1) for _ in range(3))
        normals.append(unit([(x, y, z)])[0])

    def tilted(degrees):
        """The normal rotated by `degrees` about a random axis - an adjusted normal set."""
        out = []
        for normal in normals:
            helper = (0.0, 1.0, 0.0) if abs(normal[1]) < 0.9 else (1.0, 0.0, 0.0)
            side = unit([(normal[1] * helper[2] - normal[2] * helper[1],
                          normal[2] * helper[0] - normal[0] * helper[2],
                          normal[0] * helper[1] - normal[1] * helper[0])])[0]
            radians = math.radians(degrees * random.uniform(0.0, 1.0))
            out.append(tuple(normal[i] * math.cos(radians) + side[i] * math.sin(radians) for i in range(3)))
        return out

    def tangent_basis():
        """Perpendicular to the normal - what a real tangent channel looks like."""
        out = []
        for normal in normals:
            helper = (0.0, 1.0, 0.0) if abs(normal[1]) < 0.9 else (1.0, 0.0, 0.0)
            out.append(unit([(normal[1] * helper[2] - normal[2] * helper[1],
                              normal[2] * helper[0] - normal[0] * helper[2],
                              normal[0] * helper[1] - normal[1] * helper[0])])[0])
        return out

    # Every assertion gets an expectation in every case, so "it went green" cannot stand in for "it was checked".
    # The adjusted set spreads its tilts widely, because that is what the real data does (the body has 18% beyond
    # 60 degrees); a narrow spread would leave assertion 4 untested.
    cases = [
        ("a copy of the shading normals", normals,
         {"directions, not UVs": True, "tracks the shading normal": True,
          "not a tangent basis": True, "something in this character is adjusted": False}),
        ("a genuine tangent basis", tangent_basis(),
         {"directions, not UVs": True, "tracks the shading normal": False,
          "not a tangent basis": False, "something in this character is adjusted": True}),
        ("an adjusted normal set", tilted(100.0),
         {"directions, not UVs": True, "tracks the shading normal": True,
          "not a tangent basis": True, "something in this character is adjusted": True}),
    ]
    failed = 0
    for label, outline, expectations in cases:
        stats = measure(normals, [tuple(vector) + (1.0,) for vector in outline], [1.0] * len(outline))
        results = assertions(stats) + [corpus_assertion([(label, stats)])]
        print("SELFTEST %-28s median %5.1f deg, perpendicular %5.1f%%, >45deg %5.1f%%"
              % (label, stats["median"], stats["perpendicular"], stats["divergent"]))
        for title, passed, detail in results:
            print("         %-58s %s   %s" % (title, "PASS" if passed else "FAIL", detail))
            wanted = next((value for key, value in expectations.items() if key in title), None)
            if wanted is None:
                failed += 1
                print("         NO EXPECTATION recorded for %r in %s" % (title, label))
            elif passed != wanted:
                failed += 1
                print("         EXPECTED %s for %s, got %s"
                      % ("PASS" if wanted else "FAIL", label, "PASS" if passed else "FAIL"))
    print()
    print("SELFTEST %s" % ("PASS - the two wrong answers go red, the right one goes green"
                           if failed == 0 else "FAIL - %d expectation(s) not met" % failed))
    return 0 if failed == 0 else 1


def main():
    argv = sys.argv[1:]
    if "--selftest" in argv:
        return selftest()
    directory = None
    render = False
    check = "--check" in argv
    bundles = []
    index = 0
    while index < len(argv):
        argument = argv[index]
        if argument == "--export" and index + 1 < len(argv):
            directory = os.path.abspath(argv[index + 1])
            index += 2
            continue
        if argument == "--render" and index + 1 < len(argv):
            directory = os.path.abspath(argv[index + 1])
            render = True
            index += 2
            continue
        if not argument.startswith("--"):
            bundles.append(argument)
        index += 1
    if directory:
        os.makedirs(directory, exist_ok=True)

    started = "nothing to inspect"
    try:
        found, problems = scan(bundles or BUNDLES, directory, render)
        started = "%d mesh(es) across %d bundle(s)" % (len(found), len(bundles or BUNDLES))
        print("\n%s, %d bundle(s) could not be read" % (started, len(problems)))
        if not check:
            return 0 if found else 1
        failures = []
        for bundle, name, stats in found:
            for title, passed, detail in assertions(stats):
                if not passed:
                    failures.append((name, title, detail))
        groups = {}
        for bundle, name, stats in found:
            groups.setdefault(bundle, []).append((name, stats))
        for bundle, entries in groups.items():
            title, passed, detail = corpus_assertion(entries)
            if not passed:
                failures.append((os.path.basename(bundle), title, detail))
            print("CORPUS %-32s %-58s %s   %s"
                  % (os.path.basename(bundle), title, "PASS" if passed else "FAIL", detail))
        for name, title, detail in failures:
            print("FAIL %-34s %-58s %s" % (name, title, detail))
        if not found:
            return 1
        print("CHECK %s" % ("all four assertions hold" if not failures
                            else "%d assertion(s) failed" % len(failures)))
        return 0 if not failures else 1
    except SystemExit:
        raise
    except Exception as error:                                       # noqa: BLE001 - reported, not raised
        print("failed: %s: %s" % (type(error).__name__, error))
        return 1


if __name__ == "__main__":
    sys.exit(main())







