"""
Build a complete, self-contained static GitHub Pages bundle (`_site/`) for AutoPlant Studio.

Generates:
  - _site/index.html & _site/404.html
  - _site/.nojekyll
  - _site/static/*           (styles.css, app.js)
  - _site/diagrams/*         (all 23 primary SVGs + dual-theme light/dark SVGs)
  - _site/api/catalog.json   (full catalog JSON matching /api/catalog)
  - _site/api/source/*.json  (per-diagram YAML/PUML/JSONL source snapshots for Studio viewer & Diff)
  - _site/api/export/autoplant_svgs.zip (pre-packaged vector archive for one-click download)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config.settings import Settings
from web.server import create_app


async def _export_static_bundle(out_dir: Path) -> None:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")

    settings = Settings()
    static_src = ROOT_DIR / "web" / "static"

    # 1. Entry HTML & static frontend assets (stamp data-static-host="true" to eliminate /api/catalog 404 probe)
    raw_index = (static_src / "index.html").read_text(encoding="utf-8")
    stamped_index = raw_index.replace(
        '<html lang="zh-CN"', '<html lang="zh-CN" data-static-host="true"', 1
    )
    (out_dir / "index.html").write_text(stamped_index, encoding="utf-8")
    (out_dir / "404.html").write_text(stamped_index, encoding="utf-8")
    shutil.copytree(static_src, out_dir / "static", dirs_exist_ok=True)
    tokens_src = ROOT_DIR / "design-tokens.json"
    if tokens_src.is_file():
        shutil.copy2(tokens_src, out_dir / "design-tokens.json")

    # 2. All rendered SVG diagrams
    if settings.OUTPUT_DIR.exists():
        shutil.copytree(settings.OUTPUT_DIR, out_dir / "diagrams", dirs_exist_ok=True)

    # 3. Query FastAPI ASGI app in-process for deterministic catalog, sources, and ZIP export
    app = create_app()
    transport = httpx.ASGITransport(app=app)
    api_dir = out_dir / "api"
    src_dir = api_dir / "source"
    exp_dir = api_dir / "export"
    src_dir.mkdir(parents=True, exist_ok=True)
    exp_dir.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(transport=transport, base_url="http://autoplant.local") as client:
        cat_resp = await client.get("/api/catalog")
        cat_resp.raise_for_status()
        catalog = cat_resp.json()

        # Strip volatile ?t=... query timestamps for deterministic static caching on GitHub Pages CDN
        for item in catalog.get("items", []):
            if item.get("svg_url"):
                item["svg_url"] = item["svg_url"].split("?")[0]
            if item.get("dark_svg_url"):
                item["dark_svg_url"] = item["dark_svg_url"].split("?")[0]
            dual = item.get("dual_svg_urls") or {}
            for k, v in list(dual.items()):
                if v:
                    dual[k] = v.split("?")[0]

        (api_dir / "catalog.json").write_text(
            json.dumps(catalog, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        th_resp = await client.get("/api/themes")
        th_resp.raise_for_status()
        themes_payload = th_resp.json()
        themes_api_dir = api_dir / "themes"
        themes_api_dir.mkdir(parents=True, exist_ok=True)
        (api_dir / "themes.json").write_text(
            json.dumps(themes_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        for th_rec in themes_payload.get("themes", []):
            tid = th_rec["id"]
            ts_resp = await client.get(f"/api/themes/{tid}/source")
            if ts_resp.status_code == 200:
                (themes_api_dir / f"{tid}.json").write_text(
                    json.dumps(ts_resp.json(), ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

        macros_resp = await client.get("/api/macros")
        if macros_resp.status_code == 200:
            (api_dir / "macros.json").write_text(
                json.dumps(macros_resp.json(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        for item in catalog.get("items", []):
            cat = item["category"]
            item_id = item["id"]
            s_resp = await client.get("/api/source", params={"category": cat, "id": item_id})
            s_resp.raise_for_status()
            (src_dir / f"{cat}__{item_id}.json").write_text(
                json.dumps(s_resp.json(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        zip_resp = await client.get(
            "/api/export/zip",
            params={"categories": "models,wbs,sequences,activity,mindmap,json", "include_dual": "true"},
        )
        zip_resp.raise_for_status()
        (exp_dir / "autoplant_svgs.zip").write_bytes(zip_resp.content)

    total = len(catalog.get("items", []))
    svg_count = sum(1 for _ in (out_dir / "diagrams").rglob("*.svg"))
    print(f"STATIC_SITE_OK items={total} svgs={svg_count} out={out_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build AutoPlant Studio static GitHub Pages site")
    parser.add_argument("--out", default="_site", help="Output directory (default: _site)")
    args = parser.parse_args()
    asyncio.run(_export_static_bundle((ROOT_DIR / args.out).resolve()))


if __name__ == "__main__":
    main()
