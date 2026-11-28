"""Ensure package imports work across standard filesystems (Windows/Linux/Mac)
and virtual FUSE mounts where os.listdir() may omit directory entries.
"""
import importlib.abc
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))


class DirectStatPathFinder(importlib.abc.MetaPathFinder):
    """Fallback MetaPathFinder using direct os.path.isfile/isdir stat checks."""

    def find_spec(self, fullname: str, path=None, target=None):
        parts = fullname.split(".")
        search_roots = [str(ROOT_DIR)] if path is None else list(path)
        mod_name = parts[-1]

        for base in search_roots:
            pkg_init = os.path.join(base, mod_name, "__init__.py")
            if os.path.isfile(pkg_init):
                return importlib.util.spec_from_file_location(
                    fullname,
                    pkg_init,
                    submodule_search_locations=[os.path.join(base, mod_name)],
                )
            py_file = os.path.join(base, f"{mod_name}.py")
            if os.path.isfile(py_file):
                return importlib.util.spec_from_file_location(fullname, py_file)
        return None


if not any(isinstance(f, DirectStatPathFinder) for f in sys.meta_path):
    sys.meta_path.append(DirectStatPathFinder())

# Windows console encoding safeguard for Vietnamese Unicode characters
if sys.platform == "win32":
    try:
        if sys.stdout and hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        if sys.stderr and hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

