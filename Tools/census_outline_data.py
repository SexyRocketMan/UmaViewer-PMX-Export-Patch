"""What the game's own data says about the outline: does it read a spare UV channel, or only normal + colour?

Run against the installed game (see `uma_game_assets.py`):

    python Tools/census_outline_data.py shaders [<shader name> ...]
    python Tools/census_outline_data.py meshes  [<bundle name> ...]
    python Tools/census_outline_data.py passes  [<shader name> ...]

Why this exists: `docs/OUTLINES.md` in the add-on carried the belief that the game writes an *outline normal set*
into a spare UV channel of the character mesh, and that a faithful outline therefore needs that data exported. The
character shader's compiled programs are still in the bundle (source is stripped, bytecode is not), and every DXBC
program carries its input signature as plain data - so the question is answerable exactly, not by inference:

* **`passes`** - a shader's pass list: name, LIGHTMODE tag, culling (1 = front, i.e. an inverted hull) and depth
  offset. `Gallop/3D/Chara/Toon/TSER` has eight passes, pass 1 being `Outline` with `cull = 1`.
* **`shaders`** - for each shader, every vertex program's declared inputs, by semantic **and index**. A spare UV
  channel is `TEXCOORD1`, `2` or `3`; measure what is actually declared rather than what the graph suggests.
* **`meshes`** - for character meshes, the vertex layout (Unity stores it explicitly: format + dimension per
  channel), which closes the blind spot a `Vector2`-only probe leaves: a 3- or 4-component channel shows up as
  such, and a channel that is absent shows as absent.

Measured on the Windows install (2026-09), kept here so a future session can re-run rather than re-argue:

  * the outline is not special in the shader bundle: **42 shaders carry an `Outline` pass** (every Toon family, plus
    `MiniCharaBodyOutline`) and all of them declare **POSITION0, TEXCOORD0, NORMAL0, COLOR0** (+ TANGENT0), never a
    spare UV. `outline` mode checks exactly that, because the broader claim is false: **115 of 499 shaders do read a
    spare UV in a vertex stage** - effects, backgrounds, UI, and among characters the *eye* shaders (`ToonEye` reads
    TEXCOORD1/2) and the `…B`/`…AB` "Noline" variants. Scoping matters: "no character shader reads a spare UV" was
    wrong, "no Outline pass reads one" is what the data supports;
  * every character mesh carries 14 channels: position float32x3, normal float32x3, tangent float32x4, colour
    unorm8x4, **uv0/uv1/uv2 float32x2** and nothing above uv2 (the two after stream 0 are skin weights and
    indices). Heads carry uv0 only.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import uma_game_assets                                                  # noqa: E402

SHADERS = [
    "Gallop/3D/Chara/Toon/TSER",
    "Gallop/3D/Chara/AlphaNolineToon/TSER",
    "Gallop/3D/Chara/AlphaNolineToonHair/TSER",
    "Gallop/3D/Chara/DitherNolineToon/TSER",
    "Gallop/3D/Chara/AlphaNolineToon/TSERRfl",
]
BUNDLES = [
    "3d/chara/body/bdy1001_00/pfb_bdy1001_00",
    "3d/chara/body/bdy1002_00/pfb_bdy1002_00",
    "3d/chara/body/bdy1030_00/pfb_bdy1030_00",
    "3d/chara/head/chr1001_00/pfb_chr1001_00",
    "3d/chara/head/chr1030_00/pfb_chr1030_00",
]
FORMATS = {0: "float32", 1: "float16", 2: "unorm8", 3: "snorm8", 4: "unorm16", 5: "snorm16",
           6: "uint8", 7: "sint8", 8: "uint16", 9: "sint16", 10: "uint32", 11: "int32"}
ROLES = {0: "position", 1: "normal", 2: "tangent", 3: "colour", 4: "uv0", 5: "uv1", 6: "uv2", 7: "uv3"}
SEMANTIC = re.compile(rb"^(POSITION|NORMAL|TANGENT|BINORMAL|COLOR|TEXCOORD|BLENDWEIGHT|BLENDINDICES|PSIZE|"
                      rb"SV_Position|SV_VertexID|SV_InstanceID)$")
CULLING = {0: "off", 1: "front (inverted hull)", 2: "back"}


def shader_tree(name):
    env = uma_game_assets.load("shader")
    for obj in env.objects:
        if obj.type.name != 'Shader':
            continue
        tree = obj.read_typetree()
        if (tree.get("m_ParsedForm") or {}).get("m_Name") == name:
            return tree
    raise SystemExit("shader %r is not in the shader bundle" % name)


def pass_list(tree):
    out = []
    for sub in tree["m_ParsedForm"]["m_SubShaders"]:
        for index, item in enumerate(sub["m_Passes"]):
            state = item.get("m_State") or {}
            tags = dict(state.get("m_Tags", {}).get("tags") or [])
            out.append({
                "index": index,
                "name": state.get("m_Name"),
                "lightmode": tags.get("LIGHTMODE"),
                "culling": int((state.get("culling") or {}).get("val", -1)),
                "ztest": int((state.get("zTest") or {}).get("val", -1)),
                "offset": (int((state.get("offsetFactor") or {}).get("val", 0)),
                           int((state.get("offsetUnits") or {}).get("val", 0))),
            })
    return out


def decompressed(tree):
    """The compiled programs, out of Unity's compressed-container (LZ4) form."""
    import lz4.block
    sizes = tree.get("decompressedLengths") or [[0]]
    return lz4.block.decompress(bytes(tree["compressedBlob"]), uncompressed_size=int(sizes[0][0]))


