"""Physical text styles for Studio sheets, independent of scanner geometry."""

import os
import sys
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

MIN_TEXT_SIZE_MM = 0.8
MAX_TEXT_SIZE_MM = 8
LABEL_SIZE_MM = 2.2
QUESTION_SIZE_MM = 1.7
MIN_QUESTION_NUMBER_OFFSET_MM = -2
MAX_QUESTION_NUMBER_OFFSET_MM = 8
STUDIO_FONT_STYLES = ("regular", "bold", "italic", "bold-italic")
STUDIO_TEXT_ALIGNMENTS = ("left", "center", "right")

# Use real faces by fixed filename; no layout-supplied paths or bundled fonts.
_FONT_FILES = {
    "sans": {
        "regular": ("arial.ttf", "Arial.ttf", "LiberationSans-Regular.ttf", "DejaVuSans.ttf"),
        "bold": ("arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf", "DejaVuSans-Bold.ttf"),
        "italic": ("ariali.ttf", "Arial Italic.ttf", "LiberationSans-Italic.ttf", "DejaVuSans-Oblique.ttf"),
        "bold-italic": ("arialbi.ttf", "Arial Bold Italic.ttf", "LiberationSans-BoldItalic.ttf", "DejaVuSans-BoldOblique.ttf"),
    },
    "serif": {
        "regular": ("times.ttf", "Times New Roman.ttf", "LiberationSerif-Regular.ttf", "DejaVuSerif.ttf"),
        "bold": ("timesbd.ttf", "Times New Roman Bold.ttf", "LiberationSerif-Bold.ttf", "DejaVuSerif-Bold.ttf"),
        "italic": ("timesi.ttf", "Times New Roman Italic.ttf", "LiberationSerif-Italic.ttf", "DejaVuSerif-Italic.ttf"),
        "bold-italic": ("timesbi.ttf", "Times New Roman Bold Italic.ttf", "LiberationSerif-BoldItalic.ttf", "DejaVuSerif-BoldItalic.ttf"),
    },
    "mono": {
        "regular": ("cour.ttf", "Courier New.ttf", "LiberationMono-Regular.ttf", "DejaVuSansMono.ttf"),
        "bold": ("courbd.ttf", "Courier New Bold.ttf", "LiberationMono-Bold.ttf", "DejaVuSansMono-Bold.ttf"),
        "italic": ("couri.ttf", "Courier New Italic.ttf", "LiberationMono-Italic.ttf", "DejaVuSansMono-Oblique.ttf"),
        "bold-italic": ("courbi.ttf", "Courier New Bold Italic.ttf", "LiberationMono-BoldItalic.ttf", "DejaVuSansMono-BoldOblique.ttf"),
    },
    "switzerland": {
        "regular": ("Switzerland", "switzerland", "Switzerland-Regular", "Switzerland Regular"),
        "bold": ("Switzerland-Bold", "Switzerland Bold", "SwitzerlandBold", "switzerland-bold"),
        "italic": ("Switzerland-Italic", "Switzerland Italic", "SwitzerlandItalic", "switzerland-italic", "Switzerland-Oblique"),
        "bold-italic": ("Switzerland-BoldItalic", "Switzerland Bold Italic", "SwitzerlandBoldItalic", "switzerland-bolditalic", "Switzerland-BoldOblique"),
    },
    "georgia": {
        "regular": ("georgia.ttf", "Georgia.ttf"),
        "bold": ("georgiab.ttf", "Georgia Bold.ttf"),
        "italic": ("georgiai.ttf", "Georgia Italic.ttf"),
        "bold-italic": ("georgiaz.ttf", "Georgia Bold Italic.ttf"),
    },
    "verdana": {
        "regular": ("verdana.ttf", "Verdana.ttf"),
        "bold": ("verdanab.ttf", "Verdana Bold.ttf"),
        "italic": ("verdanai.ttf", "Verdana Italic.ttf"),
        "bold-italic": ("verdanaz.ttf", "Verdana Bold Italic.ttf"),
    },
    "calibri": {
        "regular": ("calibri.ttf", "Calibri.ttf"),
        "bold": ("calibrib.ttf", "Calibri Bold.ttf"),
        "italic": ("calibrii.ttf", "Calibri Italic.ttf"),
        "bold-italic": ("calibriz.ttf", "Calibri Bold Italic.ttf"),
    },
}
_FALLBACK_FONTS = {"switzerland": "sans", "georgia": "serif", "verdana": "sans", "calibri": "sans"}
STUDIO_FONT_FAMILIES = tuple(_FONT_FILES)


