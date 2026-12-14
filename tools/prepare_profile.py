#!/usr/bin/env python3
"""Prepare a library profile on a computer without pip or Git.

Without --expect, this tool only resolves the commit. Review the source before
confirming it. The result is executable Python code, not a sandbox.
Home Assistant never imports this tool.
"""

from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "custom_components" / "wiz_segments" / "_vendor"
API = "https://api.github.com/repos/"
SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*/[a-zA-Z0-9][a-zA-Z0-9_.-]*")
MODULE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\.py")
REQUIRED = {"__init__.py", "bulb.py", "segments.py", "LICENSE"}
MAX_FILE = 1_000_000


def require(ok: object, message: str) -> None:
    if not ok:
        raise ValueError(message)


def git_blob(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def get_json(path: str) -> dict:
    request = Request(API + path, headers={
        "User-Agent": "wiz-segments-profile/1.0",
        "Accept": "application/vnd.github+json",
    })
    with urlopen(request, timeout=30) as reply:
        data = reply.read(4_000_001)
    require(len(data) <= 4_000_000, "GitHub-Antwort ist zu groß.")
    decoded = json.loads(data)
    require(isinstance(decoded, dict), "Unerwartete Antwort von GitHub.")
    return decoded


def resolve(repo: str, *, pr: int | None, branch: str | None, commit: str | None) -> dict:
    require(REPO.fullmatch(repo), "Repository als Besitzer/Projekt angeben.")
    base = repo
    if pr is not None:
        require(pr > 0, "Ungültige PR-Nummer.")
        head = get_json(f"{repo}/pulls/{pr}")["head"]
        require(head.get("repo"), "Der Fork zu diesem PR fehlt.")
        repo, branch, commit = head["repo"]["full_name"], head["ref"], head["sha"]
        require(REPO.fullmatch(repo), "Unerwarteter Fork-Name.")
    elif branch is not None:
        require(branch and all(p not in ('', '.', '..') for p in branch.split('/')),
                "Ungültiger Branch.")
        ref = get_json(f"{repo}/git/ref/heads/{quote(branch, safe='/')}")
        require(ref["ref"] == f"refs/heads/{branch}", "Falscher Branch in der Antwort.")
        commit = ref["object"]["sha"]
    require(isinstance(commit, str) and SHA.fullmatch(commit),
            "Vollständige Commit-ID (40 kleine Hex-Zeichen) erforderlich.")
    return {"repository": repo, "base": base, "pr": pr, "ref": branch, "sha": commit}


def download(meta: dict) -> tuple[dict, dict[str, bytes]]:
    repo = meta["repository"]
    tree = get_json(f"{repo}/git/trees/{meta['sha']}?recursive=1")
    require(not tree.get("truncated", False), "Unvollständiger Dateibaum.")
    blobs: dict[str, list] = {}
    for record in tree["tree"]:
        path = record["path"]
        if path == "LICENSE":
            name = path
        elif path.startswith("pywizlight/") and MODULE.fullmatch(path[11:]):
            name = path[11:]
            if name == "cli.py":
                continue
        else:
            continue
        require(record["type"] == "blob" and record["mode"] in ("100644", "100755"),
                f"Keine normale Quelldatei: {path}")
        require(0 < record["size"] <= MAX_FILE and SHA.fullmatch(record["sha"]),
                f"Ungültiger Git-Verweis: {path}")
        require(name not in blobs, f"Datei doppelt: {name}")
        blobs[name] = [record["size"], record["sha"]]
    require(REQUIRED <= blobs.keys(),
            "Lizenz oder Segment-API fehlt: pywizlight/segments.py und bulb.py benötigt.")
    require(len(blobs) <= 45, "Unerwartet viele Module.")
    sources = {}
    for name, (size, sha) in sorted(blobs.items()):
        item = get_json(f"{repo}/git/blobs/{sha}")
        require(item["encoding"] == "base64" and item["size"] == size and item["sha"] == sha,
                f"Ungültige Antwort zu {name}.")
        sources[name] = base64.b64decode(''.join(item["content"].split()), validate=True)
    return {**meta, "git_blobs": blobs}, sources


def adapt(name: str, original: bytes) -> bytes:
    """Change only package imports and the private default slot."""
    if name == "LICENSE":
        require(b"MIT License" in original[:250], "Andere Lizenz: bitte manuell prüfen.")
        return original
    require(MODULE.fullmatch(name) and name != 'cli.py', f"Unerwartetes Modul: {name}")
    text = original.decode("utf-8")
    text = re.sub(r"(?m)^([ \t]*from[ \t]+)pywizlight(?:\.|(?=[ \t]+import\b))",
                  r"\g<1>.", text)
    if name == "segments.py":
        text = re.sub(r"(?m)^(SEGMENT_SCENE_ID\s*(?::\s*int\s*)?=\s*)\d+\b",
                      r"\g<1>256", text)
        text = text.replace('Custom mode slot the steps are written to ("Custom Mode 3").',
                            'Private default: use slot 256 only.')
    tree = ast.parse(text, filename=name)
    compile(tree, name, 'exec')
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            require(node.level <= 1, f"Externer relativer Import: {name}")
            packages = [] if node.level else [node.module or ""]
        elif isinstance(node, ast.Import):
            packages = [alias.name for alias in node.names]
        else:
            continue
        for package in packages:
            require(package.split('.')[0] in sys.stdlib_module_names,
                    f"Nicht unterstützter Import {package!r} in {name}.")
    if name == "segments.py":
        require(any(isinstance(n, ast.ClassDef) and n.name == 'SegmentStep' for n in tree.body),
                "Segment-API fehlt: SegmentStep.")
    if name == "bulb.py":
        classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
        require({'PilotBuilder', 'wizlight'} <= classes.keys(), "PilotBuilder oder wizlight fehlt.")
        methods = {n.name: n for n in classes['PilotBuilder'].body if isinstance(n, ast.FunctionDef)}
        require({'__init__', 'set_pilot_message'} <= methods.keys(), "PilotBuilder-API fehlt.")
        args = methods['__init__'].args
        require(any(a.arg == 'segments' for a in args.args + args.kwonlyargs),
                "Segment-API fehlt: PilotBuilder(segments=...).")
        require({'send', 'async_close'} <= {n.name for n in classes['wizlight'].body
                                            if isinstance(n, ast.AsyncFunctionDef)},
                "wizlight.send/async_close fehlt.")
    return text.encode("utf-8")


def install(out: Path, meta: dict, originals: dict[str, bytes]) -> Path:
    """Write a new, immutable profile directory atomically."""
    sha = meta["sha"]
    require(SHA.fullmatch(sha), "Ungültige Commit-ID.")
    blobs = meta["git_blobs"]
    require(REQUIRED <= blobs.keys() and set(blobs) == set(originals),
            "Unvollständige Quellenauswahl oder fehlende Segment-API.")
    files = {}
    for name, data in sorted(originals.items()):
        require([len(data), git_blob(data)] == list(blobs[name]),
                f"Git-Prüfsumme stimmt nicht: {name}.")
        files[name] = adapt(name, data)
    hashes = {key: hashlib.sha256(data).hexdigest() for key, data in files.items()}
    manifest = {**meta, "format": 1, "slot": 256, "sha256": hashes}
    out.mkdir(exist_ok=True, parents=True)
    target = out / ("pywizlight_" + sha)
    require(not target.exists(), f"Profil existiert bereits, nicht geändert: {target}")
    with tempfile.TemporaryDirectory(prefix=".prepare-", dir=out) as tmp:
        root = Path(tmp) / "profile"
        root.mkdir()
        for name, data in files.items():
            (root / name).write_bytes(data)
        (root / "profile.json").write_bytes((json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode())
        root.rename(target)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', default='sbidy/pywizlight', help='Besitzer/Projekt')
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument('--pr', type=int, help='PR-Nummer im Basisprojekt')
    src.add_argument('--branch', help='Branch im gewählten Repository')
    src.add_argument('--commit', help='Vollständige Commit-ID')
    parser.add_argument('--expect', help='Explizit geprüfte, vollständige Commit-ID')
    parser.add_argument('--out', type=Path, default=DEFAULT_OUT, help='Zielordner _vendor')
    args = parser.parse_args()
    try:
        meta = resolve(args.repo, pr=args.pr, branch=args.branch, commit=args.commit)
        print(f"Quelle: https://github.com/{meta['repository']}/tree/{meta['sha']}")
        print("Commit:", meta["sha"])
        if args.expect is None:
            print("Keine Dateien geschrieben. Quellcode prüfen, dann denselben Befehl ergänzen um:")
            print("--expect", meta["sha"])
            return
        require(args.expect == meta['sha'], "Anderer Commit als erwartet. Nichts installiert.")
        dest = install(args.out, *download(meta))
        print(f"Profil vorbereitet: {dest}\nNur dieses neue Verzeichnis nach _vendor kopieren.")
    except HTTPError as err:
        parser.exit(1, f"GitHub: HTTP {err.code}. Quelle und API-Limit prüfen.\n")
    except (ValueError, KeyError, TypeError, SyntaxError, OSError) as err:
        parser.exit(1, f"Abbruch: {err}\n")


if __name__ == "__main__":
    main()
