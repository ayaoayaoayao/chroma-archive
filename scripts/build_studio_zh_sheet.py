#!/usr/bin/env python3
"""
Rebuild a target Google Sheet with the harmonious Chinese Archive Studio layout
(Noto Serif SC + Noto Sans SC), bilingual titles (中文主名 + 英文原名),
audited motif/type labels, and dark museum-style paginated Gallery Wall contact sheet.

Usage:
  ART_ARCHIVE_SHEET_ID=<YOUR_SPREADSHEET_ID> python3 scripts/build_studio_zh_sheet.py
  # or pass the spreadsheet ID as the first CLI argument.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "artworks.json"
DEFAULT_SHEET_ID = os.environ.get("ART_ARCHIVE_SHEET_ID", "")

FAMILY_SOFT_BG = {
    "红色系": "#F4D6D4",
    "橙色系": "#F8DFC9",
    "黄色系": "#F7EBC2",
    "绿色系": "#D5E8D8",
    "青蓝系": "#D2E2F0",
    "棕金暖调": "#E7DDD2",
    "黑白灰": "#E2E2DE",
}

TONE_SOFT_BG = {
    "暖调": "#FBE3CE",
    "冷调": "#D6E5F1",
    "大地暖褐": "#E5DACD",
    "中性黑白": "#E4E4E0",
}


def hex_to_rgb01(h: str) -> dict[str, float]:
    h = h.lstrip("#")
    return {
        "red": int(h[0:2], 16) / 255.0,
        "green": int(h[2:4], 16) / 255.0,
        "blue": int(h[4:6], 16) / 255.0,
    }


def contrast_fg(h: str) -> dict[str, float]:
    h = h.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    return hex_to_rgb01("#171A20" if lum > 0.56 else "#FAF9F6")


def run_gsheets(*args: str, retries: int = 4) -> str:
    cmd = ["gsheets", *args]
    for attempt in range(retries):
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            return res.stdout
        err = res.stderr or res.stdout
        if ("429" in err or "RATE_LIMIT_EXCEEDED" in err or "quota" in err.lower()) and attempt < retries - 1:
            wait_s = 12 * (attempt + 1)
            print(f"[Retry {attempt + 1}] Rate limit hit, waiting {wait_s}s...", file=sys.stderr)
            time.sleep(wait_s)
            continue
        print(f"[ERROR] {' '.join(cmd)}\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}", file=sys.stderr)
        sys.exit(res.returncode)
    return ""


def raw_batch(sheet_id: str, reqs: list[dict[str, Any]], chunk_size: int = 350) -> None:
    for start in range(0, len(reqs), chunk_size):
        chunk = reqs[start : start + chunk_size]
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
            json.dump({"requests": chunk}, tf, ensure_ascii=False)
            tf_path = tf.name
        run_gsheets("mutate", "raw-batch", sheet_id, "-f", tf_path)
        print(f"  raw-batch {start + 1}..{min(start + chunk_size, len(reqs))}/{len(reqs)}")


def cell_fmt(
    sid: int, r0: int, r1: int, c0: int, c1: int,
    bg: str | None = None, fg: str | None = None,
    bold: bool = False, italic: bool = False, font_size: int = 9,
    font_family: str = "Noto Sans SC",
    halign: str | None = None, valign: str = "MIDDLE",
    wrap: str | None = None, num_fmt: tuple[str, str] | None = None,
) -> dict[str, Any]:
    uf: dict[str, Any] = {}
    fields: list[str] = []
    if bg is not None:
        uf["backgroundColor"] = hex_to_rgb01(bg)
        fields.append("userEnteredFormat.backgroundColor")
    tf: dict[str, Any] = {"fontFamily": font_family, "fontSize": font_size, "bold": bold, "italic": italic}
    if fg is not None:
        tf["foregroundColor"] = hex_to_rgb01(fg)
    uf["textFormat"] = tf
    fields.append("userEnteredFormat.textFormat")
    if halign:
        uf["horizontalAlignment"] = halign
        fields.append("userEnteredFormat.horizontalAlignment")
    if valign:
        uf["verticalAlignment"] = valign
        fields.append("userEnteredFormat.verticalAlignment")
    if wrap:
        uf["wrapStrategy"] = wrap
        fields.append("userEnteredFormat.wrapStrategy")
    if num_fmt:
        uf["numberFormat"] = {"type": num_fmt[0], "pattern": num_fmt[1]}
        fields.append("userEnteredFormat.numberFormat")
    return {
        "repeatCell": {
            "range": {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1},
            "cell": {"userEnteredFormat": uf},
            "fields": ",".join(fields),
        }
    }


def set_col_w(sid: int, c0: int, c1: int, px: int) -> dict[str, Any]:
    return {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": c0, "endIndex": c1}, "properties": {"pixelSize": px}, "fields": "pixelSize"}}


def set_row_h(sid: int, r0: int, r1: int, px: int) -> dict[str, Any]:
    return {"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "ROWS", "startIndex": r0, "endIndex": r1}, "properties": {"pixelSize": px}, "fields": "pixelSize"}}


def merge(sid: int, r0: int, r1: int, c0: int, c1: int) -> dict[str, Any]:
    return {"mergeCells": {"range": {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}, "mergeType": "MERGE_ALL"}}


def main() -> None:
    sheet_id = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SHEET_ID
    if not sheet_id:
        print("Error: please pass spreadsheet ID as arg or set ART_ARCHIVE_SHEET_ID env var.", file=sys.stderr)
        sys.exit(1)
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    meta = payload["meta"]
    items = payload["items"]
    n = len(items)
    audit = meta.get("audit", {})
    print(f"[Studio ZH] Rebuilding {sheet_id} with {n} bilingual artworks...")

    run_gsheets("mutate", "rename", sheet_id, "公有领域视觉档案库（200件 · 中英对照色彩索引）")

    # Inspect current sheets and create fresh clean tab IDs 301/302/303 (rename sheet 0 to 总览看板)
    info = json.loads(run_gsheets("readonly", "info", sheet_id, "--json"))
    dash_sid = info["sheets"][0]["properties"].get("sheetId", 0)
    existing_ids = {s["properties"].get("sheetId", 0) for s in info["sheets"]}

    setup_reqs: list[dict[str, Any]] = []
    # Delete all stale charts on every sheet
    for sh in info.get("sheets", []):
        for ch in sh.get("charts", []):
            cid = ch.get("chartId")
            if cid is not None:
                setup_reqs.append({"deleteEmbeddedObject": {"objectId": cid}})

    # Rename sheet 0 -> 总览看板
    setup_reqs.append({"updateSheetProperties": {"properties": {"sheetId": dash_sid, "title": "总览看板", "gridProperties": {"rowCount": 48, "columnCount": 14}}, "fields": "title,gridProperties.rowCount,gridProperties.columnCount"}})
    setup_reqs.append({"unmergeCells": {"range": {"sheetId": dash_sid, "startRowIndex": 0, "endRowIndex": 48, "startColumnIndex": 0, "endColumnIndex": 14}}})

    # Add fresh clean tabs (avoid stale merges/formatting from v1/v2!)
    for sid, title, rows, cols, hide_grid in [
        (301, "画廊墙", 68, 12, True),
        (302, "主档案目录", n + 10, 27, False),
        (303, "色系与审计", 32, 6, False),
    ]:
        if sid not in existing_ids:
            setup_reqs.append({"addSheet": {"properties": {"sheetId": sid, "title": title, "gridProperties": {"rowCount": rows, "columnCount": cols, "hideGridlines": hide_grid}}}})

    # Delete previous v2 English-named tabs cleanly
    for old_sid in (101, 102, 201, 202, 203):
        if old_sid in existing_ids:
            setup_reqs.append({"deleteSheet": {"sheetId": old_sid}})

    raw_batch(sheet_id, setup_reqs)
    run_gsheets("mutate", "clear", sheet_id, "总览看板!A1:N48")

    # ---------------- TAB 3: 主档案目录 (302) ----------------
    cat_last_row = n + 2
    cat_rows: list[list[Any]] = [
        ["公有领域主档案", "", "", "", "", "中英对照色彩与主题目录（200 件 CC0 馆藏 · 勾选「显示 / 收藏」可筛选和标记灵感）"] + [""] * 21,
        [
            "显示", "收藏", "当前可见", "预览图", "编号",
            "中文标题", "英文原名", "作者 / 来源", "博物馆",
            "冷暖调", "色系", "细色名",
            "主色 1", "主色 2", "主色 3", "主色 4", "主色 5",
            "主题母题", "作品类型", "年代", "年代分期", "构图",
            "材质工艺", "馆藏部门", "高清原图", "馆藏页面", "授权 / 笔记",
        ],
    ]
    for i, it in enumerate(items):
        r = 3 + i
        p = (it["palette"] + [it["dominant_hex"]] * 5)[:5]
        prev = it["preview_url"].replace('"', '""')
        hi = it["high_res_url"].replace('"', '""')
        pg = it["museum_page_url"].replace('"', '""')
        cat_rows.append([
            True,
            False,
            f"=AND(A{r}=TRUE)",
            f'=IMAGE("{prev}", 1)',
            it["archive_id"],
            it.get("title_zh") or it["title"],
            it["title"],
            it.get("artist_zh") or it["artist"],
            it["museum"],
            it["color_tone"],
            it["color_family"],
            it["color_subfamily"],
            p[0], p[1], p[2], p[3], p[4],
            it["motif"],
            it["type_zh"],
            it.get("date_zh") or it["date"],
            it["era"],
            it["aspect_bucket"],
            it.get("medium_zh") or it["medium"] or "见馆藏页",
            it["department"] or "综合",
            f'=HYPERLINK("{hi}", "高清原图 ↗")',
            f'=HYPERLINK("{pg}", "馆藏页面 ↗")',
            it["license"],
        ])

    # ---------------- TAB 2: 画廊墙 (301) — Dark museum contact sheet! ----------------
    # 4 cols × 10 rows = 40 plates/page, 5 pages total
    # Per plate (3 cols × 6 rows incl spacer):
    #   r+0: Preview (=IMAGE)
    #   r+1: 中文标题
    #   r+2: 英文原名 (subtle muted italic)
    #   r+3: 作者 · 年代 · 主题
    #   r+4: [主色 HEX] [细色名] [高清原图 ↗]
    #   r+5: spacer
    gal_rows: list[list[Any]] = [[""] * 12 for _ in range(5 + 10 * 6)]
    gal_rows[0][0] = "画廊墙 · 深色分页实时联系表"
    gal_rows[0][9] = '="第 " & (($J$2-1)*40+1) & "–" & MIN($J$2*40, ' + str(n) + ') & " 件 / 共 ' + str(n) + ' 件"'
    gal_rows[1][0] = "首次打开如预览图显示 #REF!，请点一次顶部「允许访问」即可加载缩略图  ·  在右侧切换页码可实时翻阅全部 200 件"
    gal_rows[1][8] = "当前页码（40 件/页）→"
    gal_rows[1][9] = 1
    gal_rows[1][10] = f"共 {(n + 39) // 40} 页"
    gal_rows[2][0] = "每格实时读取「主档案目录」并保留中文主名、英文原名、主色 HEX 与高清原图直链"

    gal_merges: list[dict[str, Any]] = [
        merge(301, 0, 1, 0, 9),
        merge(301, 0, 1, 9, 12),
        merge(301, 1, 2, 0, 8),
        merge(301, 1, 2, 10, 12),
        merge(301, 2, 3, 0, 12),
    ]

    for plate in range(40):
        gr = plate // 4
        gc = plate % 4
        base_r = 4 + gr * 6
        c0 = gc * 3
        idx_expr = f"(($J$2-1)*40+{plate + 1})"

        def cidx(col: str) -> str:
            return f"IFERROR(INDEX('主档案目录'!${col}$3:${col}${cat_last_row}, {idx_expr}), \"\")"

        gal_rows[base_r][c0] = f"={cidx('D')}"       # Preview
        gal_rows[base_r + 1][c0] = f"={cidx('F')}"   # 中文标题
        gal_rows[base_r + 2][c0] = f"={cidx('G')}"   # 英文原名
        gal_rows[base_r + 3][c0] = f'=IF({cidx("E")}="", "", {cidx("H")} & " · " & {cidx("T")} & " · " & {cidx("R")})'
        gal_rows[base_r + 4][c0] = f"={cidx('M')}"   # Hex 1
        gal_rows[base_r + 4][c0 + 1] = f"={cidx('L')}"  # 细色名
        gal_rows[base_r + 4][c0 + 2] = f"={cidx('Y')}"  # 高清原图 ↗

        gal_merges.extend([
            merge(301, base_r, base_r + 1, c0, c0 + 3),
            merge(301, base_r + 1, base_r + 2, c0, c0 + 3),
            merge(301, base_r + 2, base_r + 3, c0, c0 + 3),
            merge(301, base_r + 3, base_r + 4, c0, c0 + 3),
        ])

    # ---------------- TAB 1: 总览看板 (dash_sid) ----------------
    cf_list = meta["color_families"]
    tones_list = sorted(meta.get("color_tones", {}).items(), key=lambda x: -x[1])
    motifs_list = sorted(meta.get("motifs", {}).items(), key=lambda x: -x[1])
    eras_order = ["1600 年前", "1600–1799", "1800–1899", "1900 年后", "年代不详"]
    eras_list = [(e, meta.get("eras", {}).get(e, 0)) for e in eras_order if meta.get("eras", {}).get(e, 0) > 0]
    museums_list = list(meta["museums"].keys())

    dash_rows: list[list[Any]] = [
        ["公有领域视觉档案库 · 总览看板", "", "", "", "", ""],
        [f"收录 {n} 件 CC0 馆藏  ·  全部中英对照  ·  精确重复 {audit.get('exact_duplicates', 0)} 件  ·  视觉近似对 {audit.get('near_duplicate_pairs', 0)} 对（同手稿对开页）", "", "", "", "", ""],
        ["本地视觉看板：双击打开项目根目录的 index.html（温润书卷风：目录卡纸 / 无界 / 三联漫游 / 展板色墙）", "", "", "", "", ""],
        ["", "", "", "", "", ""],
        ["色标", "色系分类", "作品数", "占比", "收藏数", "氛围与灵感用途"],
    ]
    for idx, cf in enumerate(cf_list):
        r = 6 + idx
        dash_rows.append([
            "",
            cf["name"],
            f"=COUNTIF('主档案目录'!$K$3:$K${cat_last_row}, B{r})",
            f"=C{r}/$C${6 + len(cf_list)}",
            f"=COUNTIFS('主档案目录'!$K$3:$K${cat_last_row}, B{r}, '主档案目录'!$B$3:$B${cat_last_row}, TRUE)",
            cf["mood"],
        ])
    cf_tot_r = 6 + len(cf_list)
    dash_rows.append(["", "合计", f"=SUM(C6:C{cf_tot_r - 1})", f"=SUM(D6:D{cf_tot_r - 1})", f"=SUM(E6:E{cf_tot_r - 1})", "按画面内侧主色自动归类"])
    dash_rows.append(["", "", "", "", "", ""])

    tone_hdr_r = cf_tot_r + 2
    dash_rows.append(["冷暖色调", "作品数", "占比", "年代分期", "作品数", "占比"])
    max_te = max(len(tones_list), len(eras_list))
    for i in range(max_te):
        t_name = tones_list[i][0] if i < len(tones_list) else ""
        e_name = eras_list[i][0] if i < len(eras_list) else ""
        dash_rows.append([
            t_name,
            f"=COUNTIF('主档案目录'!$J$3:$J${cat_last_row}, A{tone_hdr_r + 1 + i})" if t_name else "",
            f"=B{tone_hdr_r + 1 + i}/$C${cf_tot_r}" if t_name else "",
            e_name,
            f"=COUNTIF('主档案目录'!$U$3:$U${cat_last_row}, D{tone_hdr_r + 1 + i})" if e_name else "",
            f"=E{tone_hdr_r + 1 + i}/$C${cf_tot_r}" if e_name else "",
        ])
    dash_rows.append(["", "", "", "", "", ""])

    motif_hdr_r = tone_hdr_r + max_te + 2
    dash_rows.append(["主题母题", "作品数", "占比", "博物馆与构图", "作品数", "占比"])
    right_items = museums_list + ["横构图", "竖构图", "方构图"]
    max_mr = max(len(motifs_list), len(right_items))
    for i in range(max_mr):
        m_name = motifs_list[i][0] if i < len(motifs_list) else ""
        r_name = right_items[i] if i < len(right_items) else ""
        r_col = "$I$3:$I$" if r_name in museums_list else "$V$3:$V$"
        dash_rows.append([
            m_name,
            f"=COUNTIF('主档案目录'!$R$3:$R${cat_last_row}, A{motif_hdr_r + 1 + i})" if m_name else "",
            f"=B{motif_hdr_r + 1 + i}/$C${cf_tot_r}" if m_name else "",
            r_name,
            f"=COUNTIF('主档案目录'!{r_col}{cat_last_row}, D{motif_hdr_r + 1 + i})" if r_name else "",
            f"=E{motif_hdr_r + 1 + i}/$C${cf_tot_r}" if r_name else "",
        ])

    # ---------------- TAB 4: 色系与审计 (303) ----------------
    sub_counts = sorted(meta.get("color_subfamilies", {}).items(), key=lambda x: -x[1])
    tax_rows: list[list[Any]] = [
        ["细色名与数据审计说明", "", "", "", "", ""],
        ["细色名", "作品数", "占比", "所属大类", "审计项目", "核查结果"],
    ]
    audit_notes = [
        ("中英对照完整度", "200 / 200（100% 人工级忠实译名，保留英文原名）"),
        ("精确重复（ID）", f"{audit.get('exact_duplicates', 0)} 件"),
        ("视觉近似对（dHash≤4）", f"{audit.get('near_duplicate_pairs', 0)} 对（ART-036/037 同手稿不同对开页）"),
        ("本地缩略图", f"{n} 张（共 {meta['total_thumb_mb']} MB，平均 {meta['avg_thumb_kb']} KB/张）"),
        ("高清原图", "保留博物馆在线直链（单张 2.4–8.5 MB 不占本机）"),
        ("授权许可", "100% CC0 公有领域（克利夫兰艺术博物馆 + 大都会）"),
    ]
    max_tx = max(len(sub_counts), len(audit_notes))
    for i in range(max_tx):
        sc_name = sub_counts[i][0] if i < len(sub_counts) else ""
        an_k, an_v = audit_notes[i] if i < len(audit_notes) else ("", "")
        tax_rows.append([
            sc_name,
            f"=COUNTIF('主档案目录'!$L$3:$L${cat_last_row}, A{3 + i})" if sc_name else "",
            f"=B{3 + i}/{n}" if sc_name else "",
            f"=IFERROR(INDEX('主档案目录'!$K$3:$K${cat_last_row}, MATCH(A{3 + i}, '主档案目录'!$L$3:$L${cat_last_row}, 0)), \"\")" if sc_name else "",
            an_k,
            an_v,
        ])

    # Write ALL 4 tabs in one batch
    batch_ops = [
        {"op": "write", "range": f"主档案目录!A1:AA{len(cat_rows)}", "data": cat_rows},
        {"op": "write", "range": f"画廊墙!A1:L{len(gal_rows)}", "data": gal_rows},
        {"op": "write", "range": f"总览看板!A1:F{len(dash_rows)}", "data": dash_rows},
        {"op": "write", "range": f"色系与审计!A1:F{len(tax_rows)}", "data": tax_rows},
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as tf:
        json.dump(batch_ops, tf, ensure_ascii=False)
        bpath = tf.name
    run_gsheets("mutate", "batch", sheet_id, "-f", bpath)
    print("[Studio ZH] Data written cleanly to all 4 tabs.")

    # ---------------- STYLING: Reset Dashboard completely first! ----------------
    fmt: list[dict[str, Any]] = [
        cell_fmt(dash_sid, 0, 48, 0, 14, bg="#FAF9F6", fg="#171A20", font_size=9),
        merge(dash_sid, 0, 1, 0, 6),
        merge(dash_sid, 1, 2, 0, 6),
        merge(dash_sid, 2, 3, 0, 6),
        cell_fmt(dash_sid, 0, 1, 0, 6, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=14, font_family="Noto Serif SC", halign="LEFT"),
        cell_fmt(dash_sid, 1, 2, 0, 6, bg="#F6F1EA", fg="#3A3834", font_size=9, halign="LEFT"),
        cell_fmt(dash_sid, 2, 3, 0, 6, bg="#F1ECE4", fg="#524F49", font_size=9, halign="LEFT"),
        cell_fmt(dash_sid, 4, 5, 0, 6, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=9, halign="CENTER"),
        cell_fmt(dash_sid, 5, cf_tot_r - 1, 2, 5, bg="#FFFFFF", fg="#171A20", font_size=9),
        cell_fmt(dash_sid, 5, cf_tot_r - 1, 5, 6, bg="#FFFFFF", fg="#4E4B45", font_size=9),
        cell_fmt(dash_sid, cf_tot_r - 1, cf_tot_r, 0, 6, bg="#ECE8E0", fg="#171A20", bold=True, font_size=9),
        cell_fmt(dash_sid, 5, cf_tot_r, 2, 3, halign="RIGHT"),
        cell_fmt(dash_sid, 5, cf_tot_r, 3, 4, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        cell_fmt(dash_sid, 5, cf_tot_r, 4, 5, halign="RIGHT"),
        cell_fmt(dash_sid, tone_hdr_r - 1, tone_hdr_r, 0, 6, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=9, halign="CENTER"),
        cell_fmt(dash_sid, tone_hdr_r, tone_hdr_r + max_te, 0, 6, bg="#FFFFFF", fg="#171A20", font_size=9),
        cell_fmt(dash_sid, tone_hdr_r, tone_hdr_r + max_te, 1, 2, halign="RIGHT"),
        cell_fmt(dash_sid, tone_hdr_r, tone_hdr_r + max_te, 2, 3, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        cell_fmt(dash_sid, tone_hdr_r, tone_hdr_r + max_te, 4, 5, halign="RIGHT"),
        cell_fmt(dash_sid, tone_hdr_r, tone_hdr_r + max_te, 5, 6, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        cell_fmt(dash_sid, motif_hdr_r - 1, motif_hdr_r, 0, 6, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=9, halign="CENTER"),
        cell_fmt(dash_sid, motif_hdr_r, motif_hdr_r + max_mr, 0, 6, bg="#FFFFFF", fg="#171A20", font_size=9),
        cell_fmt(dash_sid, motif_hdr_r, motif_hdr_r + max_mr, 1, 2, halign="RIGHT"),
        cell_fmt(dash_sid, motif_hdr_r, motif_hdr_r + max_mr, 2, 3, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        cell_fmt(dash_sid, motif_hdr_r, motif_hdr_r + max_mr, 4, 5, halign="RIGHT"),
        cell_fmt(dash_sid, motif_hdr_r, motif_hdr_r + max_mr, 5, 6, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        set_row_h(dash_sid, 0, 1, 44),
        set_row_h(dash_sid, 1, 3, 28),
        set_row_h(dash_sid, 4, cf_tot_r, 27),
        set_col_w(dash_sid, 0, 1, 148),
        set_col_w(dash_sid, 1, 2, 118),
        set_col_w(dash_sid, 2, 3, 82),
        set_col_w(dash_sid, 3, 4, 152),
        set_col_w(dash_sid, 4, 5, 78),
        set_col_w(dash_sid, 5, 6, 224),
    ]
    for idx, cf in enumerate(cf_list):
        fmt.append(cell_fmt(dash_sid, 5 + idx, 6 + idx, 0, 1, bg=cf["swatch"]))
        fmt.append(cell_fmt(dash_sid, 5 + idx, 6 + idx, 1, 2, bg=FAMILY_SOFT_BG.get(cf["name"], "#F5F5F1"), fg="#171A20", bold=True))

    fmt.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "各色系作品分布（200 件）",
                    "backgroundColor": hex_to_rgb01("#FFFFFF"),
                    "basicChart": {
                        "chartType": "BAR",
                        "legendPosition": "NO_LEGEND",
                        "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": dash_sid, "startRowIndex": 4, "endRowIndex": cf_tot_r - 1, "startColumnIndex": 1, "endColumnIndex": 2}]}}}],
                        "series": [{"series": {"sourceRange": {"sources": [{"sheetId": dash_sid, "startRowIndex": 4, "endRowIndex": cf_tot_r - 1, "startColumnIndex": 2, "endColumnIndex": 3}]}}, "color": hex_to_rgb01("#2C5270"), "dataLabel": {"type": "DATA", "placement": "OUTSIDE_END"}}],
                        "headerCount": 1,
                    },
                },
                "position": {"overlayPosition": {"anchorCell": {"sheetId": dash_sid, "rowIndex": 4, "columnIndex": 6}, "offsetXPixels": 16, "widthPixels": 490, "heightPixels": 280}},
            }
        }
    })
    fmt.append({
        "addChart": {
            "chart": {
                "spec": {
                    "title": "主题母题分布（修订后 12 类）",
                    "backgroundColor": hex_to_rgb01("#FFFFFF"),
                    "basicChart": {
                        "chartType": "BAR",
                        "legendPosition": "NO_LEGEND",
                        "domains": [{"domain": {"sourceRange": {"sources": [{"sheetId": dash_sid, "startRowIndex": motif_hdr_r - 1, "endRowIndex": motif_hdr_r + len(motifs_list), "startColumnIndex": 0, "endColumnIndex": 1}]}}}],
                        "series": [{"series": {"sourceRange": {"sources": [{"sheetId": dash_sid, "startRowIndex": motif_hdr_r - 1, "endRowIndex": motif_hdr_r + len(motifs_list), "startColumnIndex": 1, "endColumnIndex": 2}]}}, "color": hex_to_rgb01("#8D6846"), "dataLabel": {"type": "DATA", "placement": "OUTSIDE_END"}}],
                        "headerCount": 1,
                    },
                },
                "position": {"overlayPosition": {"anchorCell": {"sheetId": dash_sid, "rowIndex": motif_hdr_r - 1, "columnIndex": 6}, "offsetXPixels": 16, "widthPixels": 490, "heightPixels": 340}},
            }
        }
    })

    # ---------------- STYLING: 画廊墙 (301) — Dark Museum Contact Sheet ----------------
    fmt.extend(gal_merges)
    fmt.append(cell_fmt(301, 0, len(gal_rows), 0, 12, bg="#161512", fg="#EFECE5", font_size=9))
    fmt.append(cell_fmt(301, 0, 1, 0, 9, bg="#100F0D", fg="#F6F3ED", bold=True, font_size=14, font_family="Noto Serif SC", halign="LEFT"))
    fmt.append(cell_fmt(301, 0, 1, 9, 12, bg="#2A2620", fg="#E6C987", bold=True, font_size=10, halign="CENTER"))
    fmt.append(cell_fmt(301, 1, 2, 0, 8, bg="#2B2416", fg="#F2D79B", font_size=9, halign="LEFT"))
    fmt.append(cell_fmt(301, 1, 2, 8, 9, bg="#1F1D19", fg="#CCC5B9", bold=True, font_size=9, halign="RIGHT"))
    fmt.append(cell_fmt(301, 1, 2, 9, 10, bg="#F6F3ED", fg="#161512", bold=True, font_size=11, halign="CENTER"))
    fmt.append(cell_fmt(301, 1, 2, 10, 12, bg="#1F1D19", fg="#CCC5B9", font_size=9, halign="LEFT"))
    fmt.append(cell_fmt(301, 2, 3, 0, 12, bg="#161512", fg="#9D978C", font_size=9, halign="LEFT"))
    fmt.append(set_row_h(301, 0, 1, 44))
    fmt.append(set_row_h(301, 1, 2, 32))
    fmt.append(set_row_h(301, 2, 3, 24))
    fmt.append(set_row_h(301, 3, 4, 12))
    fmt.append({
        "setDataValidation": {
            "range": {"sheetId": 301, "startRowIndex": 1, "endRowIndex": 2, "startColumnIndex": 9, "endColumnIndex": 10},
            "rule": {
                "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": str(p)} for p in range(1, (n + 39) // 40 + 1)]},
                "showCustomUi": True,
                "strict": True,
            },
        }
    })
    for gc in range(4):
        c0 = gc * 3
        fmt.append(set_col_w(301, c0, c0 + 1, 88))
        fmt.append(set_col_w(301, c0 + 1, c0 + 2, 114))
        fmt.append(set_col_w(301, c0 + 2, c0 + 3, 94))
    for gr in range(10):
        base_r = 4 + gr * 6
        fmt.append(set_row_h(301, base_r, base_r + 1, 174))
        fmt.append(set_row_h(301, base_r + 1, base_r + 2, 28))
        fmt.append(set_row_h(301, base_r + 2, base_r + 3, 20))
        fmt.append(set_row_h(301, base_r + 3, base_r + 4, 21))
        fmt.append(set_row_h(301, base_r + 4, base_r + 5, 26))
        fmt.append(set_row_h(301, base_r + 5, base_r + 6, 16))
        for gc in range(4):
            c0 = gc * 3
            fmt.append(cell_fmt(301, base_r, base_r + 1, c0, c0 + 3, bg="#211F1B", halign="CENTER"))
            fmt.append(cell_fmt(301, base_r + 1, base_r + 2, c0, c0 + 3, bg="#25231E", fg="#F6F3ED", bold=True, font_size=10, font_family="Noto Serif SC", halign="LEFT", wrap="CLIP"))
            fmt.append(cell_fmt(301, base_r + 2, base_r + 3, c0, c0 + 3, bg="#25231E", fg="#A8A195", italic=True, font_size=8, halign="LEFT", wrap="CLIP"))
            fmt.append(cell_fmt(301, base_r + 3, base_r + 4, c0, c0 + 3, bg="#25231E", fg="#BDB6A9", font_size=8, halign="LEFT", wrap="CLIP"))
            fmt.append(cell_fmt(301, base_r + 4, base_r + 5, c0, c0 + 1, bg="#322E29", fg="#F1EDE5", bold=True, font_size=8, halign="CENTER"))
            fmt.append(cell_fmt(301, base_r + 4, base_r + 5, c0 + 1, c0 + 2, bg="#2B2823", fg="#D5CEC1", font_size=8, halign="CENTER"))
            fmt.append(cell_fmt(301, base_r + 4, base_r + 5, c0 + 2, c0 + 3, bg="#2B2823", fg="#E6C987", bold=True, font_size=8, halign="CENTER"))
            fmt.append({
                "updateBorders": {
                    "range": {"sheetId": 301, "startRowIndex": base_r, "endRowIndex": base_r + 5, "startColumnIndex": c0, "endColumnIndex": c0 + 3},
                    "top": {"style": "SOLID", "color": hex_to_rgb01("#3D3932")},
                    "bottom": {"style": "SOLID", "color": hex_to_rgb01("#3D3932")},
                    "left": {"style": "SOLID", "color": hex_to_rgb01("#3D3932")},
                    "right": {"style": "SOLID", "color": hex_to_rgb01("#3D3932")},
                }
            })

    # ---------------- STYLING: 主档案目录 (302) ----------------
    fmt.append(merge(302, 0, 1, 0, 5))
    fmt.append(merge(302, 0, 1, 5, 27))
    fmt.append({
        "updateSheetProperties": {
            "properties": {"sheetId": 302, "gridProperties": {"frozenRowCount": 2, "frozenColumnCount": 5}},
            "fields": "gridProperties.frozenRowCount,gridProperties.frozenColumnCount",
        }
    })
    fmt.append({"setBasicFilter": {"filter": {"range": {"sheetId": 302, "startRowIndex": 1, "endRowIndex": cat_last_row, "startColumnIndex": 0, "endColumnIndex": 27}}}})
    fmt.append(cell_fmt(302, 0, 1, 0, 27, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=12, font_family="Noto Serif SC", halign="LEFT"))
    fmt.append(cell_fmt(302, 1, 2, 0, 27, bg="#283C5C", fg="#FAF9F6", bold=True, font_size=9, halign="CENTER", wrap="WRAP"))
    fmt.append(set_row_h(302, 0, 1, 36))
    fmt.append(set_row_h(302, 1, 2, 32))
    fmt.append(set_row_h(302, 2, cat_last_row, 72))

    for chk_col in (0, 1):
        fmt.append({
            "setDataValidation": {
                "range": {"sheetId": 302, "startRowIndex": 2, "endRowIndex": cat_last_row, "startColumnIndex": chk_col, "endColumnIndex": chk_col + 1},
                "rule": {"condition": {"type": "BOOLEAN"}, "strict": True},
            }
        })

    cat_widths = [
        46, 46, 72, 84, 70,          # A-E
        180, 195, 148, 128,          # F-I
        74, 76, 114,                 # J-L
        66, 66, 66, 66, 66,          # M-Q
        88, 86, 94, 82, 66,          # R-V
        150, 122, 86, 86, 112,       # W-AA
    ]
    for ci, px in enumerate(cat_widths):
        fmt.append(set_col_w(302, ci, ci + 1, px))

    fmt.append(cell_fmt(302, 2, cat_last_row, 0, 5, fg="#4E4B45", font_size=8, halign="CENTER"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 5, 6, fg="#171A20", bold=True, font_size=9, font_family="Noto Serif SC", halign="LEFT", wrap="WRAP"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 6, 7, fg="#6E6A62", italic=True, font_size=8, halign="LEFT", wrap="WRAP"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 7, 9, fg="#3A3834", font_size=8, halign="CENTER", wrap="WRAP"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 17, 22, fg="#3A3834", font_size=8, halign="CENTER", wrap="WRAP"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 22, 24, fg="#585650", font_size=8, halign="LEFT", wrap="WRAP"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 24, 26, fg="#2C5270", bold=True, font_size=8, halign="CENTER"))
    fmt.append(cell_fmt(302, 2, cat_last_row, 26, 27, fg="#585650", font_size=8, halign="CENTER", wrap="WRAP"))

    for i, it in enumerate(items):
        r = 2 + i
        fmt.append(cell_fmt(302, r, r + 1, 9, 10, bg=TONE_SOFT_BG.get(it["color_tone"], "#EEEEEE"), fg="#171A20", font_size=8, halign="CENTER"))
        fmt.append(cell_fmt(302, r, r + 1, 10, 11, bg=FAMILY_SOFT_BG.get(it["color_family"], "#EEEEEE"), fg="#171A20", bold=True, font_size=8, halign="CENTER"))
        fmt.append(cell_fmt(302, r, r + 1, 11, 12, fg="#171A20", font_size=8, halign="CENTER"))
        p = (it["palette"] + [it["dominant_hex"]] * 5)[:5]
        for j, hx in enumerate(p):
            fmt.append({
                "repeatCell": {
                    "range": {"sheetId": 302, "startRowIndex": r, "endRowIndex": r + 1, "startColumnIndex": 12 + j, "endColumnIndex": 13 + j},
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": hex_to_rgb01(hx),
                            "horizontalAlignment": "CENTER",
                            "verticalAlignment": "MIDDLE",
                            "textFormat": {"fontFamily": "Noto Sans SC", "fontSize": 8, "bold": True, "foregroundColor": contrast_fg(hx)},
                        }
                    },
                    "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,verticalAlignment,textFormat)",
                }
            })

    # ---------------- STYLING: 色系与审计 (303) ----------------
    fmt.extend([
        merge(303, 0, 1, 0, 6),
        cell_fmt(303, 0, 1, 0, 6, bg="#1B2A41", fg="#FAF9F6", bold=True, font_size=12, font_family="Noto Serif SC", halign="LEFT"),
        cell_fmt(303, 1, 2, 0, 6, bg="#283C5C", fg="#FAF9F6", bold=True, font_size=9, halign="CENTER"),
        cell_fmt(303, 2, 2 + max_tx, 1, 2, halign="RIGHT"),
        cell_fmt(303, 2, 2 + max_tx, 2, 3, halign="RIGHT", num_fmt=("PERCENT", "0.0%")),
        cell_fmt(303, 2, 2 + max_tx, 3, 4, halign="CENTER"),
        set_row_h(303, 0, 1, 38),
        set_row_h(303, 1, 2, 30),
        set_row_h(303, 2, 2 + max_tx, 26),
        set_col_w(303, 0, 1, 150),
        set_col_w(303, 1, 2, 74),
        set_col_w(303, 2, 3, 74),
        set_col_w(303, 3, 4, 96),
        set_col_w(303, 4, 5, 174),
        set_col_w(303, 5, 6, 340),
    ])

    raw_batch(sheet_id, fmt, chunk_size=350)
    print(f"[Studio ZH] COMPLETE! https://docs.google.com/spreadsheets/d/{sheet_id}/edit")


if __name__ == "__main__":
    main()
