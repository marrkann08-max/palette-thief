"""Shared fixtures for the browser tests: a local server for docs/ and a browser from Playwright.

The engine is Chromium unless chosen otherwise (Firefox has no ``is_mobile``: the phone layout is still checked
at the phone's size, with touch)::

    E2E_BROWSER=webkit pytest -m e2e
    pytest -m e2e tests/e2e --e2e-browser firefox

PALETTE_THIEF_DOCS points the tests at another copy of the site (e.g. an older version, to reproduce a bug).
"""
import functools
import http.server
import io
import os
import re
import threading
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")

DOCS = Path(os.environ.get("PALETTE_THIEF_DOCS") or Path(__file__).resolve().parents[2] / "docs")
SCENE = DOCS / "scenes" / "neon.jpg"


NO_CSP = "X-Test-Without-CSP"   # pages asked for with this header come without their CSP <meta> (see _Browser)
CSP_META = re.compile(rb'<meta http-equiv="Content-Security-Policy"[^>]*>\n?')


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_head(self):
        if not self.headers.get(NO_CSP):
            return super().send_head()
        path = Path(self.translate_path(self.path))
        if path.is_dir():
            path = path / "index.html"
        if path.suffix != ".html" or not path.is_file():
            return super().send_head()
        body = CSP_META.sub(b"", path.read_bytes())
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        return io.BytesIO(body)


def serve(directory):
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(directory)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_address[1]}/"


@pytest.fixture(scope="module")
def site():
    server, url = serve(DOCS)
    yield url
    server.shutdown()


ENGINES = ("chromium", "firefox", "webkit")


def pytest_addoption(parser):
    parser.addoption("--e2e-browser", choices=ENGINES, default=os.environ.get("E2E_BROWSER", "chromium"),
                     help="browser engine for the end-to-end tests (default: $E2E_BROWSER or chromium)")


def _engine(config) -> str:
    engine = config.getoption("--e2e-browser", default=None) or os.environ.get("E2E_BROWSER", "chromium")
    if engine not in ENGINES:
        raise pytest.UsageError(f"E2E_BROWSER must be one of {', '.join(ENGINES)}, not {engine!r}")
    return engine


def pytest_report_header(config):
    return f"e2e browser: {_engine(config)}"


@pytest.fixture(scope="session")
def e2e_engine(pytestconfig) -> str:
    """The engine the end-to-end tests run in."""
    return _engine(pytestconfig)


def _without_csp(kwargs):
    """Context options that switch the pages' policy off (bypass_csp; WebKit ignores it for a <meta> policy, so
    the test server also leaves the <meta> out when asked by header), unless bypass_csp=False is passed."""
    if kwargs.get("bypass_csp") is False:
        return kwargs
    headers = {**kwargs.get("extra_http_headers", {}), NO_CSP: "1"}
    return {**kwargs, "bypass_csp": True, "extra_http_headers": headers}


class _Browser:
    """The browser, with pages that skip the pages' Content Security Policy unless a test asks for it.

    Playwright runs string expressions (evaluate, wait_for_function) with eval, which the policy rightly blocks;
    tests/e2e/test_csp.py checks the policy itself with bypass_csp=False and no string expressions.
    """

    def __init__(self, browser, engine="chromium"):
        self._b, self._engine = browser, engine

    def new_context(self, **kwargs):
        if self._engine == "firefox":   # Firefox doesn't emulate mobile viewports; keep the size and touch
            kwargs.pop("is_mobile", None)
        return self._b.new_context(**_without_csp(kwargs))

    def new_page(self, **kwargs):
        return self._b.new_page(**_without_csp(kwargs))

    def __getattr__(self, name):
        return getattr(self._b, name)


@pytest.fixture(scope="module")
def browser(e2e_engine):
    with playwright.sync_playwright() as p:
        b = getattr(p, e2e_engine).launch()
        yield _Browser(b, e2e_engine)
        b.close()


def open_page(browser, url, errors, allow=(), **context_args):
    context = browser.new_context(**{"viewport": {"width": 1280, "height": 900}, "accept_downloads": True, **context_args})
    pg = context.new_page()
    pg.on("pageerror", lambda e: errors.append(str(e)) if not any(a in str(e) for a in allow) else None)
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


def known_difference(request, engines, reason, platforms=None):
    """Mark the running test as an expected failure (not strict) in the given engines, and optionally only on the
    given platforms (sys.platform prefixes): engine differences show in the report instead of being hidden."""
    import sys

    engine = request.getfixturevalue("e2e_engine")
    if engine in engines and (platforms is None or sys.platform.startswith(tuple(platforms))):
        request.applymarker(pytest.mark.xfail(strict=False, reason=f"{engine}: {reason}"))
