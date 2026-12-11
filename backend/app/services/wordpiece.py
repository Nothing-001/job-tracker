"""Turns text into word-piece ids, the way the meaning model's tokenizer.json says, in plain Python.

The meaning model ships a Hugging Face tokenizer.json. Reading it needs no library: it names a normalizer (how
text is cleaned up), a pre-tokenizer (how it's split into words) and a model (how a word becomes vocabulary ids).
The model this app downloads uses BERT's: clean up, lowercase and drop accents, split on spaces and punctuation,
then split each word into the longest pieces in the vocabulary, left to right ("pytorch" -> "py", "##torch").
This module does those steps the way the `tokenizers` library does, which tests compare when it's installed, so
the app doesn't need that library and the packages it brings.

Supported: normalizers BertNormalizer, Lowercase, StripAccents, NFC/NFD/NFKC/NFKD, Strip, Replace and Sequence;
pre-tokenizers BertPreTokenizer, Whitespace, WhitespaceSplit, Punctuation and Sequence; models WordPiece and
WordLevel. Anything else raises ValueError naming it, so a different model fails clearly instead of quietly
producing wrong ids.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable
from pathlib import Path

Step = Callable[[str], str]
Split = Callable[[list[str]], list[str]]

# BERT counts all of ASCII's non-alphanumeric printable characters as punctuation ($, +, <, =, >, ^, `, |, ~
# included), plus every character in Unicode's punctuation categories.
_ASCII_PUNCT = frozenset(chr(c) for r in ((33, 48), (58, 65), (91, 97), (123, 127)) for c in range(*r))
# Control characters BERT drops; tab, newline and carriage return become spaces.
_ASCII_CLEAN: dict[int, int | str | None] = {c: None for c in (*range(0, 9), 11, 12, *range(14, 32), 127)}
_ASCII_CLEAN |= {9: 32, 10: 32, 13: 32}
_CJK = ((0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0x20000, 0x2A6DF), (0x2A700, 0x2B73F), (0x2B740, 0x2B81F),
        (0x2B820, 0x2CEAF), (0xF900, 0xFAFF), (0x2F800, 0x2FA1F))
_WHITESPACE_WORDS = re.compile(r"\w+|[^\w\s]+")
_ASCII_PUNCT_OR_RUN = re.compile(r"[!-/:-@\[-`{-~]|[^!-/:-@\[-`{-~]+")  # one ASCII punctuation mark, or a run of others
_REPLACEMENT = chr(0xFFFD)  # what decoders put where bytes were broken; BERT drops it


def is_punctuation(ch: str) -> bool:
    return ch in _ASCII_PUNCT or unicodedata.category(ch).startswith("P")


def _is_cjk(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _CJK)


def _is_control(ch: str) -> bool:
    return ch not in "\t\n\r" and unicodedata.category(ch).startswith("C")


def _strip_accents(text: str) -> str:
    """BERT's way: decompose (é becomes e and a combining accent), then drop the non-spacing marks."""
    text = unicodedata.normalize("NFD", text)
    marks = {ord(c): None for c in set(text) if unicodedata.category(c) == "Mn"}
    return text.translate(marks) if marks else text


def bert_normalizer(clean_text: bool = True, handle_chinese_chars: bool = True, strip_accents: bool | None = None,
                    lowercase: bool = True) -> Step:
    strip = lowercase if strip_accents is None else strip_accents

    def normalize(text: str) -> str:
        # One translation table per text, built from its few distinct characters outside ASCII, so the
        # character-by-character work happens in C rather than in a Python loop.
        if text.isascii():
            text = text.translate(_ASCII_CLEAN) if clean_text else text
        else:
            table: dict[int, int | str | None] = dict(_ASCII_CLEAN) if clean_text else {}
            for c in set(text):
                if c.isascii():
                    continue
                if clean_text and (c == _REPLACEMENT or _is_control(c)):
                    table[ord(c)] = None
                elif clean_text and c.isspace():
                    table[ord(c)] = " "
                elif handle_chinese_chars and _is_cjk(c):
                    table[ord(c)] = f" {c} "
            text = text.translate(table)
            if strip:
                text = _strip_accents(text)
        return text.lower() if lowercase else text

    return normalize


def bert_pre_tokenize(words: list[str]) -> list[str]:
    """Split on whitespace (dropped) and around each punctuation character (kept, alone)."""
    out: list[str] = []
    for chunk in (part for w in words for part in w.split()):
        if chunk.isalnum():
            out.append(chunk)
            continue
        for piece in _ASCII_PUNCT_OR_RUN.findall(chunk):
            if len(piece) == 1 or piece.isascii() or piece.isalnum():
                out.append(piece)
            else:  # may hold punctuation from outside ASCII (— ’ « …)
                out.extend(_punctuation_isolated([piece]))
    return out


