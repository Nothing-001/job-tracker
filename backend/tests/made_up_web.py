"""A made-up web on this computer for the form-filling tests: every site has a name of its own (careers.acme.test), and the
browser is told that all names lead here. So a test can go from a job blog to the company's site as you would."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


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
