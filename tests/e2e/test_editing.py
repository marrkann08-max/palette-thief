"""The editing tools of the browser app: undo and redo, the before/after slider, progress and cancelling, download
sizes, saving and loading settings and palettes, honest contrast advice, and accessibility."""
import io
import json
from pathlib import Path

import numpy as np
import pytest
from conftest import DOCS, open_page, ready, swatch_hexes

pytestmark = pytest.mark.e2e

AXE = Path(__file__).resolve().parents[2] / "js" / "node_modules" / "axe-core" / "axe.min.js"
STATUS_DONE = "document.querySelector('#status').textContent.includes('px in')"


def wait_for_target(pg, width):
    """Wait until the picture to repaint is shown (at `width` pixels across) and repainted."""
    pg.wait_for_function(f"document.querySelector('#before').width === {width}", timeout=30000)
    wait_repainted(pg)


def wait_repainted(pg):
    pg.wait_for_function(f"!document.querySelector('#status').textContent.includes('Repainting') && {STATUS_DONE}", timeout=30000)


def gradient_jpeg(w, h):
    from PIL import Image
    y, x = np.mgrid[0:h, 0:w]
    rgb = np.stack([x / w, y / h, 0.5 + 0.5 * np.sin(x / 97.0 + y / 61.0)], -1)
    buf = io.BytesIO()
    Image.fromarray((rgb * 255).astype(np.uint8)).save(buf, "JPEG", quality=90)
    return buf.getvalue()


def set_range(pg, sel, value):
    pg.eval_on_selector(sel, f"""el => {{ el.value = '{value}';
        el.dispatchEvent(new Event('input', {{bubbles: true}})); el.dispatchEvent(new Event('change', {{bubbles: true}})); }}""")


# ---------- undo and redo ----------

def test_undo_and_redo_palette_edits_and_settings(page):
    assert page.is_disabled("#undo") and page.is_disabled("#redo")
    first = swatch_hexes(page)
    page.click("[data-lock='0']")
    assert page.is_enabled("#undo")
    page.fill("#k", "4")
    page.dispatch_event("#k", "input")
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 4")
    set_range(page, "#strength", 40)
    wait_repainted(page)

    page.click("#undo")   # strength
    assert page.input_value("#strength") == "100" and page.text_content("#strength-out") == "100%"
    assert "Strength 40%" in page.text_content("#history-note")
    page.keyboard.press("Control+z")   # 4 colours
    assert len(swatch_hexes(page)) == 6 and page.input_value("#k") == "6"
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "true"
    page.keyboard.press("Control+z")   # the lock
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "false"
    assert swatch_hexes(page) == first
    assert page.is_disabled("#undo")

    page.keyboard.press("Control+Shift+z")
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "true"
    page.keyboard.press("Meta+Shift+z")   # Cmd on a Mac
    assert len(swatch_hexes(page)) == 4
    page.click("#redo")
    assert page.input_value("#strength") == "40"
    assert page.is_disabled("#redo")
    wait_repainted(page)

    # A new edit after undoing drops what could be redone.
    page.click("#undo")
    page.click("#mode-posterise")
    assert page.is_disabled("#redo")
    page.keyboard.press("Control+z")
    assert page.get_attribute("#mode-transfer", "aria-pressed") == "true"


def test_undo_restores_a_colour_edit_and_a_contrast_fix(page):
    before = swatch_hexes(page)
    page.eval_on_selector("[data-edit='1']", """el => { el.value = '#00ff88';
        el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); }""")
    assert "#00ff88" in swatch_hexes(page)
    page.keyboard.press("Control+z")
    assert swatch_hexes(page) == before
    assert page.locator(".swatch.locked").count() == 0


def test_ctrl_z_in_a_number_field_is_left_to_the_field(page):
    page.select_option("#out-size", "custom")
    page.fill("#out-side", "900")
    page.click("[data-lock='0']")
    page.focus("#out-side")
    page.keyboard.press("Control+z")
    assert page.get_attribute("[data-lock='0']", "aria-pressed") == "true"


