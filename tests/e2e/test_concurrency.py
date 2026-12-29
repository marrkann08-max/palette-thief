"""Concurrency in the browser app: requests that overlap, finish out of order, or are abandoned.

The app decodes and repaints in a worker, so a slow job (a big picture) can finish after a fast one started
later. Whatever the order of completion, what is shown must belong to the newest request, and leaving or
reloading the page mid-job must not break anything.

    pytest -m e2e tests/e2e/test_concurrency.py [--e2e-browser firefox|webkit]
"""
from __future__ import annotations

import functools
import http.server
import threading
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

playwright = pytest.importorskip("playwright.sync_api")
pytestmark = pytest.mark.e2e

DOCS = Path(__file__).resolve().parents[2] / "docs"
# Fails in Chromium and WebKit (the worker decodes uploads concurrently, so a big picture's result lands after a
# small one sent later); Firefox happens to finish them in order. Not strict: passes once the app drops stale results.
NEEDS_APP = pytest.mark.xfail(strict=False, reason="needs feat/app: an older result arriving late overwrites a newer one")


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def site():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(DOCS)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


@pytest.fixture(scope="module")
def browser(e2e_engine):
    with playwright.sync_playwright() as p:
        b = getattr(p, e2e_engine).launch()
        yield b
        b.close()


@pytest.fixture
def page(browser, site):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(site)
    ready(pg)
    pg.errors = errors
    yield pg
    context.close()
    assert not errors, errors


def ready(pg):
    pg.wait_for_selector("#compare.ready", timeout=60000)
    settled(pg)


def settled(pg, timeout=60000):
    pg.wait_for_function("document.querySelector('#status').textContent.includes('px in')", timeout=timeout)


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """A big picture (slow to decode and repaint) and small ones (fast), each easy to tell apart."""
    folder = tmp_path_factory.mktemp("pictures")
    rng = np.random.default_rng(0)
    big = (rng.random((2400, 3200, 3)) * 255).astype(np.uint8)
    Image.fromarray(big).save(folder / "big.png", compress_level=1)
    Image.fromarray(np.full((30, 40, 3), (255, 0, 0), np.uint8)).save(folder / "red.png")
    Image.fromarray(np.full((24, 36, 3), (0, 0, 255), np.uint8)).save(folder / "blue.png")
    return folder


def canvas_size(pg, selector):
    return pg.eval_on_selector(selector, "c => [c.width, c.height]")


def swatch_hexes(pg):
    return pg.eval_on_selector_all("#swatches .hexbtn", "els => els.map(e => e.dataset.hex)")


def quiet_for(pg, ms=2500):
    """Let any job still running finish (an older one may land after the newer one)."""
    pg.wait_for_timeout(ms)


@NEEDS_APP
def test_a_slow_older_target_does_not_replace_a_newer_one(page, files):
    page.set_input_files("#file-target", str(files / "big.png"))
    page.set_input_files("#file-target", str(files / "red.png"))
    settled(page)
    quiet_for(page, 4000)
    settled(page)
    assert canvas_size(page, "#before") == [40, 30]
    assert canvas_size(page, "#after") == [40, 30]


@NEEDS_APP
def test_a_slow_older_source_does_not_replace_a_newer_palette(page, files):
    page.set_input_files("#file-source", str(files / "big.png"))
    page.set_input_files("#file-source", str(files / "red.png"))
    settled(page)
    quiet_for(page, 4000)
    settled(page)
    assert swatch_hexes(page) == ["#ff0000"]


def test_rapid_palette_sizes_end_with_the_last_one(page):
    for k in ("3", "9", "2", "7", "4"):
        page.fill("#k", k)
        page.dispatch_event("#k", "input")
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 4", timeout=30000)
    settled(page)
    quiet_for(page)
    assert len(swatch_hexes(page)) == 4
    assert page.input_value("#k") == "4"


def test_rapid_strength_changes_end_with_the_last_one(page):
    """Ending at strength 0, the repaint shown must be the untouched picture, whatever finished last."""
    for value in ("100", "40", "90", "0"):
        page.fill("#strength", value)
        page.dispatch_event("#strength", "input")
    settled(page)
    quiet_for(page)
    settled(page)
    diff = page.evaluate("""() => {
        const a = document.querySelector('#before'), b = document.querySelector('#after');
        const da = a.getContext('2d').getImageData(0, 0, a.width, a.height).data;
        const db = b.getContext('2d').getImageData(0, 0, b.width, b.height).data;
        let worst = 0;
        for (let i = 0; i < da.length; i += 4) for (let c = 0; c < 3; c++) worst = Math.max(worst, Math.abs(da[i + c] - db[i + c]));
        return worst; }""")
    assert diff <= 2


def test_switching_modes_back_and_forth_ends_in_the_last_mode(page):
    for _ in range(3):
        page.click("#mode-posterise")
        page.click("#mode-transfer")
    settled(page)
    quiet_for(page)
    assert page.is_visible("#transfer-options")
    assert "px in" in page.text_content("#status")


def test_a_new_target_during_a_large_download_keeps_the_new_target(page, files):
    page.set_input_files("#file-target", str(files / "big.png"))
    settled(page, 90000)
    page.click("#download-large")
    page.set_input_files("#file-target", str(files / "blue.png"))
    quiet_for(page, 6000)
    assert canvas_size(page, "#before") == [36, 24]
    assert canvas_size(page, "#after") == [36, 24]
    assert "px in" in page.text_content("#status")


def test_reloading_in_the_middle_of_a_job_leaves_a_working_page(browser, site, files):
    context = browser.new_context()
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(site)
    ready(pg)
    pg.set_input_files("#file-target", str(files / "big.png"))
    pg.reload()
    ready(pg)
    pg.set_input_files("#file-target", str(files / "red.png"))
    settled(pg)
    assert canvas_size(pg, "#before") == [40, 30]
    context.close()
    assert not errors, errors


def test_leaving_and_closing_in_the_middle_of_a_job(browser, site, files):
    context = browser.new_context()
    pg = context.new_page()
    pg.goto(site)
    ready(pg)
    pg.set_input_files("#file-source", str(files / "big.png"))
    pg.goto("about:blank")       # navigate away while the worker is busy
    pg.go_back()
    ready(pg)
    pg.set_input_files("#file-target", str(files / "big.png"))
    pg.close()                   # and close a page mid-job
    other = context.new_page()
    other.goto(site)
    ready(other)
    assert len(swatch_hexes(other)) == 6
    context.close()