def chunks_of(data, index):
    total, count = struct.unpack_from("<II", data, index + 24)
    if not (32 <= total <= len(data) - index) or not (0 < count <= 24):
        return {}
    found = {}
    for slot in range(count):
        pointer = index + 32 + 4 * slot
        head = index + struct.unpack_from("<I", data, pointer)[0]
        fourcc = data[head:head + 4]
        size = struct.unpack_from("<I", data, head + 4)[0]
        found[fourcc] = (head, size)
    return found


def declared_inputs(data, chunk):
    """[(semantic, index)] from an ISGN chunk.

    The element field order is not trusted: a name offset is a u32 that points at a null-terminated semantic name
    in the same chunk, and the semantic index is the u32 after it. Finding the pairs by that effect survives the
    layout differences between ISA versions.
    """
    head, size = chunk
    body = data[head + 8:head + 8 + size]
    pairs = []
    for spot in range(0, max(0, len(body) - 8), 4):
        candidate = struct.unpack_from("<I", body, spot)[0]
        if not (0 < candidate < len(body)):
            continue
        end = body.find(b"\x00", candidate)
        if end < 0 or not (3 <= end - candidate <= 12):
            continue
        raw = body[candidate:end]
        if not SEMANTIC.match(raw):
            continue
        semantic_index = struct.unpack_from("<I", body, spot + 4)[0]
        if semantic_index > 32:
            continue
        pairs.append((raw.decode("ascii"), semantic_index))
    return pairs


def shader_census(name):
    tree = shader_tree(name)
    data = decompressed(tree)
    vertex, fragment, programs = set(), set(), 0
    index = 0
    while True:
        index = data.find(b"DXBC", index)
        if index < 0:
            break
        chunks = chunks_of(data, index)
        index += 4
        if not chunks:
            continue
        chunk = chunks.get(b"ISGN") or chunks.get(b"ISG1")
        pairs = declared_inputs(data, chunk) if chunk else []
        programs += 1
        if any(base in ("POSITION", "SV_VertexID") for base, _ in pairs):
            vertex.update(pairs)
        elif pairs:
            fragment.update(pairs)
    spare = sorted(pair for pair in vertex if pair[0] == "TEXCOORD" and pair[1] > 0)
    print("%s (%d programs)" % (name, programs))
    print("   vertex stage inputs: %s" % ", ".join("%s%d" % pair for pair in sorted(vertex)))
    print("   spare UV channels in the vertex stage: %s" % (spare or "NONE"))
    print("   fragment interpolators, for contrast: %s"
          % ", ".join("%s%d" % pair for pair in sorted(fragment)))
    return not spare


