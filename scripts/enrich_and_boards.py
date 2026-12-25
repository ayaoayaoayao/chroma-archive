#!/usr/bin/env python3
"""
Enrich the 200-artwork archive with Public Domain Archive Studio taxonomy:
- color_tone (暖调 / 冷调 / 大地暖褐 / 中性黑白)
- color_subfamily (refined museum color names like 朱红 Crimson, 苔绿 Moss Sage, 灰蓝 Chambray...)
- motif (visual subject classification: 风景山水, 植物花卉, 织物纹样, 陶瓷器物, 人物肖像, 动物瑞兽, 叙事与宗教, 静物日常, 建筑空间, 器饰综合)
- era (1600 年前 / 1600–1799 / 1800–1899 / 1900 年后 / 年代不详)
- perceptual dHash duplicate audit

Also renders curated full-bleed color-soaked exhibition wall PNG posters into /boards/!
"""

from __future__ import annotations

import colorsys
import csv
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATA_FILE = DATA_DIR / "artworks.json"
BOARDS_DIR = ROOT / "boards"

# macOS fonts for crisp museum-editorial board posters
FONT_SANS_ZH = "/System/Library/Fonts/Hiragino Sans GB.ttc"
FONT_SERIF_EN_ITALIC = "/System/Library/Fonts/Supplemental/Georgia Italic.ttf"
FONT_SANS_EN = "/System/Library/Fonts/Avenir Next.ttc"
FONT_SANS_EN_ALT = "/System/Library/Fonts/HelveticaNeue.ttc"


def load_font(path: str, size: int, index: int = 0) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size=size, index=index)
    except Exception:
        return ImageFont.truetype(FONT_SANS_EN_ALT, size=size)


def dhash(img: Image.Image, hash_size: int = 8) -> int:
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = 0
    for b in diff.flatten():
        bits = (bits << 1) | int(bool(b))
    return bits


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def parse_era(date_str: str) -> str:
    if not date_str:
        return "年代不详"
    s = date_str.lower()
    if any(k in s for k in ["bce", "b.c.", "bc"]):
        return "1600 年前"
    # Extract 4-digit years
    years = [int(y) for y in re.findall(r"\b(1[0-9]{3}|20[0-2][0-9]|[1-9][0-9]{2})\b", s)]
    if years:
        y = years[0]
        if y < 1600:
            return "1600 年前"
        if y < 1800:
            return "1600–1799"
        if y < 1900:
            return "1800–1899"
        return "1900 年后"
    # Century match like "18th century"
    cm = re.search(r"(\d{1,2})(?:st|nd|rd|th)\s+century", s)
    if cm:
        c = int(cm.group(1))
        if c <= 16:
            return "1600 年前"
        if c <= 18:
            return "1600–1799"
        if c == 19:
            return "1800–1899"
        return "1900 年后"
    return "年代不详"


def classify_tone_and_sub(item: dict[str, Any]) -> tuple[str, str]:
    r, g, b = item["dominant_rgb"]
    h, l, s = colorsys.rgb_to_hls(r / 255.0, g / 255.0, b / 255.0)
    hue = h * 360.0
    fam = item["color_family"]

    if fam == "黑白灰":
        if l < 0.24:
            return "中性黑白", "炭黑 Charcoal"
        if l > 0.72:
            return "中性黑白", "米白 Ivory"
        return "中性黑白", "岩灰 Stone"

    if fam == "棕金暖调":
        if l < 0.26:
            return "大地暖褐", "深焙 Umber"
        if s < 0.28:
            return "大地暖褐", "灰褐 Taupe"
        return "大地暖褐", "古铜 Sepia"

    if fam == "红色系":
        if hue >= 325 or hue < 10:
            return "暖调", "玫瑰 Rose" if l > 0.56 else "朱红 Crimson"
        return "暖调", "绯红 Scarlet"

    if fam == "橙色系":
        if l < 0.48:
            return "暖调", "赤陶 Terracotta"
        if hue >= 28:
            return "暖调", "琥珀 Amber"
        return "暖调", "珊瑚 Coral"

    if fam == "黄色系":
        if s >= 0.42 and l >= 0.56:
            return "暖调", "明黄 Saffron"
        return "暖调", "赭金 Ochre Gold"

    if fam == "绿色系":
        if hue < 105:
            return "冷调", "橄榄 Olive"
        if s < 0.30:
            return "冷调", "苔绿 Moss Sage"
        return "冷调", "翠绿 Emerald"

    if fam == "青蓝系":
        if l < 0.34:
            return "冷调", "深海 Navy"
        if hue < 198:
            return "冷调", "青瓷 Turquoise" if s >= 0.45 else "灰蓝 Chambray"
        return "冷调", "钴蓝 Sky Cobalt"

    return "冷调", "鸢尾 Violet"


