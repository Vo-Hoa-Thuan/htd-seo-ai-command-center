import sys
import os
import re

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if sys.stderr and hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from core.db import db_manager

TYPO_RULES = [
    ("sẵng", "sẵn"),
    ("toType-C", "to Type-C"),
    ("chiệu nhiệt", "chịu nhiệt"),
    ("chiệu", "chịu"),
    ("rãnh tay", "rảnh tay"),
    ("băng tầng", "băng tần"),
    ("cảm biết áp suát lốp", "cảm biến áp suất lốp"),
    ("cảm biết", "cảm biến"),
    ("áp suát", "áp suất"),
    ("Qùa tặng", "Quà tặng"),
    ("Qùa", "Quà"),
    ("Trợ lý A.I Thuần Việt KIKI", "Trợ lý giọng nói Kiki"),
    ("A.I Thuần Việt KIKI", "Trợ lý giọng nói Kiki"),
    ("sắc nét đỉnh cao", "độ sắc nét cao"),
]

def sanitize_text(text: str) -> str:
    res = text
    for old, new in TYPO_RULES:
        res = res.replace(old, new)
    # clean multiple colons
    res = re.sub(r":{2,}", ":", res)
    return res

def main():
    rows = db_manager.fetch_all("SELECT id, product_code, attribute_name, attribute_value FROM product_facts")
    updated = 0
    for r in rows:
        attr_n = r["attribute_name"] or ""
        attr_v = r["attribute_value"] or ""
        clean_n = sanitize_text(attr_n)
        clean_v = sanitize_text(attr_v)
        if clean_n != attr_n or clean_v != attr_v:
            db_manager.execute(
                "UPDATE product_facts SET attribute_name = ?, attribute_value = ? WHERE id = ?",
                (clean_n, clean_v, r["id"])
            )
            updated += 1
    print(f"✅ Đã chuẩn hóa {updated} bản ghi trong product_facts thành công!")

if __name__ == "__main__":
    main()