# ---------- before/after slider ----------

def test_compare_slider_works_with_keys_and_pointer(page):
    cut = page.locator("#cut")
    assert cut.get_attribute("role") == "slider"
    assert cut.get_attribute("aria-valuenow") == "50"
    assert cut.get_attribute("aria-valuemin") == "0" and cut.get_attribute("aria-valuemax") == "100"
    assert cut.get_attribute("aria-label")
    cut.focus()
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    assert cut.get_attribute("aria-valuenow") == "47"
    page.keyboard.press("Shift+ArrowRight")
    assert cut.get_attribute("aria-valuenow") == "57"
    page.keyboard.press("End")
    assert cut.get_attribute("aria-valuenow") == "100"
    page.keyboard.press("Home")
    assert cut.get_attribute("aria-valuenow") == "0"
    assert "0%" in cut.get_attribute("aria-valuetext")
    assert page.evaluate("getComputedStyle(document.querySelector('#compare')).getPropertyValue('--cut').trim()") == "0%"
    box = page.locator("#compare").bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.25, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] * 0.75, box["y"] + box["height"] / 2, steps=4)
    page.mouse.up()
    assert abs(int(cut.get_attribute("aria-valuenow")) - 75) <= 1


# ---------- progress, cancel and download sizes ----------

def test_full_size_download_shows_progress_and_can_be_cancelled(page):
    pytest.importorskip("PIL")
    page.set_input_files("#file-target", files=[{"name": "big.jpg", "mimeType": "image/jpeg", "buffer": gradient_jpeg(4800, 3200)}])
    wait_for_target(page, 1600)
    note = page.text_content("#size-note")
    assert "The preview is 1600 × 1067 px; the original is 4800 × 3200 px" in note
    assert "Original size (4800 × 3200)" in page.text_content("#out-size")
    page.select_option("#out-size", "original")
    assert "repainted from the original at 4800 × 3200 px" in page.text_content("#size-note")
    downloads = []
    page.on("download", downloads.append)
    page.click("#download-image")
    page.wait_for_selector("#progress:not([hidden])")
    page.wait_for_function("document.querySelector('#progress-text').textContent.startsWith('Repainting the download')")
    assert page.get_attribute("#progress-text", "aria-live") == "polite"
    page.click("#cancel")
    page.wait_for_function("document.querySelector('#status').textContent === 'Cancelled.'")
    assert page.is_hidden("#progress")
    assert page.is_visible("#retry")
    page.wait_for_timeout(500)
    assert downloads == []
    # The cancelled worker is replaced: the next download works.
    page.select_option("#out-size", "custom")
    page.fill("#out-side", "900")
    page.dispatch_event("#out-side", "input")
    assert "at 900 × 600 px" in page.text_content("#size-note")
    with page.expect_download(timeout=60000) as dl:
        page.click("#download-image")
    assert dl.value.suggested_filename == "repainted-900x600.png"
    from PIL import Image
    assert Image.open(dl.value.path()).size == (900, 600)


SLOW_WORKER = """
const handleNow = self.onmessage;
self.onmessage = (e) => {   // hold each repaint for 3 s, so it can be cancelled
  if (e.data && e.data.job && e.data.job.kind === "transfer" && self.__slow) { const t = Date.now(); while (Date.now() - t < 3000); }
  return handleNow(e);
};
"""


