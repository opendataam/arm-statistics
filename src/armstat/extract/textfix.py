"""Repair text written with legacy (pre-Unicode) Armenian and Cyrillic fonts.

Many older Armstat documents use 8-bit fonts such as "Arial Armenian" or
"Times Armenian" whose glyphs are mapped to the ArmSCII-8 code page. Text extracted
from them appears as Latin-1 garbage, e.g. ``"Ð³Û³ëï³Ý"`` instead of ``"Հայաստան"``.
The same happens with Cyrillic fonts without a Unicode map (cp1251 mojibake,
e.g. ``"Ñîäåðæàíèå"`` instead of ``"Содержание"``). Documents made on a Mac have Russian in
Mac-Cyrillic fonts, extracted as the MacRoman characters of its bytes (``"flÌ‚‡ð¸"`` instead of
``"январь"``).

The functions here detect such fragments and decode them. Detection is applied to
small fragments (a PDF span, a spreadsheet cell, a Word run) so that properly encoded
text in the same document is never touched.
"""

from __future__ import annotations

import re

# ArmSCII-8, bytes 0xA0..0xFF -> Unicode. The legacy fonts of Armstat publications (ArialArmenian,
# TimesArmenian...) have the ligature "և" at 0xA8, where the standard has an em dash: "ºñ¨³Ý" is
# "Երևան" and "Î³Ã ¨ Ï³ÃÝ³ÙÃ»ñù" is "Կաթ և կաթնամթերք". 0xA2, the "և" of the standard, does not
# occur in their PDFs.
_ARMSCII_HIGH = {
    0xA0: " ", 0xA1: " ", 0xA2: "և", 0xA3: "։", 0xA4: ")", 0xA5: "(",
    0xA6: "»", 0xA7: "«", 0xA8: "և", 0xA9: ".", 0xAA: "՝", 0xAB: ",",
    0xAC: "-", 0xAD: "֊", 0xAE: "…", 0xAF: "՜", 0xB0: "՛", 0xB1: "՞",
    0xFE: "՚", 0xFF: " ",
}
for _k in range(38):
    _ARMSCII_HIGH[0xB2 + 2 * _k] = chr(0x0531 + _k)  # capital letters
    _ARMSCII_HIGH[0xB3 + 2 * _k] = chr(0x0561 + _k)  # small letters

_ARMSCII_TABLE = {code: ch for code, ch in _ARMSCII_HIGH.items()}

_LEGACY_ARM_FONT_RE = re.compile(r"armenian|tarumian|artarum|arian\b|armnet|^ar[ _-]|grqi|latarm", re.I)
# 8-bit Cyrillic fonts of old Word/PageMaker documents, mapped like cp1251 ("Àâñòðèÿ" = "Австрия")
_LEGACY_CYR_FONT_RE = re.compile(r"cyr|latrus|baltica", re.I)
_HIGH_RE = re.compile(r"[²-ý]")
# in a legacy Armenian font the punctuation 0xA2..0xB1 is Armenian too ("ª" = "՝", "£" = "։")
_LEGACY_ANY_RE = re.compile(r"[\u00a2-\u00ff]")
_ARMENIAN_RE = re.compile(r"[Ա-և]")
_CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")


def is_legacy_armenian_font(font_name: str | None) -> bool:
    return bool(font_name) and bool(_LEGACY_ARM_FONT_RE.search(font_name))


def is_legacy_cyrillic_font(font_name: str | None) -> bool:
    return bool(font_name) and not is_legacy_armenian_font(font_name) and \
        bool(_LEGACY_CYR_FONT_RE.search(font_name))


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


