"""Personio career sites (<company>.jobs.personio.de/xml): the public XML feed of open positions.

Some companies' sites ask robots to stay away; the polite client then skips them like any other site."""

from ...textutil import parse_iso
from .base import RawPosting, _join, _json, _text, _title, parse_xml, xml_text
from .polite import client


def fetch_personio(slug: str, company: str | None = None) -> list[RawPosting]:
    base = f"https://{slug}.jobs.personio.de"
    what = f"Personio site '{slug}'"
    with client() as c:
        r = c.get(f"{base}/xml", headers={"Accept": "application/xml, text/xml"})
    if r.status_code != 200:
        _json(r, what)  # raises the matching error: not found, rate-limited, refused...
    root = parse_xml(r.content, what)
    out = []
    for pos in root.findall("position"):
        pid = xml_text(pos, "id")
        offices = [xml_text(pos, "office"), *((o.text or "").strip() for o in pos.findall("additionalOffices/office"))]
        sections = [
            _join([xml_text(d, "name"), _text(xml_text(d, "value"))], "\n")
            for d in pos.findall("jobDescriptions/jobDescription")
        ]
        out.append(
            RawPosting(
                source=f"personio:{slug}",
                external_id=pid or None,
                url=f"{base}/job/{pid}" if pid else None,
                title=xml_text(pos, "name"),
                company=company or xml_text(pos, "subcompany") or _title(slug),
                location=_join(offices, "; ") or None,
                description="\n\n".join(s for s in sections if s) or None,
                posted_at=parse_iso(xml_text(pos, "createdAt")),
            )
        )
    return out
