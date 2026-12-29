"""Choose the browser engine for the end-to-end tests: Chromium (the default), Firefox or WebKit.

    E2E_BROWSER=webkit pytest -m e2e
    pytest -m e2e tests/e2e --e2e-browser firefox

(The option is only known when tests/e2e is named on the command line, as pytest reads this file late
otherwise; the environment variable always works.)

The tests launch ``p.chromium``; here ``sync_playwright()`` is wrapped so that name gives the chosen engine
instead, and a few options one engine lacks are adapted (Firefox has no ``is_mobile``: the phone layout is
still checked at the phone's size, with touch). Behaviour of the app itself that differs between engines is
recorded below as expected failures naming the engine, so they show in the report instead of being hidden.
"""
from __future__ import annotations

import os

import pytest

ENGINES = ("chromium", "firefox", "webkit")

# Known differences of the app between engines: test id prefix -> (engines, reason). Each is an xfail(strict=False):
# it starts passing (XPASS) once the app is fixed.
KNOWN = {
}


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


def pytest_configure(config):
    engine = _engine(config)
    if engine == "chromium":
        return
    try:
        from playwright import sync_api
    except ImportError:
        return
    original = sync_api.sync_playwright

    class Engine:
        """The Playwright object with ``chromium`` pointing at the chosen engine."""

        def __init__(self, p):
            self._p = p

        def __getattr__(self, name):
            return getattr(self._p, name)

        @property
        def chromium(self):
            return Launcher(getattr(self._p, engine))

    class Launcher:
        def __init__(self, browser_type):
            self._type = browser_type

        def __getattr__(self, name):
            return getattr(self._type, name)

        def launch(self, *args, **kwargs):
            browser = self._type.launch(*args, **kwargs)
            if engine == "firefox":   # Firefox doesn't emulate mobile viewports; keep the size and touch
                new_context = browser.new_context

                def without_is_mobile(*a, **kw):
                    kw.pop("is_mobile", None)
                    return new_context(*a, **kw)

                browser.new_context = without_is_mobile
            return browser

    class Manager:
        def __init__(self):
            self._cm = original()

        def __enter__(self):
            return Engine(self._cm.__enter__())

        def __exit__(self, *exc):
            return self._cm.__exit__(*exc)

        def start(self):
            return Engine(self._cm.start())

    sync_api.sync_playwright = Manager


def pytest_collection_modifyitems(config, items):
    engine = _engine(config)
    for item in items:
        for prefix, (engines, reason) in KNOWN.items():
            if item.nodeid.split("::", 1)[-1].startswith(prefix) and engine in engines:
                item.add_marker(pytest.mark.xfail(strict=False, reason=f"{engine}: {reason}"))


@pytest.fixture(scope="session")
def e2e_engine(pytestconfig) -> str:
    """The engine the end-to-end tests run in."""
    return _engine(pytestconfig)