# Mac-Cyrillic: the Baltica fonts of Mac documents (BalticaPlain, BalticaBold, BalticaItalic; the
# Windows family is "Baltica", "Baltica-Italic", "BalticaCyrillic"...) map the bytes of Mac-Cyrillic
# text to MacRoman glyphs: "ç‡ËÏÂÌÓ‚‡ÌËÂ" is "Наименование". "р" (0xF0, the Apple logo in
# MacRoman) comes as "ð", and "я" (0xDF) and "ё" (0xDE) as the ligatures "ﬂ" and "ﬁ", which table
# cells expand to "fl" and "fi" ("flÌ‚‡ð¸" = "январь").
_MAC_CYR_FONT_RE = re.compile(r"^(?:[A-Z]{6}\+)?Baltica(?:Plain|Bold|Italic|BoldItalic)$", re.I)
_MAC_ROMAN = bytes(range(0x80, 0x100)).decode("mac_roman")
_MAC_TABLE = {ord(r): c for r, c in zip(_MAC_ROMAN, bytes(range(0x80, 0x100)).decode("mac_cyrillic"), strict=True)}
_MAC_TABLE.update({0xF0: "р", 0xF8FF: "р"})
# the letters of Mac-Cyrillic as MacRoman characters: А-Я, Ё, ё, я, а-ю
_MAC_LETTERS = frozenset(_MAC_ROMAN[0x00:0x20] + _MAC_ROMAN[0x5D:0x7F] + "ð\uf8ff")
# letters of Mac-Cyrillic text that are no Latin-1 characters: Russian text in cp1251 or ArmSCII-8
# does not have them ("‡" = "а", "‚" = "в", "‰" = "д", "˚" = "ы"; not "›" = "Ё", a quote elsewhere)
_MAC_MARKS = frozenset(ch for ch in _MAC_LETTERS if ord(ch) > 0xFF and ch != "\u203a")
_MAC_WORD_RE = re.compile("[0-9A-Za-z" + re.escape("".join(sorted(_MAC_LETTERS))) + "]+")
_NON_ASCII_RE = re.compile(r"[^\x00-\x7f]")


def is_mac_cyrillic_font(font_name: str | None) -> bool:
    return bool(font_name) and bool(_MAC_CYR_FONT_RE.match(font_name))


def decode_mac_cyrillic(text: str) -> str:
    """Decode Mac-Cyrillic text extracted as MacRoman characters; "fl" and "fi" are the expanded
    ligatures of "я" and "ё" (call it on Mac-Cyrillic words only)."""
    return text.replace("fl", "\ufb02").replace("fi", "\ufb01").translate(_MAC_TABLE)


def fix_mac_cyrillic(text: str) -> tuple[str, str | None]:
    """Decode the text of a Mac-Cyrillic font: (decoded, 'maccyr'), or (text, None) when it has no
    8-bit characters or is Unicode already."""
    if not text or not _NON_ASCII_RE.search(text) or _CYRILLIC_RE.search(text) or _ARMENIAN_RE.search(text):
        return text, None
    fixed = text.translate(_MAC_TABLE)
    return (fixed, "maccyr") if fixed != text else (text, None)


def _mixed_case(text: str) -> int:
    """Number of lowercase letters followed by a capital in a word: few in real Russian text."""
    return len(re.findall(r"[а-яё][А-ЯЁ]", text))


def mac_cyrillic_evidence(text: str) -> int:
    """How much better the text of a Baltica font of Mac origin reads as Mac-Cyrillic than as cp1251
    (negative: cp1251; a large number when it has letters that only Mac-Cyrillic text has). A few
    Windows documents use a cp1251 font with the same name: "Îáúåìû" is "Объемы" there."""
    if any(ch in _MAC_MARKS for ch in text):
        return 1000
    return _mixed_case(decode_cp1251_mojibake(text)) - _mixed_case(text.translate(_MAC_TABLE))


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
    if not text or not (_HIGH_RE.search(text.translate(_PRE_NORMALISE))
                        or (is_legacy_armenian_font(font_name) and _LEGACY_ANY_RE.search(text))):
        return text, None
    if _ARMENIAN_RE.search(text):
        fixed, changed = _fix_mixed(text, is_legacy_armenian_font(font_name))
        return (fixed, "armscii") if changed else (text, None)
    if looks_armscii(text) or (is_legacy_armenian_font(font_name) and _LEGACY_ANY_RE.search(text)
                               and not _ARMENIAN_RE.search(text)):
        return decode_armscii(text), "armscii"
    if is_legacy_cyrillic_font(font_name) and not _CYRILLIC_RE.search(text) \
            and re.search(r"[\u00c0-\u00ff]", text):
        return decode_cp1251_mojibake(text), "cp1251"
    if looks_cp1251_mojibake(text):
        return decode_cp1251_mojibake(text), "cp1251"
    return text, None


