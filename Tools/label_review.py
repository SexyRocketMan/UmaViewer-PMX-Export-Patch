"""Review and edit prop labels: the pictures beside the JSON, and a search box that runs the real matcher.

Three modes, standard library only (Pillow is used by `prepare` to crop the previews):

    python Tools/label_review.py prepare --dump C:/tmp/prop_review
    python Tools/label_review.py serve   --dump C:/tmp/prop_review --port 8765
    python Tools/label_review.py query   --dump C:/tmp/prop_review "taiki gun"

`prepare` turns the dump's 256 px previews into 128 px crops that fill their square (the object occupies
10-50 % of a 256 px frame, so cropping is what makes them legible at reading size) and writes `cards.json`,
one record per prop merging the dump index with `derived.json` - the family, the variant stem, and the
characters whose cut-ins reference the prop.

`serve` is the review page. Cards open an editor with name, aliases, groups, tags, description and a
confidence; saves are atomic, backed up once per session and appended to an edit log. The queues (unclear,
no group, low confidence, unedited) are what a review pass actually walks, and the search box runs the same
weighted matcher the viewer would port, so "taiki gun" is an acceptance test rather than a guess.

`query` is that matcher without a browser:

    python Tools/label_review.py query --dump C:/tmp/prop_review "taiki gun"
    python Tools/label_review.py query --dump C:/tmp/prop_review --top 5 weapon

The matcher, deliberately: field weights (name > alias > group > tag > used-by > description > id), exact
token matches before prefix/substring ones, every query token required but a partial answer with a penalty
rather than nothing, and a phrase bonus. At 1 377 documents of a handful of short fields that is instant and
needs no IDF tuning; BM25 would be dead weight at this size.
"""

import argparse
import json
import os
import re
import shutil
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

GROUPS = ["Drink", "Food", "Book", "Toy", "Tool", "Furniture", "Clothing",
          "Ball", "Animal", "Sign", "Container", "Weapon", "Sport", "Instrument", "Plant", "Nature", "Unclear"]

FIELD_WEIGHTS = [
    ("name", 10.0),
    ("aliases", 8.0),
    ("groups", 6.0),
    ("tags", 5.0),
    ("usedByName", 4.0),
    ("description", 2.0),
    ("id", 1.0),
]
SPLIT = re.compile(r"[^0-9a-z]+")


def norm(text):
    return SPLIT.sub(" ", str(text or "").lower()).strip()


def tokens(text):
    return [t for t in norm(text).split(" ") if t]


def compact(text):
    return norm(text).replace(" ", "")


def field_texts(card, label):
    label = label or {}
    return {
        "name": label.get("name", ""),
        "aliases": " ".join(label.get("aliases", []) or []),
        "groups": " ".join(label.get("groups", []) or []),
        "tags": " ".join(label.get("tags", []) or []),
        "usedByName": " ".join(card.get("usedByName", []) or []),
        "description": label.get("description", ""),
        "id": f"{card.get('id','')} {card.get('variantOf','')} {card.get('family','')}",
    }


def score(card, label, query):
    """Weighted field match. Exact token hits beat substrings, a phrase in the name beats everything."""
    q_tokens = tokens(query)
    if not q_tokens:
        return 0.0
    fields = field_texts(card, label)
    prepared = {k: (tokens(v), compact(v)) for k, v in fields.items()}

    total = 0.0
    missing = 0
    for token in q_tokens:
        best = 0.0
        for key, weight in FIELD_WEIGHTS:
            field_tokens, field_compact = prepared[key]
            if token in field_tokens:
                best = max(best, weight)
            elif len(token) >= 3 and any(t.startswith(token) for t in field_tokens):
                best = max(best, weight * 0.85)          # a prefix: "taik" for "taiki"
            elif len(token) >= 4 and token in field_compact:
                # a joined word only: "taikishuttle" holds "taiki". The four-character floor keeps a short
                # query out of the middle of an unrelated word - "somethinGUNclear" matched every unclear
                # label before this, and they trailed the revolver on every gun search.
                best = max(best, weight * 0.6)
        if best == 0.0:
            missing += 1
        total += best

    if missing:
        # every token has to land somewhere, but a query that misses one word still beats nothing
        return total * 0.35 / len(q_tokens)

    phrase = norm(query)
    if phrase and phrase in norm(fields["name"]):
        total += FIELD_WEIGHTS[0][1] * 1.5
    elif phrase and phrase in norm(fields["aliases"]):
        total += FIELD_WEIGHTS[1][1] * 1.0
    return total