def test_preview_repaint_can_be_cancelled_and_retried(browser, site):
    errors = []
    context, pg = open_page(browser, site, errors)
    worker = (DOCS / "worker.js").read_text(encoding="utf-8")
    slow = {"on": True}
    context.route("**/worker.js", lambda route: route.fulfill(
        content_type="text/javascript", body=worker + SLOW_WORKER + ("self.__slow = true;" if slow["on"] else "")))
    pg.goto(site)
    ready(pg)   # the first workers are slow
    slow["on"] = False   # ones started from now on are quick
    set_range(pg, "#strength", 60)
    pg.wait_for_selector("#progress:not([hidden])", timeout=10000)
    assert "Repainting the preview" in pg.text_content("#progress-text")
    pg.click("#cancel")
    pg.wait_for_function("document.querySelector('#status').textContent === 'Cancelled.'")
    assert pg.is_hidden("#progress")
    pg.click("#retry")   # on a new, quick worker
    wait_repainted(pg)
    assert pg.input_value("#strength") == "60"
    context.close()
    assert not errors, errors


# ---------- settings and palette files ----------

def test_settings_export_and_import(page, tmp_path):
    page.click("[data-lock='2']")
    set_range(page, "#strength", 70)
    page.select_option("#match", "sinkhorn")
    wait_repainted(page)
    with page.expect_download() as dl:
        page.click("#save-settings")
    assert dl.value.suggested_filename == "sunset-settings.json"
    saved = json.loads(Path(dl.value.path()).read_text(encoding="utf-8"))
    assert saved["format"] == "palette-thief-settings" and saved["version"] == 1
    assert [c["hex"] for c in saved["palette"]] == swatch_hexes(page)
    assert [c["locked"] for c in saved["palette"]] == [False, False, True, False, False, False]
    assert saved["options"]["strength"] == 70 and saved["options"]["match"] == "sinkhorn"
    hexes = swatch_hexes(page)

    # Change things, then load the file back.
    page.click("#mode-posterise")
    page.fill("#k", "3")
    page.dispatch_event("#k", "input")
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 3")
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    page.set_input_files("#file-settings", str(path))
    page.wait_for_function("document.querySelector('#history-note').textContent.startsWith('Loaded settings')")
    assert swatch_hexes(page) == hexes
    assert page.get_attribute("[data-lock='2']", "aria-pressed") == "true"
    assert page.input_value("#strength") == "70" and page.input_value("#match") == "sinkhorn"
    assert page.get_attribute("#mode-transfer", "aria-pressed") == "true"
    wait_repainted(page)
    page.keyboard.press("Control+z")   # loading is a step that can be undone
    assert len(swatch_hexes(page)) == 3


@pytest.mark.parametrize("name, text", [
    ("brand.gpl", "GIMP Palette\nName: brand\nColumns: 0\n#\n 17  34  51\t#112233\n255 136   0\t#ff8800\n"),
    ("brand.txt", "#112233\n#ff8800\n"),
    ("brand.json", json.dumps({"name": "brand", "colours": [{"hex": "#112233", "rgb": [17, 34, 51], "share": 0.6},
                                                            {"hex": "#ff8800", "rgb": [255, 136, 0], "share": 0.4}]})),
])
def test_import_a_palette_file(page, tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    page.set_input_files("#file-settings", str(path))
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 2")
    assert swatch_hexes(page) == ["#112233", "#ff8800"]
    assert page.locator(".swatch.locked").count() == 2
    assert f"from {name}" in page.text_content("#k-note")
    wait_repainted(page)


def test_a_bad_file_is_refused_with_a_reason(page, tmp_path):
    before = swatch_hexes(page)
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"format": "palette-thief-settings", "version": 1, "palette": [{"rgb": [0.5, float("nan"), 0]}]})
                    .replace("NaN", "null"), encoding="utf-8")
    page.set_input_files("#file-settings", str(path))
    page.wait_for_function("document.querySelector('#history-note').textContent.startsWith(\"Couldn't load bad.json\")")
    assert "0 to 1" in page.text_content("#history-note")
    assert swatch_hexes(page) == before


# ---------- contrast advice ----------

