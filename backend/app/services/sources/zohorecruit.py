"""Zoho Recruit careers sites (careers.zohocorp.com, <name>.zohorecruit.in...): the RSS feed each site publishes.

The feed is Zoho's own way of handing a company's openings to job boards and search engines ("post jobs to job search
engines, job boards and the web"), and the sites' robots.txt allows /jobs/. It lists every open job with its title,
link, category, location and description."""

import html as _html
import re
from datetime import datetime
from email.utils import parsedate_to_datetime

from .base import RawPosting, _json, _text, _title, parse_xml, xml_text
from .polite import client

_HOST = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
_PAGE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
ZOHO_RECRUIT_SUFFIXES = (".zohorecruit.com", ".zohorecruit.in", ".zohorecruit.eu", ".zohorecruit.com.au")
ZOHO_OWN_SITES = {"careers.zohocorp.com": "Zoho"}


def zoho_site(key: str) -> tuple[str, str]:
    """Accepts 'careers.zohocorp.com', 'host/PageName' or a careers link; returns (host, page name)."""
    s = re.sub(r"^https?://", "", key.strip()).split("?")[0].split("#")[0].strip("/")
    host, _, rest = s.partition("/")
    host = host.lower()
    segs = [p for p in rest.split("/") if p]
    page = segs[1] if len(segs) >= 2 and segs[0].lower() == "jobs" else (segs[0] if segs else "Careers")
    if not _HOST.match(host) or not (host in ZOHO_OWN_SITES or host.endswith(ZOHO_RECRUIT_SUFFIXES)):
        raise ValueError(f"'{key}' isn't a Zoho Recruit careers site (like careers.zohocorp.com).")
    if not _PAGE.match(page):
        raise ValueError(f"'{key}' isn't a Zoho Recruit careers page name.")
    return host, page


def fetch_zohorecruit(key: str, company: str | None = None) -> list[RawPosting]:
    host, page = zoho_site(key)
    name = company or ZOHO_OWN_SITES.get(host) or _title(host.split(".")[0])
    what = f"{name} careers (Zoho Recruit)"
    with client() as c:
        r = c.get(f"https://{host}/jobs/{page}/rss", headers={"Accept": "application/rss+xml, application/xml, text/xml"})
    if r.status_code != 200:
        _json(r, what)  # raises the matching error: not found, rate-limited, refused...
    root = parse_xml(r.content, what)
    out = []
    for item in root.iter("item"):
        link = xml_text(item, "link")
        title = _html.unescape(xml_text(item, "title")).strip()
        if not link or not title:
            continue
        body = xml_text(item, "description")
        place = re.search(r"Location:\s*(.*?)\s*<br", body, re.S)
        category = re.search(r"Category:\s*(.*?)\s*<br", body, re.S)
        # Zoho writes the region twice ("Tamil Nadu Tamil Nadu India"): keep each word once, in order.
        location = " ".join(dict.fromkeys((_text(place.group(1)) if place else "").split())) or None
        detail = body.split('id="spandesc"', 1)[-1]
        posted: datetime | None = None
        try:
            posted = parsedate_to_datetime(xml_text(item, "pubDate")).replace(tzinfo=None)
        except (TypeError, ValueError):
            posted = None
        jid = re.search(r"/jobs/[^/]+/(\d+)", link)
        out.append(RawPosting(
            source=f"zohorecruit:{host}" + ("" if page == "Careers" else f"/{page}"),
            external_id=jid.group(1) if jid else None,
            url=link.split("?")[0], title=title, company=name, location=location,
            description="\n\n".join(x for x in (_text(category.group(1)) if category else "", _text(detail)) if x) or None,
            posted_at=posted,
        ))
    return out