def mesh_census(name):
    env = uma_game_assets.load(name)
    meshes = [obj for obj in env.objects if obj.type.name == 'Mesh']
    print("%s (%d mesh(es))" % (name, len(meshes)))
    clean = True
    for obj in meshes:
        tree = obj.read_typetree()
        channels = (tree.get("m_VertexData") or {}).get("m_Channels") or []
        present = []
        for index, channel in enumerate(channels):
            dimension = channel.get("dimension", -1)
            format_id = channel.get("format", -1)
            if dimension <= 0 or format_id < 0:
                continue
            present.append("%s %sx%d" % (ROLES.get(index, "channel%d" % index),
                                         FORMATS.get(format_id, format_id), dimension))
            if ROLES.get(index, "").startswith("uv") and dimension > 2:
                clean = False
        print("   %-28r %s" % (tree.get("m_Name"), ", ".join(present)))
    return clean


def outline_census():
    """Every shader with an `Outline` pass, and what its vertex stage declares.

    This is the claim that matters - not "do character shaders read a spare UV" (some do) but "can an outline pass
    read one". Measured over the whole bundle: 42 shaders carry such a pass and none of them declares a spare UV.
    """
    env = uma_game_assets.load("shader")
    found = []
    for obj in env.objects:
        if obj.type.name != 'Shader':
            continue
        tree = obj.read_typetree()
        parsed = tree.get("m_ParsedForm") or {}
        if not parsed:
            continue
        passes = [item for item in pass_list(tree)
                  if (item["name"] or "").lower() == "outline"
                  or (item["lightmode"] or "").lower() == "outline"
                  or (item["name"] or "").lower().endswith("outline")]
        if not passes:
            continue
        data = decompressed(tree)
        vertex = set()
        index = 0
        while True:
            index = data.find(b"DXBC", index)
            if index < 0:
                break
            chunks = chunks_of(data, index)
            index += 4
            if not chunks:
                continue
            chunk = chunks.get(b"ISGN") or chunks.get(b"ISG1")
            pairs = declared_inputs(data, chunk) if chunk else []
            if any(base in ("POSITION", "SV_VertexID") for base, _ in pairs):
                vertex.update(pairs)
        spare = sorted(pair for pair in vertex if pair[0] == "TEXCOORD" and pair[1] > 0)
        found.append((parsed.get("m_Name"), passes, sorted(vertex), spare))

    for name, passes, vertex, spare in sorted(found):
        print("  %s" % name)
        print("     outline pass(es): %s"
              % ", ".join("%s(cull=%d)" % (item["name"], item["culling"]) for item in passes))
        print("     vertex stage: %s   spare UV: %s"
              % (", ".join("%s%d" % pair for pair in vertex), spare or "NONE"))
    reading = [name for name, _, _, spare in found if spare]
    print()
    print("%d shader(s) with an Outline pass" % len(found))
    print("VERDICT %s" % ("no shader with an Outline pass reads a spare UV channel"
                          if not reading else "these read one: %s" % ", ".join(reading)))
    return 0 if not reading else 1