def test_contrast_advice_is_honest_when_the_target_cant_be_reached(page, tmp_path):
    # On #777777 nothing reaches 7:1 (black gives 4.68:1), but AA (4.5:1) is reachable.
    path = tmp_path / "greys.txt"
    path.write_text("#7a7a7a\n#777777\n", encoding="utf-8")
    page.set_input_files("#file-settings", str(path))
    page.wait_for_function("document.querySelectorAll('#swatches .swatch').length === 2")
    page.click("#contrast button[data-fg='0'][data-bg='1']")
    fix = page.text_content("#fix")
    assert "No colour reaches 7:1 (AAA) on #777777; the most any can is 4.68:1." in fix
    assert "for AAA" not in fix
    aa = page.locator("#fix [data-fix]", has_text="for AA")
    assert aa.count() == 1
    label = aa.text_content()
    aa.click()
    new = label.split()[1]
    assert new in swatch_hexes(page)
    # The new colour, as its hex code, really reaches 4.5:1 on #777777.
    ratio = page.evaluate("""async (hex) => { const P = await import('./palette.js');
        const c = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255);
        return P.contrastRatio(c, [0x77 / 255, 0x77 / 255, 0x77 / 255]); }""", new)
    assert ratio >= 4.5


def test_contrast_table_grades_the_exported_hex_codes(page):
    cells = page.evaluate("""async () => { const P = await import('./palette.js');
        return [...document.querySelectorAll('#contrast td button[data-fg]')].map(b => {
          const fg = b.style.color, bg = b.style.backgroundColor;
          const rgb = (s) => s.match(/\\d+/g).slice(0, 3).map(v => v / 255);
          return [P.contrastRatio(rgb(fg), rgb(bg)), b.querySelector('small').textContent]; }); }""")
    for ratio, text in cells:
        shown = float(text.split()[0])
        assert shown <= ratio + 1e-9 and ratio - shown < 0.1   # rounded down, never up past a threshold
        grade = "AAA" if ratio >= 7 else "AA large" if 3 <= ratio < 4.5 else "AA" if ratio >= 4.5 else "✕"
        assert text.endswith(grade)


# ---------- accessibility ----------

def axe(pg):
    pg.add_script_tag(content=AXE.read_text(encoding="utf-8"))
    # The contrast table's cells and the advice's sample deliberately show each pair of palette colours, readable or
    # not: that is what they check. Everything else must pass, colour contrast included.
    result = pg.evaluate("""axe.run(document, {
        runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'],
        rules: { 'color-contrast': { enabled: false } } }).then(async all => {
          const contrast = await axe.run({ exclude: [['#contrast td button'], ['#fix .sample']] }, { runOnly: ['color-contrast'] });
          return { violations: [...all.violations, ...contrast.violations] }; })""")
    return [(v["id"], v["impact"], [n["target"] for n in v["nodes"]][:5]) for v in result["violations"]]


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "phone"])
def test_axe_finds_no_violations(browser, site, viewport):
    if not AXE.exists():
        pytest.skip("axe-core isn't installed: cd js && npm ci")
    errors = []
    phone = viewport["width"] < 500
    context, pg = open_page(browser, site, errors, viewport=viewport, is_mobile=phone, has_touch=phone)
    pg.goto(site)
    ready(pg)
    pg.click("#contrast td button[data-fg]")   # show the contrast advice too
    violations = axe(pg)
    assert violations == [], "\n".join(map(str, violations))
    context.close()


def focus_ring(pg):
    """Is the focused element (or the box that shows its focus) outlined?"""
    return pg.evaluate("""() => { const el = document.activeElement;
        const shown = el.matches('.pick input') ? el.closest('.pick') : el;
        const s = getComputedStyle(shown);
        return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2; }""")


