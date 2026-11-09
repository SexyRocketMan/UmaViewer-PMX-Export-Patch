"""Merge label batches into one labels.json, with the checks a human pass would otherwise do at the end.

A labelling pass arrives in slices - one file per batch, several sessions, the odd hand edit - and the thing
that goes wrong is silent: a slice that missed ten ids, a group spelling that drifted (`Drink` / `Drinks`), a
label for a prop that is not in the dataset at all. This merges and reports all three.

    python Tools/merge_labels.py --cards D:/props/review/cards.json \
        --out D:/props/labels.json part1.json part2.json overrides.json

Later files win, so an override file given last repairs earlier slices without editing them. Output is the
shape the web gallery already reads: `{"schema": "umaviewer-labels/1", "labels": {id: {...}}}`.

Exit code is 1 when a batch names an id the dataset does not have, so a mis-typed slice cannot pass unnoticed.
"""

import argparse
import json
import os
import sys

GROUPS = ["Drink", "Food", "Book", "Toy", "Tool", "Furniture", "Clothing", "Ball", "Animal",
          "Sign", "Container", "Weapon", "Sport", "Instrument", "Plant", "Nature", "Unclear"]
FIELDS = ("name", "aliases", "groups", "tags", "description", "confidence")


def load(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if isinstance(data, dict) and "labels" in data and isinstance(data["labels"], dict):
        return data["labels"]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batches", nargs="+", help="label files, later ones win")
    parser.add_argument("--cards", help="cards.json, to check ids and count coverage")
    parser.add_argument("--out", required=True)
    parser.add_argument("--strict-groups", action="store_true", help="treat an unknown group as an error")
    args = parser.parse_args()

    known = None
    if args.cards:
        with open(args.cards, "r", encoding="utf-8") as handle:
            known = [card["id"] for card in json.load(handle).get("cards", [])]
        known_set = set(known)

    merged = {}
    origin = {}
    strays = []
    for path in args.batches:
        labels = load(path)
        for ident, label in labels.items():
            if known is not None and ident not in known_set:
                strays.append((os.path.basename(path), ident))
                continue
            merged[ident] = label
            origin[ident] = os.path.basename(path)

    # field hygiene: report rather than rewrite, because a human is going to look at these
    problems = []
    groups_seen = {}
    for ident, label in merged.items():
        for field in FIELDS:
            if field not in label:
                problems.append(f"{ident}: missing '{field}'")
        groups = label.get("groups") or []
        if not groups:
            problems.append(f"{ident}: no group")
        for group in groups:
            groups_seen[group] = groups_seen.get(group, 0) + 1
            if group not in GROUPS:
                problems.append(f"{ident}: group '{group}' is not in the vocabulary"
                                + ("" if not args.strict_groups else " (strict)"))
        if not label.get("name"):
            problems.append(f"{ident}: empty name")

    unclear = [i for i, l in merged.items() if "Unclear" in (l.get("groups") or [])]
    low = [i for i, l in merged.items() if float(l.get("confidence") or 0) < 0.6 and i not in unclear]

    out = {"schema": "umaviewer-labels/1", "labels": dict(sorted(merged.items()))}
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1, ensure_ascii=False)
        handle.write("\n")

    print(f"merged {len(args.batches)} file(s) -> {args.out}")
    print(f"labels: {len(merged)}" + (f" of {len(known)} in the dataset"
                                     + (f" ({len(known) - len(merged)} still unlabelled)" if len(merged) < len(known) else "")
                                     if known else ""))
    print(f"unclear: {len(unclear)}  low confidence (<0.6): {len(low)}")
    print("groups: " + ", ".join(f"{g} {groups_seen[g]}" for g in sorted(groups_seen, key=lambda g: -groups_seen[g])))
    if strays:
        print(f"\n{len(strays)} id(s) not in the dataset (skipped):")
        for batch, ident in strays[:12]:
            print(f"  {batch}: {ident}")
    if problems:
        print(f"\n{len(problems)} field problem(s):")
        for problem in problems[:20]:
            print(f"  {problem}")
    if strays or (problems and args.strict_groups):
        sys.exit(1)


if __name__ == "__main__":
    main()
