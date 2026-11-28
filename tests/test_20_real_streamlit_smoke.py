"""Real Streamlit script execution, without starting a web server or worker."""
from pathlib import Path
import pytest
from streamlit.testing.v1 import AppTest

from core.config import settings
from core.db import db_manager
from services.import_excel import ExcelImportService

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / "app.py", *sorted((ROOT / "pages").glob("*.py"))]


@pytest.fixture(scope="module", autouse=True)
def isolated_ui_data():
    db_manager.init_db()
    ExcelImportService(db_manager).import_content_master_workbook(
        settings.sample_data_dir / "HTD_SEO_AI_CONTENT_MASTER_V2_CHATGPT_2026.xlsx")


@pytest.mark.parametrize("page", PAGES, ids=lambda page: page.name)
def test_real_streamlit_page_renders(page):
    rendered = AppTest.from_file(str(page)).run(timeout=8)
    assert not rendered.exception, [error.message for error in rendered.exception]
