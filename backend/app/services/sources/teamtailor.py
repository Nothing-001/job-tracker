"""Teamtailor career sites (<company>.teamtailor.com/jobs.rss): the public RSS feed, with locations."""

from .base import RawPosting, _join, _json, _text, _title, feed_date, parse_xml, xml_text
from .polite import client

_TT = "{https://teamtailor.com/locations}"


def fetch_teamtailor(slug: str, company: str | None = None) -> list[RawPosting]:
    what = f"Teamtailor site '{slug}'"
    with client() as c:
        r = c.get(f"https://{slug}.teamtailor.com/jobs.rss", headers={"Accept": "application/rss+xml, application/xml"})
    if r.status_code != 200:
        _json(r, what)  # raises the matching error: not found, rate-limited, refused...
    root = parse_xml(r.content, what)
    out = []
    for it in root.findall("./channel/item"):
        places = [
            _join([xml_text(loc, f"{_TT}city") or xml_text(loc, f"{_TT}name"), xml_text(loc, f"{_TT}country")])
            for loc in it.findall(f"{_TT}locations/{_TT}location")
        ]
        remote = xml_text(it, "remoteStatus").lower()
        if remote in ("fully", "remote"):
            places.append("Remote")
        out.append(
            RawPosting(
                source=f"teamtailor:{slug}",
                external_id=xml_text(it, "guid") or None,
                url=xml_text(it, "link") or None,
                title=xml_text(it, "title"),
                company=company or _title(slug),
                location=_join(places, "; ") or None,
                description=_text(xml_text(it, "description")),
                posted_at=feed_date(xml_text(it, "pubDate")),
            )
        )
    return out
