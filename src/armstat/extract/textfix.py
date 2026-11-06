"""Repair text written with legacy (pre-Unicode) Armenian and Cyrillic fonts.

Many older Armstat documents use 8-bit fonts such as "Arial Armenian" or
"Times Armenian" whose glyphs are mapped to the ArmSCII-8 code page. Text extracted
from them appears as Latin-1 garbage, e.g. ``"Ð³Û³ëï³Ý"`` instead of ``"Հայաստան"``.
The same happens with Cyrillic fonts without a Unicode map (cp1251 mojibake,
e.g. ``"Ñîäåðæàíèå"`` instead of ``"Содержание"``).

The functions here detect such fragments and decode them. Detection is applied to
small fragments (a PDF span, a spreadsheet cell, a Word run) so that properly encoded
text in the same document is never touched.
"""

from __future__ import annotations

import re

# ArmSCII-8, bytes 0xA0..0xFF -> Unicode
_ARMSCII_HIGH = {
    0xA0: " ", 0xA1: " ", 0xA2: "և", 0xA3: "։", 0xA4: ")", 0xA5: "(",
    0xA6: "»", 0xA7: "«", 0xA8: "—", 0xA9: ".", 0xAA: "՝", 0xAB: ",",
    0xAC: "-", 0xAD: "֊", 0xAE: "…", 0xAF: "՜", 0xB0: "՛", 0xB1: "՞",
    0xFE: "՚", 0xFF: " ",
}
for _k in range(38):
    _ARMSCII_HIGH[0xB2 + 2 * _k] = chr(0x0531 + _k)  # capital letters
    _ARMSCII_HIGH[0xB3 + 2 * _k] = chr(0x0561 + _k)  # small letters

_ARMSCII_TABLE = {code: ch for code, ch in _ARMSCII_HIGH.items()}

_LEGACY_ARM_FONT_RE = re.compile(r"armenian|tarumian|artarum|arian\b|armnet|^ar[ _-]|grqi", re.I)
_HIGH_RE = re.compile(r"[²-ý]")
_ARMENIAN_RE = re.compile(r"[Ա-և]")
_CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")


def is_legacy_armenian_font(font_name: str | None) -> bool:
    return bool(font_name) and bool(_LEGACY_ARM_FONT_RE.search(font_name))


# Some PDF producers normalise U+00B5 MICRO SIGN to U+03BC GREEK SMALL LETTER MU.
_PRE_NORMALISE = str.maketrans({"\u03bc": "\u00b5"})


def decode_armscii(text: str) -> str:
    text = text.translate(_PRE_NORMALISE)
    return "".join(_ARMSCII_TABLE.get(ord(ch), ch) if 0xA0 <= ord(ch) <= 0xFF else ch for ch in text)


def decode_cp1251_mojibake(text: str) -> str:
    out = []
    for ch in text:
        o = ord(ch)
        if 0x80 <= o <= 0xFF:
            out.append(bytes([o]).decode("cp1251", errors="replace"))
        else:
            out.append(ch)
    return "".join(out)


def _high_stats(text: str) -> tuple[int, float, float]:
    text = text.translate(_PRE_NORMALISE)
    high = [ord(c) for c in _HIGH_RE.findall(text)]
    if not high:
        return 0, 0.0, 0.0
    odd = sum(1 for o in high if o % 2 == 1) / len(high)
    low_block = sum(1 for o in high if o < 0xC0) / len(high)
    return len(high), odd, low_block


def looks_armscii(text: str) -> bool:
    """ArmSCII text is mostly small letters = odd bytes, many in 0xB2..0xBF."""
    n, odd, low_block = _high_stats(text)
    if n < 2 or _ARMENIAN_RE.search(text) or _CYRILLIC_RE.search(text):
        return False
    letters = sum(1 for c in text if c.isalpha())
    if letters and n / letters < 0.4:
        return False
    # '²' (0xB2) and '³' (0xB3) are the letter "a" (Ա/ա), the most frequent Armenian letter;
    # in cp1251 the same bytes are rare Ukrainian letters.
    a_ratio = sum(1 for c in text if c in "\u00b2\u00b3") / n
    return (odd >= 0.7 and low_block >= 0.15) or (a_ratio >= 0.1 and low_block >= 0.15)


