# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Inspect / diff PMX files without Blender or Unity.

  uv run pmx_inspect.py summary   <file.pmx> [more.pmx ...]
  uv run pmx_inspect.py bones     <file.pmx>
  uv run pmx_inspect.py tails     <file.pmx> [--named] [--pairs]
  uv run pmx_inspect.py orient    <file.pmx> [--against old.pmx] [--named Hip,Head]
  uv run pmx_inspect.py weights   <file.pmx> [--material M_Eye]
  uv run pmx_inspect.py morphs    <file.pmx> [--grep Eye_2]
  uv run pmx_inspect.py names     <file.pmx> [--require Name1,Name2]  # vmd byte limit + duplicates
  uv run pmx_inspect.py integrity <file.pmx>                          # declared index sizes vs counts
  uv run pmx_inspect.py check     <file.pmx>        # the uma_addon eye contract + eye skinning
  uv run pmx_inspect.py eyes      <file.pmx>        # are the two eyes vertex-symmetric?
  uv run pmx_inspect.py diff      <a.pmx> <b.pmx>

`check` verifies what the Blender uma_addon relies on once "Refine Structure" runs: the four eye-range morphs are
present in a spelling the exporter can write, and the eyeball is skinned to Eye_L / Eye_R. `eyes` answers whether
the model could ever have shown the add-on's pre-2.35.20 eye defect: the mirror step paired one eye's vertices
with the other's by exact position, so a vertex with no twin kept the *source* eye's motion. `check`, `integrity`,
`names`, `tails` and `eyes` exit 1 when a check fails; the other subcommands exit 0.
"""

from __future__ import annotations

import argparse
import math
import re
import sys

# asset names are japanese, and a windows console is not utf-8 by default
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

from collections import Counter
from dataclasses import dataclass, field

# The morph names the addon's "Refine Structure" operator resolves by exact name.
# See uma_addon/.../operators/AddonOperators.py -> RefineBoneStructure.fix_eye_shapekeys.
ADDON_EYE_RANGE_MORPHS = [
    "Eye_20_R(XRange)[M_Face]",
    "Eye_20_L(XRange)[M_Face]",
    "Eye_21_R(YRange)[M_Face]",
    "Eye_21_L(YRange)[M_Face]",
]

# The same four morphs in every spelling Config.PmxMorphNameMode can write. The stock addon resolves only
# "tagged"; the fork's naming resolver matches the other two by meaning, so all three are valid exports.
EYE_RANGE_SPELLINGS = {
    "tagged": ("Eye_20_R(XRange)[M_Face]", "Eye_20_L(XRange)[M_Face]",
               "Eye_21_R(YRange)[M_Face]", "Eye_21_L(YRange)[M_Face]"),
    "short": ("Eye_20_R", "Eye_20_L", "Eye_21_R", "Eye_21_L"),
    "unified": ("Eye_XRange_R", "Eye_XRange_L", "Eye_YRange_R", "Eye_YRange_L"),
}


class Reader:
    def __init__(self, data: bytes) -> None:
        self.d = data
        self.p = 0

    def bytes(self, n: int) -> bytes:
        b = self.d[self.p:self.p + n]
        if len(b) != n:
            raise EOFError(f"wanted {n} bytes at {self.p}, got {len(b)}")
        self.p += n
        return b

    def u8(self) -> int:
        v = self.d[self.p]
        self.p += 1
        return v

    def i8(self) -> int:
        v = self.d[self.p]
        self.p += 1
        return v - 256 if v > 127 else v

    def i32(self) -> int:
        v = int.from_bytes(self.bytes(4), "little", signed=True)
        return v

    def u32(self) -> int:
        return int.from_bytes(self.bytes(4), "little", signed=False)

    def u16(self) -> int:
        return int.from_bytes(self.bytes(2), "little", signed=False)

    def f32(self) -> float:
        import struct
        return struct.unpack("<f", self.bytes(4))[0]

    def vec(self, n: int) -> list[float]:
        return [self.f32() for _ in range(n)]

    def index(self, size: int, signed: bool = True) -> int:
        if size == 1:
            return self.i8() if signed else self.u8()
        if size == 2:
            return int.from_bytes(self.bytes(2), "little", signed=signed)
        if size == 4:
            return self.i32() if signed else self.u32()
        raise ValueError(f"bad index size {size}")


@dataclass
class Bone:
    index: int
    name: str
    name_en: str
    pos: list[float]
    parent: int
    flags: int
    tail_bone: int | None = None
    tail_pos: list[float] | None = None
    inherit_parent: int | None = None
    inherit_weight: float | None = None
    ik: dict | None = None


@dataclass
class Material:
    index: int
    name: str
    name_en: str
    face_count: int
    texture: int
    sphere_texture: int | None = None
    sphere_mode: int = 0
    toon_texture: int | None = None
    shared_toon: int | None = None
    comment: str = ""


@dataclass
class Vertex:
    pos: list[float]
    weight_type: int
    bones: list[int]
    weights: list[float]
    #: the texture coordinates, which the reader used to skip - `uv` is the pmx's own pair and `extra_uvs` the spare
    #: sets (each a Vector4, of which the exporter's outline normals use x, y and the z in the fourth) along with the
    #: first spare set's leading pair. Kept because what a mask says under a material is a per-texel question: the
    #: corner of a mesh samples a fine lace pattern at almost nothing
    uv: tuple = (0.0, 0.0)
    extra_uvs: list = field(default_factory=list)

    def texcoords(self, channel=0):
        """The 2-component texcoord `channel`: 0 is the pmx's own UV, 1.. are the spare sets (docs/PMX_EXTENSIONS.md)."""
        if channel <= 0:
            return tuple(self.uv[:2])
        if channel - 1 < len(self.extra_uvs):
            return tuple(self.extra_uvs[channel - 1][:2])
        return (0.0, 0.0)