def _punctuation_isolated(words: list[str]) -> list[str]:
    out: list[str] = []
    for w in words:
        start = 0
        for i, ch in enumerate(w):
            if is_punctuation(ch):
                if i > start:
                    out.append(w[start:i])
                out.append(ch)
                start = i + 1
        if start < len(w):
            out.append(w[start:])
    return out


def _normalizer(spec: dict | None) -> Step:
    if not spec:
        return lambda s: s
    kind = spec.get("type")
    if kind == "BertNormalizer":
        return bert_normalizer(spec.get("clean_text", True), spec.get("handle_chinese_chars", True),
                               spec.get("strip_accents"), spec.get("lowercase", True))
    if kind == "Lowercase":
        return str.lower
    if kind == "StripAccents":  # unlike BERT's own option, every kind of combining mark
        return lambda s: "".join(c for c in s if not unicodedata.category(c).startswith("M"))
    if kind in ("NFC", "NFD", "NFKC", "NFKD"):
        return lambda s: unicodedata.normalize(kind, s)
    if kind == "Strip":
        left, right = spec.get("strip_left", True), spec.get("strip_right", True)

        def strip(s: str) -> str:
            s = s.lstrip() if left else s
            return s.rstrip() if right else s
        return strip
    if kind == "Replace":
        pattern, content = spec.get("pattern") or {}, spec.get("content", "")
        if "String" in pattern:
            old = pattern["String"]
            return lambda s: s.replace(old, content)
        if "Regex" in pattern:
            rx = re.compile(pattern["Regex"])
            return lambda s: rx.sub(lambda _: content, s)
    if kind == "Sequence":
        steps = [_normalizer(s) for s in spec.get("normalizers", [])]

        def run(s: str) -> str:
            for step in steps:
                s = step(s)
            return s
        return run
    raise ValueError(f"unsupported normalizer {kind!r}")


def _pre_tokenizer(spec: dict | None) -> Split:
    if not spec:
        return lambda words: words
    kind = spec.get("type")
    if kind == "BertPreTokenizer":
        return bert_pre_tokenize
    if kind == "Whitespace":
        return lambda words: [m for w in words for m in _WHITESPACE_WORDS.findall(w)]
    if kind == "WhitespaceSplit":
        return lambda words: [p for w in words for p in w.split()]
    if kind == "Punctuation" and spec.get("behavior", "Isolated") == "Isolated":
        return _punctuation_isolated
    if kind == "Sequence":
        steps = [_pre_tokenizer(s) for s in spec.get("pretokenizers", [])]

        def run(words: list[str]) -> list[str]:
            for step in steps:
                words = step(words)
            return words
        return run
    raise ValueError(f"unsupported pre-tokenizer {kind!r}")


class Tokenizer:
    """Word-piece ids for a text, from a tokenizer.json. Pieces that aren't in the vocabulary are left out (the
    meaning model ignores them anyway)."""

    CACHE = 200_000  # words remembered; job text repeats the same few thousand words

    def __init__(self, spec: dict):
        model = spec.get("model") or {}
        self.kind = model.get("type")
        if self.kind not in ("WordPiece", "WordLevel"):
            raise ValueError(f"unsupported tokenizer model {self.kind!r}")
        vocab = model.get("vocab")
        if not isinstance(vocab, dict) or not vocab:
            raise ValueError("the tokenizer has no vocabulary")
        self.vocab: dict[str, int] = vocab
        self.unknown = vocab.get(model.get("unk_token") or "[UNK]")
        self.prefix = model.get("continuing_subword_prefix") or "##"
        self.max_chars = model.get("max_input_chars_per_word") or 100
        self.normalize = _normalizer(spec.get("normalizer"))
        self.split = _pre_tokenizer(spec.get("pre_tokenizer"))
        self._cache: dict[str, list[int]] = {}

    @classmethod
    def from_file(cls, path: Path) -> Tokenizer:
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def token_id(self, token: str) -> int | None:
        return self.vocab.get(token)

    def _pieces(self, word: str) -> list[int]:
        if self.kind == "WordLevel":
            found = self.vocab.get(word)
            return [] if found is None or found == self.unknown else [found]
        if len(word) > self.max_chars:
            return []
        ids: list[int] = []
        start, n = 0, len(word)
        while start < n:
            end, found = n, None
            while start < end:
                found = self.vocab.get(word[start:end] if start == 0 else self.prefix + word[start:end])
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
        for word in self.split([self.normalize(text)]):
            hit = self._cache.get(word)
            if hit is None:
                hit = self._pieces(word)
                if len(self._cache) < self.CACHE:
                    self._cache[word] = hit
            out.extend(hit)
        return out
