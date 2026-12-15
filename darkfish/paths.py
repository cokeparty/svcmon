import sys
from pathlib import Path


def app_dir() -> Path:
    """exe로 묶였으면 exe 폴더, 아니면 저장소 루트."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def static_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS")) / "darkfish" / "static"
    return Path(__file__).resolve().parent / "static"
