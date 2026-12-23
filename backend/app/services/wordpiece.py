"""Turns text into word-piece ids, the way the meaning model's tokenizer.json says, in plain Python.

The meaning model (semantic.py) uses BERT's tokenizer: clean the text up, lowercase it and drop accents, split it on
spaces and punctuation, then split each word into the longest pieces in the vocabulary, left to right ("pytorch" ->
"py", "##torch"). This module does those steps the way the `tokenizers` library does, which a test compares when it's
installed, so the app doesn't need that library and the packages it brings. A tokenizer.json of any other kind raises
ValueError, so a different model fails clearly instead of quietly producing wrong ids.
"""

import json
import re
import unicodedata
from pathlib import Path

# BERT counts all of ASCII's non-alphanumeric printable characters as punctuation ($, +, <, =, >, ^, `, |, ~
# included), plus every character in Unicode's punctuation categories.
_ASCII_PUNCT = frozenset(chr(c) for r in ((33, 48), (58, 65), (91, 97), (123, 127)) for c in range(*r))
# Control characters BERT drops; tab, newline and carriage return become spaces.
_ASCII_CLEAN: dict[int, int | str | None] = {c: None for c in (*range(0, 9), 11, 12, *range(14, 32), 127)}
_ASCII_CLEAN |= {9: 32, 10: 32, 13: 32}
_CJK = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0x20000, 0x2A6DF), (0x2A700, 0x2B73F), (0x2B740, 0x2B81F),
        (0x2B820, 0x2CEAF), (0xF900, 0xFAFF), (0x2F800, 0x2FA1F))
_ASCII_PUNCT_OR_RUN = re.compile(r"[!-/:-@\[-`{-~]|[^!-/:-@\[-`{-~]+")  # one ASCII punctuation mark, or a run of others
_REPLACEMENT = chr(0xFFFD)  # what decoders put where bytes were broken; BERT drops it


def normalize(text: str) -> str:
    """BERT's clean-up: control characters out, one kind of space, room around each Chinese character, lower case, and
    no accents (é is split into e and a combining accent, which is then dropped)."""
    if text.isascii():
        return text.translate(_ASCII_CLEAN).lower()
    # One translation table per text, built from its few distinct characters outside ASCII, so the
    # character-by-character work happens in C rather than in a Python loop.
    table = dict(_ASCII_CLEAN)
    for c in (c for c in set(text) if not c.isascii()):
        if c == _REPLACEMENT or unicodedata.category(c).startswith("C"):
            table[ord(c)] = None
        elif c.isspace():
            table[ord(c)] = " "
        elif any(lo <= ord(c) <= hi for lo, hi in _CJK):
            table[ord(c)] = f" {c} "
    text = unicodedata.normalize("NFD", text.translate(table))
    return text.translate({ord(c): None for c in set(text) if unicodedata.category(c) == "Mn"}).lower()


def split(text: str) -> list[str]:
    """Split on whitespace (dropped) and around each punctuation character (kept, alone)."""
    out: list[str] = []
    for chunk in text.split():
        if chunk.isalnum():
            out.append(chunk)
            continue
        for piece in _ASCII_PUNCT_OR_RUN.findall(chunk):
            if len(piece) == 1 or piece.isascii() or piece.isalnum():
                out.append(piece)
            else:  # may hold punctuation from outside ASCII (— ’ « …)
                start = 0
                for i, ch in enumerate(piece):
                    if ch in _ASCII_PUNCT or unicodedata.category(ch).startswith("P"):
                        out += [piece[start:i], ch]
                        start = i + 1
                out.append(piece[start:])
    return [w for w in out if w]


class Tokenizer:
    """Word-piece ids for a text, from a tokenizer.json. Pieces that aren't in the vocabulary are left out (the
    meaning model ignores them anyway)."""

    CACHE = 200_000  # words remembered; job text repeats the same few thousand words

    def __init__(self, spec: dict):
        steps = [spec.get(k) or {} for k in ("normalizer", "pre_tokenizer", "model")]
        kinds = [s.get("type") for s in steps]
        if kinds != ["BertNormalizer", "BertPreTokenizer", "WordPiece"] or not steps[0].get("lowercase", True):
            raise ValueError(f"unsupported tokenizer ({', '.join(map(str, kinds))})")
        self.vocab: dict[str, int] = steps[2].get("vocab") or {}
        if not self.vocab:
            raise ValueError("the tokenizer has no vocabulary")
        self.unknown = self.vocab.get(steps[2].get("unk_token") or "[UNK]")
        self.max_chars = steps[2].get("max_input_chars_per_word") or 100
        self._cache: dict[str, list[int]] = {}

    @classmethod
    def from_file(cls, path: Path) -> "Tokenizer":
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def _pieces(self, word: str) -> list[int]:
        if len(word) > self.max_chars:
            return []
        ids: list[int] = []
        start, n = 0, len(word)
        while start < n:
            end, found = n, None
            while start < end:
                found = self.vocab.get(word[start:end] if start == 0 else "##" + word[start:end])
                if found is not None:
                    break
                end -= 1
            if found is None:
                return []  # a word that can't be fully split is unknown as a whole
            ids.append(found)
            start = end
        return [i for i in ids if i != self.unknown]

    def ids(self, text: str) -> list[int]:
        out: list[int] = []
        for word in split(normalize(text)):
            hit = self._cache.get(word)
            if hit is None:
                hit = self._pieces(word)
                if len(self._cache) < self.CACHE:
                    self._cache[word] = hit
            out.extend(hit)
        return out
