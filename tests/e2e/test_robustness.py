"""The offline cache: the browser app must never serve stale code or touch other apps' caches."""
import shutil

import pytest
from conftest import DOCS, ready, serve

pytestmark = pytest.mark.e2e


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


def test_a_new_version_is_used_on_the_next_visit(browser, tmp_path):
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
