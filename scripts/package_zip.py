"""Package the HTD SEO AI Command Center release ZIP file safely and cleanly.
Excludes virtual environments, cache dirs, secrets, logs, and sensitive .env files.
"""
import os
import zipfile
import hashlib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUTPUT_ZIP = ROOT_DIR / "htd-seo-ai-command-center-v5-recovery-checkpoint.zip"

EXCLUDE_DIRS = {
    ".venv",
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".idea",
    ".vscode",
    "secrets",
    "logs",
    "exports",
    ".gemini",
    ".system_generated",
    "data", "sample_data", "scratch", ".agents", ".codex", ".aws",
    "docs",
}

EXCLUDE_EXTENSIONS = {
    ".pyc",
    ".pyo",
    ".pyd",
    ".zip",
    ".enc",
    ".log",
}

EXCLUDE_EXACT_FILES = {
    ".env",
    ".env.backup",
    ".env.local",
    ".DS_Store",
    "Thumbs.db",
    "regenerate_draft_63.py", "update_post_4529_perfect.py", "sanitize_product_facts.py", "audit_content.py", "seed_real_data.py",
}

SOURCE_DIRS = {"core", "connectors", "services", "pages", "ui", "tests", "scripts", "prompts", ".streamlit"}
SOURCE_ROOT_FILES = {"app.py", "sitecustomize.py", "README.md", "README_WINDOWS.md", "AUDIT_FIX_REPORT.md",
                     ".env.example",
                     "kiem_tra_van_hanh.bat", "OPERATIONS_WINDOWS.md",
                     "kiem_tra_van_hanh.bat", "OPERATIONS_WINDOWS.md",
                     "WORKFLOW_CURRENT.md", "WORKFLOW_CURRENT.mmd",
                     "TEST_RESULTS.md", "requirements.txt", "pytest.ini", "Dockerfile", "docker-compose.yml",
                     "run_windows.bat", "chay_tu_dong.bat", "dang_nhap_google.bat", ".dockerignore",
                     "docker-compose.cloud.yml", "cloud.env.example", "CLOUD_AGENT_BLUEPRINT.md", "kiem_tra_tool.bat", "CAMERA_SEO_PRIORITY_PLAN.md"}

def release_files(include_data=False):
    if include_data:
        raise ValueError("Business data must be backed up separately; source releases never include it")
    for directory, dirs, files in os.walk(ROOT_DIR):
        dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS and not (Path(directory) / d).is_symlink()]
        if Path(directory) == ROOT_DIR:
            dirs[:] = [d for d in dirs if d in SOURCE_DIRS]
        for name in sorted(files):
            path = Path(directory) / name
            if path.is_symlink() or path == OUTPUT_ZIP or name in EXCLUDE_EXACT_FILES:
                continue
            if Path(directory) == ROOT_DIR and name not in SOURCE_ROOT_FILES:
                continue
            tokenizer = path == ROOT_DIR / 'prompts/tokenizers/o200k_base.tiktoken'
            if tokenizer and hashlib.sha256(path.read_bytes()).hexdigest() != '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d':
                raise ValueError('Public tokenizer asset hash mismatch')
            launcher = path == ROOT_DIR / 'scripts/launch_app.ps1'
            if Path(directory) != ROOT_DIR and path.suffix.lower() not in {'.py', '.md', '.toml'} and not tokenizer and not launcher:
                continue
            if (name.lower().startswith('.env') and name != '.env.example') or (not tokenizer and path.suffix.lower() != '.py' and any(word in name.lower() for word in ('token', 'credential', 'secret'))):
                continue
            if path.suffix.lower() in EXCLUDE_EXTENSIONS | {'.db', '.sqlite', '.sqlite3', '.pem', '.key', '.xlsx', '.xls', '.csv'}:
                continue
            yield path, path.relative_to(ROOT_DIR)


def make_archive():
    if OUTPUT_ZIP.exists():
        raise FileExistsError('Checkpoint already exists; choose a new output path to preserve it')
    count = 0
    with zipfile.ZipFile(OUTPUT_ZIP, 'x', zipfile.ZIP_DEFLATED) as archive:
        for path, relative in release_files():
            archive.write(path, arcname=relative.as_posix())
            count += 1
    print(f'Clean source archive created: {count} files')


if __name__ == '__main__':
    make_archive()
