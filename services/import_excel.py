"""Excel Importer Service for HTD Content Master (7 sheets, 117 rows) and MASTER PRODUCT (32 sheets) — V4 Optimized.
Includes in-memory parsed workbook cache keyed by `(resolved_path, mtime)` and batch SQLite transactions
so repeated test/runtime imports complete in milliseconds instead of re-parsing 32 XML sheets every time.
"""
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import openpyxl
from openpyxl.utils import get_column_letter

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import slugify_vi

logger = get_logger("import_excel")

CATEGORY_SHEET_MAP = {
    "HƯỚNG DẪN": "02 - HƯỚNG DẪN",
    "NHẬT KÝ LẮP ĐẶT": "03 - NHẬT KÝ LẮP ĐẶT",
    "Ô TÔ MỚI": "04 - Ô TÔ MỚI",
    "SỰ KIỆN": "05 - SỰ KIỆN",
}

NON_PRODUCT_SHEETS = {"NOTE R&D", "DANH MỤC", "TÍNH NĂNG ĐẶC BIỆT HTD"}

# In-memory cache keyed by (abs_path_str, mtime_ns) for fast repeated imports
_PARSED_MASTER_CACHE: Dict[Tuple[str, int], Dict[str, Any]] = {}
_PARSED_PRODUCT_CACHE: Dict[Tuple[str, int], Dict[str, Any]] = {}