def classify_motif(item: dict[str, Any]) -> str:
    text = f"{item.get('title', '')} {item.get('type', '')} {item.get('medium', '')} {item.get('source_tag', '')} {item.get('department', '')}".lower()
    t_zh = item.get("type_zh", "")

    if t_zh == "织物/纹样" or any(k in text for k in ["textile", "curtain", "kimono", "robe", "carpet", "tapestry", "silk", "embroider", "brocade", "panel with", "cushion"]):
        return "织物纹样"
    if t_zh == "陶瓷/器物" or any(k in text for k in ["bowl", "vase", "dish", "jar", "plate", "cup", "teapot", "pitcher", "bottle", "caddy", "ewer", "porcelain", "ceramic", "celadon", "box", "flask", "vessel", "censer"]):
        return "陶瓷器物"
    if any(k in text for k in ["flower", "floral", "iris", "lotus", "lily", "lilies", "rose", "poppy", "botanical", "blossom", "tree", "trees", "plant", "plum", "peony", "bamboo", "sunflower", "orchids", "leaf", "leaves", "garden", "bouquet", "daffodil"]):
        return "植物花卉"
    if any(k in text for k in ["landscape", "mountain", "river", "sea", "seashore", "ocean", "lake", "pond", "wave", "bridge", "sunset", "hill", "valley", "forest", "field", "tide", "cliff", "snow", "waterfall", "stream", "coast", "harbor", "marsh", "canal", "marsh"]):
        return "风景山水"
    if any(k in text for k in ["horse", "bird", "parrot", "fish", "dragon", "tiger", "lion", "dog", "cat", "deer", "duck", "goose", "crane", "owl", "monkey", "elephant", "insect", "butterfly", "pheasant", "cock", "rooster"]):
        return "动物瑞兽"
    if any(k in text for k in ["portrait", "woman", "man", "girl", "boy", "self-portrait", "head of", "dancer", "mother", "child", "lady", "king", "queen", "emperor", "actor", "courtesan", "geisha", "musician"]):
        return "人物肖像"
    if any(k in text for k in ["virgin", "christ", "saint", "angel", "buddha", "deity", "shiva", "vishnu", "krishna", "madonna", "altarpiece", "passion", "myth", "apollo", "venus", "cupid", "god ", "goddess", "temple", "monk"]):
        return "叙事与宗教"
    if any(k in text for k in ["still life", "apples", "fruit", "peach", "grape", "lemon", "pear"]):
        return "静物日常"
    if any(k in text for k in ["window", "palace", "pavilion", "house", "street", "room", "interior", "arch", "door", "cathedral", "church"]):
        return "建筑空间"
    return "器饰综合"


