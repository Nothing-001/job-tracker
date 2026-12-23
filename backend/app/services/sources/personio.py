"""Personio career sites (<company>.jobs.personio.de/xml): the public XML feed of open positions.

Some companies' sites ask robots to stay away; the polite client then skips them like any other site."""

import xml.etree.ElementTree as ET
from functools import partial

from ...textutil import parse_iso
from .base import RawPosting, _join, _text, _title, xml_text
from .polite import get_xml


def fetch_personio(slug: str, company: str | None = None) -> list[RawPosting]:
    base = f"https://{slug}.jobs.personio.de"
    out = []
    for pos in get_xml(f"{base}/xml", f"Personio site '{slug}'").findall("position"):
        pid = xml_text(pos, "id")
        offices = [xml_text(pos, "office"), *(o.text for o in pos.findall("additionalOffices/office"))]
        out.append(
            RawPosting(
                source=f"personio:{slug}",
                external_id=pid or None,
                url=f"{base}/job/{pid}" if pid else None,
                title=xml_text(pos, "name"),
                company=company or xml_text(pos, "subcompany") or _title(slug),
                location=_join(offices, "; ") or None,
                description=partial(_about, pos),
                posted_at=parse_iso(xml_text(pos, "createdAt")),
            )
        )
    return out


def _about(pos: ET.Element) -> str:
    sections = [_join([xml_text(d, "name"), _text(xml_text(d, "value"))], "\n") for d in pos.findall("jobDescriptions/jobDescription")]
    return "\n\n".join(s for s in sections if s)