@dataclass
class Model:
    version: float
    encoding: str
    extra_uv: int
    sizes: dict
    name: str
    name_en: str
    vertices: list[Vertex] = field(default_factory=list)
    surfaces: list[int] = field(default_factory=list)
    textures: list[str] = field(default_factory=list)
    materials: list[Material] = field(default_factory=list)
    bones: list[Bone] = field(default_factory=list)
    morph_names: list[str] = field(default_factory=list)
    morph_cats: list[int] = field(default_factory=list)
    #: the morph bodies: `name`, `cat` (panel), `type` and `items` - vertex morphs hold (index, (x, y, z))
    morph_data: list[dict] = field(default_factory=list)
    end_offset: int = 0
    file_size: int = 0
    #: (section, byte offset) as the reader enters each section - after a failed parse, the last entry names
    #: the section that was misread
    trace: list = field(default_factory=list)


#: section trace of the most recent read - when the parse raised, there is no Model and this is all there is
LAST_TRACE: list = []


def read_model(path: str) -> Model:
    with open(path, "rb") as fh:
        data = fh.read()
    r = Reader(data)
    if r.bytes(4) != b"PMX ":
        raise ValueError(f"not a PMX file: {path}")
    version = r.f32()
    gcount = r.u8()
    g = [r.u8() for _ in range(gcount)]
    encoding = "utf-16-le" if g[0] == 0 else "utf-8"
    sizes = {"vertex": g[2], "texture": g[3], "material": g[4],
             "bone": g[5], "morph": g[6], "rigidbody": g[7]}

    def text() -> str:
        return r.bytes(r.i32()).decode(encoding, errors="replace")

    model = Model(version=version, encoding=encoding, extra_uv=g[1], sizes=sizes,
                  name=text(), name_en=text())

    def note(label: str) -> None:
        global LAST_TRACE
        model.trace.append((label, r.p))
        LAST_TRACE = model.trace          # survives a failed parse, when there is no model to return

    note("name")
    text(); text()  # comments
    note("comments")

    note("vertices")
    for _ in range(r.i32()):
        pos = r.vec(3)
        r.vec(3)
        uv = r.vec(2)
        # each extra uv is one Vector4, so g[1] extra sets cost 4 * g[1] floats
        extra_uvs = [r.vec(4) for _ in range(g[1])]
        wt = r.u8()
        bones: list[int] = []
        weights: list[float] = []
        if wt == 0:
            bones = [r.index(sizes["bone"])]; weights = [1.0]
        elif wt == 1:
            b0 = r.index(sizes["bone"]); b1 = r.index(sizes["bone"]); w0 = r.f32()
            bones = [b0, b1]; weights = [w0, 1.0 - w0]
        elif wt == 2:
            bones = [r.index(sizes["bone"]) for _ in range(4)]
            weights = [r.f32() for _ in range(4)]
        elif wt == 3:
            b0 = r.index(sizes["bone"]); b1 = r.index(sizes["bone"]); w0 = r.f32()
            bones = [b0, b1]; weights = [w0, 1.0 - w0]
            r.vec(3); r.vec(3); r.vec(3)
        elif wt == 4:
            bones = [r.index(sizes["bone"]) for _ in range(4)]
            weights = [r.f32() for _ in range(4)]
        else:
            raise ValueError(f"unknown weight type {wt}")
        r.f32()
        model.vertices.append(Vertex(pos, wt, bones, weights, tuple(uv), extra_uvs))

    note("surfaces")
    for _ in range(r.i32()):
        model.surfaces.append(r.index(sizes["vertex"], signed=False))

    note("textures")
    for _ in range(r.i32()):
        model.textures.append(text())

    note("materials")
    for i in range(r.i32()):
        name = text(); name_en = text()
        r.vec(4); r.vec(3); r.f32(); r.vec(3)
        r.u8(); r.vec(4); r.f32()
        tex = r.index(sizes["texture"])
        sphere = r.index(sizes["texture"]); sphere_mode = r.u8()
        # the toon field is a flag byte: 1 means a shared toon (a plain byte index), 0 means a texture index
        shared_toon = r.u8()
        if shared_toon == 1:
            shared_toon_index = r.u8()
            toon = None
        else:
            shared_toon_index = None
            toon = r.index(sizes["texture"])
        comment = text()
        model.materials.append(Material(i, name, name_en, r.i32(), tex,
                                        sphere_texture=sphere, sphere_mode=sphere_mode,
                                        toon_texture=toon, shared_toon=shared_toon_index,
                                        comment=comment))

    note("bones")
    for i in range(r.i32()):
        b = Bone(i, text(), text(), r.vec(3), r.index(sizes["bone"]), 0)
        r.i32()  # transform level
        b.flags = r.u16()
        if b.flags & 0x0001:
            b.tail_bone = r.index(sizes["bone"])
        else:
            b.tail_pos = r.vec(3)
        # 0x0080 is local attribution, 0x0100 rotates with the parent, 0x0200 translates with it; all three
        # carry the inherit pair, so reading only the latter two desyncs by eight bytes per such bone
        if b.flags & (0x0080 | 0x0100 | 0x0200):
            b.inherit_parent = r.index(sizes["bone"]); b.inherit_weight = r.f32()
        if b.flags & 0x0400:
            r.vec(3)
        if b.flags & 0x0800:
            r.vec(3); r.vec(3)
        if b.flags & 0x2000:
            r.i32()
        if b.flags & 0x0020:
            ik = {"target": r.index(sizes["bone"]), "loop": r.i32(), "limit_angle": r.f32(), "links": []}
            for _ in range(r.i32()):
                link = {"bone": r.index(sizes["bone"])}
                if r.u8() == 1:
                    r.vec(3); r.vec(3)
                ik["links"].append(link)
            b.ik = ik
        model.bones.append(b)

    note("morphs")
    for _ in range(r.i32()):
        morph_name = text()
        model.morph_names.append(morph_name)
        text()
        morph_cat = r.u8()
        model.morph_cats.append(morph_cat)
        mtype = r.u8()
        off = r.i32()
        items = []
        if mtype == 0:
            for _ in range(off):
                items.append((r.index(sizes["morph"]), r.f32()))
        elif mtype == 1:
            for _ in range(off):
                items.append((r.index(sizes["vertex"]), tuple(r.vec(3))))
        elif mtype == 2:
            for _ in range(off):
                items.append((r.index(sizes["bone"]), tuple(r.vec(3)), tuple(r.vec(4))))
        elif mtype in (3, 4, 5, 6, 7):
            # UV, then the four extra UV sets: a vertex index and one Vector4 each
            for _ in range(off):
                items.append((r.index(sizes["vertex"]), tuple(r.vec(4))))
        elif mtype == 8:
            # material morph: index, an offset flag, then 28 floats - diffuse (4), specular (3) and its
            # coefficient, ambient (3), edge colour (4), edge size, and the texture, sphere and toon tints (4 each)
            for _ in range(off):
                index = r.index(sizes["material"])
                multiply = r.u8()
                items.append((index, multiply, tuple(r.vec(28))))
        elif mtype == 9:
            # flip morph: a morph index and a weight, the same shape as a group morph
            for _ in range(off):
                items.append((r.index(sizes["morph"]), r.f32()))
        elif mtype == 10:
            # impulse morph: a bone index, a local flag and a velocity
            for _ in range(off):
                items.append((r.index(sizes["bone"]), r.i32(), r.f32()))
        else:
            raise ValueError(f"unknown morph type {mtype}")
        model.morph_data.append({"name": morph_name, "cat": morph_cat, "type": mtype, "items": items})

    # display frames, then rigid bodies and joints. The exporter always writes at least one frame, so a reader
    # that stops after the morphs leaves those bytes unread - which is what the integrity cursor check catches.
    note("frames")
    for _ in range(r.i32()):
        text(); text()
        r.u8()                          # isSpecial
        for _ in range(r.i32()):
            is_morph = r.u8()
            r.index(sizes["morph"] if is_morph else sizes["bone"])

    note("rigidbodies")
    for _ in range(r.i32()):
        text(); text()
        r.index(sizes["bone"])          # the bone the body is attached to
        r.u8()                          # group
        r.u16()                         # collision mask
        r.u8()                          # shape
        r.vec(3); r.vec(3); r.vec(3)    # size, position, rotation
        r.f32(); r.f32(); r.f32(); r.f32(); r.f32(); r.u8()   # mass, damping, restitution, friction, mode

    note("joints")
    for _ in range(r.i32()):
        text(); text()
        r.u8()                          # dof type
        r.index(sizes["rigidbody"]); r.index(sizes["rigidbody"])
        r.vec(3); r.vec(3)
        r.vec(3); r.vec(3); r.vec(3); r.vec(3)
        r.vec(3); r.vec(3)

    model.end_offset = r.p
    model.file_size = len(data)
    return model


