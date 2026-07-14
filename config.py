"""零钱簿运行配置。所有用户数据均保存在本机 data 目录。"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


ROOT = app_root()
DATA_DIR = Path(os.environ.get("LINGQIANBU_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("LINGQIANBU_DB_PATH", DATA_DIR / "ledger.db"))
MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
