"""Local font discovery and real glyph validation for the R010 simulator.

Fonts are read from the machine and are never written into the repository.
Validation checks the font cmap/glyph name, Pillow-rendered notdef bitmaps,
blank masks and text bounding boxes rather than merely checking file existence.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import unicodedata

from .schema import sha256_bytes

FONT_DIR = Path(r"C:\Windows\Fonts")
FONT_CANDIDATES = {
    "MicrosoftYaHei": {
        "normal": "msyh.ttc", "bold": "msyhbd.ttc", "italic": None, "bolditalic": None,
    },
    "SimSun": {
        "normal": "simsun.ttc", "bold": None, "italic": None, "bolditalic": None,
    },
    "DengXian": {
        "normal": "Deng.ttf", "bold": "Dengb.ttf", "italic": None, "bolditalic": None,
    },
    "Arial": {
        "normal": "arial.ttf", "bold": "arialbd.ttf",
        "italic": "ariali.ttf", "bolditalic": "arialbi.ttf",
    },
    "TimesNewRoman": {
        "normal": "times.ttf", "bold": "timesbd.ttf",
        "italic": "timesi.ttf", "bolditalic": "timesbi.ttf",
    },
}

DEV_FAMILIES = {"zh": "MicrosoftYaHei", "mixed": "MicrosoftYaHei", "en": "Arial"}
HOLDOUT_FAMILIES = {"zh": "SimSun", "mixed": "SimSun", "en": "TimesNewRoman"}
NATURAL_FAMILIES = ("MicrosoftYaHei", "Arial", "SimSun", "TimesNewRoman")


@dataclass(frozen=True)
class FontAsset:
    family: str
    style_key: str
    path: str
    exists: bool
    sha256: str | None

    def public(self):
        return {"family": self.family, "style_key": self.style_key,
                "available": self.exists, "font_file_sha256": self.sha256}


@lru_cache(maxsize=1)
def discover_fonts(font_dir: str | None = None) -> dict[str, dict[str, FontAsset]]:
    root = Path(font_dir) if font_dir else FONT_DIR
    found: dict[str, dict[str, FontAsset]] = {}
    for family, styles in FONT_CANDIDATES.items():
        family_out = {}
        for style, filename in styles.items():
            if filename is None:
                continue
            path = root / filename
            exists = path.is_file()
            digest = sha256_bytes(path.read_bytes()) if exists else None
            family_out[style] = FontAsset(family, style, str(path), exists, digest)
        found[family] = family_out
    return found


def font_for(language: str, split: str, family: str | None = None) -> str:
    if family:
        return family
    if split == "holdout":
        return HOLDOUT_FAMILIES.get(language, "SimSun")
    if split == "natural_holdout":
        return HOLDOUT_FAMILIES.get(language, "SimSun")
    return DEV_FAMILIES.get(language, "MicrosoftYaHei")


def resolve_font(family: str, *, bold: bool = False, italic: bool = False,
                 font_dir: str | None = None) -> FontAsset:
    found = discover_fonts(font_dir)
    if family not in found:
        raise ValueError(f"unknown local font family: {family}")
    styles = found[family]
    wanted = ("bold" if bold else "") + ("italic" if italic else "")
    key = wanted or "normal"
    if key not in styles:
        if key == "bolditalic" and "bold" in styles:
            key = "bold"
        elif key in ("italic", "bolditalic") and "normal" in styles:
            key = "normal"
        elif key == "bold" and "normal" in styles:
            key = "normal"
    asset = styles.get(key)
    if asset is None or not asset.exists:
        raise FileNotFoundError(f"font {family}/{key} is not available locally")
    return asset


@lru_cache(maxsize=128)
def _font_tables(path: str):
    from fontTools.ttLib import TTFont
    value = TTFont(path, fontNumber=0, lazy=True)
    cmap = value.getBestCmap() or {}
    glyph_order = set(value.getGlyphOrder())
    return cmap, glyph_order


@lru_cache(maxsize=128)
def _pil_font(path: str, size: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, size=size, index=0)


@lru_cache(maxsize=128)
def _notdef_mask(path: str, size: int) -> bytes:
    font = _pil_font(path, size)
    return bytes(font.getmask("\U0010ffff"))


def validate_text(family: str, text: str, *, size: int = 30,
                  bold: bool = False, italic: bool = False,
                  font_dir: str | None = None) -> dict:
    """Validate actual codepoint coverage and rendered ink for one text run."""
    asset = resolve_font(family, bold=bold, italic=italic, font_dir=font_dir)
    cmap, glyph_order = _font_tables(asset.path)
    pil_font = _pil_font(asset.path, size)
    notdef = _notdef_mask(asset.path, size)
    missing = []
    missing_glyph = []
    tofu = []
    blank = []
    combining = []
    for ch in text:
        if ch.isspace():
            continue
        if unicodedata.category(ch) in ("Mn", "Mc", "Me"):
            combining.append(ch)
        cp = ord(ch)
        glyph_name = cmap.get(cp)
        if cp not in cmap:
            missing.append(ch)
            continue
        if glyph_name == ".notdef" or glyph_name not in glyph_order:
            missing_glyph.append(ch)
            continue
        mask = bytes(pil_font.getmask(ch))
        if mask == notdef:
            tofu.append(ch)
        elif not any(mask):
            blank.append(ch)
    if not any(not ch.isspace() for ch in text):
        blank.append("<all-whitespace>")
    # Full-run bbox catches a missing/blank text run as well.
    try:
        bbox = pil_font.getbbox(text or " ")
    except Exception:
        bbox = None
    bbox_ok = bool(bbox and bbox[2] > bbox[0] and bbox[3] > bbox[1])
    return {
        "font_family": family, "font_style_key": asset.style_key,
        "font_file_sha256": asset.sha256,
        "codepoints": len([ch for ch in text if not ch.isspace()]),
        "cmap_missing": missing, "missing_glyph": missing_glyph,
        "notdef_rendered": tofu, "blank_rendered": blank,
        "combining_characters": combining,
        "text_bbox": list(bbox) if bbox else None,
        "bbox_ok": bbox_ok,
        "coverage_ok": not (missing or missing_glyph or tofu or blank) and bbox_ok,
        "shaping_note": ("no combining marks in this run; Pillow basic layout"
                         if not combining else
                         "combining marks present; HarfBuzz shaping is not assumed"),
    }


def font_public_inventory(font_dir: str | None = None) -> list[dict]:
    out = []
    for family, styles in discover_fonts(font_dir).items():
        for style in ("normal", "bold", "italic", "bolditalic"):
            asset = styles.get(style)
            if asset:
                out.append({
                    "family": family, "style": style, "available": asset.exists,
                    "sha256": asset.sha256,
                    "license_note": "system-local font; not redistributed by this repository",
                })
    return out
