"""Packaged runtime assets for buyer_ledger with source-tree fallback."""

from pathlib import Path
from typing import Dict

PACKAGE_ROOT = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_ROOT / "data"
SOURCE_ROOT = PACKAGE_ROOT.parent

BUNDLED_ASSETS: Dict[str, str] = {
    "tools.json": "catalog/tools.json",
    "delivery-contract.json": "docs/delivery-contract.json",
    "ocr_image.swift": "scripts/ocr_image.swift",
}


def resource_path(filename: str, fallback_rel: str = "") -> Path:
    """Resolve a runtime asset from packaged data/ first, then source checkout."""
    packaged = DATA_DIR / filename
    if packaged.is_file():
        return packaged
    rel = fallback_rel or BUNDLED_ASSETS.get(filename, filename)
    fallback = SOURCE_ROOT / rel
    if fallback.is_file():
        return fallback
    return packaged
