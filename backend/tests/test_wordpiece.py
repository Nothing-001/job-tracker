"""The plain-Python tokenizer the meaning model uses (app/services/wordpiece.py).

The parity tests build tokenizers with Hugging Face's `tokenizers` library and check that ours gives the same ids
for awkward text: accents, CJK, emoji, control characters, URLs, long words. They run where that library happens
to be installed and are skipped elsewhere; the app itself doesn't need it.
"""

import json

import pytest

from app.services.wordpiece import Tokenizer

PIECES = """[UNK] [CLS] [SEP] senior machine - learning learn ##ing engineer ( py ##torch tensor ##flow / ) , bengaluru
— ₹ 30 lp ##a re ##sume naive cafe sao paulo angstrom 数 据 科 学 家 分 析 snake _ case c + # . net node js e mail user @
example com https : jobs ? id = 42 tabs and new lines vt ff nul rep ##l emoji symbols © € $ ^ ` | ~ < > a ##a un ##bel
##ie ##va ##bly python ##ic ##ista ##y istanbul strasse file fi ##le quotes « » curly “ ” single ‘ ’ en – em … ellipsis
¿ ¡ 3 14 1 000 2nd 10 ##x 100 % म ##श ##ी ##न تعلم الآلة the data scientist""".split()  # noqa: SIM905
VOCAB = {p: i for i, p in enumerate(dict.fromkeys(PIECES))}

TEXTS = [
    "Senior Machine-Learning Engineer (PyTorch/TensorFlow), Bengaluru — ₹30 LPA",
    "Résumé naïve café São Paulo Ångström",
    "数据科学家 データ 分析 데이터",
    "snake_case C++ C# .NET Node.js e-mail user@example.com https://example.com/jobs?id=42",
    "Tabs\tand\nnew\r\nlines\x0bvt\x0cff\x00nul�repl​zwsp\x85next sep nbsp",
    "emoji 🚀🔥 and symbols © ® ™ € $ ^ ` | ~ < = >",
    "a" * 99 + " " + "a" * 100 + " " + "a" * 101,
    "unbelievably pythonic pythonista pytorchy pytorch",
    "İstanbul ǅemal ß Straße ﬁle ＦＵＬＬ ｗｉｄｔｈ",
    "",
    "   \t\n ",
    "«Quotes» “curly” ‘single’ – en — em … ellipsis ¿¡",
    "3.14 1,000 2nd 10x 100%",
    "मशीन लर्निंग تعلم الآلة",
    "The data scientist,the DATA-scientist;the data_scientist",
]


def _ours(hf) -> Tokenizer:
    return Tokenizer(json.loads(hf.to_str()))


def _same(hf, ours: Tokenizer, unknown: int | None):
    for text in TEXTS:
        want = [i for i in hf.encode(text, add_special_tokens=False).ids if i != unknown]
        assert ours.ids(text) == want, text


def test_bert_word_pieces():
    tok = Tokenizer({"normalizer": {"type": "BertNormalizer", "lowercase": True},
                     "pre_tokenizer": {"type": "BertPreTokenizer"},
                     "model": {"type": "WordPiece", "unk_token": "[UNK]", "vocab": VOCAB}})
    names = {i: p for p, i in VOCAB.items()}
    assert [names[i] for i in tok.ids("Résumé: PyTorch, C++ & snake_case!")] == [
        "re", "##sume", ":", "py", "##torch", ",", "c", "+", "+", "snake", "_", "case"]  # & and ! are unknown
    assert tok.ids("pytorchy") == [VOCAB["py"], VOCAB["##torch"], VOCAB["##y"]]
    assert tok.ids("pythonz") == []  # can't be split all the way: unknown as a whole, left out
    assert tok.ids("a" * 101) == [] and len(tok.ids("a" * 100)) == 100  # a ##a ##a ...: the longest known pieces


def test_unsupported_parts_fail_clearly():
    with pytest.raises(ValueError, match="BPE"):
        Tokenizer({"model": {"type": "BPE", "vocab": {"a": 0}}})
    with pytest.raises(ValueError, match="Precompiled"):
        Tokenizer({"normalizer": {"type": "Precompiled"}, "model": {"type": "WordPiece", "vocab": {"a": 0}}})
    with pytest.raises(ValueError, match="Metaspace"):
        Tokenizer({"pre_tokenizer": {"type": "Metaspace"}, "model": {"type": "WordPiece", "vocab": {"a": 0}}})
    with pytest.raises(ValueError, match="vocabulary"):
        Tokenizer({"model": {"type": "WordPiece", "vocab": {}}})


@pytest.mark.parametrize("lowercase,strip_accents", [(True, None), (False, None), (False, True), (True, False)])
def test_same_ids_as_the_tokenizers_library_for_bert(lowercase, strip_accents):
    tk = pytest.importorskip("tokenizers")
    hf = tk.Tokenizer(tk.models.WordPiece(vocab=VOCAB, unk_token="[UNK]", max_input_chars_per_word=100))
    hf.normalizer = tk.normalizers.BertNormalizer(clean_text=True, handle_chinese_chars=True,
                                                  strip_accents=strip_accents, lowercase=lowercase)
    hf.pre_tokenizer = tk.pre_tokenizers.BertPreTokenizer()
    _same(hf, _ours(hf), VOCAB["[UNK]"])


def test_same_ids_as_the_tokenizers_library_for_other_layouts():
    tk = pytest.importorskip("tokenizers")
    n, p = tk.normalizers, tk.pre_tokenizers
    hf = tk.Tokenizer(tk.models.WordPiece(vocab=VOCAB, unk_token="[UNK]"))
    hf.normalizer = n.Sequence([n.NFD(), n.StripAccents(), n.Lowercase(), n.Strip()])
    hf.pre_tokenizer = p.Sequence([p.WhitespaceSplit(), p.Punctuation()])
    _same(hf, _ours(hf), VOCAB["[UNK]"])

    words = {w: i for i, w in enumerate(["[UNK]", "senior", "machine", "learning", "engineer", "the", "data", "-", ",",
                                         "scientist", "python", "file", "full", "width", "ß"])}
    hf = tk.Tokenizer(tk.models.WordLevel(vocab=words, unk_token="[UNK]"))
    hf.normalizer = n.Sequence([n.NFKC(), n.Lowercase(), n.Replace("_", " ")])
    hf.pre_tokenizer = p.Whitespace()
    _same(hf, _ours(hf), words["[UNK]"])
