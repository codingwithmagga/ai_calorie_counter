"""Normalized text for food search, shared by stored names and queries."""

import re
import unicodedata

# Folded on both sides (stored names and queries), so "Hühnerei", "huehnerei"
# and "huhnerei" are the same key. Applied after casefold(), which already
# turns "ß" into "ss".
_UMLAUTS = (("ä", "a"), ("ö", "o"), ("ü", "u"), ("ae", "a"), ("oe", "o"), ("ue", "u"))
_NON_WORD = re.compile(r"[\W_]+")


def search_key(text_: str) -> str:
    """Lower case, umlauts folded, other accents and punctuation removed."""
    key = unicodedata.normalize("NFKC", text_).casefold()
    for umlaut, plain in _UMLAUTS:
        key = key.replace(umlaut, plain)
    key = "".join(
        ch for ch in unicodedata.normalize("NFKD", key) if not unicodedata.combining(ch)
    )
    return " ".join(_NON_WORD.sub(" ", key).split())
