"""The study page: a run is 12 comparisons and 2 attention checks, and the answers are sent to the answers form
when one is set (otherwise offered to download or copy)."""
import json
import shutil
import urllib.parse

import pytest
from conftest import DOCS, serve

pytestmark = pytest.mark.e2e

FORM = "https://docs.google.com/forms/d/e/test-form/formResponse"


def _take_the_study(pg):
    pg.click("#start")
    # The page takes no answer until both repaints are on screen, so each key is pressed until it counts.
    for i in range(14):
        nxt = pg.locator("#done") if i == 13 else pg.locator("#count", has_text=f"Comparison {i + 2} of 14")
        for _ in range(60):
            pg.keyboard.press("1")
            try:
                nxt.wait_for(state="visible", timeout=500)
                break
            except Exception:
                continue
        else:
            raise AssertionError(f"answer {i + 1} was never taken")


def test_without_a_form_the_answers_are_offered_to_send_by_hand(browser, site):
    pg = browser.new_page()
    pg.goto(site + "study/")
    _take_the_study(pg)
    assert pg.locator("#manual").is_visible()
    sent = json.loads(pg.locator("#answers").text_content())
    assert sent["page_version"] == 3 and sent["n_trials"] == 14 and len(sent["answers"]) == 14
    assert sum(a["kind"] == "attention" for a in sent["answers"]) == 2
    pg.close()


def test_with_a_form_a_finished_run_is_sent_once(browser, tmp_path):
    copy = tmp_path / "study"
    shutil.copytree(DOCS / "study", copy)
    js = copy / "study.js"
    js.write_text(js.read_text(encoding="utf-8").replace('const FORM = { action: "", field: "" };',
                                                         f'const FORM = {{ action: "{FORM}", field: "entry.123" }};'),
                  encoding="utf-8")
    server, url = serve(tmp_path)
    try:
        context = browser.new_context()
        posts = []

        def capture(route):
            posts.append(route.request.post_data or "")
            route.fulfill(status=200, body="ok")

        context.route(FORM, capture)
        pg = context.new_page()
        pg.goto(url + "study/")
        _take_the_study(pg)
        pg.locator("#sending", has_text="have been sent").wait_for(timeout=15000)
        assert len(posts) == 1
        fields = urllib.parse.parse_qs(posts[0])
        sent = json.loads(fields["entry.123"][0])
        assert sent["page_version"] == 3 and len(sent["answers"]) == 14
        assert not pg.locator("#manual").is_visible()
        pg.reload()   # coming back later: the answers are shown, not sent a second time
        pg.locator("#sending", has_text="have been sent").wait_for(timeout=15000)
        assert len(posts) == 1
        context.close()
    finally:
        server.shutdown()