def material_vertices(model: Model, needle: str) -> list[int] | None:
    cursor = 0
    for m in model.materials:
        idx = model.surfaces[cursor:cursor + m.face_count]
        cursor += m.face_count
        if needle in m.name:
            return sorted(set(idx))
    return None


def cmd_summary(paths: list[str], args) -> int:
    for path in paths:
        m = read_model(path)
        print(f"== {path}")
        print(f"   PMX {m.version} encoding={m.encoding} extraUV={m.extra_uv} sizes={m.sizes}")
        print(f"   name={m.name!r}/{m.name_en!r}")
        print(f"   verts={len(m.vertices)} indices={len(m.surfaces)} textures={len(m.textures)} "
              f"materials={len(m.materials)} bones={len(m.bones)} morphs={len(m.morph_names)}")
        print(f"   morph categories: {dict(Counter(m.morph_cats))}")

    if getattr(args, "materials", False):
        for path in paths:
            m = read_model(path)
            print(f"== {path}")
            for material in m.materials:
                texture = m.textures[material.texture] if 0 <= material.texture < len(m.textures) else None
                sphere = (m.textures[material.sphere_texture]
                          if material.sphere_texture is not None and 0 <= material.sphere_texture < len(m.textures)
                          else None)
                toon = (m.textures[material.toon_texture]
                        if material.toon_texture is not None and 0 <= material.toon_texture < len(m.textures)
                        else None)
                print(f"   [{material.index:2}] {material.name!r}")
                print(f"        texture={texture} sphere={sphere} (mode {material.sphere_mode}) toon={toon}")
                if material.comment:
                    print(f"        comment={material.comment}")
    return 0


def cmd_bones(paths: list[str], args) -> int:
    m = read_model(paths[0])
    for b in m.bones:
        parent = m.bones[b.parent].name if 0 <= b.parent < len(m.bones) else str(b.parent)
        tail = (m.bones[b.tail_bone].name if (b.flags & 1 and b.tail_bone is not None
                                              and 0 <= b.tail_bone < len(m.bones)) else b.tail_bone)
        print(f"[{b.index:3}] {b.name!r:26} en={b.name_en!r:26} parent={parent!r:20} "
              f"pos=({b.pos[0]:.4f},{b.pos[1]:.4f},{b.pos[2]:.4f}) flags={b.flags:#06x} tail={tail}")
    return 0


def cmd_weights(paths: list[str], args) -> int:
    m = read_model(paths[0])
    cursor = 0
    for mat in m.materials:
        if args.material and args.material not in mat.name:
            cursor += mat.face_count
            continue
        vids = sorted(set(m.surfaces[cursor:cursor + mat.face_count]))
        cursor += mat.face_count
        totals: dict[str, float] = {}
        wtypes = Counter()
        for vi in vids:
            v = m.vertices[vi]
            wtypes[v.weight_type] += 1
            for bi, w in zip(v.bones, v.weights):
                if w <= 1e-4:
                    continue
                name = m.bones[bi].name if 0 <= bi < len(m.bones) else f"<{bi} OOR>"
                totals[name] = totals.get(name, 0.0) + w
        print(f"\n== material[{mat.index}] {mat.name!r} verts={len(vids)} tris={mat.face_count // 3} "
              f"weight_types={dict(wtypes)}")
        for name, w in sorted(totals.items(), key=lambda kv: -kv[1]):
            print(f"   {name!r:34} weight={w:10.1f}")
    return 0


