#!/usr/bin/env python3
"""
Collect 200 open-access CC0 public-domain museum artworks from:
- Cleveland Museum of Art (CMA)
- The Metropolitan Museum of Art (Met)

Stores ONLY lightweight JPEG thumbnails locally (max edge 480px)
and preserves online high-res original & museum page URLs.
Performs perceptual color extraction & classification into 8 families.
"""

from __future__ import annotations

import argparse
import colorsys
import csv
import io
import json
import math
import os
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import numpy as np
import requests
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
THUMBS_DIR = ROOT / "thumbs"
DATA_DIR = ROOT / "data"

USER_AGENT = "PDArtArchiveLocal/1.0 (personal inspiration board)"

COLOR_FAMILIES = [
    ("红色系", "red", "#C94038", "热烈、戏剧、节庆、焦糖朱红"),
    ("橙色系", "orange", "#D97530", "温暖、阳光、陶土、复古胶片"),
    ("黄色系", "yellow", "#D9AE30", "明快、希望、赭黄、日光纸感"),
    ("绿色系", "green", "#4A8258", "自然、生机、植物、青苔翠绿"),
    ("青蓝系", "blue", "#356A9B", "沉静、深海、天青、蓝白瓷韵"),
    ("紫色系", "purple", "#775599", "神秘、晚霞、优雅、鸢尾紫调"),
    ("棕金暖调", "warm-neutral", "#8D6846", "古典、沉稳、木质、旧纸暖金"),
    ("黑白灰", "monochrome", "#5D6268", "克制、版画、水墨、光影素描"),
]

FAMILY_ORDER = {name: i for i, (name, _, _, _) in enumerate(COLOR_FAMILIES)}
FAMILY_EN = {name: en for name, en, _, _ in COLOR_FAMILIES}


def make_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT})
    return s


def clean_text(val: Any) -> str:
    if val is None:
        return ""
    s = re.sub(r"\s+", " ", str(val)).strip()
    return s


def rgb_to_hex(rgb: tuple[int, int, int] | list[int] | np.ndarray) -> str:
    r, g, b = [max(0, min(255, int(round(float(x))))) for x in rgb]
    return f"#{r:02X}{g:02X}{b:02X}"


def classify_color(rgb: tuple[int, int, int], mean_sat: float | None = None) -> tuple[str, float, float, float]:
    """Classify an RGB color into one of the 8 Chinese inspiration-board families."""
    r, g, b = [c / 255.0 for c in rgb]
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    hue_deg = h * 360.0

    # Genuinely monochrome (ink, charcoal, etching, silver gelatin, ivory)
    if (mean_sat is not None and mean_sat < 0.09) or s < 0.08 or (l < 0.10 and s < 0.24) or (l > 0.93 and s < 0.18):
        return "黑白灰", round(hue_deg, 1), round(s, 3), round(l, 3)

    # Warm muted browns/ochres/aged paper -> 棕金暖调
    if 15 <= hue_deg <= 58 and ((l < 0.39 and s < 0.56) or (s < 0.24 and 0.22 <= l <= 0.78)):
        return "棕金暖调", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 342 <= hue_deg or hue_deg < 15:
        if s < 0.24 and l < 0.65:
            return "棕金暖调", round(hue_deg, 1), round(s, 3), round(l, 3)
        if l < 0.25 and s < 0.42:
            return "棕金暖调", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "红色系", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 15 <= hue_deg < 41:
        if s < 0.30 or l < 0.32:
            return "棕金暖调", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "橙色系", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 41 <= hue_deg < 70:
        if s < 0.24 or l < 0.38:
            return "棕金暖调", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "黄色系", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 70 <= hue_deg < 168:
        if s < 0.10:
            return "黑白灰", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "绿色系", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 168 <= hue_deg < 254:
        if s < 0.09:
            return "黑白灰", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "青蓝系", round(hue_deg, 1), round(s, 3), round(l, 3)
    if 254 <= hue_deg < 322:
        if s < 0.12:
            return "黑白灰", round(hue_deg, 1), round(s, 3), round(l, 3)
        return "紫色系", round(hue_deg, 1), round(s, 3), round(l, 3)
    # 322..342 magenta/rose
    if s < 0.18:
        return "黑白灰", round(hue_deg, 1), round(s, 3), round(l, 3)
    return "红色系", round(hue_deg, 1), round(s, 3), round(l, 3)