def rank(cards, labels, query):
    scored = []
    for card in cards:
        s = score(card, labels.get(card["id"]), query)
        if s > 0:
            scored.append((s, card))
    scored.sort(key=lambda pair: (-pair[0], (labels.get(pair[1]["id"], {}) or {}).get("name", pair[1]["id"])))
    return scored


def selftest(dump):
    """The search behaviour as assertions: what a user types, and what has to come first.

    It runs against a dump that has labels, so it is a property of the data as much as of the matcher - which
    is the point. The first case is the one that found the substring bug: `gun` used to match inside
    "somethinGUNclear", so every unclear label trailed the revolver.
    """
    cards = load_json(os.path.join(dump, "review", "cards.json"), {}).get("cards", [])
    labels = load_json(os.path.join(dump, "labels.json"), {}).get("labels", {})
    if not labels:
        sys.exit(f"no labels.json in {dump} to test against")

    # query, the prop that has to be there, how deep it may sit, and why. Depth is part of the case rather
    # than a fudge: "weapon" genuinely matches the rapier (an alias) above the revolver (a group), and one
    # character's name matches all of that character's props at once, ordered by name.
    cases = [
        ("gun", "pfb_chr_prop1079_00", 1, "an alias carries the synonym"),
        ("taiki gun", "pfb_chr_prop1079_00", 1, "a character from derived data plus a synonym"),
        ("icecream", "pfb_chr_prop1117_00", 1, "a joined word still finds a two-word name"),
        ("weapon", "pfb_chr_prop1079_00", 3, "a group name"),
        ("pian", "pfb_toon_prop1021_00", 1, "a prefix of a name"),
    ]
    failures = 0
    for query_text, expected, depth, note in cases:
        hits = [card["id"] for _, card in rank(cards, labels, query_text)]
        place = hits.index(expected) + 1 if expected in hits else 0
        ok = 0 < place <= depth
        failures += 0 if ok else 1
        where = f"#{place}" if place else "missing"
        print(f"{'ok  ' if ok else 'FAIL'}  {query_text:14} -> {expected:24} {where:8} ({note})")

    strays = [card["id"] for _, card in rank(cards, labels, "gun")
              if str(labels.get(card["id"], {}).get("name", "")).startswith("Something")]
    print(f"{'ok  ' if not strays else 'FAIL'}  {'gun is not inside a word':14} -> {len(strays)} stray(s)")
    failures += 0 if not strays else 1

    print(f"\n{len(cases) + 1 - failures} of {len(cases) + 1} check(s) passed")
    return 1 if failures else 0


# ---------------------------------------------------------------------------------------------------------------
# prepare


def prepare(dump, derived_path, size):
    from PIL import Image

    review = os.path.join(dump, "review")
    os.makedirs(review, exist_ok=True)
    index_path = os.path.join(dump, "index.json")
    if not os.path.exists(index_path):
        sys.exit(f"no index.json in {dump} - is it a dump models folder?")
    with open(index_path, "r", encoding="utf-8") as handle:
        index = json.load(handle)

    derived = {}
    if os.path.exists(derived_path):
        with open(derived_path, "r", encoding="utf-8") as handle:
            derived = json.load(handle).get("props", {})

    cards, cropped, missing = [], 0, 0
    for model in index.get("models", []):
        if model.get("kind") != "prop":
            continue
        ident = model.get("name", "")
        thumb = model.get("thumb", "")
        source = os.path.join(dump, thumb) if thumb else ""
        if not source or not os.path.exists(source):
            missing += 1
            continue
        target = os.path.join(review, f"{ident}.png")
        if not os.path.exists(target) or os.path.getmtime(target) < os.path.getmtime(source):
            image = Image.open(source).convert("RGBA")
            box = image.getchannel("A").getbbox()
            if box:
                image = image.crop(box)
                side = max(image.size)
                square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
                square.paste(image, (0, 0))
                image = square
            image = image.resize((size, size), Image.LANCZOS)
            image.save(target, "PNG", optimize=True)
            cropped += 1
        facts = derived.get(ident, {})
        cards.append({
            "id": ident,
            "family": facts.get("family", model.get("family", "")),
            "variantOf": facts.get("variantOf", ""),
            "variants": facts.get("variants", 1),
            "usedBy": facts.get("usedBy", []),
            "usedByName": facts.get("usedByName", []),
            "sources": facts.get("sources", [])[:3],
            "size": model.get("size", ""),
            "bones": model.get("bones", 0),
            "handBones": model.get("handBones", 0),
            "preview": f"review/{ident}.png",
            "thumb256": thumb,
        })

    cards.sort(key=lambda card: (card["family"], card["variantOf"], card["id"]))
    with open(os.path.join(review, "cards.json"), "w", encoding="utf-8") as handle:
        json.dump({"schema": "umaviewer-review/1", "size": size, "cards": cards}, handle, indent=1, ensure_ascii=False)
    print(f"{len(cards)} card(s), {cropped} preview(s) cropped to {size} px"
          + (f", {missing} without a preview" if missing else ""))
    print(f"wrote {os.path.join(review, 'cards.json')}")


