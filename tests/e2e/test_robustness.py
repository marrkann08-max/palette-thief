"""Races, worker crashes and the offline cache: the browser app must always show the newest result, recover from a
crashed worker, and never serve stale code or touch other apps' caches."""
import io
import shutil

import numpy as np
import pytest
from conftest import DOCS, SCENE, known_difference, open_page, ready, serve, swatch_hexes

pytestmark = pytest.mark.e2e

# Delays fetches of URLs containing window.__slow, so an older request can be made to finish last.
SLOW_FETCH = """(() => {
  const real = window.fetch;
  window.fetch = async (input, init) => {
    const url = String(input && input.url || input);
    if (window.__slow && url.includes(window.__slow)) await new Promise((r) => setTimeout(r, 1500));
    return real(input, init);
  };
})();"""

MEAN_OF = """async (url) => {
  const c = document.querySelector('#before');
  const bmp = await createImageBitmap(await (await fetch(url)).blob());
  const o = document.createElement('canvas');   // not OffscreenCanvas: some WebKit builds lack it
  o.width = c.width; o.height = c.height;
  const x = o.getContext('2d');
  x.drawImage(bmp, 0, 0, c.width, c.height);
  const mean = (d) => {
    const m = [0, 0, 0];
    for (let i = 0; i < d.length; i += 4) for (let k = 0; k < 3; k++) m[k] += d[i + k];
    return m.map(v => v / (d.length / 4));
  };
  return [mean(c.getContext('2d').getImageData(0, 0, c.width, c.height).data), mean(x.getImageData(0, 0, c.width, c.height).data)];
}"""


def test_an_older_picture_never_replaces_a_newer_one(browser, site):
    errors = []
    context, pg = open_page(browser, site, errors)
    pg.add_init_script(SLOW_FETCH)
    pg.goto(site)
    ready(pg)
    pg.evaluate("window.__slow = 'scenes/sunset'")
    pg.click("[data-scene='sunset'][data-for='target']")   # slow: arrives after the next one
    pg.click("[data-scene='neon'][data-for='target']")
    pg.wait_for_timeout(2500)
    pg.wait_for_function("document.querySelector('#status').textContent.includes('px in')")
    assert pg.get_attribute("[data-scene='neon'][data-for='target']", "aria-pressed") == "true"
    assert pg.get_attribute("[data-scene='sunset'][data-for='target']", "aria-pressed") == "false"
    shown, neon = pg.evaluate(MEAN_OF, "scenes/neon.jpg")
    assert np.abs(np.subtract(shown, neon)).max() < 3
    context.close()
    assert not errors, errors


def big_noise_jpeg():
    from PIL import Image
    rng = np.random.default_rng(0)
    im = Image.fromarray((rng.random((2000, 6000, 3)) * 255).astype(np.uint8))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def test_a_slow_upload_never_replaces_a_quicker_later_one(page):
    pytest.importorskip("PIL")
    page.set_input_files("#file-target", files=[{"name": "big.jpg", "mimeType": "image/jpeg", "buffer": big_noise_jpeg()}])
    page.set_input_files("#file-target", str(SCENE))
    page.wait_for_timeout(3000)
    page.wait_for_function("document.querySelector('#status').textContent.includes('px in')", timeout=30000)
    w, h = page.evaluate("[document.querySelector('#before').width, document.querySelector('#before').height]")
    assert abs(w / h - 480 / 320) < 0.01   # the neon scene (3:2), not the 3:1 noise


CRASHING_WORKER = "self.onmessage = () => setTimeout(() => { throw new Error('worker blew up'); });"
BROKEN_WORKER = "this is not JavaScript ("


@pytest.mark.parametrize("bad", [CRASHING_WORKER, BROKEN_WORKER], ids=["crashes", "fails-to-load"])
def test_a_crashed_worker_shows_an_error_and_the_next_request_works(browser, site, bad):
    errors = []
    context, pg = open_page(browser, site, errors, allow=("worker blew up", "SyntaxError", "Unexpected identifier"))
    served = {"bad": 0, "broken": True}

    def worker(route):
        # Every worker started before the page reports the crash is broken: one per kind of job, or one fewer
        # where the browser has no OffscreenCanvas and pictures are decoded on the page instead.
        if served["broken"]:
            served["bad"] += 1
            route.fulfill(status=200, content_type="text/javascript", body=bad)
        else:
            route.continue_()

    context.route("**/worker.js", worker)
    pg.goto(site)
    pg.wait_for_function("/stopped unexpectedly/.test(document.querySelector('#status').textContent)", timeout=15000)
    served["broken"] = False
    assert served["bad"] >= 1
    # The next requests get a new worker and work.
    pg.click("[data-scene='sunset'][data-for='source']")
    pg.click("[data-scene='neon'][data-for='target']")
    ready(pg)
    assert len(swatch_hexes(pg)) == 6
    context.close()
    assert not [e for e in errors if "worker" not in e.lower()], errors


def test_cache_clean_up_leaves_other_apps_caches_alone(browser, site):
    context = browser.new_context()
    pg = context.new_page()
    # Before the app's service worker exists: another app's cache and an old one of ours.
    pg.add_init_script("""caches.open('someone-elses-app').then(c => c.put('/x', new Response('x')));
        caches.open('palette-thief-v1').then(c => c.put('/y', new Response('y')));""")
    pg.goto(site)
    ready(pg)
    pg.evaluate("navigator.serviceWorker.ready")
    pg.wait_for_function("caches.keys().then(k => !k.includes('palette-thief-v1'))", timeout=15000)
    keys = pg.evaluate("caches.keys()")
    assert "someone-elses-app" in keys
    ours = [k for k in keys if k.startswith("palette-thief-")]
    assert len(ours) == 1
    context.close()


def test_a_new_version_is_used_on_the_next_visit(browser, tmp_path, request):
    known_difference(request, ["webkit"], "Playwright's WebKit on Linux doesn't bring a page controlled by its service worker back "
                     "after a reload", platforms=["linux"])
    copy = tmp_path / "site"
    shutil.copytree(DOCS, copy, ignore=shutil.ignore_patterns("media", "study", "api", "benchmarks.html", "results.json"))
    server, url = serve(copy)
    try:
        context = browser.new_context()
        pg = context.new_page()
        pg.goto(url)
        ready(pg)
        pg.evaluate("navigator.serviceWorker.ready")
        pg.reload()
        ready(pg)
        assert pg.evaluate("navigator.serviceWorker.controller !== null")
        # Publish a new version of the code.
        app = copy / "app.js"
        app.write_text(app.read_text(encoding="utf-8") + '\nwindow.__build = "new";\n', encoding="utf-8")
        pg.reload()
        ready(pg)
        assert pg.evaluate("window.__build") == "new"
        # And offline, the newest version it has seen is the one used.
        context.set_offline(True)
        pg.reload()
        ready(pg)
        assert pg.evaluate("window.__build") == "new"
        context.close()
    finally:
        server.shutdown()