def cmd_morphs(paths: list[str], args) -> int:
    for path in paths:
        m = read_model(path)
        names = [n for n in m.morph_names if not args.grep or args.grep.lower() in n.lower()]
        print(f"== {path}: {len(m.morph_names)} morphs, {len(names)} matching")
        for n in names:
            print(f"   {n}")
    return 0


def cmd_diff(paths: list[str], args) -> int:
    a, b = read_model(paths[0]), read_model(paths[1])
    print(f"A = {paths[0]}\nB = {paths[1]}")
    map_a = {x.name: x for x in a.bones}
    map_b = {x.name: x for x in b.bones}
    print(f"bones         : A={len(a.bones)} B={len(b.bones)} onlyA={sorted(set(map_a) - set(map_b))[:10]} "
          f"onlyB={sorted(set(map_b) - set(map_a))[:10]}")
    pos_diff, par_diff = [], []
    for name in sorted(set(map_a) & set(map_b)):
        x, y = map_a[name], map_b[name]
        if math.dist(x.pos, y.pos) > 1e-4:
            pos_diff.append(name)
        px = a.bones[x.parent].name if 0 <= x.parent < len(a.bones) else str(x.parent)
        py = b.bones[y.parent].name if 0 <= y.parent < len(b.bones) else str(y.parent)
        if px != py:
            par_diff.append((name, px, py))
    print(f"bone pos diff : {len(pos_diff)} {pos_diff[:10]}")
    print(f"bone parent   : {len(par_diff)} {par_diff[:10]}")
    print(f"vertices      : A={len(a.vertices)} B={len(b.vertices)}")
    if len(a.vertices) == len(b.vertices):
        moved = sum(1 for va, vb in zip(a.vertices, b.vertices) if math.dist(va.pos, vb.pos) > 1e-4)
        print(f"vertex pos diff > 1e-4: {moved}")
        different_weights = 0
        for va, vb in zip(a.vertices, b.vertices):
            wa = {a.bones[i].name: round(w, 4) for i, w in zip(va.bones, va.weights) if w > 1e-4}
            wb = {b.bones[i].name: round(w, 4) for i, w in zip(vb.bones, vb.weights) if w > 1e-4}
            if wa != wb:
                different_weights += 1
        print(f"weight map diff       : {different_weights}")
    print(f"materials     : A={len(a.materials)} B={len(b.materials)}")
    print(f"morphs        : A={len(a.morph_names)} B={len(b.morph_names)}")
    only_a = [n for n in a.morph_names if n not in set(b.morph_names)]
    only_b = [n for n in b.morph_names if n not in set(a.morph_names)]
    print(f"  morph names only in A ({len(only_a)}): {only_a[:6]}")
    print(f"  morph names only in B ({len(only_b)}): {only_b[:6]}")
    return 0


def cmd_check(paths: list[str], args) -> int:
    ok = True
    for path in paths:
        m = read_model(path)
        print(f"== {path}")
        names = set(m.morph_names)

        # the four eye-range morphs have to be resolvable in a spelling the exporter writes; which spelling
        # decides which addon can use them, so a missing one of the three is not a failure of the model
        complete = [scheme for scheme, wanted in EYE_RANGE_SPELLINGS.items()
                    if all(n in names for n in wanted)]
        if complete:
            print(f"   eye-range morphs present as: {', '.join(complete)}")
            if "tagged" not in complete:
                print("      the stock uma_addon resolves only the tagged spelling; this one needs the "
                      "fork's naming resolver (MorphNaming.cs / the addon's utils/naming.py)")
        else:
            ok = False
            print("   !! none of the four eye-range morphs is complete in any spelling:")
            for scheme, wanted in EYE_RANGE_SPELLINGS.items():
                found = [n for n in wanted if n in names]
                print(f"      {scheme:8} {len(found)}/4 present"
                      + (f", missing {[n for n in wanted if n not in names]}" if found else ""))

        vids = material_vertices(m, "_eye")
        if vids is None:
            print("   !! no eye material found")
            ok = False
            continue
        totals: dict[str, float] = {}
        for vi in vids:
            for bi, w in zip(m.vertices[vi].bones, m.vertices[vi].weights):
                if w > 1e-4:
                    totals[m.bones[bi].name] = totals.get(m.bones[bi].name, 0.0) + w
        eye_bound = {k: v for k, v in totals.items() if k in ("Eye_L", "Eye_R")}
        print(f"   eye material ({len(vids)} verts) skinned to: {dict(sorted(totals.items(), key=lambda kv: -kv[1])[:5])}")
        if len(eye_bound) != 2:
            print("   !! eyeball is not bound to both Eye_L and Eye_R")
            ok = False
        else:
            print(f"   eyeball -> Eye_L/Eye_R ok ({eye_bound})")
    return 0 if ok else 1


