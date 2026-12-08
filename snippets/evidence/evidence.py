"""Evidence checks shared by every LLM step (principle 1).

A quote must be found **verbatim** in the page it names. Whitespace and typographic quotes or
dashes do not count as a difference; words do. A quote the LLM copied loosely may be replaced
by the page's own passage when the two are nearly the same, never by a weaker one.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

MAX_QUOTE_CHARS = 600
# A loose quote is replaced by a passage of the page only when they are this similar:
# strict on purpose, a weaker passage would be weaker evidence (principle 1).
REPAIR_MIN_SIMILARITY = 0.85
MAX_REPAIR_SENTENCES = 3


# typographic quotes, dashes and no-break space -> plain ASCII
_QUOTES = str.maketrans(
    {chr(0x2018): "'", chr(0x2019): "'", chr(0x201C): '"', chr(0x201D): '"',
     chr(0x201E): '"', chr(0x2013): "-", chr(0x2014): "-", chr(0x00A0): " "}
)  # fmt: skip


def normalize(text: str) -> str:
    """Whitespace and typographic quotes/dashes do not count as a difference; words do."""
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return " ".join(text.split())


_SENTENCE_END = re.compile(r"(?<=[.!?:])\s+|\n+")


def repair_quote(quote: str, text: str) -> str | None:
    """A passage of ``text`` to use instead of a loosely copied ``quote``, or None.

    1-3 whole sentences nearly the same as the quote; failing that, the stretch of the text
    the quote was cut from (a sentence stopped half-way), when nearly all of the quote is in
    it and it is about as long. Either way the result is the material's own words."""
    target = normalize(quote)
    sentences = [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]
    best, best_ratio = None, REPAIR_MIN_SIMILARITY
    for start in range(len(sentences)):
        for size in range(1, min(MAX_REPAIR_SENTENCES, len(sentences) - start) + 1):
            passage = " ".join(sentences[start : start + size])
            if len(passage) > MAX_QUOTE_CHARS:
                break
            ratio = SequenceMatcher(None, target, normalize(passage), autojunk=False).ratio()
            if ratio >= best_ratio:
                best, best_ratio = passage, ratio
    return best or _cut_from(target.rstrip(" .,;:!?"), normalize(text))


def _cut_from(target: str, text: str) -> str | None:
    if not target:
        return None
    matcher = SequenceMatcher(None, target, text, autojunk=False)
    blocks = [b for b in matcher.get_matching_blocks() if b.size]
    if not blocks:
        return None
    covered = sum(b.size for b in blocks) / len(target)
    span = text[blocks[0].b : blocks[-1].b + blocks[-1].size]
    if covered >= REPAIR_MIN_SIMILARITY and abs(len(span) - len(target)) <= 0.1 * len(target):
        return span
    return None


def verify_quote(quote: str, text: str) -> tuple[str | None, str | None]:
    """``(quote to keep, why it was refused)`` for a quote said to come from ``text``.

    The quote to keep is the LLM's own when it is verbatim, else the page's own nearly equal
    passage; ``None`` with a reason when neither holds."""
    if not quote.strip():
        return None, "empty quote"
    found = normalize(quote) in normalize(text)
    if found and len(normalize(quote)) <= MAX_QUOTE_CHARS:
        return quote, None
    repaired = repair_quote(quote, text)
    if repaired is not None:
        return repaired, None
    if found:
        return None, f"quote longer than {MAX_QUOTE_CHARS} characters"
    return None, "quote not found verbatim in the page"