def kmeans_rgb(pixels: np.ndarray, k: int = 6, iters: int = 12, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Simple fast deterministic K-Means in RGB space."""
    rng = np.random.default_rng(seed)
    n = len(pixels)
    if n <= k:
        return pixels.astype(np.float32), np.ones(n, dtype=np.float32) / max(n, 1)

    # k-means++ style seeding for stable, vibrant clusters
    centers = np.empty((k, 3), dtype=np.float32)
    centers[0] = pixels[rng.integers(0, n)]
    for i in range(1, k):
        dists = np.min(np.sum((pixels[:, None, :] - centers[None, :i, :]) ** 2, axis=2), axis=1)
        total = dists.sum()
        if total <= 1e-6:
            centers[i] = pixels[rng.integers(0, n)]
        else:
            probs = dists / total
            centers[i] = pixels[rng.choice(n, p=probs)]

    labels = np.zeros(n, dtype=np.int32)
    for _ in range(iters):
        dists = np.sum((pixels[:, None, :] - centers[None, :, :]) ** 2, axis=2)
        new_labels = np.argmin(dists, axis=1)
        if np.array_equal(new_labels, labels):
            break
        labels = new_labels
        for j in range(k):
            mask = labels == j
            if np.any(mask):
                centers[j] = pixels[mask].mean(axis=0)

    counts = np.bincount(labels, minlength=k).astype(np.float32)
    weights = counts / counts.sum()
    return centers, weights


def extract_palette(img: Image.Image) -> dict[str, Any]:
    """Trim outer margins to ignore frames/mats, run K-Means, pick smart dominant color & 5-color palette."""
    rgb_img = img.convert("RGB")
    w, h = rgb_img.size
    # Trim 14% border so museum backdrops & wooden frames don't dominate color classification
    mx, my = int(w * 0.14), int(h * 0.14)
    cropped = rgb_img.crop((mx, my, max(mx + 1, w - mx), max(my + 1, h - my)))
    small = cropped.resize((96, 96), Image.Resampling.LANCZOS)
    arr = np.asarray(small, dtype=np.float32).reshape(-1, 3)

    # Subsample deterministically to max 4000 px for speed
    if len(arr) > 4000:
        step = len(arr) / 4000.0
        idx = np.floor(np.arange(4000) * step).astype(int)
        arr = arr[idx]

    centers, weights = kmeans_rgb(arr, k=6, iters=12, seed=42)
    order = np.argsort(-weights)
    centers = centers[order]
    weights = weights[order]

    # Build distinct top-5 palette
    palette_entries = []
    for c, wt in zip(centers, weights):
        if wt < 0.02:
            continue
        rgb_t = tuple(int(round(max(0, min(255, v)))) for v in c)
        hue, light, sat = colorsys.rgb_to_hls(*[v / 255.0 for v in rgb_t])
        palette_entries.append({
            "rgb": rgb_t,
            "hex": rgb_to_hex(rgb_t),
            "weight": float(wt),
            "sat": sat,
            "light": light,
            "hue": hue * 360.0,
        })

    # Choose dominant color:
    # Favor chromatic clusters when they have significant presence (>= 0.14)
    # so white paper margins / dark frames don't erase a vivid artwork's main color.
    dominant = palette_entries[0]
    best_score = -1.0
    for entry in palette_entries:
        sat = entry["sat"]
        light = entry["light"]
        wt = entry["weight"]
        is_extreme_bg = (light > 0.88 or light < 0.11) and sat < 0.22
        is_vivid = sat >= 0.20 and 0.14 <= light <= 0.84
        # Mild salience boost for chromatic artwork tones
        boost = 1.65 if is_vivid and wt >= 0.11 else (0.55 if is_extreme_bg else 1.0)
        score = wt * boost * (1.0 + sat * 0.65)
        if score > best_score:
            best_score = score
            dominant = entry

    # Compute overall average saturation across sampled artwork pixels
    mean_sat = float(np.mean([colorsys.rgb_to_hls(px[0]/255.0, px[1]/255.0, px[2]/255.0)[2] for px in arr[::4]]))
    dom_rgb = dominant["rgb"]
    dom_hex = dominant["hex"]
    family, hue_deg, sat, light = classify_color(dom_rgb, mean_sat=mean_sat)

    palette_hex = [e["hex"] for e in palette_entries[:5]]
    while len(palette_hex) < 5:
        palette_hex.append(dom_hex)

    return {
        "dominant_hex": dom_hex,
        "dominant_rgb": list(dom_rgb),
        "palette": palette_hex,
        "color_family": family,
        "color_family_en": FAMILY_EN[family],
        "hue": hue_deg,
        "saturation": sat,
        "lightness": light,
    }


def fetch_cma_candidates(session: requests.Session, limit_per_query: int = 28, max_queries: int | None = None) -> list[dict[str, Any]]:
    """Fetch diverse CC0 candidates from Cleveland Museum of Art."""
    queries = [
        {"type": "Painting", "q": "landscape", "skip": 0},
        {"type": "Painting", "q": "flowers", "skip": 0},
        {"type": "Painting", "q": "sea", "skip": 0},
        {"type": "Painting", "q": "blue", "skip": 0},
        {"type": "Painting", "q": "red", "skip": 0},
        {"type": "Painting", "q": "garden", "skip": 0},
        {"type": "Print", "q": "Hiroshige", "skip": 0},
        {"type": "Print", "q": "Hokusai", "skip": 0},
        {"type": "Print", "q": "poster", "skip": 0},
        {"type": "Print", "q": "botanical", "skip": 0},
        {"type": "Drawing", "q": "watercolor", "skip": 0},
        {"type": "Drawing", "q": "pastel", "skip": 0},
        {"type": "Textile", "q": "silk", "skip": 0},
        {"type": "Ceramic", "q": "porcelain", "skip": 0},
        {"type": "Ceramic", "q": "glaze", "skip": 0},
        {"type": "Painting", "q": "purple", "skip": 0},
        {"type": "Painting", "q": "green", "skip": 0},
        {"type": "Painting", "q": "yellow", "skip": 0},
        {"type": "Print", "q": "ink", "skip": 0},
        {"type": "Drawing", "q": "charcoal", "skip": 0},
        {"type": "Painting", "q": "sunset", "skip": 0},
        {"type": "Painting", "q": "gold", "skip": 0},
    ]
    seen_ids: set[int] = set()
    candidates: list[dict[str, Any]] = []
    base = "https://openaccess-api.clevelandart.org/api/artworks/"
    if max_queries:
        queries = queries[:max_queries]
    for q in queries:
        params = {
            "cc0": 1,
            "has_image": 1,
            "limit": limit_per_query,
            "skip": q["skip"],
            "type": q["type"],
            "q": q["q"],
        }
        try:
            r = session.get(base, params=params, timeout=20)
            r.raise_for_status()
            data = r.json().get("data", [])
        except Exception as e:
            print(f"[CMA warn] query {q}: {e}", file=sys.stderr)
            continue
        for item in data:
            cid = item.get("id")
            if not cid or cid in seen_ids:
                continue
            if item.get("share_license_status") != "CC0":
                continue
            images = item.get("images") or {}
            web_url = (images.get("web") or {}).get("url")
            print_url = (images.get("print") or {}).get("url") or web_url
            if not web_url or not print_url:
                continue
            title = clean_text(item.get("title"))
            if not title:
                continue
            creators = item.get("creators") or []
            artist = clean_text(creators[0].get("description") if creators else "") or clean_text(
                (item.get("culture") or [""])[0]
            ) or "佚名 / Unknown"
            # Shorten artist display nicely if it has long parenthetical
            artist_short = clean_text(creators[0].get("name") if creators and creators[0].get("name") else artist)
            seen_ids.add(cid)
            candidates.append({
                "uid": f"cma_{cid}",
                "museum": "克利夫兰艺术博物馆",
                "museum_short": "CMA",
                "accession": clean_text(item.get("accession_number")),
                "title": title,
                "artist": artist_short or artist,
                "artist_full": artist,
                "date": clean_text(item.get("creation_date")) or "年代不详",
                "medium": clean_text(item.get("technique")) or "",
                "type": clean_text(item.get("type")) or "Artwork",
                "department": clean_text(item.get("department")) or "",
                "culture": clean_text((item.get("culture") or [""])[0]),
                "preview_url": web_url,
                "high_res_url": print_url,
                "museum_page_url": clean_text(item.get("url")),
                "license": "CC0 公有领域",
                "source_tag": q["q"],
            })
    print(f"[CMA] Collected {len(candidates)} unique CC0 candidates.")
    return candidates


def fetch_met_candidates(session: requests.Session, max_per_query: int = 12, max_queries: int | None = None) -> list[dict[str, Any]]:
    """Fetch iconic CC0 highlights from The Metropolitan Museum of Art via /objects?departmentIds=..."""
    # Known iconic CC0 object IDs (verified live via /objects/{id})
    curated_ids: list[tuple[int, str]] = [
        (436535, "van_gogh"),   # Wheat Field with Cypresses
        (436524, "van_gogh"),   # Irises
        (436532, "van_gogh"),   # Self-Portrait with a Straw Hat
        (436528, "van_gogh"),   # Olive Trees
        (437133, "monet"),      # Bridge over a Pond of Water Lilies
        (437127, "monet"),      # Garden at Sainte-Adresse
        (438008, "monet"),      # Water Lilies
        (437122, "monet"),      # Bouquet of Sunflowers
        (45434, "hokusai"),     # Under the Wave off Kanagawa
        (45440, "hokusai"),     # Fine Wind, Clear Morning (Red Fuji)
        (437881, "vermeer"),    # Young Woman with a Water Pitcher
        (436155, "degas"),      # The Rehearsal of the Ballet Onstage
        (436144, "degas"),      # The Dance Class
        (437381, "redon"),      # Bouquet of Flowers
        (437384, "redon"),      # Etruscan Vase with Flowers
        (435882, "cezanne"),    # Still Life with Apples and a Pot of Primroses
        (437430, "renoir"),     # By the Seashore
        (437853, "turner"),     # The Grand Canal, Venice
        (436446, "gauguin"),    # Ia Orana Maria
        (437532, "seurat"),     # Study for A Sunday on La Grande Jatte
        (436947, "manet"),      # Boating
        (437305, "pissarro"),   # Boulevard Montmartre
        (435991, "corot"),      # Ville d'Avray
        (436838, "klee_or_pd"), # Check PD
        (438817, "klimt_or_pd"),# Check PD
        (436575, "el_greco"),   # View of Toledo
        (435809, "bruegel"),    # The Harvesters
        (437984, "rembrandt"),  # Aristotle with a Bust of Homer
        (435896, "chardin"),    # Soap Bubbles
        (436105, "david"),      # The Death of Socrates
        (436622, "hals"),       # Young Man and Woman in an Inn
        (437489, "ruisdael"),   # Wheat Fields
        (438011, "monet"),      # Poppy Field
        (437372, "redon"),      # Pandora
        (436530, "van_gogh"),   # First Steps
        (436527, "van_gogh"),   # Shoes
        (436533, "van_gogh"),   # Sunflowers / Oleanders
        (436531, "van_gogh"),   # Peasant Woman
        (437126, "monet"),      # La Grenouillère
        (437129, "monet"),      # The Manneporte
    ]

    # Department sampling for rich diversity (paintings, Asian art, prints/drawings, Islamic art)
    dept_plan = [
        (11, 80, "european_painting"),
        (6, 55, "asian_art"),
        (9, 45, "drawings_prints"),
        (14, 30, "islamic_art"),
    ]
    if max_queries:
        candidate_ids = curated_ids[: max_queries * 2]
    else:
        seen_ids = {oid for oid, _ in curated_ids}
        candidate_ids = list(curated_ids)
        rng = random.Random(2026)
        base_objs = "https://collectionapi.metmuseum.org/public/collection/v1/objects"
        for dept_id, count, tag in dept_plan:
            try:
                r = session.get(base_objs, params={"departmentIds": dept_id}, timeout=20)
                r.raise_for_status()
                all_ids = r.json().get("objectIDs") or []
                sample_ids = rng.sample(all_ids, min(count, len(all_ids)))
                for oid in sample_ids:
                    if oid not in seen_ids:
                        seen_ids.add(oid)
                        candidate_ids.append((oid, tag))
            except Exception as e:
                print(f"[Met warn] dept {dept_id}: {e}", file=sys.stderr)

    base_obj = "https://collectionapi.metmuseum.org/public/collection/v1/objects/"
    print(f"[Met] Fetching metadata for {len(candidate_ids)} candidate objects...")
    candidates: list[dict[str, Any]] = []

    def fetch_one(pair: tuple[int, str]) -> dict[str, Any] | None:
        oid, tag = pair
        try:
            r = requests.get(f"{base_obj}{oid}", headers={"User-Agent": USER_AGENT}, timeout=15)
            if r.status_code != 200:
                return None
            obj = r.json()
        except Exception:
            return None
        if not obj.get("isPublicDomain"):
            return None
        primary = clean_text(obj.get("primaryImage"))
        small = clean_text(obj.get("primaryImageSmall")) or primary
        if not primary:
            return None
        title = clean_text(obj.get("title"))
        if not title:
            return None
        artist = clean_text(obj.get("artistDisplayName")) or clean_text(obj.get("culture")) or "佚名 / Unknown"
        obj_url = clean_text(obj.get("objectURL")) or f"https://www.metmuseum.org/art/collection/search/{oid}"
        # Use direct images2.metmuseum.org URL only if redirect check resolves cleanly during download
        return {
            "uid": f"met_{oid}",
            "museum": "大都会艺术博物馆",
            "museum_short": "Met",
            "accession": clean_text(obj.get("accessionNumber")),
            "title": title,
            "artist": artist,
            "artist_full": clean_text(obj.get("artistDisplayBio")) and f"{artist} ({clean_text(obj.get('artistDisplayBio'))})" or artist,
            "date": clean_text(obj.get("objectDate")) or "年代不详",
            "medium": clean_text(obj.get("medium")) or "",
            "type": clean_text(obj.get("classification")) or clean_text(obj.get("objectName")) or "Artwork",
            "department": clean_text(obj.get("department")) or "",
            "culture": clean_text(obj.get("culture")) or "",
            "preview_url": small,
            "high_res_url": primary,
            "museum_page_url": obj_url,
            "license": "CC0 公有领域",
            "source_tag": tag,
        }

    with ThreadPoolExecutor(max_workers=10) as ex:
        for res in ex.map(fetch_one, candidate_ids):
            if res:
                candidates.append(res)

    print(f"[Met] Collected {len(candidates)} unique CC0 candidates.")
    return candidates


def download_and_analyze(item: dict[str, Any], thumb_dir: Path, max_edge: int = 480) -> dict[str, Any] | None:
    """Download preview image, save lightweight JPEG thumb, resolve final preview URL, extract palette."""
    thumb_path = thumb_dir / f"{item['uid']}.jpg"
    preview_url = item["preview_url"]
    img_bytes = None
    final_preview_url = preview_url

    if thumb_path.exists() and thumb_path.stat().st_size > 2000:
        try:
            with Image.open(thumb_path) as im:
                im.load()
                img = im.copy()
        except Exception:
            img = None
    else:
        img = None

    if img is None:
        for attempt in range(2):
            try:
                r = requests.get(
                    preview_url,
                    headers={"User-Agent": USER_AGENT},
                    timeout=25,
                    allow_redirects=True,
                )
                if r.status_code == 200 and len(r.content) > 2000:
                    ct = r.headers.get("Content-Type", "")
                    if "image" in ct or r.content[:2] == b"\xff\xd8" or r.content[:4] == b"\x89PNG":
                        img_bytes = r.content
                        final_preview_url = r.url  # captures images2.metmuseum.org directly
                        break
            except Exception:
                time.sleep(0.6)
        if not img_bytes:
            return None
        try:
            with Image.open(io.BytesIO(img_bytes)) as raw:
                raw = ImageOps.exif_transpose(raw).convert("RGB")
                orig_w, orig_h = raw.size
                if orig_w < 120 or orig_h < 120:
                    return None
                raw.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                raw.save(thumb_path, format="JPEG", quality=78, optimize=True, progressive=True)
                img = raw.copy()
        except Exception:
            return None
    else:
        orig_w, orig_h = img.size

    tw, th = img.size
    ratio = tw / th if th else 1.0
    if ratio > 1.18:
        orientation = "横构图"
    elif ratio < 0.85:
        orientation = "竖构图"
    else:
        orientation = "方构图"

    color_info = extract_palette(img)
    out = dict(item)
    out.update(color_info)
    out["preview_url"] = final_preview_url
    out["thumb_path"] = f"thumbs/{item['uid']}.jpg"
    out["thumb_width"] = tw
    out["thumb_height"] = th
    out["thumb_kb"] = round(thumb_path.stat().st_size / 1024.0, 1)
    out["aspect_ratio"] = round(ratio, 3)
    out["orientation"] = orientation
    return out


def normalize_type_zh(raw_type: str) -> str:
    t = raw_type.lower()
    if any(k in t for k in ["painting", "oil", "screen", "panel"]):
        return "绘画"
    if any(k in t for k in ["print", "woodblock", "lithograph", "etching", "engraving", "poster"]):
        return "版画/海报"
    if any(k in t for k in ["drawing", "watercolor", "pastel", "gouache", "sketch", "chalk"]):
        return "素描/水彩"
    if any(k in t for k in ["textile", "silk", "tapestry", "embroidery", "kimono", "garment", "costume", "carpet"]):
        return "织物/纹样"
    if any(k in t for k in ["ceramic", "porcelain", "pottery", "vase", "vessel", "earthenware", "stoneware", "jade"]):
        return "陶瓷/器物"
    if any(k in t for k in ["glass", "enamel", "mosaic"]):
        return "玻璃/珐琅"
    if any(k in t for k in ["manuscript", "book", "folio", "miniature", "scroll", "album"]):
        return "手稿/图谱"
    return "综合艺术"


def select_balanced(items: list[dict[str, Any]], target: int = 200) -> list[dict[str, Any]]:
    """Select `target` artworks balanced across color families & museum sources."""
    # Deduplicate by normalized title + artist
    deduped: list[dict[str, Any]] = []
    seen_keys: set[str] = set()
    for it in items:
        key = re.sub(r"[^a-z0-9]", "", (it["title"] + it["artist"]).lower())[:60]
        if key in seen_keys:
            continue
        seen_keys.add(key)
        deduped.append(it)

    buckets: dict[str, list[dict[str, Any]]] = {name: [] for name, _, _, _ in COLOR_FAMILIES}
    for it in deduped:
        buckets[it["color_family"]].append(it)

    # Inside each bucket, prefer diverse museum + higher saturation (for color families) & clear quality
    for name, lst in buckets.items():
        if name == "黑白灰":
            lst.sort(key=lambda x: (x["museum_short"] != "Met", x["saturation"], abs(x["lightness"] - 0.5)))
        else:
            lst.sort(key=lambda x: (-x["saturation"] * 0.7 - (0.15 if x["museum_short"] == "Met" else 0.0)))

    # Desired per-family soft quotas summing to 200
    quotas = {
        "红色系": 25,
        "橙色系": 24,
        "黄色系": 22,
        "绿色系": 26,
        "青蓝系": 32,
        "紫色系": 18,
        "棕金暖调": 29,
        "黑白灰": 24,
    }

    selected: list[dict[str, Any]] = []
    selected_uids: set[str] = set()

    # Pass 1: fill up to quota while alternating CMA / Met for balanced sources
    for name, q in quotas.items():
        cma_list = [x for x in buckets[name] if x["museum_short"] == "CMA"]
        met_list = [x for x in buckets[name] if x["museum_short"] == "Met"]
        picked = 0
        i = j = 0
        while picked < q and (i < len(cma_list) or j < len(met_list)):
            if j < len(met_list) and (picked % 2 == 0 or i >= len(cma_list)):
                cand = met_list[j]
                j += 1
            elif i < len(cma_list):
                cand = cma_list[i]
                i += 1
            else:
                break
            if cand["uid"] not in selected_uids:
                selected.append(cand)
                selected_uids.add(cand["uid"])
                picked += 1

    # Pass 2: if under target, fill remaining slots from leftover items prioritizing underrepresented families & Met/CMA balance
    if len(selected) < target:
        leftovers = [x for x in deduped if x["uid"] not in selected_uids]
        leftovers.sort(key=lambda x: (-x["saturation"] if x["color_family"] != "黑白灰" else x["saturation"]))
        for cand in leftovers:
            if len(selected) >= target:
                break
            selected.append(cand)
            selected_uids.add(cand["uid"])

    selected = selected[:target]

    # Sort nicely: color family order -> smooth Hue -> Lightness (rainbow gallery wall!)
    selected.sort(
        key=lambda x: (
            FAMILY_ORDER[x["color_family"]],
            x["lightness"] if x["color_family"] == "黑白灰" else x["hue"],
            -x["saturation"],
            x["lightness"],
        )
    )

    # Assign sequential archive IDs ART-001 .. ART-200 and clean zh type
    for idx, it in enumerate(selected, start=1):
        it["archive_id"] = f"ART-{idx:03d}"
        it["type_zh"] = normalize_type_zh(f"{it['type']} {it['medium']}")
    return selected


def cleanup_unused_thumbs(selected: list[dict[str, Any]], thumb_dir: Path) -> None:
    keep = {Path(it["thumb_path"]).name for it in selected}
    removed = 0
    for f in thumb_dir.glob("*.jpg"):
        if f.name not in keep:
            f.unlink()
            removed += 1
    if removed:
        print(f"[Cleanup] Removed {removed} unselected temp thumbnails so only final {len(selected)} remain.")


def write_outputs(selected: list[dict[str, Any]]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    total_kb = sum(it["thumb_kb"] for it in selected)
    family_counts = {}
    museum_counts = {}
    type_counts = {}
    for it in selected:
        family_counts[it["color_family"]] = family_counts.get(it["color_family"], 0) + 1
        museum_counts[it["museum"]] = museum_counts.get(it["museum"], 0) + 1
        type_counts[it["type_zh"]] = type_counts.get(it["type_zh"], 0) + 1

    meta = {
        "title": "公有领域视觉灵感档案库",
        "count": len(selected),
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_thumb_mb": round(total_kb / 1024.0, 2),
        "avg_thumb_kb": round(total_kb / max(1, len(selected)), 1),
        "color_families": [
            {
                "name": name,
                "key": en,
                "swatch": sw,
                "mood": mood,
                "count": family_counts.get(name, 0),
            }
            for name, en, sw, mood in COLOR_FAMILIES
        ],
        "museums": museum_counts,
        "types": type_counts,
    }

    payload = {"meta": meta, "items": selected}
    (DATA_DIR / "artworks.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / "artworks.js").write_text(
        "window.ART_ARCHIVE = " + json.dumps(payload, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    csv_fields = [
        "archive_id",
        "color_family",
        "dominant_hex",
        "palette",
        "title",
        "artist",
        "date",
        "museum",
        "type_zh",
        "medium",
        "orientation",
        "high_res_url",
        "museum_page_url",
        "preview_url",
        "thumb_path",
        "thumb_kb",
        "license",
    ]
    with (DATA_DIR / "artworks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for it in selected:
            row = {k: it.get(k, "") for k in csv_fields}
            row["palette"] = " ".join(it["palette"])
            w.writerow(row)

    print(f"[Saved] {len(selected)} artworks | local thumbs total: {meta['total_thumb_mb']} MB (avg {meta['avg_thumb_kb']} KB/img)")
    print("[Color distribution]", family_counts)
    print("[Museum distribution]", museum_counts)
    print("[Type distribution]", type_counts)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=200)
    parser.add_argument("--sample-only", action="store_true", help="Only fetch and test 4 sample artworks")
    args = parser.parse_args()

    THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    session = make_session()
    if args.sample_only:
        print("=== SAMPLE TEST MODE (2 CMA + 2 Met) ===")
        cma = fetch_cma_candidates(session, limit_per_query=2, max_queries=2)[:2]
        met = fetch_met_candidates(session, max_per_query=2, max_queries=2)[:2]
        pool = cma + met
        results = []
        for it in pool:
            r = download_and_analyze(it, THUMBS_DIR)
            if r:
                results.append(r)
                print(json.dumps({
                    "uid": r["uid"],
                    "title": r["title"],
                    "museum": r["museum"],
                    "color_family": r["color_family"],
                    "dominant_hex": r["dominant_hex"],
                    "palette": r["palette"],
                    "thumb_kb": r["thumb_kb"],
                    "thumb_size": f"{r['thumb_width']}x{r['thumb_height']}",
                    "high_res_url": r["high_res_url"][:70],
                }, ensure_ascii=False))
        return

    cma_cands = fetch_cma_candidates(session, limit_per_query=22)
    met_cands = fetch_met_candidates(session, max_per_query=14)
    all_cands = cma_cands + met_cands
    random.Random(2026).shuffle(all_cands)

    # Cap candidate downloads to ~380 so we have plenty for color balancing without over-fetching
    # Prioritize balanced mix of CMA (~200) and Met (~180)
    cma_pick = [x for x in all_cands if x["museum_short"] == "CMA"][:220]
    met_pick = [x for x in all_cands if x["museum_short"] == "Met"][:220]
    work_list = cma_pick + met_pick
    print(f"[Download] Processing {len(work_list)} candidates (CMA={len(cma_pick)}, Met={len(met_pick)})...")

    processed: list[dict[str, Any]] = []
    done = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        futures = {ex.submit(download_and_analyze, it, THUMBS_DIR): it["uid"] for it in work_list}
        for fut in as_completed(futures):
            done += 1
            res = fut.result()
            if res:
                processed.append(res)
            if done % 40 == 0 or done == len(work_list):
                print(f"  Progress: {done}/{len(work_list)} | valid: {len(processed)}")

    selected = select_balanced(processed, target=args.target)
    cleanup_unused_thumbs(selected, THUMBS_DIR)
    write_outputs(selected)


if __name__ == "__main__":
    main()