def cmd_integrity(paths: list[str], args) -> int:
    """Audit the declared index sizes against the counts and every index against the file.

    Checked in order, because the first failure makes the rest meaningless: the parse consumes the file byte for
    byte, each declared size can address its count (vertex indices are unsigned, the rest signed), and every index
    lies inside its range, -1 counting as pmx's "none" where the format allows it.
    """
    ok = True
    for path in paths:
        with open(path, "rb") as fh:
            head = fh.read(4)
        if head != b"PMX ":
            print(f"== {path}\n   !! not a pmx file")
            ok = False
            continue
        m = read_model(path)
        print(f"== {path}")
        print(f"   {len(m.vertices)} vertices, {len(m.surfaces)} surface indices, {len(m.textures)} textures, "
              f"{len(m.materials)} materials, {len(m.bones)} bones, {len(m.morph_names)} morphs")
        print(f"   declared index sizes: " + ", ".join(f"{k}={v}" for k, v in m.sizes.items()))

        # 1. did the parse consume the file exactly?
        if m.end_offset == m.file_size:
            print(f"   [ok] the parse consumed all {m.file_size} bytes")
        else:
            print(f"   [FAIL] the parse stopped at {m.end_offset} of {m.file_size} bytes "
                  f"({m.file_size - m.end_offset:+d}) - the declared sizes do not match what was written")
            ok = False

        # 2. can each declared size address its count?
        limits = {"vertex": len(m.vertices), "texture": len(m.textures), "material": len(m.materials),
                  "bone": len(m.bones), "morph": len(m.morph_names)}
        for kind, count in limits.items():
            size = m.sizes.get(kind)
            if size not in (1, 2, 4):
                print(f"   [FAIL] {kind} index size {size} is not 1, 2 or 4")
                ok = False
                continue
            if kind == "vertex":
                capacity = 256 ** size          # a pmx vertex index is unsigned
            else:
                capacity = 128 * 256 ** (size - 1)      # the rest are signed
            if count > capacity:
                print(f"   [FAIL] {kind}: {count} entries need more than {capacity} "
                      f"that a {size} byte index can address")
                ok = False
            else:
                print(f"   [ok] {kind}: {count} entries fit a {size} byte index (capacity {capacity})")

        # 3. every index in range
        problems = 0
        high = max(m.surfaces) if m.surfaces else -1
        if m.surfaces and high >= len(m.vertices):
            print(f"   [FAIL] a surface index is {high}, past the last vertex ({len(m.vertices) - 1})")
            problems += 1
        elif m.surfaces:
            print(f"   [ok] surface indices run 0..{high} inside {len(m.vertices)} vertices")

        total_faces = sum(mat.face_count for mat in m.materials)
        if total_faces != len(m.surfaces):
            print(f"   [FAIL] the materials' face counts sum to {total_faces}, "
                  f"but the file holds {len(m.surfaces)} indices")
            problems += 1
        else:
            cursor = 0
            bad = None
            for mat in m.materials:
                if mat.face_count % 3:
                    bad = f"material {mat.index} ({mat.name}) has {mat.face_count} indices, not a multiple of 3"
                    break
                cursor += mat.face_count
            if bad:
                print(f"   [FAIL] {bad}")
                problems += 1
            else:
                print(f"   [ok] the materials' face counts sum to the surface list exactly, all multiples of 3")

        for mat in m.materials:
            for label, value, count in (("texture", mat.texture, len(m.textures)),
                                        ("sphere", mat.sphere_texture, len(m.textures)),
                                        ("toon", mat.toon_texture, len(m.textures))):
                if value is None:
                    continue
                if value == -1:
                    continue
                if not 0 <= value < count:
                    print(f"   [FAIL] material {mat.index} ({mat.name}) {label} index {value} "
                          f"is outside 0..{count - 1}")
                    problems += 1
        for bone in m.bones:
            # -1 is pmx's "no bone" and an exported uma model's root bone uses it, so -1 is in range for the
            # fields that allow it; an ik target may not be -1.
            if not -1 <= bone.parent < len(m.bones):
                print(f"   [FAIL] bone {bone.index} ({bone.name}) parent {bone.parent} "
                      f"is outside -1..{len(m.bones) - 1}")
                problems += 1
            if bone.tail_bone is not None and not -1 <= bone.tail_bone < len(m.bones):
                print(f"   [FAIL] bone {bone.index} ({bone.name}) tail {bone.tail_bone} out of range")
                problems += 1
            if bone.ik:
                if not 0 <= bone.ik["target"] < len(m.bones):
                    print(f"   [FAIL] bone {bone.index} ({bone.name}) ik target out of range")
                    problems += 1
                for link in bone.ik["links"]:
                    if not 0 <= link["bone"] < len(m.bones):
                        print(f"   [FAIL] bone {bone.index} ({bone.name}) ik link out of range")
                        problems += 1
        weighted = 0
        for index, vertex in enumerate(m.vertices):
            for bone in vertex.bones:
                weighted += 1
                if not 0 <= bone < len(m.bones):
                    print(f"   [FAIL] vertex {index} is skinned to bone {bone}, "
                          f"outside 0..{len(m.bones) - 1}")
                    problems += 1
                    break
        if not problems:
            print(f"   [ok] every texture, bone and skinning index is inside its range "
                  f"({weighted} bone references over {len(m.vertices)} vertices)")
        else:
            ok = False
    return 0 if ok else 1


def cmd_names(paths: list[str], args) -> int:
    """Validate morph names: they must be unique and fit a vmd's 15 byte shift-jis name field."""
    ok = True
    required = [n for n in (args.require or "").split(",") if n]
    for path in paths:
        m = read_model(path)
        names = m.morph_names
        lengths = {n: len(n.encode("shift_jis", errors="replace")) for n in names}
        over = {n: length for n, length in lengths.items() if length > 15}
        dupes = [n for n, c in Counter(names).items() if c > 1]

        tagged = sum(1 for n in names if "(" in n and "[" in n)
        if tagged == len(names) and names:
            scheme = "tagged (BlenderCompatible)"
        elif all(re.match(r"^(Eye|Brow|Ear|Mouth)_", n) for n in names) and names:
            scheme = "unified"
        else:
            scheme = "short/other"

        print(f"== {path}")
        print(f"   morphs={len(names)} distinct={len(set(names))} "
              f"maxBytes={max(lengths.values()) if lengths else 0} scheme={scheme}")
        if over:
            ok = False
            print(f"   !! {len(over)} morph name(s) do not fit a vmd name field (>15 bytes shift-jis):")
            for n, length in sorted(over.items(), key=lambda kv: -kv[1])[:10]:
                print(f"        {length:3}B  {n}")
        if dupes:
            ok = False
            print(f"   !! duplicate morph names (Blender would rename them .001 and break vmd import): {dupes[:10]}")
        if required:
            missing = [n for n in required if n not in set(names)]
            if missing:
                ok = False
                print(f"   !! required morph name(s) missing: {missing}")
            else:
                print(f"   required names present: {required}")
        if not over and not dupes:
            print("   all names are unique and within the vmd limit")
    return 0 if ok else 1