def _clean_cell_str(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _resolve_merged_value(ws: openpyxl.worksheet.worksheet.Worksheet, row: int, col: int) -> Tuple[str, str]:
    cell = ws.cell(row, col)
    coord = f"{get_column_letter(col)}{row}"
    if cell.value is not None:
        return _clean_cell_str(cell.value), coord

    for merged_range in ws.merged_cells.ranges:
        if merged_range.min_row <= row <= merged_range.max_row and merged_range.min_col <= col <= merged_range.max_col:
            top_left_val = ws.cell(merged_range.min_row, merged_range.min_col).value
            return _clean_cell_str(top_left_val), str(merged_range.coord)
    return "", coord


class ExcelImportService:
    """Service to import HTD Content Master V2 and MASTER PRODUCT Excel workbooks."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def _parse_master_workbook_cached(self, excel_path: Path) -> Dict[str, Any]:
        cache_key = (str(excel_path.resolve()), excel_path.stat().st_mtime_ns)
        if cache_key in _PARSED_MASTER_CACHE:
            return _PARSED_MASTER_CACHE[cache_key]

        wb = openpyxl.load_workbook(excel_path, data_only=True)
        sheet_names = list(wb.sheetnames)

        detailed_prompts_by_kw: Dict[str, str] = {}
        category_sheet_counts: Dict[str, int] = {}

        for cat_name, s_name in CATEGORY_SHEET_MAP.items():
            if s_name in wb.sheetnames:
                ws_cat = wb[s_name]
                valid_cnt = 0
                for r in range(2, ws_cat.max_row + 1):
                    stt_val = ws_cat.cell(r, 1).value
                    kw_val = _clean_cell_str(ws_cat.cell(r, 2).value)
                    prompt_val = _clean_cell_str(ws_cat.cell(r, 6).value)
                    if stt_val is not None and kw_val:
                        valid_cnt += 1
                        detailed_prompts_by_kw[slugify_vi(kw_val)] = prompt_val
                category_sheet_counts[cat_name] = valid_cnt

        prompt_master_b2 = ""
        if "06 - PROMPT MASTER" in wb.sheetnames:
            prompt_master_b2 = _clean_cell_str(wb["06 - PROMPT MASTER"]["B2"].value)

        if "01 - MASTER BÀI VIẾT" not in wb.sheetnames:
            raise ValueError("File Excel thiếu sheet bắt buộc `01 - MASTER BÀI VIẾT`.")

        ws_master = wb["01 - MASTER BÀI VIẾT"]
        parsed_rows = []
        row_errors: List[str] = []
        category_breakdown: Dict[str, int] = {}

        for r in range(2, ws_master.max_row + 1):
            stt_raw = ws_master.cell(r, 1).value
            wp_cat = _clean_cell_str(ws_master.cell(r, 2).value)
            cluster = _clean_cell_str(ws_master.cell(r, 3).value)
            primary_kw = _clean_cell_str(ws_master.cell(r, 4).value)
            intent = _clean_cell_str(ws_master.cell(r, 5).value)
            angle = _clean_cell_str(ws_master.cell(r, 6).value)
            priority = _clean_cell_str(ws_master.cell(r, 7).value) or "P1"
            short_cmd = _clean_cell_str(ws_master.cell(r, 8).value)
            excel_status = _clean_cell_str(ws_master.cell(r, 9).value) or "Chưa viết"
            pub_url = _clean_cell_str(ws_master.cell(r, 10).value)
            notes = _clean_cell_str(ws_master.cell(r, 11).value) if ws_master.max_column >= 11 else ""

            if stt_raw is None and not primary_kw:
                continue
            try:
                stt = int(stt_raw)
            except (ValueError, TypeError):
                row_errors.append(f"Dòng {r}: STT không hợp lệ ({stt_raw})")
                continue

            if not primary_kw or not wp_cat:
                row_errors.append(f"Dòng {r} (STT {stt}): Thiếu từ khóa chính hoặc Danh mục WP")
                continue

            norm_kw = slugify_vi(primary_kw)
            detailed_prompt = detailed_prompts_by_kw.get(norm_kw, "")
            category_breakdown[wp_cat] = category_breakdown.get(wp_cat, 0) + 1
            parsed_rows.append(
                (
                    stt, wp_cat, cluster, primary_kw, norm_kw, intent, angle, priority,
                    short_cmd, detailed_prompt, excel_status, pub_url, notes, excel_path.name, r,
                )
            )

        data = {
            "sheet_names": sheet_names,
            "category_sheet_counts": category_sheet_counts,
            "prompt_master_b2": prompt_master_b2,
            "parsed_rows": parsed_rows,
            "row_errors": row_errors,
            "category_breakdown": category_breakdown,
        }
        _PARSED_MASTER_CACHE[cache_key] = data
        return data

    def import_content_master_workbook(
        self,
        excel_path: Path,
        overwrite_user_verified: bool = False,
    ) -> Dict[str, Any]:
        """Import `HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx` (7 sheets, 117 topics: 83/18/10/6)."""
        excel_path = Path(excel_path)
        if not excel_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file Content Master: {excel_path}")

        parsed = self._parse_master_workbook_cached(excel_path)
        inserted = 0
        updated = 0
        skipped_verified = 0
        now_str = utc_now_iso()

        with self.db.connect() as conn:
            existing_map = {
                int(row["stt"]): int(row["user_verified"])
                for row in conn.execute("SELECT stt, user_verified FROM content_master").fetchall()
            }

            for row_tuple in parsed["parsed_rows"]:
                (
                    stt, wp_cat, cluster, primary_kw, norm_kw, intent, angle, priority,
                    short_cmd, detailed_prompt, excel_status, pub_url, notes, fname, r,
                ) = row_tuple

                if stt in existing_map:
                    if existing_map[stt] == 1 and not overwrite_user_verified:
                        skipped_verified += 1
                        continue
                    conn.execute(
                        """
                        UPDATE content_master SET
                            wp_category = ?, seo_cluster = ?, primary_keyword = ?, normalized_keyword = ?,
                            search_intent = ?, content_angle = ?, priority = ?, short_command = ?,
                            detailed_prompt = ?, excel_status = ?, published_url_excel = ?, notes = ?,
                            source_file = ?, source_sheet = '01 - MASTER BÀI VIẾT', source_row = ?, updated_at = ?
                        WHERE stt = ?
                        """,
                        (
                            wp_cat, cluster, primary_kw, norm_kw, intent, angle, priority,
                            short_cmd, detailed_prompt, excel_status, pub_url, notes,
                            fname, r, now_str, stt,
                        ),
                    )
                    updated += 1
                else:
                    conn.execute(
                        """
                        INSERT INTO content_master (
                            stt, wp_category, seo_cluster, primary_keyword, normalized_keyword,
                            search_intent, content_angle, priority, short_command, detailed_prompt,
                            excel_status, published_url_excel, notes, source_file, source_sheet,
                            source_row, user_verified, imported_at, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '01 - MASTER BÀI VIẾT', ?, 0, ?, ?)
                        """,
                        (
                            stt, wp_cat, cluster, primary_kw, norm_kw, intent, angle, priority,
                            short_cmd, detailed_prompt, excel_status, pub_url, notes,
                            fname, r, now_str, now_str,
                        ),
                    )
                    inserted += 1

        total_valid = sum(parsed["category_breakdown"].values())
        self.db.log_sync_run(
            sync_type="IMPORT_CONTENT_MASTER_EXCEL",
            source_name=excel_path.name,
            status="SUCCESS",
            records_processed=total_valid,
            records_inserted=inserted,
            records_updated=updated,
            data_label="SNAPSHOT",
            error_details="; ".join(parsed["row_errors"]),
        )
        return {
            "status": "SUCCESS",
            "source_file": excel_path.name,
            "sheet_count": len(parsed["sheet_names"]),
            "sheets": parsed["sheet_names"],
            "total_master_rows": total_valid,
            "category_breakdown": dict(parsed["category_breakdown"]),
            "category_sheet_counts": dict(parsed["category_sheet_counts"]),
            "inserted": inserted,
            "updated": updated,
            "skipped_user_verified": skipped_verified,
            "prompt_master_b2_extracted": bool(parsed["prompt_master_b2"]),
            "prompt_master_b2_length": len(parsed["prompt_master_b2"]),
            "row_errors": list(parsed["row_errors"]),
        }

    def _parse_product_workbook_cached(self, excel_path: Path) -> Dict[str, Any]:
        cache_key = (str(excel_path.resolve()), excel_path.stat().st_mtime_ns)
        if cache_key in _PARSED_PRODUCT_CACHE:
            return _PARSED_PRODUCT_CACHE[cache_key]

        wb = openpyxl.load_workbook(excel_path, data_only=True)
        sheet_names = list(wb.sheetnames)

        danh_muc_specs: Dict[str, Dict[str, Tuple[str, str]]] = {}
        product_group_map: Dict[str, str] = {}

        if "DANH MỤC" in wb.sheetnames:
            ws_dm = wb["DANH MỤC"]
            for r in range(4, 13):
                p_code = _clean_cell_str(ws_dm.cell(r, 4).value)
                if not p_code:
                    continue
                product_group_map[p_code] = "Android Box cho ô tô"
                danh_muc_specs[p_code] = {
                    "cpu": (_clean_cell_str(ws_dm.cell(r, 5).value), f"E{r}"),
                    "ram_rom": (_clean_cell_str(ws_dm.cell(r, 6).value), f"F{r}"),
                    "ch_play_sim_4g": (_clean_cell_str(ws_dm.cell(r, 7).value), f"G{r}"),
                    "independent_gps": (_clean_cell_str(ws_dm.cell(r, 8).value), f"H{r}"),
                    "hdmi_out": (_clean_cell_str(ws_dm.cell(r, 9).value), f"I{r}"),
                    "camera_adas": (_clean_cell_str(ws_dm.cell(r, 10).value), f"J{r}"),
                    "vehicle_connection": (_clean_cell_str(ws_dm.cell(r, 11).value), f"K{r}"),
                }

            current_group = "Thiết bị HTD"
            for r in range(25, min(100, ws_dm.max_row + 1)):
                val_b = _clean_cell_str(ws_dm.cell(r, 2).value)
                if not val_b:
                    continue
                upper_b = val_b.upper()
                if "CAMERA HÀNH TRÌNH" in upper_b:
                    current_group = "Camera hành trình"
                elif "PHỤ KIỆN VINFAST" in upper_b:
                    current_group = "Phụ kiện VinFast"
                elif "TPMS" in upper_b:
                    current_group = "Cảm biến áp suất lốp TPMS"
                elif "BƠM ĐIỆN" in upper_b:
                    current_group = "Bơm điện và Kích bình"
                elif val_b.startswith("HTD"):
                    product_group_map[val_b.strip()] = current_group

        parsed_facts: List[Tuple[str, str, str, str, str, str, str]] = []
        parsed_products: List[Tuple[str, str, str, str, str, str, str, str, str, str, str, str, str, str, str, str]] = []

        if "TÍNH NĂNG ĐẶC BIỆT HTD" in wb.sheetnames:
            ws_fn = wb["TÍNH NĂNG ĐẶC BIỆT HTD"]
            current_cat = "ANDROID BOX"
            for r in range(1, min(100, ws_fn.max_row + 1)):
                c_val = _clean_cell_str(ws_fn.cell(r, 3).value)
                d_val = _clean_cell_str(ws_fn.cell(r, 4).value)
                if c_val and not d_val and len(c_val) < 40:
                    current_cat = c_val
                    continue
                if c_val and d_val:
                    parsed_facts.append(
                        (
                            f"ECOSYSTEM_{slugify_vi(current_cat).upper()}",
                            f"TÍNH NĂNG ĐẶC BIỆT ({current_cat})",
                            c_val,
                            d_val,
                            excel_path.name,
                            "TÍNH NĂNG ĐẶC BIỆT HTD",
                            f"C{r}:D{r}",
                        )
                    )

        for s_name in sheet_names:
            if s_name in NON_PRODUCT_SHEETS:
                continue

            ws = wb[s_name]
            p_code = s_name.strip()
            dm_lookup_key = p_code.replace("HTD-D14ULTRA ADAS", "HTD-D14 ULTRA ADAS")
            dm_spec = danh_muc_specs.get(dm_lookup_key, {})

            p_group = product_group_map.get(dm_lookup_key) or product_group_map.get(p_code)
            if not p_group:
                if "C2" in p_code:
                    p_group = "Camera hành trình"
                elif any(x in p_code for x in ["MHU", "ODO", "VF3", "G1"]):
                    p_group = "Phụ kiện VinFast"
                elif "TP" in p_code:
                    p_group = "Cảm biến áp suất lốp TPMS"
                elif any(x in p_code for x in ["P25", "PK026"]):
                    p_group = "Bơm điện và Kích bình"
                else:
                    p_group = "Android Box cho ô tô"

            warranty_val = ""
            gift_val = ""
            url_val = ""
            summary_notes_list: List[str] = []
            current_section = "MÔ TẢ SẢN PHẨM"

            for r in range(1, min(65, ws.max_row + 1)):
                col_b, coord_b = _resolve_merged_value(ws, r, 2)
                col_c = _clean_cell_str(ws.cell(r, 3).value)

                if not col_b and not col_c:
                    continue

                upper_b = col_b.upper()
                if any(
                    sec in upper_b
                    for sec in [
                        "MÔ TẢ SẢN PHẨM",
                        "THÔNG TIN KỸ THUẬT",
                        "SẢN PHẨM LÀM ĐƯỢC GÌ",
                        "SẢN PHẨM GIÚP GÌ",
                        "ĐIỂM CHUYỂN ĐỔI",
                        "THÔNG TIN BÁN HÀNG",
                        "THÔNG TIN SƠ LƯỢC",
                    ]
                ):
                    if "THÔNG TIN SƠ LƯỢC" in upper_b:
                        current_section = "THÔNG TIN SƠ LƯỢC"
                        summary_notes_list.append(col_b)
                    else:
                        current_section = col_b
                    continue

                if col_b == p_code or col_b.strip() == s_name.strip():
                    continue

                if "BẢO HÀNH" in upper_b:
                    warranty_val = col_c or col_b
                elif "QÙA TẶNG" in upper_b or "QUÀ TẶNG" in upper_b:
                    gift_val = col_c or ""
                elif "LINK SẢN PHẨM" in upper_b:
                    url_val = col_c or ""
                elif current_section == "THÔNG TIN SƠ LƯỢC":
                    summary_notes_list.append(col_b)

                fact_attr = col_b if col_c else f"{current_section} (Dòng {r})"
                fact_val = col_c if col_c else col_b
                cell_range = f"B{r}:C{r}" if col_c else coord_b

                if fact_val:
                    parsed_facts.append(
                        (
                            p_code,
                            current_section,
                            fact_attr[:200],
                            fact_val,
                            excel_path.name,
                            s_name,
                            cell_range,
                        )
                    )

            for spec_key, (spec_val, dm_cell) in dm_spec.items():
                if spec_val:
                    parsed_facts.append(
                        (
                            p_code,
                            "DANH MỤC MATRIX",
                            spec_key,
                            spec_val,
                            excel_path.name,
                            "DANH MỤC",
                            dm_cell,
                        )
                    )

            parsed_products.append(
                (
                    p_code,
                    p_code,
                    p_group,
                    dm_spec.get("cpu", ("", ""))[0],
                    dm_spec.get("ram_rom", ("", ""))[0],
                    dm_spec.get("ch_play_sim_4g", ("", ""))[0],
                    dm_spec.get("independent_gps", ("", ""))[0],
                    dm_spec.get("hdmi_out", ("", ""))[0],
                    dm_spec.get("camera_adas", ("", ""))[0],
                    dm_spec.get("vehicle_connection", ("", ""))[0],
                    warranty_val,
                    gift_val,
                    url_val,
                    "\n".join(summary_notes_list),
                    excel_path.name,
                    s_name,
                )
            )

        data = {
            "sheet_names": sheet_names,
            "parsed_products": parsed_products,
            "parsed_facts": parsed_facts,
        }
        _PARSED_PRODUCT_CACHE[cache_key] = data
        return data

    def import_product_master_workbook(self, excel_path: Path) -> Dict[str, Any]:
        """Import `MASTER_PRODUCT.xlsx` (32 sheets) using cached workbook structure & batch SQLite upserts."""
        excel_path = Path(excel_path)
        if not excel_path.exists():
            raise FileNotFoundError(f"Không tìm thấy file MASTER PRODUCT: {excel_path}")

        parsed = self._parse_product_workbook_cached(excel_path)
        now_str = utc_now_iso()

        with self.db.connect() as conn:
            conn.executemany(
                """
                INSERT INTO products (
                    product_code, product_name, product_group, cpu, ram_rom,
                    ch_play_sim_4g, independent_gps, hdmi_out, camera_adas,
                    vehicle_connection, warranty, promotion_gift, product_url,
                    summary_notes, source_file, source_sheet, last_imported_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_code) DO UPDATE SET
                    product_group = excluded.product_group,
                    cpu = excluded.cpu,
                    ram_rom = excluded.ram_rom,
                    ch_play_sim_4g = excluded.ch_play_sim_4g,
                    independent_gps = excluded.independent_gps,
                    hdmi_out = excluded.hdmi_out,
                    camera_adas = excluded.camera_adas,
                    vehicle_connection = excluded.vehicle_connection,
                    warranty = excluded.warranty,
                    promotion_gift = excluded.promotion_gift,
                    product_url = excluded.product_url,
                    summary_notes = excluded.summary_notes,
                    source_file = excluded.source_file,
                    source_sheet = excluded.source_sheet,
                    last_imported_at = excluded.last_imported_at
                """,
                [(*p, now_str) for p in parsed["parsed_products"]],
            )

            conn.executemany(
                """
                INSERT INTO product_facts (
                    product_code, fact_category, attribute_name, attribute_value,
                    source_file, sheet_name, cell_or_range, verification_status, last_imported_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'VERIFIED', ?)
                ON CONFLICT(product_code, sheet_name, cell_or_range, attribute_name) DO UPDATE SET
                    attribute_value = excluded.attribute_value,
                    last_imported_at = excluded.last_imported_at
                """,
                [(*f, now_str) for f in parsed["parsed_facts"]],
            )

            conn.execute(
                """
                UPDATE product_facts
                SET product_id = (SELECT id FROM products WHERE products.product_code = product_facts.product_code)
                WHERE EXISTS (SELECT 1 FROM products WHERE products.product_code = product_facts.product_code)
                """
            )

        products_count = len(parsed["parsed_products"])
        facts_count = len(parsed["parsed_facts"])
        self.db.log_sync_run(
            sync_type="IMPORT_MASTER_PRODUCT_EXCEL",
            source_name=excel_path.name,
            status="SUCCESS",
            records_processed=len(parsed["sheet_names"]),
            records_inserted=products_count,
            records_updated=facts_count,
            data_label="SNAPSHOT",
        )
        return {
            "status": "SUCCESS",
            "source_file": excel_path.name,
            "sheet_count": len(parsed["sheet_names"]),
            "sheets": parsed["sheet_names"],
            "products_imported": products_count,
            "facts_extracted": facts_count,
        }