def hex_to_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def render_board_poster(
    out_path: Path,
    title_main: str,
    title_accent: str,
    bg_hex: str,
    accent_hex: str,
    items: list[dict[str, Any]],
    cols: int = 6,
    rows: int = 3,
    subtitle: str = "public domain archive studio · cc0 1.0 · cma & met",
) -> None:
    """Render a gorgeous full-bleed color-soaked exhibition wall PNG poster."""
    W, H = 1920, 1140
    bg = hex_to_rgb(bg_hex)
    accent = hex_to_rgb(accent_hex)
    img = Image.new("RGB", (W, H), bg)
    draw = ImageDraw.Draw(img)

    # Soft vignette gradient to give subtle museum-wall depth
    y_idx = np.linspace(-1, 1, H)[:, None]
    x_idx = np.linspace(-1, 1, W)[None, :]
    rad = np.clip(np.sqrt(x_idx * x_idx * 0.7 + y_idx * y_idx * 0.9), 0, 1.3)
    shade = (1.0 - 0.16 * (rad ** 1.6))[:, :, None]
    arr = np.asarray(img, dtype=np.float32) * shade
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    draw = ImageDraw.Draw(img)

    pad_x = 120
    top_y = 66
    grid_top = 152
    grid_bottom = H - 86
    gap = 12

    # Determine light/dark text contrast against bg_hex
    lum = (0.299 * bg[0] + 0.587 * bg[1] + 0.114 * bg[2]) / 255.0
    title_fg = (242, 239, 232) if lum < 0.52 else (28, 27, 25)
    muted_fg = (196, 192, 184) if lum < 0.52 else (78, 76, 70)

    # Header: crisp main serif/sans + italic Georgia accent
    f_main = load_font(FONT_SANS_ZH, 46, index=0)
    f_italic = load_font(FONT_SERIF_EN_ITALIC, 52)
    f_hex = load_font(FONT_SANS_ZH, 18, index=0)
    f_sub = load_font(FONT_SANS_ZH, 15, index=0)

    draw.text((pad_x, top_y), title_main, font=f_main, fill=title_fg)
    bbox_main = draw.textbbox((pad_x, top_y), title_main, font=f_main)
    accent_x = bbox_main[2] + 18
    draw.text((accent_x, top_y - 2), title_accent, font=f_italic, fill=(224, 218, 206) if lum < 0.52 else (58, 55, 50))

    # Top-right ■ #HEX badge
    hex_label = f"{accent_hex.upper()}  ·  {len(items)} 件"
    hb = draw.textbbox((0, 0), hex_label, font=f_hex)
    hw = hb[2] - hb[0]
    rx = W - pad_x - hw
    ry = top_y + 24
    draw.rectangle([rx - 22, ry + 3, rx - 8, ry + 17], fill=accent, outline=(255, 255, 255, 80) if lum < 0.52 else (0, 0, 0))
    draw.text((rx, ry), hex_label, font=f_hex, fill=muted_fg)

    # Tight museum grid (uniform square-ish tiles filled edge-to-edge)
    avail_w = W - 2 * pad_x - gap * (cols - 1)
    avail_h = grid_bottom - grid_top - gap * (rows - 1)
    cell_w = avail_w // cols
    cell_h = avail_h // rows
    actual_grid_w = cell_w * cols + gap * (cols - 1)
    start_x = (W - actual_grid_w) // 2

    max_tiles = cols * rows
    picked = items[:max_tiles]
    for idx, it in enumerate(picked):
        r = idx // cols
        c = idx % cols
        x0 = start_x + c * (cell_w + gap)
        y0 = grid_top + r * (cell_h + gap)
        thumb_path = ROOT / it["thumb_path"]
        if not thumb_path.exists():
            continue
        with Image.open(thumb_path) as im:
            im = im.convert("RGB")
            tile = ImageOps.fit(im, (cell_w, cell_h), method=Image.Resampling.LANCZOS, centering=(0.5, 0.5))
            img.paste(tile, (x0, y0))

    # Subtle bottom colophon
    draw.text((start_x, H - 56), subtitle, font=f_sub, fill=muted_fg)
    count_note = f"{title_main} {title_accent}"
    cb = draw.textbbox((0, 0), count_note, font=f_sub)
    draw.text((start_x + actual_grid_w - (cb[2] - cb[0]), H - 56), count_note, font=f_sub, fill=muted_fg)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="JPEG", quality=88, optimize=True, progressive=True)


