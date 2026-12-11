"""Meaning-based matching with a small embedding model that runs on this laptop.

The model is potion-base-8M from Minish Lab (a Model2Vec "static" model): a table with one 256-number vector per
word piece, distilled from a sentence transformer. A text's vector is the average of its word pieces' vectors, so
encoding needs a tokenizer and an average, no neural network: thousands of postings a second on a laptop CPU.
Texts about the same things get vectors pointing the same way, so the cosine of two vectors says how close two
texts are in meaning, even with different words ("PyTorch" and "deep learning frameworks").

The model is downloaded once (about 30 MB) from Hugging Face into backend/data/models and works offline after
that. It needs numpy (requirements.txt); the word pieces come from wordpiece.py, which reads the model's
tokenizer.json in plain Python. Without numpy or the model, meaning scores are skipped and everything else works
as before.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

import httpx

from ..config import get_settings

log = logging.getLogger("uvicorn.error")
MODEL = "minishlab/potion-base-8M"
FILES = ("config.json", "tokenizer.json", "model.safetensors")
URL = "https://huggingface.co/{model}/resolve/main/{file}"
MAX_BYTES = 200_000_000  # far above the real size; a guard against downloading something else
MAX_CHARS = 6000  # of a text, before tokenizing
MAX_TOKENS = 512

_state = {"state": "idle", "detail": ""}  # downloading | error, while or after a download
_lock = threading.Lock()
_model: Model | None = None


class Unavailable(RuntimeError):
    """Meaning scores can't be computed: the packages or the model are missing, or the model can't be read."""


def folder() -> Path:
    return get_settings().data_path / "models" / MODEL.split("/")[1]


def packages_ok() -> bool:
    try:
        import numpy  # noqa: F401
    except ImportError:
        return False
    return True


def status() -> dict:
    """{state: ready | missing | downloading | error | no-packages, detail}."""
    if not packages_ok():
        return {"state": "no-packages", "detail": "numpy isn't installed (double-click Restart Job Tracker to install it)."}
    if _state["state"] in ("downloading", "error"):
        return dict(_state)
    if all((folder() / f).is_file() for f in FILES):
        return {"state": "ready", "detail": f"{MODEL}, on this laptop"}
    return {"state": "missing", "detail": f"{MODEL} isn't downloaded yet (about 30 MB, once)."}


def download(client: httpx.Client | None = None) -> None:
    """Fetch the model files into data/models (each via a .part file). Raises Unavailable on failure."""
    where = folder()
    where.mkdir(parents=True, exist_ok=True)
    own = client is None
    client = client or httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": "JobTracker/1.0"})
    with _lock:
        _state.update(state="downloading", detail=f"Downloading {MODEL}…")
    try:
        for name in FILES:
            dest = where / name
            if dest.is_file():
                continue
            part = dest.with_name(name + ".part")
            got = 0
            with client.stream("GET", URL.format(model=MODEL, file=name)) as r:
                if r.status_code != 200:
                    raise Unavailable(f"Hugging Face answered {r.status_code} for {name}")
                with part.open("wb") as f:
                    for chunk in r.iter_bytes(1 << 16):
                        got += len(chunk)
                        if got > MAX_BYTES:
                            raise Unavailable(f"{name} is larger than expected; not saved")
                        f.write(chunk)
            part.replace(dest)
            log.info("Downloaded %s (%.1f MB)", dest, got / 1_000_000)
        Model(where)  # proves the files can be read
    except (httpx.HTTPError, OSError, ValueError, Unavailable) as e:
        for name in FILES:
            (where / (name + ".part")).unlink(missing_ok=True)
        with _lock:
            _state.update(state="error", detail=f"Couldn't get the model: {e}")
        raise Unavailable(str(e)) from e
    finally:
        if own:
            client.close()
    with _lock:
        _state.update(state="idle", detail="")


def read_safetensors(path: Path) -> dict:
    """The arrays in a .safetensors file: an 8-byte header length, a JSON header naming each array's type, shape
    and byte range, then the raw bytes."""
    import numpy as np

    raw = path.read_bytes()
    n = int.from_bytes(raw[:8], "little")
    header = json.loads(raw[8:8 + n])
    types = {"F32": np.float32, "F16": np.float16, "F64": np.float64, "I64": np.int64, "I32": np.int32}
    out = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        if info["dtype"] not in types:
            raise Unavailable(f"Unsupported number type {info['dtype']} in {path.name}")
        dtype = np.dtype(types[info["dtype"]])
        start, end = info["data_offsets"]
        arr = np.frombuffer(raw, dtype=dtype, count=(end - start) // dtype.itemsize, offset=8 + n + start)
        out[name] = arr.reshape(info["shape"])
    return out


class Model:
    def __init__(self, where: Path):
        import numpy as np

        from .wordpiece import Tokenizer

        self.np = np
        try:
            self.tokenizer = Tokenizer.from_file(where / "tokenizer.json")
        except ValueError as e:
            raise Unavailable(f"The model's tokenizer.json can't be used: {e}") from e
        tensors = read_safetensors(where / "model.safetensors")
        if "embeddings" not in tensors:
            raise Unavailable("The model file has no embeddings")
        self.vectors = tensors["embeddings"].astype(np.float32)
        self.weights = tensors.get("weights")  # newer models: a weight per word piece
        self.mapping = tensors.get("mapping")  # newer models: word piece -> row of the table
        json.loads((where / "config.json").read_text(encoding="utf-8"))  # present and readable
        rows = len(self.mapping) if self.mapping is not None else self.vectors.shape[0]
        if max(self.tokenizer.vocab.values()) >= rows:
            raise Unavailable("The model's tokenizer and its table of vectors don't match")

    @property
    def dim(self) -> int:
        return int(self.vectors.shape[1])

    def encode(self, texts: list[str]):
        """One unit-length vector per text (a text with no known word pieces gets zeros)."""
        np = self.np
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            ids = self.tokenizer.ids(text[:MAX_CHARS])[:MAX_TOKENS]  # unknown pieces are already left out
            if not ids:
                continue
            idx = np.asarray(ids)
            rows = self.vectors[self.mapping[idx] if self.mapping is not None else idx]
            if self.weights is not None:
                rows = rows * self.weights[idx][:, None]
            out[i] = rows.mean(axis=0)
        norms = np.linalg.norm(out, axis=1, keepdims=True)  # unit length, so a dot product is the cosine
        return out / np.where(norms == 0, 1, norms)


def model() -> Model:
    """The loaded model (read once). Raises Unavailable if it can't be used now; never downloads."""
    global _model
    if _model is None:
        st = status()
        if st["state"] != "ready":
            raise Unavailable(st["detail"])
        _model = Model(folder())
    return _model


def similarities(query: str, texts: list[str]) -> list[float]:
    """Cosine similarity of each text's meaning to the query's."""
    m = model()
    vecs = m.encode([query, *texts])
    return [float(x) for x in vecs[1:] @ vecs[0]]