def cmd_tails(paths: list[str], args) -> int:
    """Where every bone points, and whether that follows the segment leading into it.

    A pmx tail is a child index or an offset, and head -> tail is the direction Blender draws; the uma rig has no
    tails, so the exporter derives them. Exits 1 when a --pairs left/right pair is not mirrored - a hair strand may
    leave the incoming segment, the head bone may not.
    """
    exit_code = 0
    for path in paths:
        m = read_model(path)
        bones = m.bones
        by_index = {b.index: b for b in bones}
        children: dict[int, list[Bone]] = {}
        for b in bones:
            children.setdefault(b.parent, []).append(b)
        print(f"== {path}")

        def head(bone: Bone) -> list[float]:
            return bone.pos

        def tail(bone: Bone) -> list[float] | None:
            if bone.tail_bone is not None and 0 <= bone.tail_bone < len(bones):
                return bones[bone.tail_bone].pos
            if bone.tail_pos is not None:
                return [bone.pos[i] + bone.tail_pos[i] for i in range(3)]
            return None

        def subtract(a, b):
            return [a[i] - b[i] for i in range(3)]

        def length(v):
            return math.sqrt(sum(c * c for c in v))

        def angle(a, b):
            la, lb = length(a), length(b)
            if la < 1e-9 or lb < 1e-9:
                return 0.0
            cosine = max(-1.0, min(1.0, sum(a[i] * b[i] for i in range(3)) / (la * lb)))
            return math.degrees(math.acos(cosine))

        if args.named:
            print("   bone                 head -> tail direction (length)")
            for name in args.named.split(","):
                bone = next((b for b in bones if b.name == name), None)
                if bone is None:
                    print(f"   {name:<20} (not in this model)")
                    continue
                end = tail(bone)
                if end is None:
                    print(f"   {name:<20} no tail")
                    continue
                delta = subtract(end, bone.pos)
                print(f"   {name:<20} ({delta[0]:+.4f}, {delta[1]:+.4f}, {delta[2]:+.4f})  len={length(delta):.4f}")

        deviations = []
        leaf_deviations = []
        for bone in bones:
            if bone.parent < 0 or bone.parent >= len(bones):
                continue
            end = tail(bone)
            if end is None:
                continue
            incoming = subtract(bone.pos, bones[bone.parent].pos)
            if length(incoming) < 1e-5:
                continue
            deviation = angle(subtract(end, bone.pos), incoming)
            deviations.append((deviation, bone.name, len(children.get(bone.index, []))))
            if not children.get(bone.index):
                leaf_deviations.append(deviation)
        off_chain = [row for row in deviations if row[0] > 5.0]
        deviations.sort(reverse=True)
        print(f"   bones: {len(bones)}, checked {len(deviations)}, off the segment leading into them "
              f"(>5 deg): {len(off_chain)}")
        for deviation, name, kids in deviations[:args.worst]:
            print(f"      {name:<28} {deviation:6.2f} deg   children={kids}")
        if leaf_deviations:
            print(f"   leaf bones: {len(leaf_deviations)}, worst deviation "
                  f"{max(leaf_deviations):.2f} deg, mean {sum(leaf_deviations) / len(leaf_deviations):.2f} deg")

        pairs = args.pairs.split(",") if args.pairs else []
        if pairs:
            print("   left/right mirror check (left against the right one mirrored across x):")
            for stem in pairs:
                left = next((b for b in bones if b.name == f"{stem}_L"), None)
                right = next((b for b in bones if b.name == f"{stem}_R"), None)
                if left is None or right is None or tail(left) is None or tail(right) is None:
                    continue
                dl = subtract(tail(left), left.pos)
                dr = subtract(tail(right), right.pos)
                deviation = angle(dl, [-dr[0], dr[1], dr[2]])
                flag = "" if deviation <= args.mirror_tolerance else "   <- not mirrored"
                if deviation > args.mirror_tolerance:
                    exit_code = 1
                print(f"      {stem + '_L/R':<20} {deviation:6.2f} deg apart{flag}")
    return exit_code


