# Contributing to Palette Thief

Thanks for helping. Bug reports, photos that come out badly, and pull requests are all welcome.

## Reporting a problem

Open an [issue](https://github.com/marrkann08-max/palette-thief/issues) with:

- the command or code you ran, and the version (`palette-thief --version`);
- what you expected and what happened;
- for a bad-looking result, the two pictures if you can share them (or a small crop that shows the problem).

For a security problem, follow [SECURITY.md](SECURITY.md) instead: please don't open a public issue.

## Setting up

```sh
git clone https://github.com/marrkann08-max/palette-thief.git
cd palette-thief
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[app]" --group dev
```

The browser demo's tests also need [Node.js](https://nodejs.org/) 18 or newer on your `PATH`; without it they are skipped.

## Before you open a pull request

```sh
ruff check .            # style and common bugs
pyright                 # types
pytest                  # all tests, including the browser port's (under Node)
pytest --cov            # the same, failing under 91.5% coverage (branches included)
pytest -m perf          # time and peak-memory guards at 1 megapixel
```

CI runs all of these, plus the tests against a built wheel, a dependency audit and the browser end-to-end tests (`pip install --group e2e && playwright install chromium && pytest -m e2e`).

Some ground rules that keep the project trustworthy:

- **The browser demo must compute what the package computes.** A change to an algorithm in `src/palette_thief/core.py` needs the same change in the JavaScript port in `js/src/lib/` (then `npm run build:docs` to refresh the website's copy); `tests/test_web.py` checks the two against each other.
- **Claims need numbers.** If a change is meant to make results better, run `python benchmarks/photos.py` (about an hour; it downloads 100 photos once) and include the before and after. The scripts write the tables in BENCHMARKS.md, so never edit those by hand.
- **Keep the default behaviour stable,** or say clearly in the pull request and in `CHANGELOG.md` under *Unreleased* what changes and how to get the old behaviour back.
- **Add a test** for every bug fixed: the smallest input that showed it.
- Keep dependencies to NumPy and Pillow. Anything else belongs in an optional extra.

## Documentation

The API reference at https://marrkann08-max.github.io/palette-thief/api/ is built from the docstrings. After changing a public function, rebuild it:

```sh
pip install pdoc
pdoc palette_thief -o docs/api --docformat markdown --footer-text "Palette Thief API reference"
```

## Style

Ruff's settings are in `pyproject.toml` (line length 140). Docstrings and messages are written in plain British English and say what something does for the user, not how it is built. Error messages say what was wrong and what to do instead.

## Releases

Maintainers release by updating the version in `pyproject.toml` and `CHANGELOG.md`, then pushing a `vX.Y.Z` tag; the release workflow builds, checks, and publishes to PyPI through trusted publishing.
