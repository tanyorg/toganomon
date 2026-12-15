#!/usr/bin/env python3
"""Write maps/bundled-maps.sha256: the SHA-256 of every version the
repository has had of each bundled map's .json (maps/track3d-map-*.json),
from its git history and the working tree.

    tools/bundled_map_hashes.py           # write it
    tools/bundled_map_hashes.py --check   # exit 1 if a map as it is now is not listed

The Docker entrypoint reads it: a map in the output volume whose .json is
one of these is an earlier bundled map (not one made by hand), so the
container replaces it with the bundled map of its image. Run it after
changing a bundled map, and commit the file with the map.
"""
import argparse
import glob
import hashlib
import os
import subprocess
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
OUT = os.path.join(ROOT, "maps", "bundled-maps.sha256")
HEAD = "# SHA-256 of every bundled map .json there has been (tools/bundled_map_hashes.py)\n"


def git(*args):
    return subprocess.run(["git", "-C", ROOT, *args], check=True, capture_output=True).stdout


def history():
    """{(sha256, name)} of every committed version of maps/track3d-map-*.json."""
    out = set()
    commits = git("log", "--format=%H", "--", "maps/").decode().split()
    for c in commits:
        names = git("ls-tree", "--name-only", c, "maps/").decode().split()
        for path in names:
            name = os.path.basename(path)
            if name.startswith("track3d-map-") and name.endswith(".json"):
                blob = git("show", f"{c}:{path}")
                out.add((hashlib.sha256(blob).hexdigest(), name))
    return out


def working_tree():
    out = set()
    for p in glob.glob(os.path.join(ROOT, "maps", "track3d-map-*.json")):
        with open(p, "rb") as f:
            out.add((hashlib.sha256(f.read()).hexdigest(), os.path.basename(p)))
    return out


def render(pairs):
    return HEAD + "".join(f"{h}  {n}\n" for h, n in sorted(pairs, key=lambda x: (x[1], x[0])))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="only check that the file is up to date")
    args = ap.parse_args()
    try:
        with open(OUT, encoding="utf-8") as f:
            now = f.read()
    except FileNotFoundError:
        now = ""
    if args.check:
        # only the maps as they are now (a shallow clone has no history)
        listed = {tuple(l.split("  ", 1)) for l in now.splitlines() if l and not l.startswith("#")}
        missing = sorted(n for h, n in working_tree() if (h, n) not in listed)
        if missing:
            sys.exit(f"maps/bundled-maps.sha256 lacks {' '.join(missing)}: run tools/bundled_map_hashes.py")
        return
    text = render(history() | working_tree() | {tuple(l.split("  ", 1)) for l in now.splitlines() if l and not l.startswith("#")})
    if now != text:
        with open(OUT, "w", encoding="utf-8") as f:
            f.write(text)
    print(f"maps/bundled-maps.sha256: {text.count(chr(10)) - 1} hashes")


if __name__ == "__main__":
    main()