_CP1251_WORD_RE = re.compile(r"[0-9À-ÿ]*[À-ÿ][0-9À-ÿ]*")
# bytes that are Armenian letters or punctuation in ArmSCII-8 and do not occur in Russian cp1251 text
_ARMSCII_ONLY_RE = re.compile(r"[\u00a2-\u00b7\u00ba-\u00bf]")
_FOOTNOTE_NUMBER_RE = re.compile(r"[0-9A-Za-z]+[¹²³]+")


# The letters of each 8-bit encoding, as the characters they are extracted as. A span that ends in
# an 8-bit character is glued to a neighbouring character only when that is a letter of the
# encoding of the span.
_CP1251_LETTERS = frozenset(map(chr, range(0xC0, 0x100))) | {"\u00a8", "\u00b8"}  # А-я, Ё, ё
_ARMSCII_LETTERS = frozenset(map(chr, range(0xB2, 0xFF))) | {"\u00a8", "\u03bc"}  # letters, "և", "բ"
_LATIN1 = frozenset(map(chr, range(0xA1, 0x100))) | {"\u03bc"}


def _pair_letters(raw: str, fixed: str) -> frozenset[str]:
    """The letters of the encoding of a (raw, decoded) span: the decoder that gives the decoded text,
    else the script of the decoded text ("§" -> "«" is ArmSCII-8 punctuation)."""
    if _is_mac_pair(raw, fixed):
        return _MAC_LETTERS
    if decode_cp1251_mojibake(raw) == fixed:
        return _CP1251_LETTERS
    if decode_armscii(raw) == fixed:
        return _ARMSCII_LETTERS
    armenian, cyrillic = bool(_ARMENIAN_RE.search(fixed)), bool(_CYRILLIC_RE.search(fixed))
    if cyrillic and not armenian:
        return _CP1251_LETTERS
    if armenian and not cyrillic:
        return _ARMSCII_LETTERS
    return _LATIN1


def _is_mac_pair(raw: str, fixed: str) -> bool:
    return raw != fixed and decode_mac_cyrillic(raw) == fixed and decode_cp1251_mojibake(raw) != fixed


def _fix_mac_words(text: str, majority: bool) -> str:
    """Decode the words of a cell left in Mac-Cyrillic: a word with letters that only Mac-Cyrillic
    has ("2002„." = "2002г."), or, when most spans of the cell are Mac-Cyrillic, a word of its
    letters ("ÍÇÚ" = "кВт", the end "éê" of "ëÖäíéê" = "СЕКТОР" cut by the cell edge). Words of
    Latin-1 letters read as cp1251 as well ("ìã" is "мг" in cp1251 and "УЛ" in Mac-Cyrillic):
    in a cell whose spans are mostly Mac-Cyrillic they are taken as Mac-Cyrillic."""

    def fix(m: re.Match) -> str:
        tok = m.group(0)
        if not _NON_ASCII_RE.search(tok):
            return tok
        if any(ch in _MAC_MARKS for ch in tok) or (majority and all(
                ch in _MAC_LETTERS for ch in tok if ord(ch) > 0x7F)):
            return decode_mac_cyrillic(tok)
        return tok

    return _MAC_WORD_RE.sub(fix, text)


