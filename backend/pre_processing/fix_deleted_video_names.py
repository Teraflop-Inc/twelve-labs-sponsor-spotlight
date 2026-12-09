"""Rename fixture ``video`` values that name a deleted asset to the game's filename.

The player opens a saved moment by matching its ``video`` field to a store
video's filename (``frontend/src/components/Player.tsx``,
``resolveAssetByFilename``). Some fixtures were captured when TwelveLabs
reported the asset's storage key instead of its filename, so their ``video`` is
``<asset_id>.mp4`` (or an ``s3://…/<asset_id>.mp4`` URL). The five original
assets were deleted on 2026-11-24, so those ids match nothing.

``OLD_ASSET_IDS`` comes from the git history of ``games.py`` (the roster before
703a936 and before 8ed038e). Only ``video`` values that end in one of those ids
plus ``.mp4`` are touched; every other field is left as it is.

Usage (from backend/)::

    uv run python -m pre_processing.fix_deleted_video_names            # dry run
    uv run python -m pre_processing.fix_deleted_video_names --write
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import demo_cache
import games

#: Deleted asset id -> game id.
OLD_ASSET_IDS = {
    "6a21c1820ca24504b0499294": "mci-liv-2019",
    "6a21c1828f3198b7e05f988f": "mci-tot-2023",
    "6a21c1827dfcff1fd72ecb09": "ars-tot-2018",
    "6a21c1829bbec24cdc84d671": "liv-mun-2025",
    "6a21c1828aacd3a009715542": "tot-che-2024",
}

_OLD_NAME = re.compile(r"(?:^|/)(" + "|".join(OLD_ASSET_IDS) + r")\.mp4$")


def filename_for_old(value: str) -> str | None:
    """The game's current filename if ``value`` names a deleted asset, else None."""
    m = _OLD_NAME.search(value)
    if not m:
        return None
    game_id = OLD_ASSET_IDS[m.group(1)]
    return next(g["filename"] for g in games.DEFAULT_GAMES if g["id"] == game_id)


def rewrite(node: Any) -> int:
    """Rewrite ``video`` values in place; return how many changed."""
    n = 0
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "video" and isinstance(v, str):
                new = filename_for_old(v)
                if new is not None:
                    node[k] = new
                    n += 1
            else:
                n += rewrite(v)
    elif isinstance(node, list):
        for x in node:
            n += rewrite(x)
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="save changes (default: dry run)")
    args = ap.parse_args(argv)

    total = 0
    for path in sorted(Path(demo_cache.FIXTURE_DIR).rglob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        n = rewrite(data)
        if not n:
            continue
        total += n
        print(f"{path.relative_to(demo_cache.FIXTURE_DIR)}: {n} row(s)")
        if args.write:
            # Same serialization as demo_cache.save, so only the renamed values diff.
            path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
    print(f"{'rewrote' if args.write else 'would rewrite'} {total} row(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