# ---------------------------------------------------------------------------------------------------------------
# serve


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def atomic_write(path, data):
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=1, ensure_ascii=False, sort_keys=True)
    os.replace(temp, path)


def serve(dump, port):
    review = os.path.join(dump, "review")
    cards_path = os.path.join(review, "cards.json")
    labels_path = os.path.join(dump, "labels.json")
    edits_path = os.path.join(dump, "labels.edits.jsonl")
    if not os.path.exists(cards_path):
        sys.exit(f"no cards.json in {review} - run prepare first")
    cards = load_json(cards_path, {}).get("cards", [])
    by_id = {card["id"]: card for card in cards}
    state = {"backed_up": False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, content_type="application/json"):
            payload = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
            if path == "/api/cards":
                labels = load_json(labels_path, {"labels": {}}).get("labels", {})
                return self._send(200, {"cards": cards, "labels": labels, "groups": GROUPS})
            if path == "/api/search":
                query = ""
                if "?" in self.path:
                    import urllib.parse
                    query = urllib.parse.parse_qs(self.path.split("?")[1]).get("q", [""])[0]
                labels = load_json(labels_path, {"labels": {}}).get("labels", {})
                hits = rank(cards, labels, query)[:60]
                return self._send(200, {"query": query,
                                        "hits": [{"id": card["id"], "score": round(s, 1)} for s, card in hits]})
            if path.startswith("/review/") or path.startswith("/thumbs/"):
                target = os.path.normpath(os.path.join(dump, path.lstrip("/")))
                if not target.startswith(os.path.abspath(dump)) or not os.path.exists(target):
                    return self._send(404, {"error": "no such image"})
                with open(target, "rb") as handle:
                    return self._send(200, handle.read(), "image/png")
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            import urllib.parse
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/api/label":
                ident = body.get("id", "")
                if ident not in by_id:
                    return self._send(400, {"error": "unknown prop"})
                store = load_json(labels_path, {"schema": "umaviewer-labels/1", "labels": {}})
                if not state["backed_up"] and os.path.exists(labels_path):
                    shutil.copy2(labels_path, f"{labels_path}.bak-{time.strftime('%Y%m%d-%H%M%S')}")
                    state["backed_up"] = True
                label = body.get("label", {})
                before = store["labels"].get(ident)
                store["labels"][ident] = label
                atomic_write(labels_path, store)
                with open(edits_path, "a", encoding="utf-8") as handle:
                    handle.write(json.dumps({"at": time.strftime("%Y-%m-%d %H:%M:%S"), "id": ident,
                                             "before": before, "after": label}, ensure_ascii=False) + "\n")
                return self._send(200, {"ok": True, "saved": len(store["labels"])})
            if self.path == "/api/delete":
                ident = body.get("id", "")
                store = load_json(labels_path, {"schema": "umaviewer-labels/1", "labels": {}})
                store["labels"].pop(ident, None)
                atomic_write(labels_path, store)
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})

    print(f"review: {len(cards)} card(s)")
    print(f"labels: {labels_path}")
    print(f"open http://127.0.0.1:{port}/  (ctrl-c to stop)")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


