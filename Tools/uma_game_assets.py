"""Read the game's own asset bundles from Python: decrypt with the game's key, then hand them to UnityPy.

The viewer does this in C# - `AssetBundleDecryptor` XORs every byte from offset 256 with a key built from the
entry's `Key` and `Config.json`'s `ABKeyText`, and `UmaDatabaseEntry.Path` says which file an asset lives in - so
this is the same arithmetic, for when a question is easier to ask of the files directly than through Unity.

What it needs, and where it comes from:

  * `Config.json` in the repo root - `MainPath` (the game folder) and `ABKeyText` (the 10-byte bundle key).
  * `meta_plain.sqlite` in the repo root - the **decrypted** copy of the game's `meta` database, which maps an
    asset name to its hashed file name, its checksum and its per-entry key. `Tools/uma_meta_probe.py` queries it.

Refreshing `meta_plain.sqlite` after a game update is not a Python job: the shipped `meta` is a SQLCipher database
(SQLite3MC, cipher 3) and the viewer already knows how to open it - `Sqlite3MC.DecryptDbToPlainFile(srcPath,
dstPath, GenFinalKey(Config.DBKey), 3)` in `Assets/Scripts/UmaDatabase/`, which opens the encrypted file with the
key and backs it up unencrypted. The 162 MB copy in the repo root is that backup, dated in its own LastWriteTime.
The bundles themselves need no such step: their key is the one above, and it is read from `Config.json`.
"""
import json
import os
import sqlite3

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
META = os.path.join(ROOT, "meta_plain.sqlite")
CONFIG = os.path.join(ROOT, "Config.json")


def config():
    with open(CONFIG, encoding="utf-8") as handle:
        return json.load(handle)


def game_path():
    return config()["MainPath"]


def ab_key():
    """The 10-byte base key the game's bundles are XORed with, as bytes."""
    return bytes.fromhex(config()["ABKeyText"])


def final_key(entry_key, base=None):
    """`UmaDatabaseEntry.FKey`: every base byte XORed with each of the 8 little-endian bytes of the entry key."""
    base = ab_key() if base is None else base
    key_bytes = int(entry_key).to_bytes(8, "little", signed=True)
    out = bytearray()
    for byte in base:
        for low in key_bytes:
            out.append(byte ^ low)
    return bytes(out)


def entry(name):
    """(name, url, key) for an asset name, out of the decrypted database."""
    if not os.path.exists(META):
        raise SystemExit("no %s - see this file's docstring for how it is made" % os.path.basename(META))
    con = sqlite3.connect(f"file:{META}?mode=ro", uri=True)
    try:
        row = con.execute("select n, h, e from a where n = ?", (name,)).fetchone()
    finally:
        con.close()
    if row is None:
        raise SystemExit("no asset named %r in the database" % name)
    return row


def query(sql, arguments=()):
    """Any query against the decrypted database - `Tools/uma_meta_probe.py` does this from the command line."""
    con = sqlite3.connect(f"file:{META}?mode=ro", uri=True)
    try:
        return con.execute(sql, arguments).fetchall()
    finally:
        con.close()


def path_of(url):
    """Where an entry's file sits: `<game>/dat/<first two characters>/<url>`."""
    return os.path.join(game_path(), "dat", url[:2], url)


def decrypt(data, key):
    """The game's own scheme: everything from byte 256 on is XORed with the repeating key."""
    if not key or len(data) <= 256:
        return data
    out = bytearray(data)
    length = len(key)
    for index in range(256, len(out)):
        out[index] ^= key[index % length]
    return bytes(out)


def bundle_bytes(name):
    _, url, key = entry(name)
    path = path_of(url)
    if not os.path.exists(path):
        raise SystemExit("%r is in the database but not installed: %s" % (name, path))
    with open(path, "rb") as handle:
        raw = handle.read()
    return decrypt(raw, final_key(key) if key else None)


def load(name):
    """A UnityPy environment for one asset bundle, decrypted."""
    try:
        import UnityPy
    except ImportError:
        raise SystemExit("this needs UnityPy: `pip install UnityPy` (the viewer itself needs nothing extra)")
    return UnityPy.load(bundle_bytes(name))
