"""Every fact the manifest can state about a prop, and nothing that needs looking at it.

Writes `derived.json` for a labelling pass: the family, the variant stem, and - the useful one - which
characters' cut-ins reference the prop.

Why `usedBy` is worth deriving rather than guessing: a prop's own name carries no character. The number in
`pfb_chr_prop1079_00` is a prop-model number (815 distinct prefixes over 1 377 props, spread 1001-7024), and
the relation graph has no ownership edge. What it does have is usage: the prop is referenced by
`cutt/cutin/skill/crd101001_001`, and a card id is the character id plus a two-digit variant, so card 101001 is
character 1010. Measured on the shipped manifest: 499 props are used by exactly one character, 21 by two,
2 by three, 975 by none (generic props - bottles, books, furniture).

    python Tools/prop_derived.py                       # writes derived.json beside the manifest
    python Tools/prop_derived.py --out D:/x/derived.json

Standard library only.
"""

import argparse
import collections
import json
import os
import re
import sqlite3
import sys

PROP_PREFIXES = ("pfb_chr_prop", "pfb_toon_prop", "pfb_rich_prop")
# a cut-in path that names a card: cutt/cutin/skill/crd101001_001, cutt/cutin/raceresult/res_crd101002_001, ...
# the card id is six digits (<character><variant>), then an underscore and the cut-in's own number
CARD = re.compile(r"(?:^|/)(?:res_)?crd(\d{6})_")
# a cut-in path that names a character's training: cutt/cutin/training/training_106220_001_02
TRAINING = re.compile(r"(?:^|/)training_(\d{4})\d{2}_")
VARIANT = re.compile(r"^(.*)_(\d{2})$")


def open_manifest(path):
    if not os.path.exists(path):
        sys.exit(f"no manifest at {path}")
    return sqlite3.connect(path)


def character_names(path):
    """id -> English name, from the translation table the viewer downloads (category-keyed, ids as strings)."""
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    names = {}
    for category, entries in data.items():
        if not isinstance(entries, dict):
            continue
        for key, value in entries.items():
            if not key.isdigit() or not isinstance(value, str):
                continue
            ident = int(key)
            # character ids live in 1000-1999; card ids (6 digits) are longer than 4 digits, so they never collide here
            if 1000 <= ident <= 1999 and len(key) == 4 and ident not in names:
                names[ident] = value
    return names


def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", default=os.path.join(here, "meta_plain.sqlite"))
    parser.add_argument("--translations", default=os.path.join(here, "translations_en.json"))
    parser.add_argument("--out", default=os.path.join(here, "derived.json"))
    args = parser.parse_args()

    db = open_manifest(args.manifest)
    cur = db.cursor()
    names = character_names(args.translations)
    print(f"manifest: {args.manifest}")
    print(f"character names: {len(names)} (from {os.path.basename(args.translations)})")

    assets = {}
    for ident, path in cur.execute("select i, n from a"):
        assets[ident] = path

    props = {}
    for ident, path in assets.items():
        name = os.path.basename(path)
        if not name.startswith(PROP_PREFIXES):
            continue
        props[ident] = path

    stems = collections.Counter()
    for path in props.values():
        name = os.path.basename(path)
        stem = VARIANT.match(name)
        stems[stem.group(1) if stem else name] += 1

    derived = {}
    for ident, path in props.items():
        name = os.path.basename(path)
        rest = path[len("3d/chara/"):] if path.startswith("3d/chara/") else path
        family = rest.split("/")[0] if "/" in rest else "other"
        stem = VARIANT.match(name)
        stem = stem.group(1) if stem else name

        used_by = set()
        via_training = set()
        sources = []
        for (from_id,) in cur.execute("select f from r where t=?", (ident,)).fetchall():
            source = assets.get(from_id, "")
            if not source:
                continue
            card = CARD.search(source)
            if card:
                # a card id is <character><variant>, so 101001 is character 1010
                used_by.add(int(card.group(1)[:-2]))
                sources.append(source)
                continue
            training = TRAINING.search(source)
            if training:
                via_training.add(int(training.group(1)))
                sources.append(source)

        derived[name] = {
            "family": family,
            "variantOf": stem,
            "variants": stems[stem],
            "usedBy": sorted(used_by),
            "usedByName": [names.get(i, str(i)) for i in sorted(used_by)],
            # the same relation guessed from a training cut-in name; kept apart because the id in
            # `training_106220_...` has not been confirmed to be a character id the way a card id has
            "usedByTrainingOnly": sorted(via_training - used_by),
            "sources": sorted(sources)[:12],
        }

    out = {
        "schema": "umaviewer-derived/1",
        "props": derived,
    }
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1, ensure_ascii=False, sort_keys=True)

    attributed = sum(1 for d in derived.values() if d["usedBy"])
    one = sum(1 for d in derived.values() if len(d["usedBy"]) == 1)
    print(f"props: {len(derived)} ({attributed} with a character hint, {one} of them unambiguous)")
    print(f"variant families: {len(stems)} (largest {max(stems.values())})")
    print(f"wrote {args.out}")


if __name__ == "__main__":
    main()