def cmd_orient(paths: list[str], args) -> int:
    """How the file's bone tails are oriented, and what changed against another export.

    A pmx stores no bone axis, so head -> tail is the orientation. Reports the distribution of tails against the
    incoming segment, child index against offset, and the named bones; --against compares an older export matched by
    bone name, so it survives reindexing. MMD's own rigs are the reference (98 models: 41% within 5 deg of the
    incoming segment, 11% past 90, 54% child index) - a hair strand is meant to leave its root wide, so compare the
    named joints as well as the total.
    """

    def load(path):
        model = read_model(path)
        bones = model.bones
        by_index = {bone.index: bone for bone in bones}
        children: dict[int, list[Bone]] = {}
        for bone in bones:
            children.setdefault(bone.parent, []).append(bone)
        return model, bones, by_index, children

    def subtract(a, b):
        return [a[i] - b[i] for i in range(3)]

    def length(vector):
        return math.sqrt(sum(component * component for component in vector))

    def angle(a, b):
        la, lb = length(a), length(b)
        if la < 1e-9 or lb < 1e-9:
            return None
        cosine = max(-1.0, min(1.0, sum(a[i] * b[i] for i in range(3)) / (la * lb)))
        return math.degrees(math.acos(cosine))

    def tails_of(bones, by_index):
        """name -> (tail vector from the head, kind, child name or None)"""
        out = {}
        for bone in bones:
            if bone.tail_bone is not None and 0 <= bone.tail_bone < len(bones):
                child = bones[bone.tail_bone]
                out[bone.name] = (subtract(child.pos, bone.pos), "child", child.name)
            elif bone.tail_pos is not None:
                out[bone.name] = (list(bone.tail_pos), "offset", None)
        return out

    def incoming(bones, by_index, bone):
        current = bone
        while current is not None and current.parent in by_index:
            parent = by_index[current.parent]
            delta = subtract(current.pos, parent.pos)
            if length(delta) > 1e-5:
                return delta
            current = parent
        return None

    model, bones, by_index, children = load(paths[0])
    tail_rows = tails_of(bones, by_index)
    print(f"== {paths[0]}   ({len(bones)} bones)")

    buckets = {"<=5": 0, "5..15": 0, "15..30": 0, "30..60": 0, "60..90": 0, ">90": 0}
    kinds = {"child": 0, "offset": 0}
    deviations = []
    for bone in bones:
        entry = tail_rows.get(bone.name)
        if entry is None:
            continue
        kinds[entry[1]] += 1
        chain = incoming(bones, by_index, bone)
        if chain is None:
            continue
        value = angle(entry[0], chain)
        if value is None:
            continue
        if value <= 5:
            buckets["<=5"] += 1
        elif value <= 15:
            buckets["5..15"] += 1
        elif value <= 30:
            buckets["15..30"] += 1
        elif value <= 60:
            buckets["30..60"] += 1
        elif value <= 90:
            buckets["60..90"] += 1
        else:
            buckets[">90"] += 1
        deviations.append((value, bone.name, len(children.get(bone.index, []))))

    measured = sum(buckets.values()) or 1
    print("   tail against the segment arriving at the bone:")
    for key, count in buckets.items():
        print(f"      {key:<7} {count:>5}  ({100.0 * count / measured:>3.0f}%)")
    print(f"   tails stored: {kinds['child']} child index, {kinds['offset']} offset")
    print(f"   MMD reference: 41% <=5 deg, 11% >90 deg, 54% child index")

    names = [name for name in args.named.split(",") if name]
    print("   named bones:")
    for name in names:
        bone = next((candidate for candidate in bones if candidate.name == name), None)
        if bone is None:
            print(f"      {name:<16} (not in this model)")
            continue
        entry = tail_rows.get(name)
        if entry is None:
            print(f"      {name:<16} no tail")
            continue
        vector, kind, target = entry
        chain = incoming(bones, by_index, bone)
        off = angle(vector, chain) if chain else None
        up = angle(vector, [0.0, 1.0, 0.0])
        print(f"      {name:<16} {kind:<6} {('-> ' + target) if target else '':<26} "
              f"len {length(vector):6.3f}  off-chain {('-' if off is None else f'{off:.1f}'):>5}  "
              f"from up {up:.1f}")

    deviations.sort(reverse=True)
    print(f"   worst {args.worst} away from the incoming segment:")
    for value, name, kids in deviations[:args.worst]:
        print(f"      {name:<28} {value:6.1f} deg   children={kids}")

    if not args.against:
        return 0

    other, other_bones, other_by_index, _ = load(args.against)
    other_tails = tails_of(other_bones, other_by_index)
    print(f"\n== changed against {args.against}")
    missing = [name for name in tail_rows if name not in other_tails]
    added = [name for name in other_tails if name not in tail_rows]
    moved = []
    for name, (vector, kind, target) in tail_rows.items():
        if name not in other_tails:
            continue
        old_vector, old_kind, old_target = other_tails[name]
        turn = angle(vector, old_vector)
        if turn is None:
            continue
        old_length, new_length = length(old_vector), length(vector)
        scale = (new_length / old_length) if old_length > 1e-9 else float("inf")
        if turn > args.tolerance or abs(scale - 1.0) > 0.01 or kind != old_kind:
            moved.append((turn, name, old_kind, old_target, old_vector, kind, target, vector, scale))
    moved.sort(reverse=True)
    print(f"   {len(moved)} of {len(tail_rows)} tails changed  "
          f"({len(missing)} bones gone, {len(added)} new)")
    for turn, name, old_kind, old_target, old_vector, kind, target, vector, scale in moved[:args.worst * 3]:
        was = f"{old_kind}{' -> ' + old_target if old_target else ''}"
        now = f"{kind}{' -> ' + target if target else ''}"
        print(f"      {name:<28} {turn:6.1f} deg  {was:<34} => {now:<34} len x{scale:.2f}")
    if len(moved) > args.worst * 3:
        print(f"      ... {len(moved) - args.worst * 3} more")
    return 0


def eye_symmetry(model: "Model", tolerance: float, weight: float):
    """`(counts, points, unpaired_distances)` - the eye vertices and how far their twins are.

    Kept separate from the printing so the numbers can be checked against a model that has been
    mutated in memory, without writing a file.
    """
    bone_index = {b.name: b.index for b in model.bones}
    points: list[tuple[float, float, float]] = []
    counts = {}
    for side in ("Eye_L", "Eye_R"):
        index = bone_index.get(side)
        if index is None:
            counts[side] = 0
            continue
        verts = [v for v in model.vertices
                 if any(b == index and w >= weight for b, w in zip(v.bones, v.weights))]
        counts[side] = len(verts)
        points.extend((v.pos[0], v.pos[1], v.pos[2]) for v in verts)
    unpaired = []
    for pos in points:
        target = (-pos[0], pos[1], pos[2])
        best = min((math.dist(target, other) for other in points), default=0.0)
        if best > tolerance:
            unpaired.append(best)
    return counts, points, sorted(unpaired)


