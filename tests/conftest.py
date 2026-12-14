import shutil
from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent
CHECKS = ROOT / "checks"


def write(dir: Path, name: str, text: str) -> None:
    (dir / name).write_text(text, encoding="utf-8")


def copy_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst, dirs_exist_ok=True)