@lru_cache(maxsize=4)
def installed_switzerland_face(style: str) -> str | None:
    """Resolve the installed Condensed family by its registered face names."""
    if sys.platform != "win32":
        return None
    import winreg

    face = {
        "regular": "Plain", "bold": "Bold", "italic": "Italic", "bold-italic": "Bold Italic",
    }.get(style)
    if face is None:
        return None
    fonts_key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, fonts_key) as key:
                filename, _ = winreg.QueryValueEx(key, f"Switzerland Condensed {face} (TrueType)")
            path = Path(filename)
            if not path.is_absolute():
                path = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / path
            if path.is_file():
                return str(path)
        except (OSError, TypeError):
            continue
    return None


def valid_studio_font(value: object) -> bool:
    return isinstance(value, str) and value in _FONT_FILES


def valid_studio_style(value: object) -> bool:
    return isinstance(value, str) and value in STUDIO_FONT_STYLES


def valid_studio_alignment(value: object) -> bool:
    return isinstance(value, str) and value in STUDIO_TEXT_ALIGNMENTS


def aligned_studio_text(left: float, width: float, align: str) -> tuple[float, str]:
    if align == "center":
        return left + width / 2, "middle"
    if align == "right":
        return left + width, "right"
    return left, "left"


def _number_in_range(value: object, minimum: float, maximum: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and minimum <= value <= maximum


def valid_studio_size(value: object) -> bool:
    return _number_in_range(value, MIN_TEXT_SIZE_MM, MAX_TEXT_SIZE_MM)


def valid_question_number_offset(value: object) -> bool:
    return _number_in_range(value, MIN_QUESTION_NUMBER_OFFSET_MM, MAX_QUESTION_NUMBER_OFFSET_MM)


def question_number_offset_mm(typography: dict) -> float:
    offset = typography.get("questionNumberOffsetMm")
    return offset if valid_question_number_offset(offset) else 0


def valid_question_number_digits(value: object) -> bool:
    return type(value) in (int, float) and value in (2, 3)


def printed_question_number(number: int, typography: dict, *, default_digits: int = 2) -> str:
    digits = typography.get("questionNumberDigits")
    return str(number).zfill(int(digits) if valid_question_number_digits(digits) else default_digits)


def studio_typography(config: dict) -> dict:
    value = (config.get("studio_config") or {}).get("typography")
    return value if isinstance(value, dict) else {}


def _style_fields(style: dict, role: str) -> tuple[str | None, float | None, str | None]:
    family, size = style.get(f"{role}Font"), style.get(f"{role}SizeMm")
    face = style.get(f"{role}Style")
    return (
        family if valid_studio_font(family) else None,
        size if valid_studio_size(size) else None,
        face if valid_studio_style(face) else None,
    )


def studio_text_style(
    typography: dict, baseline_mm: float, *, question: bool = False, block: dict | None = None,
) -> tuple[str, float, str] | None:
    """Return None for the legacy text path; block overrides affect only headings."""
    family, size, face = _style_fields(typography, "question" if question else "label")
    if not question and block is not None:
        block_family, block_size, block_face = _style_fields(block, "label")
        family = block_family or family
        size = block_size if block_size is not None else size
        face = block_face or face
    if family is None and size is None and face is None:
        return None
    if question:
        size_mm = size if size is not None else QUESTION_SIZE_MM
    else:
        size_mm = baseline_mm * (size if size is not None else LABEL_SIZE_MM) / LABEL_SIZE_MM
    return family or "sans", size_mm, face or "regular"


def _local_font_paths(filename: str) -> Iterator[str]:
    yield filename
    # Pillow finds the system font directory on Windows, but not the per-user one.
    if sys.platform == "win32" and (local := os.environ.get("LOCALAPPDATA")):
        directory = Path(local) / "Microsoft" / "Windows" / "Fonts"
        for candidate in (filename,) if Path(filename).suffix else (f"{filename}.ttf", f"{filename}.otf"):
            path = directory / candidate
            if path.is_file():
                yield str(path)


@lru_cache(maxsize=256)
def studio_pillow_font(family: str, pixel_size: int, style: str = "regular") -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if family == "switzerland" and (local := installed_switzerland_face(style)):
        try:
            return ImageFont.truetype(local, pixel_size)
        except OSError:
            pass
    filenames = _FONT_FILES[family][style]
    if fallback := _FALLBACK_FONTS.get(family):
        filenames += _FONT_FILES[fallback][style]
    for filename in filenames:
        for path in _local_font_paths(filename):
            try:
                return ImageFont.truetype(path, pixel_size)
            except OSError:
                continue
    return ImageFont.load_default(size=pixel_size)
