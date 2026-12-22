"""The website and the API agree. Every call in frontend/src/api asks for an address the API has, with the right method,
and the TypeScript type it expects matches what the API sends: a field the API doesn't have, or a null the website
isn't ready for, fails here with its name instead of showing up as an empty or broken page."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

from app.main import app

API = Path(__file__).parents[2] / "frontend" / "src" / "api"
SPEC = app.openapi()
SOURCE = re.sub(r"/\*.*?\*/|//[^\n]*(?=\n)", "", "\n".join(p.read_text("utf-8") for p in sorted(API.glob("*.ts"))), flags=re.S)


# ------------------------------------------------------------------ reading TypeScript types (what these files use of them)
@dataclass
class Type:
    kinds: set[str]  # string, number, boolean, null, array, object; "any" when it isn't told more closely
    fields: dict[str, Type] | None = None  # of an object
    optional: frozenset[str] = frozenset()  # fields that may be missing
    items: Type | None = None  # of an array


class Reader:
    """Turns the text of a type into a Type."""

    TOKEN = re.compile(r"\s*('[^']*'|\"[^\"]*\"|\w+|[{}()\[\]<>|&,;:?=]|\.\.\.)")

    def __init__(self, text: str):
        self.tokens = self.TOKEN.findall(text)
        self.at = 0

    def peek(self) -> str:
        return self.tokens[self.at] if self.at < len(self.tokens) else ""

    def take(self, *expected: str) -> str:
        token = self.peek()
        assert not expected or token in expected, f"expected {expected}, found {self.tokens[self.at: self.at + 8]}"
        self.at += 1
        return token

    def union(self) -> Type:
        parts = [self.both()]
        while self.peek() == "|":
            self.take()
            parts.append(self.both())
        return merge(parts)

    def both(self) -> Type:
        out = self.one()
        while self.peek() == "&":
            self.take()
            more = self.one()
            out = Type(out.kinds, {**(out.fields or {}), **(more.fields or {})}, out.optional | more.optional)
        return out

    def one(self) -> Type:
        if self.peek() == "|":  # a union written with a leading |
            self.take()
        token = self.take()
        if token == "{":
            out = self.object()
        elif token == "(":
            out = self.union()
            self.take(")")
        elif token[0] in "'\"":
            out = Type({"string"})
        elif token == "typeof":  # (typeof STATUSES)[number]: one of a list of words
            self.take()
            out = Type({"array"}, items=Type({"string"}))
        elif token.isdigit():
            out = Type({"number"})
        elif self.peek() == "<":
            out = self.generic(token)
        else:
            out = named(token)
        while self.peek() == "[":
            self.take()
            out = Type({"array"}, items=out) if self.peek() == "]" else (self.take("number") and out.items) or Type({"any"})
            self.take("]")
        return out

    def object(self) -> Type:
        fields, optional = {}, set()
        while self.peek() != "}":
            if self.peek() in (";", ","):
                self.take()
                continue
            name = self.take()
            if self.peek() == "?":
                self.take()
                optional.add(name)
            self.take(":")
            fields[name] = self.union()
        self.take("}")
        return Type({"object"}, fields, frozenset(optional))

    def generic(self, name: str) -> Type:
        self.take("<")
        inside = [self.union()]
        while self.peek() == ",":
            self.take()
            inside.append(self.union())
        self.take(">")
        if name == "Partial":
            return Type({"object"}, inside[0].fields, frozenset(inside[0].fields or ()))
        return Type({"object"}) if name == "Record" else Type({"any"})


def merge(parts: list[Type]) -> Type:
    """A | B. Fields count as sent when every object in the union has them."""
    objects = [p for p in parts if p.fields is not None]
    fields = {k: v for p in objects for k, v in (p.fields or {}).items()}
    optional = {k for k in fields if any(k in p.optional or k not in (p.fields or {}) for p in objects)}
    items = next((p.items for p in parts if p.items), None)
    return Type(set().union(*(p.kinds for p in parts)), fields if objects else None, frozenset(optional), items)


def _inside(start: int) -> str:
    """The text between the bracket at `start` and the one that closes it."""
    pair = {"{": "}", "(": ")", "<": ">"}[SOURCE[start]]
    depth = 0
    for i in range(start, len(SOURCE)):
        depth += {SOURCE[start]: 1, pair: -1}.get(SOURCE[i], 0)
        if depth == 0:
            return SOURCE[start + 1: i]
    raise AssertionError("a bracket is never closed")


_known: dict[str, Type] = {}


def named(name: str) -> Type:
    if name in ("string", "number", "boolean", "null"):
        return Type({name})
    if name in ("true", "false"):
        return Type({"boolean"})
    if name not in _known:
        _known[name] = Type({"any"})  # while it's being read: a type may mention itself
        if m := re.search(rf"^export interface {name}(?: extends ([^{{]+?))? \{{", SOURCE, re.M):
            own = Reader(re.sub(r"\n\s*(?=\w+\??:)", "; ", _inside(m.end() - 1)) + " }").object()
            for parent in (m[1] or "").split(","):
                if parent.strip():
                    base = named(parent.strip())
                    own = Type(own.kinds, {**(base.fields or {}), **(own.fields or {})}, own.optional | base.optional)
            _known[name] = own
        elif m := re.search(rf"^export type {name} =(.+?)(?=^\S|\Z)", SOURCE, re.M | re.S):
            _known[name] = Type({"any"}) if "infer" in m[1] else Reader(m[1]).union()
    return _known[name]


# ------------------------------------------------------------------ comparing with what the API says it sends
def _schema_kinds(schema: dict) -> set[str]:
    schema = _resolved(schema)
    if "anyOf" in schema:
        return set().union(*(_schema_kinds(s) for s in schema["anyOf"]))
    return {{"integer": "number"}.get(schema.get("type", "any"), schema.get("type", "any"))}


def _resolved(schema: dict) -> dict:
    while "$ref" in schema:
        schema = SPEC["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
    return schema


def differences(expected: Type, schema: dict, where: str) -> list[str]:
    schema = _resolved(schema)
    sent = _schema_kinds(schema)
    if "any" in expected.kinds or "any" in sent:
        return []
    if surprise := sent - expected.kinds:
        return [f"{where}: the API can send {' or '.join(sorted(surprise))}, the website expects {' or '.join(sorted(expected.kinds))}"]
    out: list[str] = []
    for option in schema.get("anyOf", [schema]):
        option = _resolved(option)
        if option.get("type") == "array" and expected.items:
            out += differences(expected.items, option.get("items") or {}, f"{where}[]")
        elif "properties" in option:
            for name, kind in (expected.fields or {}).items():
                if name in option["properties"]:
                    out += differences(kind, option["properties"][name], f"{where}.{name}")
                elif name not in expected.optional:
                    out.append(f"{where}.{name}: the API doesn't send it")
    return out


# ------------------------------------------------------------------ the calls
def _address(text: str) -> str:
    """`/api/jobs/${id}/pay` is /api/jobs/{}/pay. What's put in after a / is an id; anywhere else it's the query."""
    out, i = "", 1
    while text[i] != text[0]:
        if text.startswith("${", i):
            depth, end = 1, i + 2
            while depth:
                depth += {"{": 1, "}": -1}.get(text[end], 0)
                end += 1
            if not out.endswith("/"):
                return out
            out, i = out + "{}", end
        elif text[i] == "?":
            return out
        else:
            out, i = out + text[i], i + 1
    return out


def _calls() -> list[tuple[str, str, str]]:
    """(method, address with {} for ids, TypeScript type) of every request<T>(…) in the API files."""
    found = []
    for m in re.finditer(r"(?<!function )\brequest<", SOURCE):
        kind = _inside(m.end() - 1)
        given = _inside(m.end() + len(kind) + 1).strip()
        method = re.search(r"method: '(\w+)'", given)
        found.append((method[1] if method else "GET", _address(given), kind))
    return found


CALLS = _calls()
OPERATIONS = {(method.upper(), re.sub(r"\{\w+\}", "{}", path)): op for path, ops in SPEC["paths"].items() for method, op in ops.items()}


def test_the_calls_were_read():
    assert len(CALLS) > 60
    assert ("GET", "/api/jobs/{}", "Posting") in CALLS and ("PATCH", "/api/applications/{}", "ApplicationDetail") in CALLS
    assert {"id", "pay", "score"} <= set(named("Posting").fields or {}) and "null" in named("Posting").fields["pay"].kinds  # type: ignore[index]


@pytest.mark.parametrize("method, path, kind", CALLS, ids=[f"{m} {p}" for m, p, _ in CALLS])
def test_the_website_expects_what_the_api_sends(method, path, kind):
    op = OPERATIONS.get((method, path))
    assert op, f"the API has no {method} {path}"
    answer = next((r for code, r in op["responses"].items() if code.startswith("2")), {})
    schema = answer.get("content", {}).get("application/json", {}).get("schema") or {}
    assert differences(Reader(kind).union(), schema, kind) == []


def test_a_difference_is_noticed():
    """The comparison itself: a renamed field, a null nobody expects and a number that became text are all told."""
    api = {"type": "object", "properties": {
        "id": {"type": "string"}, "city": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "jobs": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}}}}}}
    site = Reader("{ id: number; city: string; name: string; note?: string; jobs: { title: string; pay: number }[] }").union()
    assert differences(site, api, "Job") == [
        "Job.id: the API can send string, the website expects number",
        "Job.city: the API can send null, the website expects string",
        "Job.name: the API doesn't send it",
        "Job.jobs[].pay: the API doesn't send it",
    ]
