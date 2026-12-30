"""Every page runs under a strict Content Security Policy: no inline scripts, nothing loaded from other sites.

The policy is a <meta> tag (GitHub Pages can't send headers). These tests load each page and use the app, and
fail on any policy violation the browser reports.
"""
import re

import pytest
from conftest import DOCS

pytestmark = pytest.mark.e2e

PAGES = ["index.html", "benchmarks.html", "study/index.html"]


def _policy(page):
    html = (DOCS / page).read_text(encoding="utf-8")
    m = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)">', html)
    assert m, f"{page} has no Content-Security-Policy"
    return html, dict(part.strip().split(" ", 1) for part in m.group(1).split(";"))


@pytest.mark.parametrize("page", PAGES)
def test_policy_is_strict(page):
    html, policy = _policy(page)
    assert policy["default-src"] == "'self'"
    assert "'unsafe-inline'" not in policy["script-src"] and "'unsafe-eval'" not in policy["script-src"]
    assert policy["object-src"] == "'none'" and policy["base-uri"] == "'none'"
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html), "inline <script> would be blocked"
    assert not re.search(r"\son[a-z]+=\"", html), "inline event handlers would be blocked"


@pytest.mark.parametrize("page", PAGES)
def test_page_loads_without_violations(browser, site, page):
    # No evaluate or wait_for_function here: Playwright runs those with eval, which the policy blocks.
    # Chromium reports every blocked load or eval as a console error.
    p = browser.new_page(bypass_csp=False)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    p.goto(site + page)
    p.wait_for_load_state("networkidle")
    if page == "index.html":
        # The demo scenes are decoded, measured and repainted (WebAssembly) in workers on load.
        p.locator("#status", has_text="px in").wait_for(timeout=30000)
        p.wait_for_timeout(1500)
    assert errors == []
    p.close()
