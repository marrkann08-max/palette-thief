"""End-to-end tests of the browser demo (docs/), driven in Chromium by Playwright.

    pip install --group e2e && playwright install chromium
    pytest -m e2e
"""
import json
from pathlib import Path

import pytest
from conftest import SCENE, known_difference, open_page, ready, swatch_hexes

pytestmark = pytest.mark.e2e


def test_starts_with_a_palette_a_repaint_and_the_tools(page):
    assert len(swatch_hexes(page)) == 6
    assert page.locator("#contrast td button:not([disabled])").count() == 6 * 5
    assert page.locator("#harmony .line").count() == 5
    assert "--sunset-1" in page.text_content("#code")


def test_auto_palette_size(page):
    page.check("#auto-k")
    page.wait_for_function("document.querySelector('#k-note').textContent.startsWith('Auto:')")
    n = len(swatch_hexes(page))
    assert 2 <= n <= 12
    assert page.input_value("#k") == str(n)


def test_edited_colour_is_locked_and_survives_a_new_palette(page):
    page.eval_on_selector("[data-edit='1']", """el => { el.value = '#00ff88';
        el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }""")
    assert "#00ff88" in swatch_hexes(page)
    assert page.locator(".swatch.locked").count() == 1
    page.fill("#k", "4")
    page.dispatch_event("#k", "input")
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 4")
    assert "#00ff88" in swatch_hexes(page)
    page.click("#unlock-all")
    page.wait_for_function("!document.querySelector('#swatches .swatch.locked')")


def test_lock_button_toggles(page):
    page.click("[data-lock='0']")
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "true"
    page.click("[data-lock='0']")
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "false"


def test_design_tokens_and_ase_exports(page):
    page.click("[data-fmt='tokens']")
    tokens = json.loads(page.text_content("#code"))
    group = tokens["sunset"]
    assert group["$type"] == "color" and group["1"]["$value"]["hex"].startswith("#")
    page.click("[data-fmt='ase']")
    assert page.is_disabled("#copy")
    with page.expect_download() as dl:
        page.click("#download-code")
    data = Path(dl.value.path()).read_bytes()
    assert dl.value.suggested_filename == "sunset.ase" and data[:4] == b"ASEF"


def test_contrast_fix_replaces_the_colour_with_a_readable_one(page):
    # Find a failing pair and fix it.
    cell = page.locator("#contrast td button:has-text('✕')").first
    cell.click()
    fix = page.locator("#fix [data-fix]").first
    fix.wait_for()
    label = fix.text_content()
    fix.click()
    new_hex = label.split()[1]
    assert new_hex in swatch_hexes(page)


def test_harmony_becomes_the_palette(page):
    page.click("[data-harmony='triadic']")
    assert len(swatch_hexes(page)) == 3
    assert page.locator(".swatch.locked").count() == 3
    page.wait_for_function("document.querySelector('#status').textContent.includes('px in')")


def test_recolour_only_a_picked_colour(page):
    page.select_option("#region", "pick")
    assert page.is_visible("#tolerance-row")
    compare = page.locator("#compare")
    compare.scroll_into_view_if_needed()
    box = compare.bounding_box()
    compare.click(position={"x": box["width"] * 0.2, "y": box["height"] * 0.15})   # the forest's sky
    page.wait_for_function("document.querySelector('#pick-note').textContent.includes('Recolouring parts near')")
    page.wait_for_function("document.querySelector('#status').textContent.includes('px in')")
    changed = page.evaluate("""() => {
        const a = document.querySelector('#before'), b = document.querySelector('#after');
        const da = a.getContext('2d').getImageData(0, 0, a.width, a.height).data;
        const db = b.getContext('2d').getImageData(0, 0, b.width, b.height).data;
        let n = 0;
        for (let i = 0; i < da.length; i += 4) {
          const d = Math.abs(da[i] - db[i]) + Math.abs(da[i + 1] - db[i + 1]) + Math.abs(da[i + 2] - db[i + 2]);
          if (d > 12) n++;
        }
        return n / (da.length / 4); }""")
    assert 0.05 < changed < 0.9


def test_upload_and_download_at_preview_and_original_size(page):
    page.set_input_files("#file-target", str(SCENE))
    page.wait_for_function("document.querySelector('#status').textContent.includes('px in')")
    assert "the original's full size" in page.text_content("#size-note")   # 480 x 320 fits in the preview
    with page.expect_download() as dl:
        page.click("#download-image")
    assert dl.value.suggested_filename == "repainted-480x320.png"
    page.select_option("#out-size", "original")
    with page.expect_download() as dl:
        page.click("#download-image")
    assert dl.value.suggested_filename == "repainted-480x320.png"
    assert Path(dl.value.path()).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    page.wait_for_function("document.querySelector('#status').textContent.startsWith('Saved 480')")
    # The picture stays on offer as a link to tap, in case the browser refused the automatic download.
    assert page.is_visible("#save-link")
    assert page.get_attribute("#save-link", "download") == "repainted-480x320.png"
    with page.expect_download() as dl:
        page.click("#save-link")
    assert Path(dl.value.path()).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