def looks_cp1251_mojibake(text: str) -> bool:
    """Cyrillic decoded as Latin-1: almost all high chars in 0xC0..0xFF."""
    n, odd, low_block = _high_stats(text)
    if n < 3 or _CYRILLIC_RE.search(text) or _ARMENIAN_RE.search(text):
        return False
    letters = sum(1 for c in text if c.isalpha())
    if letters and n / letters < 0.5:
        return False
    return low_block < 0.1 and 0.25 < odd < 0.75


# A "word" for token-level repair: letters, digits, Latin-1 symbols and Armenian letters.
_TOKEN_RE = re.compile(r"[\w\u00a1-\u00ff\u03bc\u0531-\u0587]+")
_QUOTES = "\u00ab\u00bb"


def _fix_mixed(text: str, legacy_font: bool) -> tuple[str, bool]:
    """Repair ArmSCII fragments inside text that already contains Unicode Armenian.

    Happens in documents partly retyped or partly converted, e.g. "²ñï³¹ñանքÇ" ("Արտադրանքի").
    Only tokens that contain both Unicode Armenian letters and ArmSCII-range characters
    (or look like ArmSCII on their own) are decoded. Guillemets at token edges are kept,
    since they are real quotes in Unicode Armenian text.
    """
    changed = False

    def fix(m: re.Match) -> str:
        nonlocal changed
        tok = m.group(0)
        if not _HIGH_RE.search(tok.translate(_PRE_NORMALISE)) or _CYRILLIC_RE.search(tok):
            return tok
        lead = len(tok) - len(tok.lstrip(_QUOTES))
        trail = len(tok) - len(tok.rstrip(_QUOTES))
        core = tok[lead:len(tok) - trail]
        # superscripts at the end are units/footnotes ("կմ²", "ցուցանիշ¹"), not ArmSCII
        if not core or not _HIGH_RE.search(core.rstrip("\u00b9\u00b2\u00b3").translate(_PRE_NORMALISE)):
            return tok
        if _ARMENIAN_RE.search(core) or looks_armscii(core) or legacy_font:
            changed = True
            return tok[:lead] + decode_armscii(core) + tok[len(tok) - trail:]
        return tok

    return _TOKEN_RE.sub(fix, text), changed


def fix_text(text: str, font_name: str | None = None) -> tuple[str, str | None]:
    """Return (fixed_text, applied_fix) where applied_fix is 'armscii', 'cp1251' or None."""
    if not text or not _HIGH_RE.search(text.translate(_PRE_NORMALISE)):
        return text, None
    if _ARMENIAN_RE.search(text):
        fixed, changed = _fix_mixed(text, is_legacy_armenian_font(font_name))
        return (fixed, "armscii") if changed else (text, None)
    if looks_armscii(text) or (is_legacy_armenian_font(font_name) and _high_stats(text)[0] >= 1
                               and not _ARMENIAN_RE.search(text)):
        return decode_armscii(text), "armscii"
    if looks_cp1251_mojibake(text):
        return decode_cp1251_mojibake(text), "cp1251"
    return text, None


# Cyrillic and Latin letters that look identical. Titles on armstat.am often mix them
# ("Armеnian" with a Cyrillic "е", "MARZЕS"), which breaks search and sorting.
_CYR_TO_LAT = str.maketrans("АВЕКМНОРСТХаеорсухіІ", "ABEKMHOPCTXaeopcyxiI")
_LAT_TO_CYR = str.maketrans("ABEKMHOPCTXaeopcyx", "АВЕКМНОРСТХаеорсух")
_WORD_RE = re.compile(r"\w+", re.U)
_LATIN_RE = re.compile(r"[A-Za-z]")


def fix_homoglyphs(text: str | None) -> str | None:
    """Make every word single-script: a word mixing Latin and Cyrillic look-alike letters is
    converted to the script of the majority of its letters."""
    if not text or not (_LATIN_RE.search(text) and _CYRILLIC_RE.search(text)):
        return text

    def fix(m: re.Match) -> str:
        w = m.group(0)
        lat = len(_LATIN_RE.findall(w))
        cyr = len(_CYRILLIC_RE.findall(w))
        if not lat or not cyr:
            return w
        if lat >= cyr:
            fixed = w.translate(_CYR_TO_LAT)
            return fixed if not _CYRILLIC_RE.search(fixed) else w
        fixed = w.translate(_LAT_TO_CYR)
        return fixed if not _LATIN_RE.search(fixed) else w

    return _WORD_RE.sub(fix, text)