def _replace_words(text: str, raw: str, fixed: str) -> tuple[str, bool]:
    """Replace ``raw`` by ``fixed`` where it is not part of a longer word in 8-bit characters: the
    one-letter word "â" ("в") is not replaced inside "ïðîèçâîäñòâî" ("производство"). Digits,
    punctuation and Unicode letters around it are fine: "2005ã." = "2005г.", and in "оêîí÷åííûõ"
    the first letter is in another font ("оконченных"). Only the letters of the encoding of the
    span count: the ArmSCII-8 quotes of "§Þðèé Äîëãîðóêèé¦" («Юрий Долгорукий») and the "μ" of
    "μÑèì/ñì" (μСим/см) do not glue a cp1251 span."""
    letters = _pair_letters(raw, fixed)

    def eight_bit(ch: str) -> bool:
        return ch in _LATIN1 or ch in letters

    out: list[str] = []
    done = start = 0
    while (i := text.find(raw, start)) >= 0:
        end = i + len(raw)
        glued_left = i > 0 and eight_bit(raw[0]) and text[i - 1] in letters
        glued_right = end < len(text) and eight_bit(raw[-1]) and text[end] in letters
        if glued_left or glued_right:
            start = i + 1
            continue
        out += [text[done:i], fixed]
        done = start = end
    if not out:
        return text, False
    return "".join(out) + text[done:], True


def _fix_cut_words(text: str, pairs: list[tuple[str, str]]) -> str:
    """Decode the words of the cell that are the start or the end of a word of a span: the cell
    cuts a span that runs past its edge ("ØÇñ" of "ØÇñ·" = "Միրգ" is "Միր", "21²" of "21²ÛÉ" =
    "21Այլ" is "21Ա"), so the cut word takes the decoding of the same characters of the span. The
    edge of the cell cuts its lines: the start of a span word ends a line of the cell, its end
    starts one. A one-character word is decoded only when it is a byte that Russian text does
    not have ("»" of "»íñá" = "եվրո")."""
    words = []
    for raw, fixed in pairs:
        raw_words, fixed_words = raw.split(), fixed.split()
        if len(raw_words) == len(fixed_words):
            words += [(r, f) for r, f in zip(raw_words, fixed_words, strict=True) if len(r) == len(f) and r != f]
    if not words:
        return text

    def cut(m: re.Match) -> str:
        tok = m.group(0)
        if not _LEGACY_ANY_RE.search(tok) or _ARMENIAN_RE.search(tok) or _CYRILLIC_RE.search(tok):
            return tok
        if len(tok) == 1 and not _ARMSCII_ONLY_RE.match(tok):
            return tok
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        ends_line = not _TOKEN_RE.search(text, m.end(), len(text) if line_end < 0 else line_end)
        starts_line = not _TOKEN_RE.search(text, line_start, m.start())
        if not ends_line and not starts_line:
            return tok
        for raw, fixed in words:
            for run in _TOKEN_RE.finditer(raw):
                part = run.group(0)
                if len(tok) >= len(part):
                    continue
                if ends_line and part.startswith(tok):
                    return fixed[run.start():run.start() + len(tok)]
                if starts_line and part.endswith(tok):
                    return fixed[run.end() - len(tok):run.end()]
        return tok

    return _TOKEN_RE.sub(cut, text)


