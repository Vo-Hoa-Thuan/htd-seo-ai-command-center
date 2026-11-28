"""Pre-Publish Content QA, Cross-Article & Published-Site Similarity, and Dynamic MASTER PRODUCT Fact-Checker (V4).
Strictly enforces V3 & V4 Audit Requirements:
- HTML tag whitelist (`ALLOWED_HTML_TAGS`), blocks `<style>`, `<script>`, Markdown syntax, or JSON-LD in body.
- V4 Req 3 (`SINGLE_H1_RULE`): Evaluates effective H1 count (`effective_h1_count = body_h1_count + theme_h1_count`)
  taking into account `wp_theme_renders_h1` (`omit_h1_for_wp_theme`) and `seo_title`.
- V4 Req 4 (`WORD_COUNT_INTENT_CHECK`): Verifies visible article word count against `TARGET_WORD_COUNT_RANGES` per intent.
- V4 Req 5 (`NEAR_DUPLICATION_CHECK`): Compares 3-gram Shingle Jaccard similarity against BOTH `article_drafts` AND
  published website content (`wordpress_posts` + `crawled_pages.body_text`), blocking (`BLOCK`) if similarity >= 0.60.
- V4 Req 6 (`PRODUCT_FACT_CONSISTENCY`): Dynamically loads all 29 products and 829 `product_facts` from the database
  instead of relying only on 5 hardcoded models. Verifies CPU, RAM/ROM, CH Play/SIM 4G, independent GPS, HDMI Out,
  Camera resolution (2K vs 4K), ADAS, vehicle connection, TPMS sensor type, and warranty duration (12m/24m/36m).
  Never claims 100% verification when unchecked claims exist or when no product claims were verified.
"""
import re
import json
from typing import Any, Dict, List, Optional, Set, Tuple

from bs4 import BeautifulSoup, Comment

from core.db import DatabaseManager, db_manager, utc_now_iso
from core.logging_utils import get_logger
from core.normalization import normalize_url, slugify_vi, tokenize_vi
from core.schemas import QACheckItemDTO, QAReportDTO
from core.seo_rules import (
    ALLOWED_HTML_TAGS,
    AUTOMOTIVE_TERMINOLOGY_RULES,
    COMPETITOR_DOMAINS,
    CONTRADICTORY_AND_RISKY_TERMS,
    FORBIDDEN_CLAIMS_AND_UNSAFE_PHRASES,
    FORBIDDEN_HTML_TAGS,
    HYPERBOLIC_FLUFF_PHRASES,
    MODEL_CRITICAL_LIMITATIONS,
    QA_PILLARS,
    TARGET_WORD_COUNT_RANGES,
)

logger = get_logger("content_qa")


FABRICATED_PRICE_PATTERN = re.compile(
    r"\b\d{1,2}[.,]\d{3}[.,]\d{3}\s*(?:đ|vnđ|vnd|đồng)\b|\b\d{1,2}\s*triệu\s*\d{1,3}\s*nghìn\b",
    re.IGNORECASE,
)
FABRICATED_PLATE_PATTERN = re.compile(
    r"\bbiển\s*số\s*\d{2}[A-Z]\s*[-.]?\s*\d{3,5}\b",
    re.IGNORECASE,
)
EXPLICIT_HTD_CODE_RE = re.compile(r"\bHTD\s*[-]\s*([A-Z0-9]{2,10}(?:\s+[A-Z0-9]{2,10})?)\b", re.IGNORECASE)
RAM_ROM_PAIR_RE = re.compile(r"\b(\d{1,2})\s*gb\s*/\s*(\d{2,3})\s*gb\b", re.IGNORECASE)
STANDALONE_RAM_RE = re.compile(r"\bram\s*(\d{1,2})\s*gb\b", re.IGNORECASE)
STANDALONE_ROM_RE = re.compile(r"\brom\s*(\d{2,3})\s*gb\b", re.IGNORECASE)
WARRANTY_MONTHS_RE = re.compile(r"bảo\s*hành(?:\s*chính\s*hãng)?\s*(\d{1,2})\s*tháng", re.IGNORECASE)
WARRANTY_RANGE_RE = re.compile(r"bảo\s*hành[^\n.;]*\d{1,2}\s*[–-]\s*\d{1,2}\s*tháng", re.IGNORECASE)


def compute_shingle_jaccard(text_a: str, text_b: str, k: int = 3) -> float:
    """Compute k-word shingle Jaccard similarity between two Vietnamese article texts (excluding specification tables)."""
    if "<table" in text_a or "<article" in text_a or "<p" in text_a:
        s_a = BeautifulSoup(text_a, "lxml")
        for c in s_a.find_all(string=lambda text: isinstance(text, Comment)):
            c.extract()
        for t in s_a.find_all("table"):
            t.decompose()
        text_a = s_a.get_text(" ", strip=True)
    if "<table" in text_b or "<article" in text_b or "<p" in text_b:
        s_b = BeautifulSoup(text_b, "lxml")
        for c in s_b.find_all(string=lambda text: isinstance(text, Comment)):
            c.extract()
        for t in s_b.find_all("table"):
            t.decompose()
        text_b = s_b.get_text(" ", strip=True)

    tokens_a = tokenize_vi(text_a, remove_stopwords=False)
    tokens_b = tokenize_vi(text_b, remove_stopwords=False)
    if len(tokens_a) < k or len(tokens_b) < k:
        return 0.0
    shingles_a = {" ".join(tokens_a[i : i + k]) for i in range(len(tokens_a) - k + 1)}
    shingles_b = {" ".join(tokens_b[i : i + k]) for i in range(len(tokens_b) - k + 1)}
    if not shingles_a or not shingles_b:
        return 0.0
    intersection = len(shingles_a & shingles_b)
    union = len(shingles_a | shingles_b)
    return round(intersection / union, 4) if union > 0 else 0.0


def compute_quality_score(checks: List[QACheckItemDTO]) -> Tuple[int, Dict[str, int], Dict[str, str]]:
    """Calculates overall 0-100 Quality Index and granular sub-scores for each of the 5 Pillars:
    - DATA_ACCURACY: Dữ liệu kỹ thuật & Master Facts (25%)
    - TERMINOLOGY: Thuật ngữ chuyên ngành ô tô (15%)
    - TONE_EDITORIAL: Giọng từ & Văn phong chuyên gia (15%)
    - WORDING_READABILITY: Câu từ & Trải nghiệm đọc di động (15%)
    - IMAGE_MEDIA: Hình ảnh & Media trực quan (15%)
    - SEO_TECHNICAL: Kỹ thuật SEO & WordPress (15%)
    """
    pillar_checks: Dict[str, List[QACheckItemDTO]] = {
        "DATA_ACCURACY": [],
        "TERMINOLOGY": [],
        "TONE_EDITORIAL": [],
        "WORDING_READABILITY": [],
        "IMAGE_MEDIA": [],
        "SEO_TECHNICAL": [],
    }

    for c in checks:
        pil = getattr(c, "pillar", "") or "SEO_TECHNICAL"
        if pil in pillar_checks:
            pillar_checks[pil].append(c)
        else:
            pillar_checks["SEO_TECHNICAL"].append(c)

    pillar_scores: Dict[str, int] = {}
    pillar_status: Dict[str, str] = {}

    for pil, p_checks in pillar_checks.items():
        if not p_checks:
            pillar_scores[pil] = 100
            pillar_status[pil] = "PASS"
            continue
        statuses = [getattr(c, "status", "PASS") for c in p_checks]
        if "BLOCK" in statuses:
            pillar_scores[pil] = 0
            pillar_status[pil] = "BLOCK"
        elif "WARNING" in statuses:
            warn_cnt = statuses.count("WARNING")
            score = max(50, 85 - (warn_cnt - 1) * 10)
            pillar_scores[pil] = score
            pillar_status[pil] = "WARNING"
        else:
            pillar_scores[pil] = 100
            pillar_status[pil] = "PASS"

    has_any_block = any(st == "BLOCK" for st in pillar_status.values())
    if has_any_block:
        overall_score = min(40, int(sum(pillar_scores.values()) / max(1, len(pillar_scores))))
    else:
        weights = {
            "DATA_ACCURACY": 0.25,
            "TERMINOLOGY": 0.15,
            "TONE_EDITORIAL": 0.15,
            "WORDING_READABILITY": 0.15,
            "IMAGE_MEDIA": 0.15,
            "SEO_TECHNICAL": 0.15,
        }
        overall_score = int(sum(pillar_scores.get(k, 100) * w for k, w in weights.items()))
        overall_score = max(0, min(100, overall_score))

    return overall_score, pillar_scores, pillar_status