PAGE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>prop labels</title>
<style>
 :root { --bg:#14161a; --panel:#1c1f26; --line:#2b3038; --ink:#e6e8ee; --dim:#8d94a3; --accent:#5aa9ff; --warn:#ffb454; }
 * { box-sizing:border-box; }
 body { margin:0; font:14px/1.45 ui-sans-serif,system-ui,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--ink); display:flex; height:100vh; overflow:hidden; }
 #list { flex:1; overflow:auto; padding:14px; }
 #side { width:430px; border-left:1px solid var(--line); background:var(--panel); padding:16px; overflow:auto; }
 .bar { display:flex; gap:8px; flex-wrap:wrap; align-items:center; margin-bottom:12px; }
 input[type=text], textarea, input[type=search] { background:#0f1115; color:var(--ink); border:1px solid var(--line); border-radius:6px; padding:6px 8px; font:inherit; width:100%; }
 textarea { resize:vertical; min-height:52px; }
 .chip { border:1px solid var(--line); border-radius:999px; padding:3px 10px; cursor:pointer; color:var(--dim); font-size:12px; white-space:nowrap; }
 .chip.on { border-color:var(--accent); color:var(--ink); background:#17222f; }
 .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(148px,1fr)); gap:10px; }
 .card { background:#0f1115; border:1px solid var(--line); border-radius:8px; overflow:hidden; cursor:pointer; position:relative; }
 .card.sel { border-color:var(--accent); }
 .card img { width:100%; aspect-ratio:1; object-fit:contain; background:#0b0d11; display:block; }
 .card .cap { padding:6px 8px; font-size:12px; }
 .card .cap b { display:block; font-weight:600; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
 .card .cap span { color:var(--dim); font-size:11px; }
 .badge { position:absolute; top:6px; left:6px; background:#000a; color:var(--warn); font-size:11px; padding:1px 6px; border-radius:999px; }
 .row { margin:10px 0; }
 label.k { display:block; color:var(--dim); font-size:12px; margin-bottom:3px; }
 .derived { background:#0f1115; border:1px solid var(--line); border-radius:8px; padding:10px; font-size:12px; color:var(--dim); margin-top:10px; }
 .derived b { color:var(--ink); font-weight:600; }
 .big { width:100%; aspect-ratio:1; object-fit:contain; background:#0b0d11; border-radius:8px; }
 button { background:#22303f; color:var(--ink); border:1px solid var(--line); border-radius:6px; padding:7px 12px; cursor:pointer; font:inherit; }
 button.primary { background:#1d4f86; border-color:#2d6fb8; }
 .hint { color:var(--dim); font-size:12px; }
</style></head><body>
<div id="list">
  <div class="bar">
    <input type="search" id="q" placeholder="search (runs the real matcher) — e.g. taiki gun, weapon, book">
    <button id="clearq">clear</button>
    <span class="hint" id="count"></span>
  </div>
  <div class="bar" id="filters"></div>
  <div class="grid" id="grid"></div>
</div>
<div id="side">
  <div class="hint">select a card &nbsp;·&nbsp; j/k next/prev &nbsp;·&nbsp; u unclear &nbsp;·&nbsp; 1-9 group &nbsp;·&nbsp; ctrl+enter save</div>
  <div id="editor"><p class="hint">nothing selected</p></div>
</div>
<script>
let cards = [], labels = {}, groups = [], sel = null, filter = "all", query = "";
const e = (t, a = {}, ...kids) => { const n = document.createElement(t); for (const [k, v] of Object.entries(a)) { if (k === "class") n.className = v; else if (k.startsWith("on")) n.addEventListener(k.slice(2), v); else n[k] = v; } for (const kid of kids) n.append(kid); return n; };

async function boot() {
  const data = await (await fetch("/api/cards")).json();
  cards = data.cards; labels = data.labels; groups = data.groups;
  buildFilters(); draw();
}
function statusOf(card) { const l = labels[card.id]; if (!l) return "todo"; if (l.unclear || (l.groups || []).includes("Unclear")) return "unclear"; if (!l.name) return "todo"; if (!(l.groups || []).length) return "nogroup"; if ((l.confidence ?? 1) < 0.6) return "low"; return "done"; }
function buildFilters() {
  const bar = document.getElementById("filters"); bar.innerHTML = "";
  const counts = {}; cards.forEach(c => counts[statusOf(c)] = (counts[statusOf(c)] || 0) + 1);
  [["all", `all ${cards.length}`], ["todo", `unedited ${counts.todo || 0}`], ["unclear", `unclear ${counts.unclear || 0}`],
   ["nogroup", `no group ${counts.nogroup || 0}`], ["low", `low confidence ${counts.low || 0}`], ["done", `done ${counts.done || 0}`]]
    .forEach(([id, text]) => bar.append(e("span", { class: "chip" + (filter === id ? " on" : ""), onclick: () => { filter = id; buildFilters(); draw(); } }, text)));
}
function visible() {
  return cards.filter(c => {
    if (filter !== "all" && statusOf(c) !== filter) return false;
    return true;
  });
}
async function draw() {
  const grid = document.getElementById("grid"); grid.innerHTML = "";
  let list = visible();
  if (query) {
    const hits = await (await fetch("/api/search?q=" + encodeURIComponent(query))).json();
    const order = new Map(hits.hits.map((h, i) => [h.id, i]));
    list = list.filter(c => order.has(c.id)).sort((a, b) => order.get(a.id) - order.get(b.id));
  }
  document.getElementById("count").textContent = `${list.length} shown`;
  for (const card of list) {
    const l = labels[card.id] || {};
    const st = statusOf(card);
    const cap = e("div", { class: "cap" }, e("b", {}, l.name || card.id), e("span", {}, (l.groups || []).join(" · ") || card.family));
    const node = e("div", { class: "card" + (sel === card.id ? " sel" : ""), onclick: () => edit(card.id) },
      e("img", { src: card.preview, loading: "lazy", alt: card.id }), cap);
    if (st === "unclear") node.append(e("div", { class: "badge" }, "unclear"));
    if (st === "todo") node.append(e("div", { class: "badge" }, "new"));
    grid.append(node);
  }
}
function edit(id) {
  sel = id; draw();
  const card = cards.find(c => c.id === id); const l = labels[id] || {};
  const side = document.getElementById("editor"); side.innerHTML = "";
  const groupsBox = e("div", { class: "bar" });
  const chosen = new Set(l.groups || []);
  groups.forEach((g, i) => groupsBox.append(e("span", {
    class: "chip" + (chosen.has(g) ? " on" : ""),
    onclick: (ev) => { const el = ev.target; if (chosen.has(g)) { chosen.delete(g); el.classList.remove("on"); } else { chosen.add(g); el.classList.add("on"); } }
  }, g)));
  const name = e("input", { type: "text", value: l.name || "", placeholder: "short name, e.g. Revolver" });
  const aliases = e("input", { type: "text", value: (l.aliases || []).join(", "), placeholder: "gun, pistol, handgun" });
  const tags = e("input", { type: "text", value: (l.tags || []).join(", "), placeholder: "metal, hand-held" });
  const desc = e("textarea", { placeholder: "one line: what it looks like" }, l.description || "");
  const conf = e("input", { type: "range", min: "0", max: "1", step: "0.05", value: String(l.confidence ?? 0.8) });
  const save = e("button", { class: "primary", onclick: () => save2(card, { name, aliases, tags, desc, conf, chosen }) }, "save (ctrl+enter)");
  const unclear = e("button", { onclick: () => { name.value = "Unclear"; chosen.clear(); chosen.add("Unclear"); conf.value = "0.2"; save.click(); } }, "mark unclear (u)");
  const del = e("button", { onclick: async () => { await fetch("/api/delete", { method: "POST", body: JSON.stringify({ id }) }); delete labels[id]; edit(id); buildFilters(); } }, "delete label");
  const derived = e("div", { class: "derived" },
    e("div", {}, e("b", {}, "derived"), " — from the manifest, not the picture"),
    e("div", {}, "id: ", card.id, " · family: ", card.family),
    e("div", {}, "variant: ", card.variantOf || card.id, " (", String(card.variants), " in family)"),
    e("div", {}, "used by: ", (card.usedByName || []).join(", ") || "nobody (generic prop)"),
    e("div", {}, "size: ", card.size || "?", " · bones: ", String(card.bones), " · hand bones: ", String(card.handBones)),
    ...(card.sources || []).map(s => e("div", {}, "← ", s)));
  side.append(e("img", { class: "big", src: card.preview }),
    e("div", { class: "row" }, e("label", { class: "k" }, "name"), name),
    e("div", { class: "row" }, e("label", { class: "k" }, "aliases (what a user might type)"), aliases),
    e("div", { class: "row" }, e("label", { class: "k" }, "groups (1-9 toggles)"), groupsBox),
    e("div", { class: "row" }, e("label", { class: "k" }, "tags"), tags),
    e("div", { class: "row" }, e("label", { class: "k" }, "description"), desc),
    e("div", { class: "row" }, e("label", { class: "k" }, "confidence "), conf),
    e("div", { class: "bar" }, save, unclear, del), derived);
  name.focus();
  const handler = (ev) => { if (ev.ctrlKey && ev.key === "Enter") save.click(); };
  side.onkeydown = handler;
}
async function save2(card, f) {
  const label = {
    name: f.name.value.trim(),
    aliases: f.aliases.value.split(",").map(s => s.trim()).filter(Boolean),
    groups: [...f.chosen],
    tags: f.tags.value.split(",").map(s => s.trim()).filter(Boolean),
    description: f.desc.value.trim(),
    confidence: parseFloat(f.conf.value),
  };
  const res = await fetch("/api/label", { method: "POST", body: JSON.stringify({ id: card.id, label }) });
  if (!res.ok) { alert("save failed"); return; }
  labels[card.id] = label; buildFilters(); draw();
}
document.getElementById("q").addEventListener("input", (ev) => { query = ev.target.value.trim(); draw(); });
document.getElementById("clearq").addEventListener("click", () => { document.getElementById("q").value = ""; query = ""; draw(); });
window.addEventListener("keydown", (ev) => {
  if (ev.target.tagName === "INPUT" || ev.target.tagName === "TEXTAREA") return;
  const list = visible(); const i = list.findIndex(c => c.id === sel);
  if (ev.key === "j" && i + 1 < list.length) edit(list[i + 1].id);
  if (ev.key === "k" && i > 0) edit(list[i - 1].id);
  if (ev.key === "u" && sel) { const b = [...document.querySelectorAll("#editor button")].find(b => b.textContent.startsWith("mark unclear")); b && b.click(); }
  if (/^[1-9]$/.test(ev.key) && sel) { const chips = [...document.querySelectorAll("#editor .chip")]; const chip = chips[parseInt(ev.key) - 1]; chip && chip.click(); }
});
boot();
</script></body></html>"""


# ---------------------------------------------------------------------------------------------------------------
# query


def query(dump, text, top):
    review = os.path.join(dump, "review")
    cards = load_json(os.path.join(review, "cards.json"), {}).get("cards", [])
    labels = load_json(os.path.join(dump, "labels.json"), {}).get("labels", {})
    hits = rank(cards, labels, text)[:top]
    if not hits:
        print(f"no match for {text!r}")
        return 1
    for score_value, card in hits:
        label = labels.get(card["id"], {})
        used = ", ".join(card.get("usedByName", []))
        print(f"{score_value:6.1f}  {card['id']:26} {label.get('name', '(unlabelled)'):28}"
              f" {', '.join(label.get('groups', [])):14} {used}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)

    p_prepare = sub.add_parser("prepare", help="crop the dump's previews and build cards.json")
    p_prepare.add_argument("--dump", required=True)
    p_prepare.add_argument("--derived", default=None, help="derived.json (default: <dump>/derived.json)")
    p_prepare.add_argument("--size", type=int, default=128)

    p_serve = sub.add_parser("serve", help="the review page")
    p_serve.add_argument("--dump", required=True)
    p_serve.add_argument("--port", type=int, default=8765)

    p_query = sub.add_parser("query", help="run the matcher without a browser")
    p_query.add_argument("--dump", required=True)
    p_query.add_argument("--top", type=int, default=8)
    p_query.add_argument("text")

    p_test = sub.add_parser("selftest", help="assert the queries a user would type land on the right prop")
    p_test.add_argument("--dump", required=True)

    args = parser.parse_args()
    if args.mode == "prepare":
        prepare(args.dump, args.derived or os.path.join(args.dump, "derived.json"), args.size)
    elif args.mode == "serve":
        serve(args.dump, args.port)
    elif args.mode == "selftest":
        sys.exit(selftest(args.dump))
    else:
        sys.exit(query(args.dump, args.text, args.top))


if __name__ == "__main__":
    main()