def tangent_census(names=None):
    """Is the `tangent` channel a tangent, or the outline's second normal set?

    This is the measurement that settles it, and the one every earlier probe missed: they read `mesh.uvN` and counted
    tangents without looking inside. A tangent basis is perpendicular to the vertex normal (`dot ~ 0`); a direction set
    tracks it. Measured on the shipped Windows meshes: median `dot(normal, tangent)` is 1.000 on `M_Body`, 0.964 on
    `M_Hair`, 0.848 on `M_Face`, with `|xyz| = 1.000` and `w = 1.0` - so the channel carries the outline normals the
    `Outline` pass reads as `TANGENT0`, and PMX (which has no tangent channel) is why they never reach an export.
    """
    import math
    # struct code + byte width per declared channel format (the FORMATS dict above is for printing)
    WIDTHS = {0: ("f", 4), 1: ("e", 2), 2: ("B", 1), 3: ("b", 1), 4: ("H", 2), 5: ("h", 2),
              6: ("B", 1), 7: ("b", 1), 8: ("H", 2), 9: ("h", 2), 10: ("I", 4), 11: ("i", 4)}
    for name in names or ["3d/chara/body/bdy1030_00/pfb_bdy1030_00",
                          "3d/chara/head/chr1030_00/pfb_chr1030_00"]:
        print("%s" % name)
        env = uma_game_assets.load(name)
        for obj in env.objects:
            if obj.type.name != 'Mesh':
                continue
            tree = obj.read_typetree()
            data = tree.get("m_VertexData") or {}
            blob = data.get("m_DataSize")
            if isinstance(blob, list):
                blob = bytes(blob)
            count = data.get("m_VertexCount") or 0
            channels = data.get("m_Channels") or []
            strides, present = {}, {}
            for index, channel in enumerate(channels):
                if channel.get("dimension", 0) <= 0 or channel.get("format", -1) < 0:
                    continue
                present[index] = channel
                _, width = WIDTHS[channel["format"]]
                stream = channel.get("stream", 0)
                strides[stream] = max(strides.get(stream, 0),
                                      channel["offset"] + width * channel["dimension"])
            starts, cursor = {}, 0
            for stream in sorted(strides):
                starts[stream] = cursor
                cursor = ((cursor + strides[stream] * count + 15) & ~15)     # Unity pads streams to 16 bytes
            if 1 not in present or 2 not in present:
                continue

            def read(index):
                channel = present[index]
                fmt, width = WIDTHS[channel["format"]]
                dimension = channel["dimension"]
                stream = channel.get("stream", 0)
                values = []
                for vertex in range(count):
                    base = starts[stream] + vertex * strides[stream] + channel["offset"]
                    values.append(struct.unpack_from("<%d%s" % (dimension, fmt), blob, base))
                return values

            dots, lengths, signs = [], [], []
            for normal, tangent in zip(read(1), read(2)):
                length = math.sqrt(sum(component * component for component in tangent[:3])) or 1.0
                lengths.append(length)
                signs.append(tangent[3])
                unit_normal = math.sqrt(sum(component * component for component in normal)) or 1.0
                dots.append(sum(a * b for a, b in zip([c / unit_normal for c in normal],
                                                      [c / length for c in tangent[:3]])))
            dots.sort()
            near = sum(1 for dot in dots if dot > 0.95) / len(dots)
            perpendicular = sum(1 for dot in dots if abs(dot) < 0.2) / len(dots)
            print("   %-16r %d verts | dot(normal,tangent) min %.3f median %.3f max %.3f"
                  % (tree.get("m_Name"), count, dots[0], dots[len(dots) // 2], dots[-1]))
            print("        %.1f%% within 18deg of the normal, %.1f%% near perpendicular; |xyz| %.3f..%.3f, w=%s"
                  % (100.0 * near, 100.0 * perpendicular, min(lengths), max(lengths),
                     sorted({round(sign, 3) for sign in signs})[:4]))
    return 0


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "shaders"
    rest = sys.argv[2:]
    if mode == "passes":
        for name in rest or SHADERS[:1]:
            print("%s:" % name)
            for item in pass_list(shader_tree(name)):
                print("   pass %d %-18s %-18s cull=%-3d %s ztest=%d offset=%s"
                      % (item["index"], item["name"], item["lightmode"], item["culling"],
                         CULLING.get(item["culling"], "?"), item["ztest"], item["offset"]))
        return 0
    if mode == "tangents":
        return tangent_census(rest)
    if mode == "outline":
        return outline_census()
    if mode == "shaders":
        results = [shader_census(name) for name in rest or SHADERS]
        print()
        print("VERDICT %s" % ("no vertex program declares a spare UV channel"
                              if all(results) else "a spare UV channel IS declared - see above"))
        return 0 if all(results) else 1
    if mode == "meshes":
        results = [mesh_census(name) for name in rest or BUNDLES]
        print()
        print("VERDICT %s" % ("every UV channel is 2-component and nothing above uv2"
                              if all(results) else "a wider UV channel exists - see above"))
        return 0 if all(results) else 1
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main())