def fix_cell_text(text: str, legacy: list[tuple[str, str]]) -> str:
    """Repair the text of a table cell with the decoded text of the legacy-font spans inside it.

    A PDF table cell is extracted as plain text, without the fonts of its characters, and short
    labels written in an ArmSCII-8 font ("êÛáõÝÇù" = "Սյունիք") cannot be told apart from cp1251
    by their characters alone ("ìàðò" is "март" in cp1251 and "ՎՈՐՑ" in ArmSCII-8). The spans of
    the page keep their fonts: every span of a legacy Armenian or Cyrillic font that lies in the
    cell is replaced by its decoded text (``legacy`` = [(raw, decoded)]), so each fragment of a
    bilingual cell is decoded by its own font. A span is replaced only where it is not part of a
    longer word, and a word cut from a span by the edge of the cell (the start or the end of a
    word of the span) takes the decoding of those characters of the span. Words left in 8-bit
    characters (spans spaced differently in the cell text, or text in other fonts) are decoded
    one by one: as cp1251 when they look like it or when all spans of the cell are Russian,
    otherwise as ArmSCII-8 when the cell has Armenian spans. Spans in Mac-Cyrillic are given in the
    form of the cell text, with the ligatures "fl" and "fi" expanded; the words of the cell left in
    Mac-Cyrillic are decoded on their own (see :func:`_fix_mac_words`).
    """
    if not text:
        return text
    pairs = sorted({(r, f) for r, f in legacy if r and r != f}, key=lambda x: -len(x[0]))
    for raw, fixed in pairs:
        for candidate in (raw, " ".join(raw.split())):
            if candidate and candidate in text:
                text, hit = _replace_words(text, candidate, " ".join(fixed.split()) if candidate != raw else fixed)
                if hit:
                    break
    if not pairs:
        return fix_text(text)[0]
    mac = [(r, f) for r, f in pairs if _is_mac_pair(r, f)]
    pairs = [(r, f) for r, f in pairs if not _is_mac_pair(r, f)]
    if mac:  # Mac-Cyrillic is decoded word by word, whatever the spans
        text = _fix_mac_words(text, len(mac) >= len(pairs))
    mixed = bool(_ARMENIAN_RE.search(text))  # the cut words below do not make a cell mixed
    text = _fix_cut_words(text, pairs)
    # Words left over: a span split differently in the cell text, or text of the cell in other
    # fonts. The cell can hold both languages, so each word is decoded on its own, never the
    # cell as a whole ("Ï³½Ù³Ï»ñåáõÃÛáõÝÝ»ñÇ ñðåäñòâ" = "կազմակերպությունների средств"):
    # - a word that looks like cp1251 is Russian ("Ñþíèê" = "Сюник");
    # - a word with bytes 0xA2..0xBF ("³" = "ա", "»" = "ե"), which Russian text does not have, or
    #   one that looks like ArmSCII-8 is Armenian;
    # - any other word goes with the majority of the spans of the cell ("ïðîèçâîäñòâî" and the
    #   short "ïî" = "по" in a Russian cell).
    out = fix_text(text)[0] if mixed else text  # "²ñï³¹ñանքÇ" fragments
    n_armenian = sum(bool(_ARMENIAN_RE.search(f)) for _r, f in pairs)
    n_russian = sum(bool(_CYRILLIC_RE.search(f)) for _r, f in pairs)
    if not n_armenian and not n_russian:
        return out
    russian = n_russian > n_armenian

    def rest(m: re.Match) -> str:
        tok = m.group(0)
        if n_armenian and _ARMENIAN_RE.search(tok):  # Armenian punctuation glued to a word: "նրանցիցª"
            # ("ªըստ" when the cell text moves it; a "«" before the word is a quote)
            return re.sub(r"^[\u00a2-\u00aa\u00ac-\u00b1]+|[\u00a2-\u00b1]+$", lambda e: decode_armscii(e.group(0)), tok)
        if _FOOTNOTE_NUMBER_RE.fullmatch(tok) or _ARMENIAN_RE.search(tok) or _CYRILLIC_RE.search(tok):
            return tok  # "45.2²" is a number with a footnote
        core = tok.strip(_QUOTES).translate(_PRE_NORMALISE)
        if not _LEGACY_ANY_RE.search(core):
            return tok
        if looks_cp1251_mojibake(core):
            return decode_cp1251_mojibake(tok)
        if n_armenian and (_ARMSCII_ONLY_RE.search(core) or looks_armscii(core) or not russian):
            return decode_armscii(tok)
        if n_russian and _CP1251_WORD_RE.fullmatch(core):
            return decode_cp1251_mojibake(tok)
        return tok

    return _TOKEN_RE.sub(rest, out)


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
