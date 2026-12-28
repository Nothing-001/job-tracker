"""A made-up web on this computer for the form-filling tests: every site has a name of its own (careers.acme.test), and the
browser is told that all names lead here. So a test can go from a job blog to the company's site as you would. The helper is
started on it by the `helped` fixture (conftest.py)."""

import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest


class Web:
    """pages: "site/path" -> its HTML, or "-> address" to send you on. What's sent to a site is kept in `sent`: nothing ever
    should be."""

    def __init__(self, pages: dict[str, str]):
        self.pages, self.visited, self.sent = pages, [], []
        web = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                at = f"{(self.headers.get('Host') or '').split(':')[0]}{urlsplit(self.path).path}"
                web.visited.append(at)
                page = web.pages.get(at)
                if page and page.startswith("-> "):
                    self.send_response(302)
                    self.send_header("Location", page[3:])
                    self.end_headers()
                    return
                body = (page or "<h1>Page not found</h1>").encode()
                self.send_response(200 if page else 404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                web.sent.append(self.path)
                self.send_response(204)
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def args(self) -> list[str]:
        return ["--no-sandbox", f"--host-resolver-rules=MAP * 127.0.0.1:{self.server.server_address[1]}"]

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@contextmanager
def window(web: Web, browser_path: str) -> Iterator:
    """A browser window on the made-up web."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=browser_path, headless=True, args=web.args)
        try:
            yield browser.new_context()
        finally:
            browser.close()


# ------------------------------------------------------------------ what most of these tests start from
BROWSER = os.environ.get("JT_TEST_BROWSER")
in_a_browser = pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
ROLE, COMPANY = "Software Engineer (Freshers)", "Acme"
BLOG, ACME = "http://jobsforfreshers.test/acme-2027/", "http://careers.acme.test/job/ACME2016168/Software-Engineer"

COOKIES = """<div id="notice" style="position:fixed;inset:0;background:#0008;z-index:99"><div style="background:#fff;margin:200px">We use cookies.
  <button type="button" onclick="window.accepted = 1">Accept all</button>
  <button type="button" onclick="document.getElementById('notice').remove()">Reject all</button></div></div>"""
MAILING = """<form action="/subscribe" method="post" class="newsletter"><h3>Get jobs by email</h3><input id="mailing" type="email" placeholder="your@email.com">
  <button>Subscribe</button></form>"""
OTHERS = """<section><h2>Similar jobs</h2><div><h3>Data Analyst</h3><a class="pill" href="/jobs/data-analyst">Apply</a></div>
  <div><h3>HR Intern</h3><a class="pill" href="/jobs/hr-intern">Apply</a></div></section>"""
FORM = """<title>Apply | Acme</title><h1>Software Engineer (Freshers)</h1><form method="post" action="/send"><label>First name <input id="first"></label>
  <label>Last name <input id="last"></label><label>Email <input id="email" type="email"></label><label>Phone <input id="phone"></label>
  <label for="cv">Resume</label><input id="cv" type="file"><button>Submit application</button></form>""" + MAILING
JOB = "<title>Software Engineer (Freshers) | Acme</title><h1>Software Engineer (Freshers)</h1>" + COOKIES + """
  <nav><button aria-haspopup="true">Apply</button></nav><button type="button" onclick="window.open('/apply/2016168')">Apply now</button>""" + MAILING + OTHERS
LISTING = f"""<title>Acme Off Campus Drive 2027: Software Engineer</title><h1>Acme Off Campus Drive 2027: Software Engineer (Freshers)</h1>{MAILING}
  <dialog open><h3>Check your eligibility</h3><label>Click to upload your resume<input id="checker" type="file"></label><button type="button">Analyse my resume</button></dialog>
  <p>Use the button, or open the <a href="{ACME}">official Acme careers listing</a>.</p>{OTHERS}
  <form id="commentform" method="post" action="/comment"><h3>Leave a reply</h3><label>Name<input id="who"></label><label>Email<input id="mail"></label>
  <label>Comment<textarea id="said"></textarea></label><button>Post comment</button></form>"""
SITES = {"jobsforfreshers.test/acme-2027/": LISTING, "careers.acme.test/job/ACME2016168/Software-Engineer": JOB, "careers.acme.test/apply/2016168": FORM}


def settle_again(helper, ctx):
    """After you've done something: until the helper has gone on from there."""
    ctx.pages[-1].wait_for_timeout(700)
    helper.look_around(ctx)
    helper.settle(ctx, limit=20)


def filled_in(page):
    return page.evaluate("() => [first.value, last.value, email.value, phone.value, cv.files.length, document.getElementById('mailing').value]")


ALL_OF_IT = ["Asha", "Verma", "asha@example.com", "+91 90000 00000", 1, ""]
