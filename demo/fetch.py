"""Download the demo audio listed in sources.json (public domain / CC0, ~108 MB).

    python demo/fetch.py

Files go to demo/audio/ (ignored by git). Already-downloaded files are checked
and skipped, so the script can be re-run safely.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIO = HERE / "audio"
USER_AGENT = "audio-mosaic-demo-fetch/0.1 (+https://github.com/Darekorrre/audio-mosaic)"


def sha1(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(url: str, dest: Path, expected_sha1: str) -> None:
    if dest.exists() and sha1(dest) == expected_sha1:
        return
    tmp = dest.with_suffix(dest.suffix + ".part")
    for wait in (5, 20, 60, 120):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            break
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503):
                raise
            print(f"    server busy ({e.code}), retrying in {wait}s")
            time.sleep(wait)
    else:
        raise SystemExit(f"could not download {url}")
    if sha1(tmp) != expected_sha1:
        tmp.unlink()
        raise SystemExit(f"checksum mismatch for {dest.name}")
    tmp.replace(dest)
    time.sleep(1)  # be polite to Wikimedia


def main() -> None:
    for stream in (sys.stdout, sys.stderr):  # song titles may not fit the console encoding
        stream.reconfigure(errors="replace")
    src = json.loads((HERE / "sources.json").read_text(encoding="utf-8"))
    (AUDIO / "library").mkdir(parents=True, exist_ok=True)
    jobs = [(src["target"], AUDIO / "target.ogg")]
    jobs += [(s, AUDIO / "library" / f"{i:02d}.ogg") for i, s in enumerate(src["library"])]
    for n, (s, dest) in enumerate(jobs, 1):
        print(f"[{n}/{len(jobs)}] {s['file']}")
        download(s["url"], dest, s["sha1"])
    print(f"done: {AUDIO}")


if __name__ == "__main__":
    main()
