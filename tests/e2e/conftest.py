"""Shared fixtures for the browser tests: a local server for docs/ and a Chromium from Playwright.

PALETTE_THIEF_DOCS points the tests at another copy of the site (e.g. an older version, to reproduce a bug).
"""
import functools
import http.server
import os
import threading
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

DOCS = Path(os.environ.get("PALETTE_THIEF_DOCS") or Path(__file__).resolve().parents[2] / "docs")
SCENE = DOCS / "scenes" / "neon.jpg"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def serve(directory):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(directory)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


@pytest.fixture(scope="module")
def site():
    server, url = serve(DOCS)
    yield url
    server.shutdown()


class _Browser:
    """The browser, with pages that skip the pages' Content Security Policy unless a test asks for it.

    Playwright runs string expressions (evaluate, wait_for_function) with eval, which the policy rightly blocks;
    tests/e2e/test_csp.py checks the policy itself with bypass_csp=False and no string expressions.
    """

    def __init__(self, browser):
        self._b = browser

    def new_context(self, **kwargs):
        return self._b.new_context(**{"bypass_csp": True, **kwargs})

    def new_page(self, **kwargs):
        return self._b.new_page(**{"bypass_csp": True, **kwargs})

    def __getattr__(self, name):
        return getattr(self._b, name)


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        b = p.chromium.launch()
        yield _Browser(b)
        b.close()


def open_page(browser, url, errors, allow=(), **context_args):
    context = browser.new_context(**{"viewport": {"width": 1280, "height": 900}, "accept_downloads": True, **context_args})
    pg = context.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("console", lambda m: errors.append(m.text) if m.type == "error" and not any(a in m.text for a in allow) else None)
    return context, pg


@pytest.fixture
def page(browser, site):
    errors = []
    context, pg = open_page(browser, site, errors)
    pg.goto(site)
    ready(pg)
    yield pg
    context.close()
    assert not errors, errors


def ready(pg):
    """Wait until the starting pictures are repainted."""
    pg.wait_for_selector("#compare.ready", timeout=30000)
    pg.wait_for_function("document.querySelector('#status').textContent.includes('px in')", timeout=30000)


def swatch_hexes(pg):
    return pg.eval_on_selector_all("#swatches .hexbtn", "els => els.map(e => e.dataset.hex)")