@pytest.mark.parametrize("viewport", [{"width": 1280, "height": 900}, {"width": 390, "height": 844}], ids=["desktop", "phone"])
def test_everything_is_reachable_by_keyboard_with_a_visible_focus(browser, site, viewport, e2e_engine):
    errors = []
    context, pg = open_page(browser, site, errors, viewport=viewport)
    pg.goto(site)
    ready(pg)
    seen, missing_ring = [], []
    for _ in range(200):
        pg.keyboard.press("Tab")
        info = pg.evaluate("""() => { const el = document.activeElement;
            if (el === document.body || el === window.__first) return null;
            window.__first = window.__first || el;
            return (el.id || el.dataset.fmt || el.dataset.lock || el.dataset.edit || el.dataset.hex || el.dataset.scene
              || el.dataset.fg || el.dataset.harmony || el.textContent.trim().slice(0, 20) || el.tagName)
              + ':' + (el.getAttribute('role') || el.tagName); }""")
        if info is None:
            break
        # Inside a video, focus moves among its built-in controls, which draw their own focus ring.
        if not (info.endswith(":VIDEO") and info in seen) and not focus_ring(pg):
            missing_ring.append(info)
        seen.append(info)
    names = " ".join(seen)
    for want in ["save-settings:", "load-settings:", "drop-source:", "k:", "auto-k:", "vivid:", "tab-css:tab", "code:tabpanel", "copy:",
                 "drop-target:", "mode-transfer:", "strength:", "match:", "cut:slider", "out-size:", "download-image:",
                 "harmony-base:", ":video"]:
        assert want.lower() in names.lower(), f"{want} not reachable by Tab: {seen}"
    if e2e_engine != "webkit":   # WebKit, like Safari by default, leaves colour pickers out of the Tab order
        assert any(s.endswith(":INPUT") and s.split(":")[0].isdigit() for s in seen), "colour inputs"
    assert missing_ring == []
    # Tabs: one stop for the group; arrow keys move between them.
    pg.focus("#tab-css")
    pg.keyboard.press("ArrowRight")
    assert pg.evaluate("document.activeElement.id") == "tab-tailwind"
    assert pg.get_attribute("#tab-tailwind", "aria-selected") == "true"
    assert '"sunset"' in pg.text_content("#code")
    # A drop zone opens the file chooser from the keyboard.
    pg.evaluate("""() => { window.__opened = [];
        HTMLInputElement.prototype.click = function () { window.__opened.push(this.id); }; }""")
    pg.focus("#drop-target")
    pg.keyboard.press("Enter")
    pg.focus("#drop-source")
    pg.keyboard.press(" ")
    assert pg.evaluate("window.__opened") == ["file-target", "file-source"]
    context.close()
    assert not errors, errors


def test_sliders_and_controls_are_labelled(page):
    sliders = page.evaluate("""() => [...document.querySelectorAll('input[type=range], [role=slider]')]
        .filter(el => !el.closest('[hidden]'))
        .map(el => [el.id, (el.labels && el.labels[0] ? el.labels[0].textContent : '') || el.getAttribute('aria-label'),
                    el.getAttribute('role') === 'slider' ? el.getAttribute('aria-valuenow') : el.value])""")
    assert {s[0] for s in sliders} >= {"k", "vivid", "strength", "lightness", "cut"}
    assert all(name and value not in (None, "") for _, name, value in sliders)
    assert page.get_attribute("#progress-text", "role") == "status"


def test_an_original_size_download_is_held_to_the_same_cap_as_a_custom_one(page):
    # The original is wider than the most a download is repainted at (16,384 px across): choosing "Original size"
    # once repainted it at full size anyway. It is now shrunk to the cap, and the note says why.
    pytest.importorskip("PIL")
    page.set_input_files("#file-target", files=[{"name": "wide.jpg", "mimeType": "image/jpeg", "buffer": gradient_jpeg(18000, 200)}])
    wait_for_target(page, 1600)
    page.select_option("#out-size", "original")
    note = page.text_content("#size-note")
    assert "repainted from the original at 16384 × 182 px" in note
    assert "the most a browser tab can safely repaint" in note
    page.select_option("#out-size", "custom")
    page.fill("#out-side", "40000")
    page.dispatch_event("#out-side", "input")
    assert "at 16384 × 182 px" in page.text_content("#size-note")
