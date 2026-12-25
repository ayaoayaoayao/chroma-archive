#!/usr/bin/env python3
"""
Targeted top-up script to balance rare color families (especially 红色系, 紫色系, 青蓝系, 绿色系, 黄色系)
by fetching vibrant CC0 artworks from CMA and swapping out excess 棕金暖调 / 橙色系 entries.
Keeps final count at exactly 200 artworks with balanced 8-family spectrum.
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_artworks as ca

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "artworks.json"
THUMBS_DIR = ROOT / "thumbs"


def fetch_targeted_cma(session, existing_uids: set[str]) -> list[dict]:
    queries = [
        # Purple / Violet / Lavender / Plum
        {"q": "violet", "limit": 45},
        {"q": "purple", "limit": 45},
        {"q": "lavender", "limit": 30},
        {"q": "iris", "limit": 35},
        {"q": "wisteria", "limit": 25},
        {"q": "amethyst", "limit": 20},
        {"q": "plum", "limit": 25},
        # Red / Crimson / Scarlet / Vermilion / Rose
        {"q": "crimson", "limit": 40},
        {"q": "scarlet", "limit": 35},
        {"q": "poppy", "limit": 35},
        {"q": "vermilion", "limit": 30},
        {"q": "magenta", "limit": 25},
        {"q": "rose", "limit": 40},
        {"q": "coral", "limit": 30},
        {"q": "pink", "limit": 40},
        {"q": "lacquer red", "limit": 25},
        # Blue / Teal / Cobalt / Indigo / Turquoise
        {"q": "cobalt", "limit": 40},
        {"q": "indigo", "limit": 35},
        {"q": "turquoise", "limit": 35},
        {"q": "azure", "limit": 25},
        {"q": "blue and white", "limit": 35},
        # Green / Emerald / Jade / Celadon
        {"q": "emerald", "limit": 35},
        {"q": "celadon", "limit": 35},
        {"q": "jade", "limit": 35},
        {"q": "foliage", "limit": 35},
        # Yellow / Lemon / Canary / Mustard
        {"q": "sunflower", "limit": 30},
        {"q": "yellow", "limit": 45},
        {"q": "daffodil", "limit": 25},
    ]
    base = "https://openaccess-api.clevelandart.org/api/artworks/"
    seen = set(existing_uids)
    out = []
    for q in queries:
        params = {"cc0": 1, "has_image": 1, "limit": q["limit"], "q": q["q"]}
        try:
            r = session.get(base, params=params, timeout=20)
            r.raise_for_status()
            data = r.json().get("data", [])
        except Exception as e:
            print(f"[CMA warn] {q}: {e}", file=sys.stderr)
            continue
        for item in data:
            cid = item.get("id")
            uid = f"cma_{cid}"
            if not cid or uid in seen or item.get("share_license_status") != "CC0":
                continue
            images = item.get("images") or {}
            web_url = (images.get("web") or {}).get("url")
            print_url = (images.get("print") or {}).get("url") or web_url
            if not web_url or not print_url:
                continue
            title = ca.clean_text(item.get("title"))
            if not title:
                continue
            t = (item.get("type") or "").lower()
            # Keep visually rich media (avoid tiny coins/weapons/tools)
            if any(skip in t for skip in ["coin", "medal", "arms", "armor", "jewelry", "seal", "weapon"]):
                continue
            creators = item.get("creators") or []
            artist = ca.clean_text(creators[0].get("description") if creators else "") or ca.clean_text(
                (item.get("culture") or [""])[0]
            ) or "佚名 / Unknown"
            artist_short = ca.clean_text(creators[0].get("name") if creators and creators[0].get("name") else artist)
            seen.add(uid)
            out.append({
                "uid": uid,
                "museum": "克利夫兰艺术博物馆",
                "museum_short": "CMA",
                "accession": ca.clean_text(item.get("accession_number")),
                "title": title,
                "artist": artist_short or artist,
                "artist_full": artist,
                "date": ca.clean_text(item.get("creation_date")) or "年代不详",
                "medium": ca.clean_text(item.get("technique")) or "",
                "type": ca.clean_text(item.get("type")) or "Artwork",
                "department": ca.clean_text(item.get("department")) or "",
                "culture": ca.clean_text((item.get("culture") or [""])[0]),
                "preview_url": web_url,
                "high_res_url": print_url,
                "museum_page_url": ca.clean_text(item.get("url")),
                "license": "CC0 公有领域",
                "source_tag": q["q"],
            })
    print(f"[Top-up] Found {len(out)} new targeted CMA candidates.")
    return out


def main() -> None:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    existing = payload["items"]
    existing_uids = {it["uid"] for it in existing}

    session = ca.make_session()
    new_cands = fetch_targeted_cma(session, existing_uids)
    # Limit downloads to max 220 diverse targeted items for speed
    import random
    random.Random(99).shuffle(new_cands)
    new_cands = new_cands[:220]

    print(f"[Top-up] Downloading & analyzing {len(new_cands)} candidates...")
    new_valid = []
    done = 0
    with ThreadPoolExecutor(max_workers=14) as ex:
        futs = [ex.submit(ca.download_and_analyze, it, THUMBS_DIR) for it in new_cands]
        for fut in as_completed(futs):
            done += 1
            res = fut.result()
            if res:
                new_valid.append(res)
            if done % 40 == 0 or done == len(new_cands):
                print(f"  Progress: {done}/{len(new_cands)} | valid: {len(new_valid)}")

    # Combine existing + new valid and pick balanced 200!
    combined = existing + new_valid
    by_fam = {}
    for x in combined:
        by_fam[x["color_family"]] = by_fam.get(x["color_family"], 0) + 1
    print("[Pool before balancing]", by_fam)

    selected = ca.select_balanced(combined, target=200)
    ca.cleanup_unused_thumbs(selected, THUMBS_DIR)
    ca.write_outputs(selected)


if __name__ == "__main__":
    main()
