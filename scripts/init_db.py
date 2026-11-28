"""Initialize all 21 database tables for HTD SEO AI Command Center."""
import importlib.util
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

_sc_path = ROOT_DIR / "sitecustomize.py"
if _sc_path.exists():
    _spec = importlib.util.spec_from_file_location("sitecustomize", str(_sc_path))
    if _spec and _spec.loader:
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)

from core.db import db_manager


def main() -> None:
    tables = db_manager.init_db()
    print(f"[OK] Đã khởi tạo thành công {len(tables)} bảng cơ sở dữ liệu tại: {db_manager.db_path}")
    for idx, t in enumerate(tables, 1):
        print(f"  {idx:02d}. {t}")


if __name__ == "__main__":
    main()
