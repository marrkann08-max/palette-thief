"""The Figma plugin's interface (figma/ui.html), driven in a browser with the plugin's main code played by the test.

In Figma the interface runs in an iframe and talks to code.js with postMessage; here the page is opened on its own,
so it is its own parent: what it sends to code.js arrives back at its own window, where the test records it and
answers the way code.js would. figma/test/plugin.test.mjs tests code.js against a stand-in for the Figma API.
"""
import io
from pathlib import Path

import numpy as np
import pytest
from conftest import open_page, serve
from PIL import Image

pytestmark = pytest.mark.e2e

FIGMA = Path(__file__).resolve().parents[2] / "figma"
RECORD = """
window.__sent = [];
addEventListener("message", (e) => {
  const m = e.data && e.data.pluginMessage;
  if (m && !["source", "targets", "target", "selection", "error"].includes(m.type)) window.__sent.push(m);
});
"""


def png(img: np.ndarray) -> list[int]:
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "PNG")
    return list(buf.getvalue())


def photo(h=48, w=64, alpha=False):
    y, x = np.mgrid[0:h, 0:w]
    rgb = np.stack([x / w, 0.3 + 0.4 * (y / h), 1 - x / w], -1)
    img = (rgb * 255).round().astype(np.uint8)
    if alpha:
        a = np.where(x < w // 2, 255, 90).astype(np.uint8)
        img = np.dstack([img, a])
    return img


def warm(h=40, w=40):
    y, x = np.mgrid[0:h, 0:w]
    return np.stack([np.full((h, w), 230), 80 + 100 * (x / w), 40 + 0 * y], -1).astype(np.uint8)


@pytest.fixture
def plugin(browser):
    server, url = serve(FIGMA)
    errors = []
    context, pg = open_page(browser, url, errors)
    pg.add_init_script(RECORD)
    pg.goto(url + "ui.html")
    yield pg
    context.close()
    server.shutdown()
    assert not errors, errors


def send(pg, message: dict):
    pg.evaluate("m => { if (m.bytes) m.bytes = new Uint8Array(m.bytes); postMessage({ pluginMessage: m }, '*'); }", message)


def sent(pg, kind: str, count: int = 1, timeout: int = 30000) -> list[dict]:
    pg.wait_for_function(f"window.__sent.filter(m => m.type === {kind!r}).length >= {count}", timeout=timeout)
    return pg.evaluate(f"window.__sent.filter(m => m.type === {kind!r}).map(m => m.bytes ? {{...m, bytes: Array.from(m.bytes)}} : m)")


def take_colours(pg, img, name="Sunset"):
    pg.click("#take")
    sent(pg, "get-source")
    send(pg, {"type": "source", "name": name, "bytes": png(img)})
    pg.wait_for_selector("#result:not([hidden])")


def shows(pg, selector, text):
    """Wait until the element's text is `text` (messages arrive a moment after they are sent)."""
    pg.wait_for_function("([s, t]) => document.querySelector(s).textContent === t", arg=[selector, text], timeout=10000)


def test_the_selection_is_shown(plugin):
    send(plugin, {"type": "selection", "count": 0, "name": None})
    shows(plugin, "#selection", "Select a layer with an image fill.")
    send(plugin, {"type": "selection", "count": 1, "name": "Hero photo"})
    shows(plugin, "#selection", 'Selected: "Hero photo"')
    send(plugin, {"type": "selection", "count": 3, "name": "a"})
    shows(plugin, "#selection", "Selected: 3 images")


def test_colours_are_taken_from_the_image_and_named_after_it(plugin):
    plugin.select_option("#count", "4")
    take_colours(plugin, warm(), "Sunset")
    labels = plugin.locator(".swatch span").all_text_contents()
    assert 1 <= len(labels) <= 4 and all(t.startswith("#") for t in labels)
    assert plugin.input_value("#name") == "Sunset"
    assert "colours from" in plugin.text_content("#status")


def test_styles_variables_and_swatches_get_the_palette(plugin):
    take_colours(plugin, photo())
    plugin.fill("#name", "Brand")
    for button, kind in [("#styles", "add-styles"), ("#variables", "add-variables"), ("#swatch-frame", "insert-swatches")]:
        plugin.click(button)
        [msg] = sent(plugin, kind)
        assert msg["name"] == "Brand"
        assert len(msg["colours"]) == len(msg["hex"]) == len(msg["shares"]) == 6
        assert sum(msg["shares"]) == pytest.approx(1)
        assert all(0 <= v <= 1 for c in msg["colours"] for v in c)


def test_repainting_sends_back_each_image_repainted_at_its_size(plugin):
    take_colours(plugin, warm())
    plugin.click("#repaint")
    sent(plugin, "get-targets")
    target = photo(alpha=True)
    send(plugin, {"type": "targets", "items": [{"id": "1", "name": "first"}, {"id": "2", "name": "second"}]})
    [ask] = sent(plugin, "get-target")
    assert ask["id"] == "1"
    send(plugin, {"type": "target", "id": "1", "name": "first", "bytes": png(target)})
    sent(plugin, "get-target", 2)
    send(plugin, {"type": "target", "id": "2", "error": "the layer is gone or has no image"})   # skipped, not stuck
    [reply] = sent(plugin, "replace-image")
    assert reply["id"] == "1"
    out = np.asarray(Image.open(io.BytesIO(bytes(reply["bytes"]))))
    assert out.shape == target.shape                       # same size, alpha kept
    np.testing.assert_array_equal(out[..., 3], target[..., 3])
    assert np.abs(out[..., :3].astype(int) - target[..., :3]).mean() > 10   # and repainted
    plugin.wait_for_function("document.querySelector('#status').textContent.includes('Repainted 1 image')")
    assert not plugin.is_disabled("#repaint")


def test_strength_zero_leaves_the_picture_as_it_was(plugin):
    take_colours(plugin, warm())
    plugin.fill("#strength", "0")
    plugin.click("#repaint")
    sent(plugin, "get-targets")
    target = photo()
    send(plugin, {"type": "targets", "items": [{"id": "1", "name": "only"}]})
    sent(plugin, "get-target")
    send(plugin, {"type": "target", "id": "1", "name": "only", "bytes": png(target)})
    [reply] = sent(plugin, "replace-image")
    out = np.asarray(Image.open(io.BytesIO(bytes(reply["bytes"]))).convert("RGB")).astype(int)
    assert np.abs(out - target).max() <= 1


def test_an_error_from_the_plugin_is_shown(plugin):
    send(plugin, {"type": "error", "text": "Select a layer with an image fill first."})
    shows(plugin, "#status", "Select a layer with an image fill first.")
    assert "error" in plugin.get_attribute("#status", "class")


def test_the_window_asks_to_fit_what_it_shows(plugin):
    [first] = sent(plugin, "resize")
    take_colours(plugin, photo())
    plugin.wait_for_function("window.__sent.filter(m => m.type === 'resize').length >= 2")
    sizes = [m["height"] for m in sent(plugin, "resize", 2)]
    assert sizes[-1] > first["height"] + 200   # the palette and repaint sections made it taller
    assert sizes[-1] == plugin.evaluate("Math.ceil(document.body.getBoundingClientRect().height)")
