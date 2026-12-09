"""Attach the 5 curated Premier League assets (already uploaded to TwelveLabs)
to a dedicated Jockey knowledge store for the demo's pre-indexed footage path
(CWORK-1032), and poll until each item is indexed.

Run from backend/:
    TWELVELABS_API_KEY=tlk_... uv run python -m pre_processing.ingest_assets --plain

    # adopt an existing store into the manifest instead of creating one:
    ... uv run python -m pre_processing.ingest_assets --store-id ks_...
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from typing import Any

import games
import jockey

# Single source of truth for the manifest location — ``games`` reads it back to
# resolve knowledge-store item ids, so both must agree on the path.
MANIFEST = games.MANIFEST_PATH

STORE_NAME = "Sponsor Spotlight — PL Classics (enriched)"
# Use --plain (no ingestion_config) for the demo store. On 2026-12-08 every
# item in a store created with ENRICHMENT failed to index after 12 to 19
# minutes, with no error given: the full match three times (AV1 twice, H.264
# once) and a 20 minute clip once. The same clip indexed in 2.5 minutes in a
# store with no ingestion_config, and the full match in about 22 minutes.
# TwelveLabs had turned the description into a json_schema enrichment with
# "granularity": "shot".
STORE_NAME_PLAIN = "Sponsor Spotlight — PL Classics (plain)"
SPORT = "soccer"
# Soccer-aware enrichment: name every sponsor surface so the platform extracts
# brands at index time, but stay broad enough to catch small/partial/background
# logos (per Jockey docs: name the entities, start broad, don't over-constrain).
ENRICHMENT = (
    "This is a soccer (association football) broadcast. Extract every visible "
    "sponsor, advertiser, and brand and where each one appears. Sponsor surfaces "
    "in soccer broadcasts include: rotating and static perimeter LED advertising "
    "boards around the pitch; shirt-front sponsors; shirt-sleeve sponsors; kit "
    "manufacturer logos (e.g. Nike, adidas, Puma swooshes/marks); shorts and "
    "training-kit sponsors; stadium fascia, stand and tunnel signage; big-screen "
    "and scoreboard advertisements; goal-net, corner-flag and substitution-board "
    "branding; flash-interview and press-conference backdrops; broadcast graphics, "
    "lower-thirds, the scorebug and on-screen bug/ident overlays; and in-broadcast "
    "commercials. For each appearance capture the brand name, the surface/placement "
    "type, the broadcast context (open play, goal, celebration, replay, close-up, "
    "wide shot, pregame, halftime, postgame, substitution, commercial), and how "
    "prominent and legible the logo is. Include small, partial, briefly-visible, "
    "angled, or background logos — not only large foreground ones. Read and "
    "transcribe brand wordmarks even when only partially visible."
)

# asset_id -> human label. The original five assets were deleted from the
# account on 2026-11-24. Matches are re-uploaded one at a time with
# ``pre_processing.upload_asset``; add each new asset id here (and in
# ``games.DEFAULT_GAMES``) and re-run this script. Games not listed yet keep
# their manifest entries untouched.
ASSETS = {
    "6b18560a69edd3606d0171c9": "Arsenal v. Tottenham Hotspur (2018-12-02)",
    "6b188dd99ea3e3e0b33c0c6c": "Manchester City v. Liverpool (2019-01-03)",
    "6b188e1f0c6851a4ec302d75": "Manchester City v. Tottenham Hotspur (2023-12-03)",
    "6b188e661849d774d19ddd83": "Liverpool v. Manchester United (2025-01-05)",
    "6b188ea537d43bb54e13bd6a": "Tottenham Hotspur v. Chelsea (2024-12-08)",
}

_lock = asyncio.Lock()


def _now() -> str:
    return time.strftime("%H:%M:%S")


async def _write(state: dict[str, Any]) -> None:
    async with _lock:
        tmp = MANIFEST.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=2))
        tmp.replace(MANIFEST)


async def index_one(state: dict[str, Any], store_id: str, asset_id: str, label: str) -> None:
    try:
        # main() sets item_id only for an item that is live in this store, so a
        # re-run resumes waiting on it instead of attaching the asset twice.
        item_id = state["videos"][asset_id].get("item_id")
        if not item_id:
            item_id = await jockey.add_item(store_id, asset_id)
            state["videos"][asset_id].update(item_id=item_id, status="indexing")
            await _write(state)
            print(f"[{_now()}] INDEX start: {label} item={item_id}", flush=True)
        else:
            print(f"[{_now()}] INDEX resume: {label} item={item_id}", flush=True)
        item = await jockey.wait_for_item(store_id, item_id, timeout_s=10800)
        st = item.get("status")
        state["videos"][asset_id]["status"] = st
        await _write(state)
        print(f"[{_now()}] {'READY' if st=='ready' else 'FAILED ('+str(st)+')'}: {label}", flush=True)
    except Exception as e:  # noqa: BLE001
        state["videos"][asset_id].update(status="error", error=f"{type(e).__name__}: {e}")
        await _write(state)
        print(f"[{_now()}] ERROR: {label} -> {type(e).__name__}: {e}", flush=True)


def _load_state(store_name: str) -> dict[str, Any]:
    """The existing manifest, or a fresh one when there is none."""
    if MANIFEST.exists():
        state = json.loads(MANIFEST.read_text())
        state.setdefault("videos", {})
        return state
    return _fresh_state(store_name, None)


def _fresh_state(store_name: str, store_id: str | None) -> dict[str, Any]:
    return {
        "store_name": store_name,
        "knowledge_store_id": store_id,
        "source": "iconik-pl-classics",
        "sport": SPORT,
        "videos": {},
    }


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plain", action="store_true", help="create the store with no enrichment")
    ap.add_argument("--store-id", help="use this existing store instead of the manifest's")
    args = ap.parse_args()
    store_name = STORE_NAME_PLAIN if args.plain else STORE_NAME

    # Resolve the key BEFORE touching the manifest (gitignored, not recoverable
    # from git): an accidental keyless run used to wipe it and only then fail.
    if not jockey.key_from_env():
        raise SystemExit(
            f"No TwelveLabs key found. Set {jockey.API_KEY_ENV_VAR}.\n"
            f"Refusing to run: it would write {MANIFEST}."
        )

    # Incremental: reuse the manifest's store and items, add only assets that
    # are not attached yet, and leave entries for other games as they are.
    state = _load_state(store_name)
    if args.store_id and args.store_id != state.get("knowledge_store_id"):
        # Items are per store, so the old entries say nothing about this one.
        # Keep the old manifest beside it rather than overwrite it.
        if MANIFEST.exists() and state.get("knowledge_store_id"):
            old = MANIFEST.with_name(f"{MANIFEST.stem}.{state['knowledge_store_id']}.json")
            old.write_text(MANIFEST.read_text())
            print(f"[{_now()}] previous manifest kept at {old}", flush=True)
        ks = await jockey.get_knowledge_store(args.store_id)
        state = _fresh_state(ks.get("name") or store_name, args.store_id)
        await _write(state)
    store_id = state.get("knowledge_store_id")
    if not store_id:
        print(f"[{_now()}] Creating knowledge store '{store_name}'", flush=True)
        store_id = await jockey.create_knowledge_store(
            name=store_name,
            description=None if args.plain else ENRICHMENT,
            metadata={"demo": "sponsor-spotlight", "source": "iconik-pl-classics", "sport": SPORT},
        )
        state["knowledge_store_id"] = store_id
        await _write(state)
    print(f"[{_now()}] knowledge_store_id={store_id}", flush=True)

    live = {it.get("asset_id"): it for it in await jockey.list_items(store_id)}
    todo = []
    for a, l in ASSETS.items():
        entry = state["videos"].setdefault(a, {"label": l, "asset_id": a, "status": "pending"})
        it = live.get(a)
        if it:
            entry.update(item_id=it["_id"], status=it.get("status") or entry.get("status"))
            if entry["status"] == "ready":
                print(f"[{_now()}] already ready: {l} item={it['_id']}", flush=True)
                continue
        else:
            entry.pop("item_id", None)
            entry.pop("error", None)
            entry["status"] = "pending"
        todo.append((a, l))
    await _write(state)

    await asyncio.gather(*(index_one(state, store_id, a, l) for a, l in todo))

    ready = sum(1 for a in ASSETS if state["videos"][a].get("status") == "ready")
    print(f"[{_now()}] DONE: {ready}/{len(ASSETS)} ready. KS={store_id}", flush=True)
    print(f"[{_now()}] manifest: {MANIFEST}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
