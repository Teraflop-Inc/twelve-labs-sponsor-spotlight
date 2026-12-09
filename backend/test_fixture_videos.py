"""Every video filename a fixture names must be one of the roster's videos.

The player opens a saved moment by its ``video`` filename, so a fixture that
names a deleted asset (``6a21c1828aacd3a009715542.mp4``) can't open its match.
Fix with ``pre_processing.fix_deleted_video_names``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import demo_cache
import games

VIDEO_FILE = re.compile(r"\.(mp4|mov|mkv|webm|m4v)$", re.IGNORECASE)
KNOWN = {g["filename"] for g in games.DEFAULT_GAMES}
FIXTURES = sorted(Path(demo_cache.FIXTURE_DIR).rglob("*.json"))


def _video_values(node, out: list[str]) -> list[str]:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "video" and isinstance(v, str):
                out.append(v)
            else:
                _video_values(v, out)
    elif isinstance(node, list):
        for x in node:
            _video_values(x, out)
    return out


def test_roster_has_a_filename_per_game():
    assert all(g.get("filename") for g in games.DEFAULT_GAMES)
    assert len(KNOWN) == len(games.DEFAULT_GAMES), "two games share a filename"


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: str(p.relative_to(demo_cache.FIXTURE_DIR)))
def test_fixture_names_only_roster_videos(path: Path):
    values = _video_values(json.loads(path.read_text(encoding="utf-8")), [])
    unknown = sorted({v for v in values if VIDEO_FILE.search(v) and v not in KNOWN})
    assert not unknown, f"{path.name} names videos not in games.DEFAULT_GAMES: {unknown}"