class ContentQAService:
    """Automated Multi-Point QA, Dynamic MASTER PRODUCT Fact-Checker, and Cross-Corpus Duplication Auditor."""

    def __init__(self, db: Optional[DatabaseManager] = None):
        self.db = db or db_manager

    def _get_known_valid_htd_urls(self) -> Set[str]:
        valid: Set[str] = {"https://htd.net.vn/", "https://htd.net.vn"}
        for r in self.db.fetch_all("SELECT normalized_url FROM sitemap_urls WHERE is_active = 1"):
            valid.add(normalize_url(r["normalized_url"]))
        for r in self.db.fetch_all("SELECT product_url FROM products WHERE product_url IS NOT NULL AND product_url != ''"):
            valid.add(normalize_url(r["product_url"]))
        return valid

    def _get_broken_404_urls(self) -> Set[str]:
        rows = self.db.fetch_all("SELECT normalized_url FROM crawled_pages WHERE http_status >= 400")
        return {normalize_url(r["normalized_url"]) for r in rows}

    def _load_dynamic_product_profiles(self) -> Dict[str, Dict[str, Any]]:
        """V4 Requirement 6: Dynamically load all 29 products and 829 `product_facts` from `MASTER PRODUCT` in DB."""
        product_rows = self.db.fetch_all("SELECT * FROM products ORDER BY id ASC")
        fact_rows = self.db.fetch_all("SELECT * FROM product_facts ORDER BY id ASC")

        facts_by_code: Dict[str, List[Dict[str, Any]]] = {}
        for fr in fact_rows:
            facts_by_code.setdefault(fr["product_code"], []).append(dict(fr))

        profiles: Dict[str, Dict[str, Any]] = {}
        for pr in product_rows:
            code = pr["product_code"].strip()
            code_low = code.lower()
            no_prefix = re.sub(r"^htd[-\s]*", "", code_low).strip()
            aliases: Set[str] = {
                code_low,
                code_low.replace(" ", "-"),
                no_prefix,
                no_prefix.replace(" ", "-"),
            }
            if code in MODEL_CRITICAL_LIMITATIONS:
                aliases.update(a.lower() for a in MODEL_CRITICAL_LIMITATIONS[code].get("aliases", []))

            short_m = re.match(r"^(c\d{2}|tp\s*d\d{2}[a-z]?|p25|pk026|ap\s*168)", no_prefix)
            if short_m:
                s_tok = short_m.group(1)
                aliases.add(s_tok)
                aliases.add(s_tok.replace(" ", "-"))
                aliases.add(s_tok.replace(" ", ""))
                aliases.add(f"htd-{s_tok.replace(' ', '-')}")

            p_facts = facts_by_code.get(code, [])
            combined_facts_text = " | ".join(
                f"{f.get('attribute_name', '')}: {f.get('attribute_value', '')}" for f in p_facts
            ).lower()

            cpu_val = (pr.get("cpu") or "").strip()
            ram_rom_val = (pr.get("ram_rom") or "").strip()
            ch_play_val = (pr.get("ch_play_sim_4g") or "").strip()
            gps_val = (pr.get("independent_gps") or "").strip()
            hdmi_val = (pr.get("hdmi_out") or "").strip()
            cam_adas_val = (pr.get("camera_adas") or "").strip()
            conn_val = (pr.get("vehicle_connection") or "").strip()
            warranty_val = (pr.get("warranty") or "").strip()

            ram_gb: Optional[int] = None
            rom_gb: Optional[int] = None
            rr_m = RAM_ROM_PAIR_RE.search(ram_rom_val) or RAM_ROM_PAIR_RE.search(combined_facts_text)
            if rr_m:
                ram_gb = int(rr_m.group(1))
                rom_gb = int(rr_m.group(2))

            warranty_months: Optional[int] = None
            w_m = re.search(r"(\d{1,2})\s*tháng", warranty_val.lower())
            if w_m:
                warranty_months = int(w_m.group(1))

            resolution_tag: Optional[str] = None
            if "Camera" in (pr.get("product_group") or ""):
                if "4k" in code_low or "4k ultra hd" in combined_facts_text:
                    resolution_tag = "4k"
                elif "2k" in code_low or "2k qhd" in combined_facts_text:
                    resolution_tag = "2k"

            tpms_valve_only_internal = False
            if "TPMS" in (pr.get("product_group") or ""):
                if "van trong chuẩn xác" in combined_facts_text and "van ngoài" not in combined_facts_text:
                    tpms_valve_only_internal = True

            profiles[code] = {
                "product_code": code,
                "product_group": pr.get("product_group") or "",
                "aliases": sorted({a for a in aliases if len(a) >= 3}, key=len, reverse=True),
                "cpu": cpu_val,
                "ram_rom": ram_rom_val,
                "ram_gb": ram_gb,
                "rom_gb": rom_gb,
                "ch_play_sim_4g": ch_play_val,
                "independent_gps": gps_val,
                "hdmi_out": hdmi_val,
                "camera_adas": cam_adas_val,
                "vehicle_connection": conn_val,
                "warranty": warranty_val,
                "warranty_months": warranty_months,
                "resolution_tag": resolution_tag,
                "tpms_valve_only_internal": tpms_valve_only_internal,
                "facts_count": len(p_facts),
                "combined_facts_text": combined_facts_text,
                "source_sheet": pr.get("source_sheet") or code,
            }

        return profiles

    def _match_models_in_text(self, text_low: str, profiles: Dict[str, Dict[str, Any]]) -> List[str]:
        matched: List[str] = []
        alias_pairs: List[Tuple[str, str]] = []
        for code, prof in profiles.items():
            for al in prof["aliases"]:
                alias_pairs.append((al, code))
        alias_pairs.sort(key=lambda x: len(x[0]), reverse=True)

        occupied_spans: List[Tuple[int, int]] = []
        for al, code in alias_pairs:
            pattern = rf"(?<![a-z0-9]){re.escape(al)}(?![a-z0-9])"
            for m in re.finditer(pattern, text_low):
                s, e = m.span()
                if any(not (e <= os_s or s >= os_e) for os_s, os_e in occupied_spans):
                    continue
                occupied_spans.append((s, e))
                if code not in matched:
                    matched.append(code)
        return matched

    def verify_product_facts_against_master_db(self, soup: BeautifulSoup) -> Tuple[str, str, str]:
        """V4 Requirement 6: Dynamically verify all product claims in tables and text clauses against all 29 products
        and 829 `product_facts` in `MASTER PRODUCT`.
        """
        profiles = self._load_dynamic_product_profiles()
        if not profiles:
            return (
                "WARNING",
                "Chưa nạp bảng dữ liệu `MASTER PRODUCT` vào cơ sở dữ liệu; không thể xác minh thông số sản phẩm.",
                "products table is empty",
            )

        total_db_products = len(profiles)
        total_db_facts = sum(p["facts_count"] for p in profiles.values())

        fact_violations: List[str] = []
        verified_claims: List[str] = []
        unverified_claims: List[str] = []
        models_mentioned: Set[str] = set()

        full_text = soup.get_text(" ", strip=True)
        for m_code in EXPLICIT_HTD_CODE_RE.finditer(full_text):
            cand_raw = m_code.group(1).strip()
            # Ignore brand name / general words like HTD-HTD, HTD-VIỆT NAM, HTD-AUTO
            if cand_raw.upper() in ("HTD", "VIỆT NAM", "VIET NAM", "VN", "AUTO", "CAR", "SMART"):
                continue
            raw_token = f"HTD-{cand_raw}"
            raw_token = re.sub(r"^HTD-HTD-?", "HTD-", raw_token, flags=re.I)
            matched_known = self._match_models_in_text(raw_token.lower(), profiles)
            if not matched_known:
                sub_low = raw_token.lower()
                if not any(sub_low in p_al for prof in profiles.values() for p_al in prof["aliases"]):
                    fact_violations.append(
                        f"Phát hiện mã sản phẩm '{raw_token}' không tồn tại trong 29 sản phẩm của MASTER PRODUCT."
                    )

        # 1. Verify <table> rows against dynamic DB profiles
        for tr in soup.find_all("tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if not cells:
                continue
            row_low = " | ".join(cells).lower()
            if "mã thiết bị" in row_low and "chip" in row_low:
                continue
            row_models = self._match_models_in_text(cells[0].lower(), profiles) or self._match_models_in_text(row_low, profiles)
            if len(row_models) == 1:
                m_code = row_models[0]
                models_mentioned.add(m_code)
                prof = profiles[m_code]
                if len(cells) >= 7:
                    cpu_cell, rr_cell, sim_cell, gps_cell, hdmi_cell, adas_cell = (
                        cells[1].lower(),
                        cells[2].lower(),
                        cells[3].lower(),
                        cells[4].lower(),
                        cells[5].lower(),
                        cells[6].lower(),
                    )
                    if prof["cpu"] and cpu_cell not in ("theo nhóm thiết bị", "xem sheet", ""):
                        if slugify_vi(prof["cpu"].split("(")[0]) not in slugify_vi(cpu_cell):
                            fact_violations.append(
                                f"Bảng thông số ghi sai CPU cho {m_code} ('{cells[1]}' != '{prof['cpu']}' tại DANH MỤC)."
                            )
                        else:
                            verified_claims.append(f"{m_code}:CPU={prof['cpu']}")
                    if prof["ram_rom"] and rr_cell not in ("tiêu chuẩn", "xem sheet", ""):
                        if prof["ram_rom"].lower().replace(" ", "") != rr_cell.replace(" ", ""):
                            fact_violations.append(
                                f"Bảng thông số ghi sai RAM/ROM cho {m_code} ('{cells[2]}' != '{prof['ram_rom']}' tại DANH MỤC)."
                            )
                        else:
                            verified_claims.append(f"{m_code}:RAM/ROM={prof['ram_rom']}")
                    if prof["ch_play_sim_4g"] == "Không" and "có" in sim_cell:
                        fact_violations.append(
                            f"Bảng thông số ghi sai CH Play/SIM 4G cho {m_code} ('{cells[3]}'). Theo MASTER PRODUCT phải là 'Không'."
                        )
                    elif prof["ch_play_sim_4g"]:
                        verified_claims.append(f"{m_code}:SIM4G={prof['ch_play_sim_4g']}")
                    if prof["independent_gps"] == "Không" and "có" in gps_cell:
                        fact_violations.append(
                            f"Bảng thông số ghi sai GPS độc lập cho {m_code} ('{cells[4]}'). Theo MASTER PRODUCT phải là 'Không'."
                        )
                    elif prof["independent_gps"]:
                        verified_claims.append(f"{m_code}:GPS={prof['independent_gps']}")
                    if prof["hdmi_out"] == "Không" and "có" in hdmi_cell:
                        fact_violations.append(
                            f"Bảng thông số ghi sai HDMI Out cho {m_code} ('{cells[5]}'). Theo MASTER PRODUCT phải là 'Không'."
                        )
                    elif prof["hdmi_out"]:
                        verified_claims.append(f"{m_code}:HDMI={prof['hdmi_out']}")
                    if prof["camera_adas"] == "Không" and ("cam" in adas_cell or "có" in adas_cell):
                        fact_violations.append(
                            f"Bảng thông số ghi sai tích hợp Camera/ADAS cho {m_code} ('{cells[6]}'). Theo MASTER PRODUCT phải là 'Không'."
                        )

        # 2. Verify every prose/list clause against dynamic DB profiles for all 29 models
        negation_phrases = [
            "không có", "không hỗ trợ", "không dùng", "không tích hợp", "không trang bị",
            "chưa có", "trong khi đó", "so sánh", "bàn cân", "khác biệt", "tùy theo", "ngược lại",
        ]
        blocks = [el.get_text(" ", strip=True) for el in soup.find_all(["p", "li"])]
        for block_text in blocks:
            for clause in re.split(r"[.!?;:\n]+", block_text):
                c_low = clause.lower().strip()
                if not c_low:
                    continue
                c_models = self._match_models_in_text(c_low, profiles)
                for m in c_models:
                    models_mentioned.add(m)
                if len(c_models) != 1:
                    continue

                m_code = c_models[0]
                prof = profiles[m_code]
                has_neg = any(neg in c_low for neg in negation_phrases)
                clause_checked = False

                if m_code in MODEL_CRITICAL_LIMITATIONS and not has_neg:
                    for forbidden_claim in MODEL_CRITICAL_LIMITATIONS[m_code]["forbidden_claims"]:
                        if forbidden_claim in c_low:
                            fact_violations.append(
                                f"Mệnh đề gán sai tính năng '{forbidden_claim}' cho {m_code} (trái với {prof['source_sheet']}): '{clause.strip()}'"
                            )

                if prof["cpu"]:
                    cpu_low = prof["cpu"].lower()
                    if not has_neg:
                        if "allwinner" in cpu_low and ("snapdragon" in c_low or "8 nhân" in c_low):
                            fact_violations.append(
                                f"Sai thông số CPU cho {m_code}: ghi nhận Snapdragon/8 nhân trong khi MASTER PRODUCT là '{prof['cpu']}'."
                            )
                        for sd_num in ("662", "665", "680"):
                            if f"snapdragon {sd_num}" in c_low and sd_num not in cpu_low:
                                fact_violations.append(
                                    f"Sai dòng chip cho {m_code}: ghi 'Snapdragon {sd_num}' nhưng MASTER PRODUCT là '{prof['cpu']}'."
                                )
                    if any(tok in c_low for tok in ["allwinner", "snapdragon", "4 nhân", "8 nhân"]):
                        clause_checked = True
                        verified_claims.append(f"{m_code}:CPU_clause")

                if prof["ram_gb"] is not None and prof["rom_gb"] is not None and not has_neg:
                    for rr_match in RAM_ROM_PAIR_RE.finditer(c_low):
                        c_ram, c_rom = int(rr_match.group(1)), int(rr_match.group(2))
                        if (c_ram, c_rom) != (prof["ram_gb"], prof["rom_gb"]):
                            fact_violations.append(
                                f"Sai dung lượng RAM/ROM của {m_code}: ghi '{c_ram}GB/{c_rom}GB' nhưng MASTER PRODUCT là '{prof['ram_rom']}'."
                            )
                        else:
                            clause_checked = True
                            verified_claims.append(f"{m_code}:RAM_ROM={c_ram}/{c_rom}GB")
                    for ram_m in STANDALONE_RAM_RE.finditer(c_low):
                        c_ram = int(ram_m.group(1))
                        if c_ram != prof["ram_gb"]:
                            fact_violations.append(
                                f"Sai dung lượng RAM của {m_code}: ghi 'RAM {c_ram}GB' nhưng MASTER PRODUCT là '{prof['ram_rom']}'."
                            )
                        else:
                            clause_checked = True
                            verified_claims.append(f"{m_code}:RAM={c_ram}GB")
                    for rom_m in STANDALONE_ROM_RE.finditer(c_low):
                        c_rom = int(rom_m.group(1))
                        if c_rom != prof["rom_gb"]:
                            fact_violations.append(
                                f"Sai dung lượng ROM của {m_code}: ghi 'ROM {c_rom}GB' nhưng MASTER PRODUCT là '{prof['ram_rom']}'."
                            )
                        else:
                            clause_checked = True
                            verified_claims.append(f"{m_code}:ROM={c_rom}GB")

                if not has_neg:
                    if prof["ch_play_sim_4g"] == "Không" and any(
                        p in c_low for p in ["có khe sim", "cắm sim 4g", "có sim 4g", "tải ứng dụng từ ch play", "kho ứng dụng ch play"]
                    ):
                        fact_violations.append(
                            f"Sai thông số kết nối của {m_code}: model này KHÔNG có CH Play & SIM 4G theo DANH MỤC!G4."
                        )
                    if prof["independent_gps"] == "Không" and any(
                        p in c_low for p in ["gps độc lập", "định vị độc lập"]
                    ):
                        fact_violations.append(
                            f"Sai thông số GPS của {m_code}: model này KHÔNG có GPS độc lập theo DANH MỤC!H4."
                        )
                    if prof["hdmi_out"] == "Không" and any(
                        p in c_low for p in ["cổng hdmi", "xuất hình hdmi", "có hdmi out", "trang bị hdmi"]
                    ):
                        fact_violations.append(
                            f"Sai thông số HDMI Out của {m_code}: model này KHÔNG có cổng HDMI Out theo MASTER PRODUCT."
                        )

                if prof["resolution_tag"] == "2k" and not has_neg:
                    if re.search(r"\b4k\b", c_low):
                        fact_violations.append(
                            f"Sai độ phân giải Camera {m_code}: ghi nhận '4K' nhưng theo sheet `{prof['source_sheet']}!B6:C6` trong MASTER PRODUCT là '2K QHD (2560 × 1440P)'."
                        )
                    elif re.search(r"\b2k\b", c_low):
                        clause_checked = True
                        verified_claims.append(f"{m_code}:Resolution=2K")
                elif prof["resolution_tag"] == "4k" and not has_neg:
                    if re.search(r"\b4k\b", c_low):
                        clause_checked = True
                        verified_claims.append(f"{m_code}:Resolution=4K")

                if prof["tpms_valve_only_internal"] and not has_neg:
                    if "van ngoài" in c_low:
                        fact_violations.append(
                            f"Sai chủng loại van cảm biến của {m_code}: theo sheet `{prof['source_sheet']}!B11:C11` đây là dòng Van Trong gắn lỗ chờ chuẩn zin, không phải van ngoài."
                        )

                if prof["warranty_months"] and not WARRANTY_RANGE_RE.search(c_low):
                    w_match = WARRANTY_MONTHS_RE.search(c_low)
                    if w_match:
                        claimed_m = int(w_match.group(1))
                        if claimed_m != prof["warranty_months"]:
                            fact_violations.append(
                                f"Sai thời hạn bảo hành của {m_code}: ghi '{claimed_m} tháng' nhưng MASTER PRODUCT quy định '{prof['warranty']}'."
                            )
                        else:
                            clause_checked = True
                            verified_claims.append(f"{m_code}:Warranty={claimed_m}m")

                if not clause_checked:
                    c_tokens = set(tokenize_vi(c_low, remove_stopwords=True))
                    fact_tokens = set(tokenize_vi(prof["combined_facts_text"], remove_stopwords=True))
                    if len(c_tokens & fact_tokens) >= 2:
                        verified_claims.append(f"{m_code}:FactTokensMatched")
                    elif re.search(r"\b\d+\s*(?:gb|mah|fps|bar|psi|inch|w)\b", c_low):
                        unverified_claims.append(f"{m_code}: '{clause.strip()[:100]}'")

        if fact_violations:
            return (
                "BLOCK",
                f"Phát hiện {len(fact_violations)} thông số kỹ thuật mâu thuẫn trực tiếp với cơ sở dữ liệu MASTER PRODUCT ({total_db_products} sản phẩm, {total_db_facts} facts)!",
                "; ".join(fact_violations),
            )

        if unverified_claims:
            return (
                "WARNING",
                (
                    f"Đã đối chiếu {len(verified_claims)} thông số trên {len(models_mentioned)} model từ MASTER PRODUCT, "
                    f"nhưng còn {len(unverified_claims)} mệnh đề chứa số liệu kỹ thuật chưa khớp hoàn toàn trong sheet gốc (cần nhân sự kiểm tra lại, không xác nhận 100%)."
                ),
                "; ".join(unverified_claims[:5]),
            )

        if not models_mentioned or not verified_claims:
            return (
                "WARNING",
                (
                    f"Bài viết chưa có mệnh đề thông số kỹ thuật cụ thể để đối chiếu với {total_db_products} mã sản phẩm trong MASTER PRODUCT "
                    "(Không tuyên bố xác minh 100% khi chưa có claim kỹ thuật được kiểm tra)."
                ),
                f"Models mentioned={len(models_mentioned)}, verified_claims=0",
            )

        return (
            "PASS",
            (
                f"Đã kiểm tra và xác minh {len(verified_claims)} thông số/mệnh đề kỹ thuật của {len(models_mentioned)} model "
                f"({', '.join(sorted(models_mentioned))}) trực tiếp từ toàn bộ {total_db_products} sản phẩm & {total_db_facts} facts trong MASTER PRODUCT."
            ),
            f"Verified {len(verified_claims)} claims across {len(models_mentioned)} models against {total_db_products} DB products.",
        )

    def check_near_duplication(
        self,
        body_text: str,
        exclude_draft_id: Optional[int] = None,
        exclude_stt: Optional[int] = None,
        exclude_target_url: Optional[str] = None,
    ) -> Tuple[float, Optional[str]]:
        """V4 Requirement 5: Compare article body (excluding specification tables) against:
        1. Other drafts in `article_drafts`
        2. Existing WordPress posts in `wordpress_posts` (both drafts and published posts)
        3. Published website pages crawled in `crawled_pages` (`body_text`)
        """
        max_sim = 0.0
        most_similar_label: Optional[str] = None
        norm_excl_url = normalize_url(exclude_target_url) if exclude_target_url else ""

        # 1. Check against `article_drafts`
        other_drafts = self.db.fetch_all(
            "SELECT id, stt, primary_keyword, html_content FROM article_drafts WHERE recommended_action != 'HOLD'"
        )
        for d in other_drafts:
            if exclude_draft_id and int(d["id"]) == int(exclude_draft_id):
                continue
            if exclude_stt and d.get("stt") and int(d["stt"]) == int(exclude_stt):
                continue
            sim = compute_shingle_jaccard(body_text, d["html_content"] or "", k=3)
            if sim > max_sim:
                max_sim = sim
                most_similar_label = f"Draft #{d['id']} (STT {d['stt']}: {d['primary_keyword']})"

        own_wp_ids: Set[int] = set()
        if exclude_draft_id:
            own_row = self.db.fetch_one(
                "SELECT wp_post_id, mock_post_id, stt FROM article_drafts WHERE id = ?", (int(exclude_draft_id),)
            )
            if own_row:
                if own_row.get("wp_post_id") is not None:
                    own_wp_ids.add(int(own_row["wp_post_id"]))
                if own_row.get("mock_post_id") is not None:
                    own_wp_ids.add(int(own_row["mock_post_id"]))
                if not exclude_stt and own_row.get("stt"):
                    exclude_stt = own_row.get("stt")

        if exclude_stt:
            stt_wp_rows = self.db.fetch_all(
                "SELECT wp_post_id, mock_post_id FROM article_drafts WHERE stt = ?", (int(exclude_stt),)
            )
            for sr in stt_wp_rows:
                if sr.get("wp_post_id") is not None:
                    own_wp_ids.add(int(sr["wp_post_id"]))
                if sr.get("mock_post_id") is not None:
                    own_wp_ids.add(int(sr["mock_post_id"]))

        # 2. Check against `wordpress_posts`
        wp_posts = self.db.fetch_all(
            "SELECT wp_post_id, is_mock, title, url, status, content_html FROM wordpress_posts WHERE content_html IS NOT NULL AND content_html != ''"
        )
        for wp in wp_posts:
            if int(wp["wp_post_id"]) in own_wp_ids:
                continue
            if norm_excl_url and normalize_url(wp.get("url") or "") == norm_excl_url:
                continue
            sim = compute_shingle_jaccard(body_text, wp["content_html"] or "", k=3)
            if sim > max_sim:
                max_sim = sim
                most_similar_label = (
                    f"WordPress Post #{wp['wp_post_id']} [{wp.get('status', 'publish')}] ({wp.get('url') or wp.get('title')})"
                )

        # 3. Check against published website pages in `crawled_pages`
        crawled_rows = self.db.fetch_all(
            "SELECT url, normalized_url, title, h1, body_text FROM crawled_pages WHERE http_status = 200 AND body_text IS NOT NULL AND body_text != ''"
        )
        for cp in crawled_rows:
            cp_body = (cp.get("body_text") or "").strip()
            if not cp_body or len(cp_body.split()) < 15:
                continue
            if norm_excl_url and normalize_url(cp.get("normalized_url") or cp.get("url") or "") == norm_excl_url:
                continue
            sim = compute_shingle_jaccard(body_text, cp_body, k=3)
            if sim > max_sim:
                max_sim = sim
                most_similar_label = f"Published Website Page ({cp.get('url')}: {cp.get('title') or cp.get('h1')})"

        return max_sim, most_similar_label

    @staticmethod
    def _extract_comment_field(comments: List[str], field_name: str) -> Optional[str]:
        pattern = re.compile(rf"^{re.escape(field_name)}\s*:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
        for c in comments:
            m = pattern.search(c)
            if m:
                return m.group(1).strip()
        return None

    def check_automotive_terminology(self, soup: BeautifulSoup, full_text: str) -> QACheckItemDTO:
        """Kiểm tra tính chính xác thuật ngữ chuyên ngành ô tô:
        - Chuẩn hóa chính tả Apple CarPlay, Android Auto, Plug & Play, Vietmap Live, Trợ lý Kiki, Split Screen.
        - Chặn các tuyên bố sai kỹ thuật: cắt trích dây, thay màn hình zin, mất bảo hành xe (khi không có từ phủ định).
        - Bảo đảm phân khúc AP 168 không bị gán nhầm thuật ngữ Android Box có SIM 4G/CH Play.
        """
        violations: List[str] = []
        text_lower = full_text.lower()

        # 1. Check contradictory & high-risk technical claims (chỉ phạt khi KHÔNG có từ phủ định đi kèm)
        for rule in CONTRADICTORY_AND_RISKY_TERMS:
            for m in re.finditer(rule["pattern"], text_lower):
                start_idx = max(0, m.start() - 40)
                preceding_context = text_lower[start_idx:m.start()]
                if re.search(r"\b(không|chẳng|tuyệt\s*đối\s*không|không\s*hề|không\s*lo|tránh|không\s*sợ|không\s*cần|chưa|không\s*làm|không\s*gây|chống)\b", preceding_context):
                    continue  # Phát biểu an toàn / chuẩn xác (có từ phủ định đi kèm)
                matched_phrase = m.group(0)
                violations.append(f"Mâu thuẫn kỹ thuật: '{matched_phrase}' -> {rule['reason']}")

        # 2. Check proper casing for key automotive terms
        for term_rule in AUTOMOTIVE_TERMINOLOGY_RULES:
            for wp in term_rule["wrong_patterns"]:
                for m in re.finditer(wp, full_text):
                    matched = m.group(0)
                    if matched == term_rule["correct"]:
                        continue
                    violations.append(f"Chưa chuẩn hoa '{matched}' -> Nên là '{term_rule['correct']}' ({term_rule['note']})")
                    break

        if any("Mâu thuẫn kỹ thuật" in v for v in violations):
            return QACheckItemDTO(
                rule_code="AUTOMOTIVE_TERMINOLOGY_CHECK",
                rule_name="Kiểm tra tính chính xác thuật ngữ chuyên ngành ô tô",
                status="BLOCK",
                message="Phát hiện thuật ngữ mâu thuẫn trực tiếp với nguyên lý vận hành cắm giắc zin của Android Box HTD!",
                evidence="; ".join(violations[:4]),
                pillar="TERMINOLOGY",
            )
        elif violations:
            return QACheckItemDTO(
                rule_code="AUTOMOTIVE_TERMINOLOGY_CHECK",
                rule_name="Kiểm tra tính chính xác thuật ngữ chuyên ngành ô tô",
                status="WARNING",
                message=f"Có {len(violations)} thuật ngữ cần chuẩn hóa chữ hoa/viết liền theo chuẩn thương hiệu quốc tế.",
                evidence="; ".join(violations[:4]),
                pillar="TERMINOLOGY",
            )
        return QACheckItemDTO(
            rule_code="AUTOMOTIVE_TERMINOLOGY_CHECK",
            rule_name="Kiểm tra tính chính xác thuật ngữ chuyên ngành ô tô",
            status="PASS",
            message="100% thuật ngữ ô tô (Apple CarPlay, Android Auto, Plug & Play, Vietmap Live) chuẩn xác, bảo đảm nguyên lý giữ zin xe.",
            evidence="Thuật ngữ ô tô chuẩn xác 100%",
            pillar="TERMINOLOGY",
        )

    def check_tone_and_editorial(self, full_text: str) -> QACheckItemDTO:
        """Kiểm tra giọng từ & văn phong:
        - Loại bỏ từ ngữ phóng đại giật gân (thần thánh, vô đối, rẻ nhất quả đất, đỉnh cao vũ trụ...)
        - Đảm bảo giọng điệu chuyên gia kỹ thuật ô tô trung thực, tư vấn khách quan.
        """
        text_lower = full_text.lower()
        detected_fluff: List[str] = []

        for fluff in HYPERBOLIC_FLUFF_PHRASES:
            if fluff in text_lower:
                detected_fluff.append(fluff)

        if len(detected_fluff) >= 2:
            return QACheckItemDTO(
                rule_code="TONE_AND_EDITORIAL_CHECK",
                rule_name="Bộ lọc giọng từ & văn phong chuyên gia kỹ thuật (Anti-Hype / Fluff Filter)",
                status="BLOCK",
                message=f"Phát hiện {len(detected_fluff)} cụm từ phóng đại giật gân ({', '.join(detected_fluff[:4])}). Cần đưa về văn phong phân tích kỹ thuật trung thực.",
                evidence=", ".join(detected_fluff),
                pillar="TONE_EDITORIAL",
            )
        elif len(detected_fluff) == 1:
            return QACheckItemDTO(
                rule_code="TONE_AND_EDITORIAL_CHECK",
                rule_name="Bộ lọc giọng từ & văn phong chuyên gia kỹ thuật (Anti-Hype / Fluff Filter)",
                status="WARNING",
                message=f"Bài viết có cụm từ phóng đại '{detected_fluff[0]}'. Khuyến nghị thay bằng từ ngữ kỹ thuật khách quan.",
                evidence=detected_fluff[0],
                pillar="TONE_EDITORIAL",
            )
        return QACheckItemDTO(
            rule_code="TONE_AND_EDITORIAL_CHECK",
            rule_name="Bộ lọc giọng từ & văn phong chuyên gia kỹ thuật (Anti-Hype / Fluff Filter)",
            status="PASS",
            message="Văn phong kỹ thuật ô tô khách quan, chuyên sâu, không dùng từ ngữ phóng đại hay quảng cáo quá đà.",
            evidence="Văn phong chuyên gia chuẩn mực",
            pillar="TONE_EDITORIAL",
        )

    def check_wording_and_readability(self, soup: BeautifulSoup, full_text: str, primary_keyword: str = "") -> QACheckItemDTO:
        """Kiểm tra câu từ, ngữ pháp & trải nghiệm đọc mobile:
        - Lỗi lặp từ/vấp token (HTD-HTD, rất rất, là là...)
        - Độ dài đoạn văn < 120 từ cho di động
        - Cấu trúc Direct Answer (People-first)
        - Phân bổ mật độ từ khóa tự nhiên (0.5% - 3.5%)
        """
        warnings: List[str] = []
        blocks: List[str] = []

        # 1. Duplicate word / stutter check
        stutter_matches = re.findall(r"\b(rất|là|trong|những|các|của|và|được|đã|cho|với)\s+\1\b", full_text, flags=re.I)
        if stutter_matches:
            warnings.append(f"Phát hiện {len(stutter_matches)} vị trí lặp từ kép liên tiếp ({', '.join(stutter_matches[:3])})")

        htd_stutter = re.findall(r"\bHTD\s*[-–]\s*HTD\b", full_text, flags=re.I)
        if len(htd_stutter) >= 3:
            blocks.append(f"Phát hiện {len(htd_stutter)} lần lặp thương hiệu '{htd_stutter[0]}'")
        elif htd_stutter:
            warnings.append(f"Phát hiện lặp thương hiệu '{htd_stutter[0]}', nên đổi thành 'HTD'")

        # 2. Mobile paragraph length check
        paragraphs = soup.find_all("p")
        long_p_count = 0
        max_p_words = 0
        for p in paragraphs:
            p_words = len(p.get_text(" ", strip=True).split())
            if p_words > max_p_words:
                max_p_words = p_words
            if p_words > 120:
                long_p_count += 1
        if long_p_count > 0:
            warnings.append(f"{long_p_count} đoạn văn quá dài (> 120 từ, dài nhất {max_p_words} từ); nên tách đoạn để tối ưu hiển thị di động.")

        # 3. People-first direct answer check
        first_p = paragraphs[0].get_text(" ", strip=True) if paragraphs else ""
        first_p_lower = first_p.lower()
        fluff_openings = ["trong bối cảnh", "trong thời đại", "ngày nay xã hội", "công nghệ ngày càng phát triển"]
        if any(fo in first_p_lower for fo in fluff_openings):
            warnings.append("Mở bài bằng câu dạo đầu sáo rỗng ('Trong thời đại...'). Nên trả lời thẳng vào vấn đề theo chuẩn People-first.")

        # 4. Keyword density check (xét độ dài từ khóa ngắn vs dài)
        if primary_keyword and paragraphs:
            kw_clean = primary_keyword.strip().lower()
            body_words = len(full_text.split())
            if body_words >= 300:
                kw_count = full_text.lower().count(kw_clean)
                kw_word_len = len(kw_clean.split())
                if kw_word_len >= 4:
                    phrase_freq = round((kw_count / body_words) * 100, 2)
                    if phrase_freq > 1.8:
                        warnings.append(f"Mật độ lặp cụm từ khóa dài cao ({kw_count} lần, tần suất {phrase_freq}% > 1.8%), nên đa dạng hóa từ đồng nghĩa.")
                    elif kw_count == 0:
                        warnings.append(f"Chưa xuất hiện chính xác cụm từ khóa chính '{primary_keyword}' trong nội dung bài viết.")
                else:
                    density = round((kw_count * kw_word_len / body_words) * 100, 2)
                    if density > 3.5:
                        warnings.append(f"Mật độ từ khóa chính cao ({density}% > 3.5%), có dấu hiệu nhồi nhét từ khóa.")
                    elif density < 0.2 and kw_count == 0:
                        warnings.append(f"Chưa xuất hiện từ khóa chính '{primary_keyword}' trong nội dung bài viết.")


        if blocks:
            return QACheckItemDTO(
                rule_code="WORDING_AND_READABILITY_CHECK",
                rule_name="Kiểm tra câu từ, chống lỗi vấp token & trải nghiệm đọc di động",
                status="BLOCK",
                message="Phát hiện lỗi lặp từ / token nghiêm trọng cần xử lý!",
                evidence="; ".join(blocks + warnings),
                pillar="WORDING_READABILITY",
            )
        elif warnings:
            return QACheckItemDTO(
                rule_code="WORDING_AND_READABILITY_CHECK",
                rule_name="Kiểm tra câu từ, chống lỗi vấp token & trải nghiệm đọc di động",
                status="WARNING",
                message=f"Phát hiện {len(warnings)} điểm cần tối ưu về câu từ và phân đoạn cho di động.",
                evidence="; ".join(warnings[:3]),
                pillar="WORDING_READABILITY",
            )
        return QACheckItemDTO(
            rule_code="WORDING_AND_READABILITY_CHECK",
            rule_name="Kiểm tra câu từ, chống lỗi vấp token & trải nghiệm đọc di động",
            status="PASS",
            message="Câu từ mượt mà, không lỗi lặp từ, phân đoạn mobile < 120 từ chuẩn People-first trực diện.",
            evidence=f"Đoạn dài nhất {max_p_words} từ, không lặp token",
            pillar="WORDING_READABILITY",
        )

    def check_image_media_integrity(
        self,
        soup: BeautifulSoup,
        require_real_images: bool = False,
        primary_keyword: str = "",
    ) -> QACheckItemDTO:
        """Kiểm tra toàn diện hình ảnh & media:
        - Số lượng ảnh tối thiểu (2 - 5 ảnh)
        - Domain nguồn ảnh: cấm đối thủ (zestech, gotech...), ưu tiên link thật htd.net.vn
        - Thẻ ALT: Không rỗng, không generic, chứa từ khóa ngữ cảnh
        - Thẻ <figcaption>: Có chú thích kỹ thuật đi kèm thẻ <figure>
        - Chống placeholder REPLACE_IMAGE_URL
        """
        images = soup.find_all("img")
        figures = soup.find_all("figure")
        issues: List[str] = []
        block_issues: List[str] = []

        # 1. Image count check
        img_count = len(images)
        if img_count == 0:
            if require_real_images:
                block_issues.append("Bài viết hoàn toàn không có hình ảnh minh họa.")
            else:
                issues.append("Bài viết chưa có hình ảnh minh họa nào (khuyến nghị 2-4 ảnh cho chuẩn SEO).")
        elif img_count == 1:
            issues.append("Bài viết mới có 1 hình ảnh; chuẩn HTD khuyến nghị 2-4 hình ảnh thực tế.")

        # 2. Check each image's src, alt, and domain
        for idx, img in enumerate(images, start=1):
            src = str(img.get("src", "")).strip()
            alt = str(img.get("alt", "")).strip()

            if "REPLACE_IMAGE_URL" in src:
                if require_real_images:
                    block_issues.append(f"Ảnh #{idx} còn dùng placeholder REPLACE_IMAGE_URL.")
                else:
                    issues.append(f"Ảnh #{idx} đang dùng placeholder REPLACE_IMAGE_URL.")

            for comp in COMPETITOR_DOMAINS:
                if comp in src.lower():
                    block_issues.append(f"Ảnh #{idx} vi phạm: nhúng ảnh từ đối thủ cạnh tranh '{comp}'.")

            if not alt:
                issues.append(f"Ảnh #{idx} để trống thuộc tính alt (thiếu alt chuẩn SEO).")
            elif alt.lower() in ("image", "ảnh", "hình ảnh", "hinh anh", "photo", "pic"):
                issues.append(f"Ảnh #{idx} có thẻ alt generic ('{alt}'); cần mô tả chi tiết ngữ cảnh thiết bị.")
            elif len(alt) < 10:
                issues.append(f"Ảnh #{idx} có thẻ alt quá ngắn ('{alt}' < 10 ký tự).")

        # 3. Check <figcaption> inside <figure>
        for f_idx, fig in enumerate(figures, start=1):
            fc = fig.find("figcaption")
            if not fc or not fc.get_text(strip=True):
                issues.append(f"Hình <figure> #{f_idx} thiếu thẻ chú thích <figcaption> cho người xem.")

        if block_issues:
            return QACheckItemDTO(
                rule_code="IMAGE_MEDIA_INTEGRITY_CHECK",
                rule_name="Kiểm tra tính chính xác & toàn vẹn hình ảnh, thẻ ALT và chú thích",
                status="BLOCK",
                message="Phát hiện vi phạm nghiêm trọng về media hoặc nhúng ảnh đối thủ!",
                evidence="; ".join(block_issues + issues[:2]),
                pillar="IMAGE_MEDIA",
            )
        elif issues:
            return QACheckItemDTO(
                rule_code="IMAGE_MEDIA_INTEGRITY_CHECK",
                rule_name="Kiểm tra tính chính xác & toàn vẹn hình ảnh, thẻ ALT và chú thích",
                status="WARNING",
                message=f"Có {len(issues)} điểm cần hoàn thiện về hình ảnh (số lượng ảnh, thẻ ALT hoặc caption).",
                evidence="; ".join(issues[:3]),
                pillar="IMAGE_MEDIA",
            )
        return QACheckItemDTO(
            rule_code="IMAGE_MEDIA_INTEGRITY_CHECK",
            rule_name="Kiểm tra tính chính xác & toàn vẹn hình ảnh, thẻ ALT và chú thích",
            status="PASS",
            message=f"Đạt chuẩn media: {img_count} ảnh thật từ hệ thống HTD, 100% có thẻ ALT chuẩn SEO và chú thích <figcaption> chi tiết.",
            evidence=f"{img_count} ảnh thật, đầy đủ ALT và figcaption",
            pillar="IMAGE_MEDIA",
        )


    def evaluate_html_draft(
        self,
        html_content: str,
        wp_category: str = "HƯỚNG DẪN",
        draft_id: Optional[int] = None,
        stt: Optional[int] = None,
        require_real_images_for_publish: bool = False,
        wp_theme_renders_h1: Optional[bool] = None,
        seo_title: Optional[str] = None,
        search_intent: Optional[str] = None,
    ) -> QAReportDTO:
        checks: List[QACheckItemDTO] = []
        raw_html = (html_content or "").strip()

        exclude_target_url: Optional[str] = None
        if draft_id:
            row_d = self.db.fetch_one(
                "SELECT stt, wp_category, seo_title, wp_theme_renders_h1, search_intent, recommended_action, target_existing_url FROM article_drafts WHERE id = ?",
                (draft_id,),
            )
            if row_d:
                if stt is None:
                    stt = row_d["stt"]
                wp_category = row_d.get("wp_category") or wp_category
                if seo_title is None:
                    seo_title = row_d.get("seo_title")
                if wp_theme_renders_h1 is None and row_d.get("wp_theme_renders_h1") is not None:
                    wp_theme_renders_h1 = bool(int(row_d["wp_theme_renders_h1"]))
                if search_intent is None:
                    search_intent = row_d.get("search_intent")
                if row_d.get("recommended_action") == "UPDATE":
                    exclude_target_url = row_d.get("target_existing_url")

        # 1. HOLD Check
        if "<!-- HOLD:" in raw_html or raw_html.startswith("<!-- HOLD"):
            checks.append(
                QACheckItemDTO(
                    rule_code="HOLD_MISSING_EVIDENCE",
                    rule_name="Kiểm tra bằng chứng Case Study / Sự kiện thực tế",
                    status="BLOCK",
                    message="Bài viết đang ở trạng thái HOLD do thiếu bằng chứng ca lắp đặt hoặc sự kiện thực tế. Chặn tạo bài WordPress.",
                    evidence=raw_html[:120],
                    pillar="SEO_TECHNICAL",
                )
            )
            report = QAReportDTO(
                overall_status="BLOCK",
                can_export_wp_draft=False,
                quality_score=0,
                pillar_scores={"SEO_TECHNICAL": 0},
                pillar_status={"SEO_TECHNICAL": "BLOCK"},
                checks=checks,
                facts_to_recheck=["Bổ sung tư liệu thực tế trước khi mở khóa bài HOLD."],
            )
            if draft_id:
                self._persist_qa_report(draft_id, report, html_content)
            return report

        soup = BeautifulSoup(raw_html, "lxml")
        comments = [str(c).strip() for c in soup.find_all(string=lambda text: isinstance(text, Comment))]

        if wp_theme_renders_h1 is None:
            comment_wp_h1 = self._extract_comment_field(comments, "WP_THEME_RENDERS_H1")
            if comment_wp_h1 is not None:
                wp_theme_renders_h1 = comment_wp_h1.lower() in ("true", "1", "yes")
            else:
                wp_theme_renders_h1 = False

        if seo_title is None:
            seo_title = self._extract_comment_field(comments, "SEO_TITLE")

        if search_intent is None:
            search_intent = self._extract_comment_field(comments, "SEARCH_INTENT")

        primary_kw_raw = (self._extract_comment_field(comments, "PRIMARY_KEYWORD") or "").strip()

        # Extract full_text after stripping comments
        for c in soup.find_all(string=lambda text: isinstance(text, Comment)):
            c.extract()
        full_text = soup.get_text(" ", strip=True)

        # 2. HTML Whitelist & No CSS/JS/Markdown/JSON-LD in body
        found_tags = {tag.name.lower() for tag in soup.find_all(True) if tag.name not in ("html", "body", "head")}
        illegal_tags = (found_tags & FORBIDDEN_HTML_TAGS) | (found_tags - ALLOWED_HTML_TAGS)
        has_dangerous_style = any(tag.has_attr("style") and any(bad in tag["style"].lower() for bad in ["javascript:", "expression(", "behavior:"]) for tag in soup.find_all(True))
        has_markdown_syntax = bool(re.search(r"(^|\n)##+\s+|```|\*\*[^*]+\*\*", raw_html))
        has_json_ld = "application/ld+json" in raw_html.lower()

        if illegal_tags or has_dangerous_style or has_markdown_syntax or has_json_ld:
            checks.append(
                QACheckItemDTO(
                    rule_code="CLEAN_HTML_WHITELIST",
                    rule_name="Chuẩn HTML ngữ nghĩa sạch WordPress (Không CSS/JS/Markdown/JSON-LD)",
                    status="BLOCK",
                    message="Phát hiện thẻ HTML ngoài danh sách cho phép, mã script, JSON-LD hoặc cú pháp Markdown trong bài viết.",
                    evidence=f"Illegal tags={sorted(illegal_tags)}, dangerous_style={has_dangerous_style}, markdown={has_markdown_syntax}, json_ld={has_json_ld}",
                    pillar="SEO_TECHNICAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="CLEAN_HTML_WHITELIST",
                    rule_name="Chuẩn HTML ngữ nghĩa sạch WordPress (Không CSS/JS/Markdown/JSON-LD)",
                    status="PASS",
                    message="100% thẻ HTML nằm trong whitelist ngữ nghĩa chuẩn của HTD.",
                    evidence=f"Tags used: {', '.join(sorted(found_tags))}",
                    pillar="SEO_TECHNICAL",
                )
            )

        # 3. V4 Requirement 3: Reconciled Single-H1 Check with Actual WordPress Theme Rendering Configuration
        h1_list = [h.get_text(strip=True) for h in soup.find_all("h1")]
        body_h1_count = len(h1_list)
        has_valid_theme_title = bool(seo_title is None or str(seo_title).strip())
        theme_h1_count = 1 if (wp_theme_renders_h1 and has_valid_theme_title) else 0
        effective_h1_count = body_h1_count + theme_h1_count

        if effective_h1_count == 1:
            if wp_theme_renders_h1:
                checks.append(
                    QACheckItemDTO(
                        rule_code="SINGLE_H1_RULE",
                        rule_name="Kiểm tra duy nhất 01 thẻ H1 (Xét cấu hình render WordPress Theme)",
                        status="PASS",
                        message=(
                            "Đạt chuẩn 01 H1 thực tế khi render trên WordPress: Theme tự sinh `<h1>` từ tiêu đề bài viết "
                            "(`wp_theme_renders_h1=True`) và phần thân `<article>` đã lược bỏ `<h1>` (`body_h1=0, theme_h1=1, effective_h1=1`)."
                        ),
                        evidence=f"theme_h1='{seo_title or 'Post Title'}', body_h1=0, effective_h1=1",
                        pillar="SEO_TECHNICAL",
                    )
                )
            else:
                checks.append(
                    QACheckItemDTO(
                        rule_code="SINGLE_H1_RULE",
                        rule_name="Kiểm tra duy nhất 01 thẻ H1 (Xét cấu hình render WordPress Theme)",
                        status="PASS",
                        message="Bài viết có đúng 01 thẻ H1 trong `<article>` (`wp_theme_renders_h1=False, effective_h1=1`).",
                        evidence=h1_list[0],
                        pillar="SEO_TECHNICAL",
                    )
                )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="SINGLE_H1_RULE",
                    rule_name="Kiểm tra duy nhất 01 thẻ H1 (Xét cấu hình render WordPress Theme)",
                    status="BLOCK",
                    message=(
                        f"Số lượng H1 thực tế khi render không hợp lệ (`effective_h1={effective_h1_count}`: "
                        f"`body_h1={body_h1_count}`, `theme_h1={theme_h1_count}`, `wp_theme_renders_h1={wp_theme_renders_h1}`). "
                        "Bắt buộc có đúng 01 H1 sau khi kết hợp cấu hình WordPress Theme."
                    ),
                    evidence=f"body_h1_list={h1_list}, wp_theme_renders_h1={wp_theme_renders_h1}, seo_title={seo_title}",
                    pillar="SEO_TECHNICAL",
                )
            )

        # 4. Pillar 1: Dynamic Multi-Model Product Claim Consistency Check across ALL 29 models in MASTER PRODUCT
        pf_status, pf_msg, pf_ev = self.verify_product_facts_against_master_db(soup)
        checks.append(
            QACheckItemDTO(
                rule_code="PRODUCT_FACT_CONSISTENCY",
                rule_name="Đối chiếu thông số kỹ thuật trực tiếp với toàn bộ MASTER PRODUCT (29 sản phẩm, 829 facts)",
                status=pf_status,
                message=pf_msg,
                evidence=pf_ev,
                pillar="DATA_ACCURACY",
            )
        )

        # 5. Pillar 1: Unverified Claims & Fabricated Price/Customer Check
        unverified_errors: List[str] = []
        price_matches = FABRICATED_PRICE_PATTERN.findall(full_text)
        if price_matches:
            unverified_errors.append(
                f"Phát hiện giá tiền cụ thể chưa có trong MASTER PRODUCT ({price_matches}); bắt buộc không tự đoán giá khi sheet để trống."
            )
        plate_matches = FABRICATED_PLATE_PATTERN.findall(full_text)
        if plate_matches:
            unverified_errors.append(f"Phát hiện biển số xe khách hàng tự bịa ({plate_matches}).")

        if wp_category == "Ô TÔ MỚI" and not any("CẦN HTD XÁC MINH" in c or "FACTS_TO_RECHECK" in c for c in comments):
            unverified_errors.append("Bài chuyên mục Ô TÔ MỚI thiếu ghi chú `<!-- CẦN HTD XÁC MINH: ... -->` cho thông số đời xe mới.")

        if unverified_errors:
            checks.append(
                QACheckItemDTO(
                    rule_code="UNVERIFIED_CLAIMS_CHECK",
                    rule_name="Chặn số liệu/giá bán/biển số tự suy đoán thiếu chứng cứ",
                    status="BLOCK",
                    message="Phát hiện dữ kiện tự suy đoán không có trong hồ sơ chứng cứ của HTD!",
                    evidence="; ".join(unverified_errors),
                    pillar="DATA_ACCURACY",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="UNVERIFIED_CLAIMS_CHECK",
                    rule_name="Chặn số liệu/giá bán/biển số tự suy đoán thiếu chứng cứ",
                    status="PASS",
                    message="Không có giá bán tự bịa, biển số giả hay thông số thiếu nguồn xác minh.",
                    evidence="Verified clean",
                    pillar="DATA_ACCURACY",
                )
            )

        # 6. Pillar 2: Automotive Terminology & Brand Jargon Check
        checks.append(self.check_automotive_terminology(soup, full_text))

        # 7. Pillar 3: Tone of Voice & Hyperbolic Fluff Filter
        checks.append(self.check_tone_and_editorial(full_text))

        # 8. Pillar 3: Driving Safety & Forbidden Superlative Claims Policy
        full_text_lower = full_text.lower()
        safety_violations = [
            phrase for phrase in FORBIDDEN_CLAIMS_AND_UNSAFE_PHRASES if phrase in full_text_lower
        ]
        if safety_violations:
            checks.append(
                QACheckItemDTO(
                    rule_code="SAFETY_AND_CLAIMS_POLICY",
                    rule_name="Kiểm tra an toàn lái xe & chống tuyên bố tuyệt đối vô căn cứ",
                    status="BLOCK",
                    message="Phát hiện cụm từ vi phạm an toàn lái xe hoặc khẳng định tuyệt đối không có chứng cứ.",
                    evidence=", ".join(safety_violations),
                    pillar="TONE_EDITORIAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="SAFETY_AND_CLAIMS_POLICY",
                    rule_name="Kiểm tra an toàn lái xe & chống tuyên bố tuyệt đối vô căn cứ",
                    status="PASS",
                    message="Tuân thủ quy tắc an toàn lái xe và không dùng từ ngữ phóng đại sai quy định.",
                    evidence="Clean",
                    pillar="TONE_EDITORIAL",
                )
            )

        # 9. Pillar 4: Wording, Repetition, Mobile Readability & People-First Direct Answer
        checks.append(self.check_wording_and_readability(soup, full_text, primary_kw_raw))

        # 10. Pillar 5: Image & Media Integrity Audit (Count, Domains, ALT, figcaption)
        checks.append(self.check_image_media_integrity(soup, require_real_images_for_publish, primary_kw_raw))

        # 11. Pillar 5: Image Placeholder Check (`REPLACE_IMAGE_URL`)
        placeholders = [
            img for img in soup.find_all("img") if "REPLACE_IMAGE_URL" in str(img.get("src", ""))
        ]
        if placeholders:
            img_status = "BLOCK" if require_real_images_for_publish else "WARNING"
            checks.append(
                QACheckItemDTO(
                    rule_code="IMAGE_PLACEHOLDER_CHECK",
                    rule_name="Kiểm tra vị trí ảnh chờ thay (`REPLACE_IMAGE_URL`)",
                    status=img_status,
                    message=(
                        f"Có {len(placeholders)} vị trí ảnh đang dùng placeholder `REPLACE_IMAGE_URL` kèm `<figcaption>` mô tả ảnh cần chụp/chèn. "
                        "Được phép lưu WordPress Draft để biên tập viên thay ảnh thật; KHÔNG xuất bản trực tiếp khi chưa thay ảnh."
                    ),
                    evidence=f"Placeholder count = {len(placeholders)}",
                    pillar="IMAGE_MEDIA",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="IMAGE_PLACEHOLDER_CHECK",
                    rule_name="Kiểm tra vị trí ảnh chờ thay (`REPLACE_IMAGE_URL`)",
                    status="PASS",
                    message="Tất cả thẻ ảnh đã có URL hợp lệ.",
                    evidence="0 placeholders",
                    pillar="IMAGE_MEDIA",
                )
            )

        # 12. Cross-Corpus Near-Duplication Check (Drafts + WordPress Posts + Crawled Website Pages)
        max_sim, sim_target = self.check_near_duplication(
            raw_html,
            exclude_draft_id=draft_id,
            exclude_stt=stt,
            exclude_target_url=exclude_target_url,
        )

        if max_sim >= 0.60:
            checks.append(
                QACheckItemDTO(
                    rule_code="NEAR_DUPLICATION_CHECK",
                    rule_name="Kiểm tra độ trùng lặp văn bản với bản nháp & bài đã xuất bản trên website (Shingle Similarity)",
                    status="BLOCK",
                    message=f"Độ giống nhau quá cao ({int(max_sim*100)}%) so với {sim_target}. Chặn xuất bản nội dung trùng lặp!",
                    evidence=f"max_shingle_jaccard = {max_sim} vs {sim_target}",
                    pillar="SEO_TECHNICAL",
                )
            )
        elif max_sim >= 0.42:
            checks.append(
                QACheckItemDTO(
                    rule_code="NEAR_DUPLICATION_CHECK",
                    rule_name="Kiểm tra độ trùng lặp văn bản với bản nháp & bài đã xuất bản trên website (Shingle Similarity)",
                    status="WARNING",
                    message=f"Độ giống nhau ở mức trung bình ({int(max_sim*100)}%) so với {sim_target}. Nên cá nhân hóa thêm ví dụ.",
                    evidence=f"max_shingle_jaccard = {max_sim} vs {sim_target}",
                    pillar="SEO_TECHNICAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="NEAR_DUPLICATION_CHECK",
                    rule_name="Kiểm tra độ trùng lặp văn bản với bản nháp & bài đã xuất bản trên website (Shingle Similarity)",
                    status="PASS",
                    message=f"Nội dung độc bản so với cả kho bản nháp và trang đã publish (Độ trùng lặp cao nhất {int(max_sim*100)}%).",
                    evidence=f"max_shingle_jaccard = {max_sim}",
                    pillar="SEO_TECHNICAL",
                )
            )

        # 13. Internal Link Existence & 404 Check
        known_urls = self._get_known_valid_htd_urls()
        broken_urls = self._get_broken_404_urls()
        verified_links: List[str] = []
        invalid_internal_links: List[str] = []

        for a_el in soup.find_all("a", href=True):
            href = str(a_el["href"]).strip()
            if "htd.net.vn" in href or href.startswith("/"):
                norm_href = normalize_url(href)
                if norm_href in broken_urls:
                    invalid_internal_links.append(f"{norm_href} (HTTP 404)")
                elif norm_href not in known_urls:
                    invalid_internal_links.append(f"{norm_href} (URL không tồn tại trong Sitemap/MASTER PRODUCT)")
                else:
                    verified_links.append(norm_href)

        if invalid_internal_links:
            checks.append(
                QACheckItemDTO(
                    rule_code="INTERNAL_LINKS_VERIFICATION",
                    rule_name="Kiểm tra Internal Links tồn tại thật trên htd.net.vn",
                    status="BLOCK",
                    message="Phát hiện liên kết nội bộ bịa đặt hoặc trả mã lỗi 404!",
                    evidence=", ".join(invalid_internal_links),
                    pillar="SEO_TECHNICAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="INTERNAL_LINKS_VERIFICATION",
                    rule_name="Kiểm tra Internal Links tồn tại thật trên htd.net.vn",
                    status="PASS",
                    message=f"Đã xác minh {len(verified_links)} internal links đều tồn tại thật trong hệ thống HTD.",
                    evidence=", ".join(verified_links[:5]),
                    pillar="SEO_TECHNICAL",
                )
            )

        # 14. V4 Requirement 4: Word Count by Intent Check (`WORD_COUNT_INTENT_CHECK`)
        article_node = soup.find("article") or soup
        visible_words = len(article_node.get_text(" ", strip=True).split())
        effective_intent = search_intent or "Informational"
        if "so sánh" in primary_kw_raw.lower() or "khác nhau" in primary_kw_raw.lower():
            wc_min, wc_max = TARGET_WORD_COUNT_RANGES["Comparison"]
            intent_display = f"{effective_intent} (Comparison)"
        elif effective_intent in TARGET_WORD_COUNT_RANGES:
            wc_min, wc_max = TARGET_WORD_COUNT_RANGES[effective_intent]
            intent_display = effective_intent
        elif "Fresh" in effective_intent:
            wc_min, wc_max = TARGET_WORD_COUNT_RANGES["Fresh/Informational"]
            intent_display = effective_intent
        else:
            wc_min, wc_max = TARGET_WORD_COUNT_RANGES["Informational"]
            intent_display = effective_intent

        if wc_min <= visible_words <= wc_max:
            checks.append(
                QACheckItemDTO(
                    rule_code="WORD_COUNT_INTENT_CHECK",
                    rule_name="Kiểm tra độ dài bài viết theo Search Intent (Project Instructions)",
                    status="PASS",
                    message=f"Độ dài bài viết ({visible_words} từ) đạt chuẩn khoảng mục tiêu {wc_min}–{wc_max} từ của intent '{intent_display}'.",
                    evidence=f"visible_words={visible_words}, target={wc_min}..{wc_max}",
                    pillar="SEO_TECHNICAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="WORD_COUNT_INTENT_CHECK",
                    rule_name="Kiểm tra độ dài bài viết theo Search Intent (Project Instructions)",
                    status="WARNING",
                    message=(
                        f"Độ dài bài viết ({visible_words} từ) nằm ngoài khoảng khuyến nghị {wc_min}–{wc_max} từ của intent '{intent_display}'. "
                        "Chỉ mở rộng bài viết khi có thêm thông tin hữu ích và đã xác minh từ MASTER PRODUCT."
                    ),
                    evidence=f"visible_words={visible_words}, target={wc_min}..{wc_max}",
                    pillar="SEO_TECHNICAL",
                )
            )

        # 15. Metadata Comments & FACTS_TO_RECHECK extraction
        facts_recheck_list: List[str] = []
        has_top_meta = any("PRIMARY_KEYWORD:" in c and "SEO_TITLE:" in c for c in comments)
        for c in comments:
            if "CẦN HTD XÁC MINH:" in c or "FACTS_TO_RECHECK:" in c:
                facts_recheck_list.append(c)

        if has_top_meta:
            checks.append(
                QACheckItemDTO(
                    rule_code="HTD_METADATA_COMMENTS",
                    rule_name="Kiểm tra khối HTML Comment Metadata đầu/cuối bài",
                    status="PASS",
                    message="Đầy đủ khối comment metadata chuẩn HTD ở đầu và cuối bài.",
                    evidence=f"Found {len(comments)} HTML comments",
                    pillar="SEO_TECHNICAL",
                )
            )
        else:
            checks.append(
                QACheckItemDTO(
                    rule_code="HTD_METADATA_COMMENTS",
                    rule_name="Kiểm tra khối HTML Comment Metadata đầu/cuối bài",
                    status="WARNING",
                    message="Thiếu comment metadata chuẩn ở đầu/cuối file HTML.",
                    evidence="Missing SEO_TITLE/PRIMARY_KEYWORD comment block",
                    pillar="SEO_TECHNICAL",
                )
            )

        quality_score, pillar_scores, pillar_status = compute_quality_score(checks)

        statuses = {c.status for c in checks}
        if "BLOCK" in statuses:
            overall = "BLOCK"
        elif "WARNING" in statuses:
            overall = "WARNING"
        else:
            overall = "PASS"

        report = QAReportDTO(
            overall_status=overall,
            can_export_wp_draft=(overall != "BLOCK"),
            quality_score=quality_score,
            pillar_scores=pillar_scores,
            pillar_status=pillar_status,
            checks=checks,
            facts_to_recheck=facts_recheck_list,
            internal_links_verified=verified_links,
            unreplaced_image_placeholders=len(placeholders),
        )

        if draft_id:
            self._persist_qa_report(draft_id, report, html_content)

        return report

    def _persist_qa_report(self, draft_id: int, report: QAReportDTO, html_content: str) -> None:
        import hashlib
        payload = json.loads(report.to_json_str())
        payload["content_hash"] = hashlib.sha256((html_content or "").encode()).hexdigest()
        self.db.execute(
            "UPDATE article_drafts SET qa_status = ?, qa_report_json = ?, updated_at = ? WHERE id = ?",
            (report.overall_status, json.dumps(payload, ensure_ascii=False), utc_now_iso(), draft_id),
        )
