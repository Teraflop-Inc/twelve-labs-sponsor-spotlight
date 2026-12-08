"""Upload one local match video to TwelveLabs and wait until the asset is ready.

Run from backend/:
    TWELVELABS_API_KEY=tlk_... uv run python -m pre_processing.upload_asset PATH [--filename NAME]

Prints the new asset id. Put it in ``games.DEFAULT_GAMES`` and
``ingest_assets.ASSETS``, then run ``ingest_assets`` to index it.
"""
from __future__ import annotations

import argparse
import asyncio
import time

import jockey


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--filename", help="asset filename (defaults to the file's basename)")
    args = ap.parse_args()
    if not jockey.key_from_env():
        raise SystemExit(f"No TwelveLabs key found. Set {jockey.API_KEY_ENV_VAR}.")

    t0 = time.monotonic()

    def progress(done: int, total: int) -> None:
        print(f"[{time.monotonic() - t0:7.0f}s] reported {done}/{total} chunks", flush=True)

    asset_id = await jockey.upload_asset_file(args.path, args.filename, progress=progress)
    t1 = time.monotonic()
    print(f"UPLOADED asset_id={asset_id} in {t1 - t0:.0f}s; waiting for ready", flush=True)
    asset = await jockey.wait_for_asset(asset_id, timeout_s=7200)
    t2 = time.monotonic()
    hls = (asset.get("hls") or {}).get("manifest_url")
    print(
        f"ASSET {asset_id} status={asset.get('status')} after {t2 - t1:.0f}s more "
        f"(total {t2 - t0:.0f}s); hls={'yes' if hls else 'no'}",
        flush=True,
    )
    if asset.get("status") != "ready":
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