def main() -> None:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    meta = payload["meta"]
    items = payload["items"]

    # 1. Duplicate audit (exact + perceptual dHash)
    hashes: list[tuple[str, int]] = []
    near_dups: list[tuple[str, str, int]] = []
    seen_uids = set()
    exact_dups = 0
    for it in items:
        if it["uid"] in seen_uids:
            exact_dups += 1
        seen_uids.add(it["uid"])
        with Image.open(ROOT / it["thumb_path"]) as im:
            h = dhash(im)
        for prev_id, prev_h in hashes:
            dist = hamming(h, prev_h)
            if dist <= 4:
                near_dups.append((prev_id, it["archive_id"], dist))
        hashes.append((it["archive_id"], h))

    # 2. Enrich every artwork
    tone_counts: dict[str, int] = {}
    sub_counts: dict[str, int] = {}
    motif_counts: dict[str, int] = {}
    era_counts: dict[str, int] = {}
    aspect_counts: dict[str, int] = {}

    for it in items:
        tone, sub = classify_tone_and_sub(it)
        motif = classify_motif(it)
        era = parse_era(it.get("date", ""))
        it["color_tone"] = tone
        it["color_subfamily"] = sub
        it["motif"] = motif
        it["era"] = era
        it["aspect_bucket"] = it["orientation"]
        tone_counts[tone] = tone_counts.get(tone, 0) + 1
        sub_counts[sub] = sub_counts.get(sub, 0) + 1
        motif_counts[motif] = motif_counts.get(motif, 0) + 1
        era_counts[era] = era_counts.get(era, 0) + 1
        aspect_counts[it["orientation"]] = aspect_counts.get(it["orientation"], 0) + 1

    # 3. Build curated color-wall exhibition boards (modeled after reference screenshots!)
    def rgb_dist(a: list[int], b: tuple[int, int, int]) -> float:
        return ((a[0] - b[0]) ** 2 * 0.30 + (a[1] - b[1]) ** 2 * 0.59 + (a[2] - b[2]) ** 2 * 0.11) ** 0.5

    def pick_closest(pool: list[dict[str, Any]], target_hex: str, n: int = 18) -> list[dict[str, Any]]:
        t = hex_to_rgb(target_hex)
        # Prefer well-proportioned works so no ultra-thin scroll blurs inside a square tile
        balanced_pool = [x for x in pool if 0.50 <= float(x.get("aspect_ratio", 1.0)) <= 2.0]
        use_pool = balanced_pool if len(balanced_pool) >= n else pool
        ranked = sorted(use_pool, key=lambda x: rgb_dist(x["dominant_rgb"], t))
        return ranked[:n]

    board_specs = [
        {
            "id": "crimson_warm",
            "title_main": "朱红与织物",
            "title_accent": "Crimson",
            "bg_hex": "#4E201C",
            "accent_hex": "#B4463C",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] == "红色系" or x["motif"] == "织物纹样" and x["color_tone"] == "暖调"],
            "file": "boards/crimson_warm.jpg",
            "desc": "朱红漆器、织物刺绣与热烈暖调绘画",
        },
        {
            "id": "ochre_botanical",
            "title_main": "植物与赭金",
            "title_accent": "Ochre Gold",
            "bg_hex": "#4F4019",
            "accent_hex": "#C99A3B",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] in ("黄色系", "橙色系") and x["motif"] in ("植物花卉", "风景山水", "静物日常", "动物瑞兽")] + [x for x in items if x["color_family"] == "黄色系"],
            "file": "boards/ochre_botanical.jpg",
            "desc": "手绘植物图谱、日光花鸟与暖金纸感",
        },
        {
            "id": "terracotta_earth",
            "title_main": "赤陶与暖褐",
            "title_accent": "Terracotta",
            "bg_hex": "#472C1E",
            "accent_hex": "#C4703E",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] == "橙色系"],
            "file": "boards/terracotta_earth.jpg",
            "desc": "浮世绘、波斯细密画、陶土与琥珀暖光",
        },
        {
            "id": "moss_landscape",
            "title_main": "风景与苔绿",
            "title_accent": "Moss Sage",
            "bg_hex": "#1E3022",
            "accent_hex": "#5D805E",
            "cols": 6, "rows": 2,
            "pool": [x for x in items if x["color_family"] == "绿色系"],
            "file": "boards/moss_landscape.jpg",
            "desc": "印象派林地、自然植被与青苔草色",
        },
        {
            "id": "cobalt_sky",
            "title_main": "海天与钴蓝",
            "title_accent": "Sky Cobalt",
            "bg_hex": "#1A2E44",
            "accent_hex": "#3D6EA8",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] == "青蓝系"],
            "file": "boards/cobalt_sky.jpg",
            "desc": "塞尚静物、马奈泛舟、梵高柏树与青釉瓷器",
        },
        {
            "id": "umber_classics",
            "title_main": "古典与深焙",
            "title_accent": "Umber",
            "bg_hex": "#2A211B",
            "accent_hex": "#8D6846",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] == "棕金暖调"],
            "file": "boards/umber_classics.jpg",
            "desc": "古典油画、木器漆艺与沉稳旧纸色调",
        },
        {
            "id": "monochrome_ink",
            "title_main": "水墨与炭灰",
            "title_accent": "Charcoal",
            "bg_hex": "#1D1F21",
            "accent_hex": "#8A8E92",
            "cols": 6, "rows": 3,
            "pool": [x for x in items if x["color_family"] == "黑白灰"],
            "file": "boards/monochrome_ink.jpg",
            "desc": "版画线稿、青花瓷器、素描光影与米白纸本",
        },
    ]

    boards_meta = []
    for spec in board_specs:
        # Dedupe inside pool while preserving order
        seen_p = set()
        dedup_pool = []
        for x in spec["pool"]:
            if x["uid"] not in seen_p:
                seen_p.add(x["uid"])
                dedup_pool.append(x)
        needed = spec["cols"] * spec["rows"]
        picked = pick_closest(dedup_pool, spec["accent_hex"], n=needed)
        # Adjust rows cleanly if fewer than full rows
        actual_rows = max(1, (len(picked) + spec["cols"] - 1) // spec["cols"])
        picked = picked[: actual_rows * spec["cols"]]
        render_board_poster(
            ROOT / spec["file"],
            spec["title_main"],
            spec["title_accent"],
            spec["bg_hex"],
            spec["accent_hex"],
            picked,
            cols=spec["cols"],
            rows=actual_rows,
        )
        boards_meta.append({
            "id": spec["id"],
            "title_main": spec["title_main"],
            "title_accent": spec["title_accent"],
            "bg_hex": spec["bg_hex"],
            "accent_hex": spec["accent_hex"],
            "file": spec["file"],
            "desc": spec["desc"],
            "count": len(picked),
            "uids": [x["uid"] for x in picked],
        })
        print(f"[Board] Rendered {spec['file']} ({len(picked)} works)")

    # 4. Update meta & save artworks.json / artworks.js / artworks.csv
    meta["generated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    meta["color_tones"] = tone_counts
    meta["color_subfamilies"] = sub_counts
    meta["motifs"] = motif_counts
    meta["eras"] = era_counts
    meta["aspects"] = aspect_counts
    meta["audit"] = {
        "exact_duplicates": exact_dups,
        "near_duplicate_pairs": len(near_dups),
        "near_dup_examples": near_dups[:5],
    }
    meta["boards"] = boards_meta

    new_payload = {"meta": meta, "items": items}
    (DATA_DIR / "artworks.json").write_text(json.dumps(new_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / "artworks.js").write_text(
        "window.ART_ARCHIVE = " + json.dumps(new_payload, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )

    csv_fields = [
        "archive_id", "color_tone", "color_family", "color_subfamily",
        "dominant_hex", "palette", "motif", "era", "aspect_bucket",
        "title", "artist", "date", "museum", "department", "type_zh", "medium",
        "high_res_url", "museum_page_url", "preview_url", "thumb_path", "thumb_kb", "license",
    ]
    with (DATA_DIR / "artworks.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_fields)
        w.writeheader()
        for it in items:
            row = {k: it.get(k, "") for k in csv_fields}
            row["palette"] = " ".join(it["palette"])
            w.writerow(row)

    print("[Audit] exact_dups:", exact_dups, "| near_dups(dHash<=4):", len(near_dups), near_dups[:5])
    print("[Color tones]", tone_counts)
    print("[Motifs]", motif_counts)
    print("[Eras]", era_counts)


if __name__ == "__main__":
    main()
