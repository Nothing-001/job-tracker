"""Teamtailor career sites (<company>.teamtailor.com/jobs.rss): the public RSS feed, with locations."""

from functools import partial

from .base import RawPosting, _join, _text, _title, feed_date, xml_text
from .polite import get_xml

_TT = "{https://teamtailor.com/locations}"


def fetch_teamtailor(slug: str, company: str | None = None) -> list[RawPosting]:
    out = []
    for it in get_xml(f"https://{slug}.teamtailor.com/jobs.rss", f"Teamtailor site '{slug}'").findall("./channel/item"):
        places = [
            _join([xml_text(loc, f"{_TT}city") or xml_text(loc, f"{_TT}name"), xml_text(loc, f"{_TT}country")])
            for loc in it.findall(f"{_TT}locations/{_TT}location")
        ]
        if xml_text(it, "remoteStatus").lower() in ("fully", "remote"):
            places.append("Remote")
        out.append(
            RawPosting(
                source=f"teamtailor:{slug}",
                external_id=xml_text(it, "guid") or None,
                url=xml_text(it, "link") or None,
                title=xml_text(it, "title"),
                company=company or _title(slug),
                location=_join(places, "; ") or None,
                description=partial(_text, xml_text(it, "description")),
                posted_at=feed_date(xml_text(it, "pubDate")),
            )
        )
    return out