def cmd_eyes(paths: list[str], args) -> int:
    """Whether the two eyes are vertex-symmetric - what the add-on's mirror step depends on.

    `Refine Structure` builds each eye control by pairing one eye's vertices with the other eye's, and the
    pairing it used until 2.35.20 wanted an *exact* mirrored twin: a vertex without one kept the source
    eye's motion, so a model that is not exactly symmetric put a few vertices of the wrong eye into each
    mirrored key and rotating one eye bone dragged part of the other.

    Models exported by this viewer measure every vertex paired to 0.000000 m, so they cannot show it -
    which is why the defect was not reproducible on them. Anything less is a model that could, and the
    exit code says so.
    """
    tolerance = args.tolerance / 1000.0          # mm on the command line
    worst_exit = 0
    for path in paths:
        m = read_model(path)
        print(f"== {path}")
        counts, points, unpaired = eye_symmetry(m, tolerance, args.weight)
        for side, count in counts.items():
            if count:
                print(f"   {side}: {count} vertices skinned to it")
            else:
                print(f"   {side}: nothing (this model has no eye controls to build)")
        if not points:
            worst_exit = 1
            continue
        paired = len(points) - len(unpaired)
        print(f"   {paired}/{len(points)} vertices have an exact mirror twin within {args.tolerance:g} mm"
              + (f"; the other {len(unpaired)} are up to {unpaired[-1]*1000:.2f} mm off" if unpaired else
                 "; worst distance 0.0000 mm"))
        if unpaired:
            print("   verdict: NOT symmetric - a build <= 2.35.19 mirrored this eye with vertices left on the")
            print("            wrong side; 2.35.20 pairs every vertex instead. A fresh export from this viewer")
            print("            is symmetric, which is why the defect can seem to come and go.")
            worst_exit = 1
        else:
            print("   verdict: exactly symmetric - this model cannot show the pre-2.35.20 eye defect")
    return worst_exit


def cmd_bounds(paths: list[str], args) -> int:
    """Where each material's geometry ended up, as a world-space box.

    A merged or retargeted part still exports without an error, so the box its vertices occupy is the only thing
    that shows it headlessly. Print a bone from the same file (`bones`) to compare against.
    """
    for path in paths:
        m = read_model(path)
        print(f"== {path}")
        cursor = 0
        for mat in m.materials:
            vids = sorted(set(m.surfaces[cursor:cursor + mat.face_count]))
            cursor += mat.face_count
            if args.material and args.material not in mat.name:
                continue
            if not vids:
                continue
            xs = [m.vertices[vi].pos[0] for vi in vids]
            ys = [m.vertices[vi].pos[1] for vi in vids]
            zs = [m.vertices[vi].pos[2] for vi in vids]
            lo = (min(xs), min(ys), min(zs))
            hi = (max(xs), max(ys), max(zs))
            size = tuple(h - l for l, h in zip(lo, hi))
            centre = tuple((l + h) / 2 for l, h in zip(lo, hi))
            print(f"   {mat.name!r:34} verts={len(vids):6}  centre=({centre[0]:7.2f},{centre[1]:7.2f},{centre[2]:7.2f}) "
                  f"size=({size[0]:6.2f},{size[1]:6.2f},{size[2]:6.2f})  "
                  f"y {lo[1]:7.2f}..{hi[1]:7.2f}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("summary", "bones", "weights", "morphs", "check", "bounds"):
        p = sub.add_parser(name)
        p.add_argument("paths", nargs="+")
        p.add_argument("--material")
        p.add_argument("--grep")
        if name == "summary":
            p.add_argument("--materials", action="store_true",
                           help="also list every material's texture, sphere map, toon map and comment")
    p = sub.add_parser("names")
    p.add_argument("paths", nargs="+")
    p.add_argument("--require", help="comma separated morph names that must exist")
    p = sub.add_parser("eyes")
    p.add_argument("paths", nargs="+")
    p.add_argument("--tolerance", type=float, default=0.1,
                   help="how close a mirrored pair has to be to count as a twin, in mm (default 0.1)")
    p.add_argument("--weight", type=float, default=0.5,
                   help="how much weight a vertex needs on Eye_L/Eye_R to belong to that eye (default 0.5)")
    p = sub.add_parser("integrity")
    p.add_argument("paths", nargs="+")
    p = sub.add_parser("diff")
    p.add_argument("paths", nargs=2)
    p = sub.add_parser("tails")
    p.add_argument("paths", nargs="+")
    p.add_argument("--named", default="Neck,Head,Shoulder_L,Shoulder_R,ShoulderRoll_L,ShoulderRoll_R,"
                                     "Arm_L,Arm_R,ArmRoll_L,ArmRoll_R,Index_03_L,Index_03_R",
                   help="comma separated bones whose direction is printed")
    p.add_argument("--pairs", default="Shoulder,ShoulderRoll,Arm,ArmRoll,Elbow,Wrist,Thigh,Knee,Index_01,Index_02",
                   help="comma separated bone stems whose left and right direction must mirror each other")
    p.add_argument("--mirror-tolerance", type=float, default=5.0,
                   help="how far a left/right pair may differ, in degrees")
    p.add_argument("--worst", type=int, default=8, help="how many of the worst bone deviations to list")
    p = sub.add_parser("orient")
    p.add_argument("paths", nargs="+", help="the file to report; with --against, only the first is read")
    p.add_argument("--against", help="an older export to compare against, matched by bone name")
    p.add_argument("--named", default="Hip,UpBody_Ctrl,Waist,Spine,Chest,Neck,Head",
                   help="comma separated bones to report one by one")
    p.add_argument("--worst", type=int, default=8, help="how many bones to list per section")
    p.add_argument("--tolerance", type=float, default=1.0,
                   help="how far a tail may turn, in degrees, before --against reports it")
    args = ap.parse_args()
    return {"summary": cmd_summary, "bones": cmd_bones, "weights": cmd_weights,
            "morphs": cmd_morphs, "diff": cmd_diff, "check": cmd_check, "bounds": cmd_bounds,
            "names": cmd_names, "tails": cmd_tails, "integrity": cmd_integrity,
            "eyes": cmd_eyes, "orient": cmd_orient}[args.cmd](args.paths, args)


if __name__ == "__main__":
    sys.exit(main())