@pytest.mark.parametrize("size", ["preview", "original"])
def test_a_phone_can_save_the_picture(browser, site, size):
    """On a phone the automatic download can be refused (it comes seconds after the tap, once the repaint is done),
    so the saved picture is also a link to tap; the file must outlive Safari's "download?" question too."""
    errors = []
    context, pg = open_page(browser, site, errors, viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    pg.goto(site)
    ready(pg)
    pg.select_option("#out-size", size)
    with pg.expect_download():
        pg.tap("#download-image")
    pg.wait_for_selector("#save-link:not([hidden])")
    pg.wait_for_timeout(1500)   # longer than the old 1 s before the file was thrown away
    with pg.expect_download() as dl:
        pg.tap("#save-link")
    assert dl.value.suggested_filename.startswith("repainted-") and dl.value.suggested_filename.endswith(".png")
    assert Path(dl.value.path()).read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    target = pg.evaluate("[...document.querySelectorAll('#save-link, #download-image')].map(e => e.getBoundingClientRect())"
                         ".every(r => r.width >= 24 && r.height >= 24)")
    assert target, "the save link must be a big enough touch target"
    context.close()
    assert not errors, errors



INSTAGRAM = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
             "Mobile/15E148 Instagram 360.0.0.0 (iPhone15,2; iOS 18_1; en_US; en; scale=3.00; 1179x2556)")


def test_in_an_apps_built_in_browser_the_picture_is_offered_to_press_and_hold(browser, site):
    """Instagram's (and other apps') built-in browsers download nothing, and a download link can open the picture in
    place of the page. There the page says so, starts no download, and shows the picture to press and hold."""
    errors = []
    context, pg = open_page(browser, site, errors, user_agent=INSTAGRAM, viewport={"width": 390, "height": 844})
    downloads = []
    pg.on("download", downloads.append)
    pg.goto(site)
    ready(pg)
    assert pg.is_visible("#in-app") and "Instagram's built-in browser" in pg.text_content("#in-app")
    pg.click("#download-image")
    pg.wait_for_selector("#hold-to-save:not([hidden])")
    assert pg.is_hidden("#save-link")
    loaded = pg.evaluate("(() => { const i = document.querySelector('#hold-image'); return i.decode().then(() => i.naturalWidth); })()")
    assert loaded > 0
    assert downloads == []
    context.close()
    assert not errors, errors


def test_an_ordinary_browser_gets_no_in_app_notice(page):
    assert page.is_hidden("#in-app")
    page.click("#download-image")
    page.wait_for_selector("#save-link:not([hidden])")
    assert page.is_hidden("#hold-to-save")


def test_posterise_mode(page):
    page.click("#mode-posterise")
    assert page.is_hidden("#transfer-options")
    page.wait_for_function("document.querySelector('#status').textContent.includes('px in')")


def test_works_offline_after_the_first_visit(browser, site, request):
    known_difference(request, ["webkit"], "Playwright's WebKit on Linux doesn't bring a page controlled by its service worker back "
                     "after a reload", platforms=["linux"])
    context = browser.new_context()
    pg = context.new_page()
    pg.goto(site)
    ready(pg)
    pg.wait_for_function("navigator.serviceWorker.controller !== null || document.querySelector('#offline').textContent !== ''")
    pg.evaluate("navigator.serviceWorker.ready")
    pg.reload()   # the service worker now controls the page
    ready(pg)
    context.set_offline(True)
    pg.reload()
    ready(pg)
    assert len(swatch_hexes(pg)) == 6
    context.close()


@pytest.mark.parametrize("width, height", [(390, 844), (768, 1024)])
def test_phone_and_tablet_layouts_fit_and_are_usable(browser, site, width, height):
    context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=True, has_touch=True)
    pg = context.new_page()
    pg.goto(site)
    ready(pg)
    overflow = pg.evaluate("document.documentElement.scrollWidth - window.innerWidth")
    assert overflow <= 0, f"page is {overflow}px wider than the screen"
    # Touch targets: the swatch controls and main buttons are at least 24 px (WCAG 2.2 target size, AA).
    small = pg.evaluate("""() => [...document.querySelectorAll('.lock, .pick, #copy, #download-image, [data-fmt]')]
        .map(e => e.getBoundingClientRect()).filter(r => r.width < 24 || r.height < 24).length""")
    assert small == 0
    pg.tap("[data-lock='0']")
    assert pg.get_attribute("[data-lock='0']", "aria-pressed") == "true"
    context.close()


def test_every_control_has_an_accessible_name(page):
    unnamed = page.evaluate("""() => [...document.querySelectorAll('button, input, select')].filter(el => {
        if (el.type === 'file' || el.closest('[hidden]')) return false;
        const label = el.labels && el.labels.length ? el.labels[0].textContent.trim() : '';
        return !(el.getAttribute('aria-label') || label || el.textContent.trim() || el.title);
      }).map(el => el.outerHTML.slice(0, 80))""")
    assert unnamed == []
    assert page.locator("html[lang=en]").count() == 1
