# Releasing

How a version of Palette Thief is released to PyPI, npm and GitHub, how to check what was published, and how to undo
a bad release. The automation is in `.github/workflows/release.yml` (build, sign, publish) and
`.github/workflows/published.yml` (check what users get). Steps marked **manual** are done by a maintainer; everything
else is done by the workflows.

## 1. Prepare the release (manual)

1. Start from a green `main`: every job of the CI workflow passes, including `API compatibility` (the API against
   `tests/api/snapshot.json` and against the latest release on PyPI) and `reproducible build`.
2. Choose the version by [Semantic Versioning](https://semver.org/). Before 1.0, breaking changes are allowed in a
   minor version but must be listed in the changelog with the way to get the old behaviour back (see
   `palette_thief/__init__.py` and [the migration guide template](#migration-guide-template)).
3. Write the version in every place it is recorded, and check they agree:
   - `pyproject.toml` (`[project] version`)
   - `js/package.json` and `js/package-lock.json` (both the top level and `packages[""]`; `npm version <v>
     --no-git-tag-version` in `js/` updates both)
   - `CITATION.cff` (`version:`), if the file exists

   ```sh
   python tools/check_versions.py              # prints the version; exits 1 if any differ
   python tools/check_versions.py --tag v0.2.0 # and checks the tag you are about to push names it too
   ```

   CI's `lint` job runs the first form on every push.
4. In `CHANGELOG.md`, turn `## [Unreleased]` into `## [0.2.0] - YYYY-MM-DD`, start a new empty `## [Unreleased]`
   above it, and update the comparison links at the bottom. **The GitHub release's notes are taken from the
   `## [0.2.0]` section** (the `awk` step in `release.yml`), so a missing or misspelled heading gives empty notes.
5. If the API changed on purpose, record it: `python tools/api_snapshot.py --update`.
6. If the browser app's cached files changed, update the service worker's version: `node js/sw-version.mjs` (`npm
   test` fails if it is out of date).
7. Commit ("Release 0.2.0"), open a pull request, and merge it once CI passes.

## 2. Tag (manual)

```sh
git switch main && git pull
git tag -a v0.2.0 -m "Palette Thief 0.2.0"
git push origin v0.2.0
```

Pushing a tag that starts with `v` starts the Release workflow. Nothing else does.

## 3. What the Release workflow does

**`build`** (one job, whose files the other jobs publish):

1. `tools/check_versions.py --tag "$GITHUB_REF_NAME"`: the tag must name the same version as `pyproject.toml`,
   `js/package.json`, its lock file and `CITATION.cff`. A mismatch stops the release before anything is built.
2. Builds the sdist and wheel with `SOURCE_DATE_EPOCH` set to the tagged commit's time, so anyone can rebuild the
   same bytes from the tag (CI's `reproducible build` job checks two builds match).
3. `twine check --strict dist/*`.
4. Installs the wheel into a clean environment and writes a CycloneDX software bill of materials
   (`sbom.cdx.json`) of everything it installs.
5. Signs SLSA build provenance for every file in `dist/` (`actions/attest-build-provenance`, Sigstore, via GitHub's
   OIDC token) and attests the SBOM for the wheel (`actions/attest-sbom`).
6. Uploads `dist/` and the SBOM as workflow artifacts.

Then, in parallel:

- **`github-release`**: creates the GitHub release for the tag, with notes from `CHANGELOG.md` plus how to verify and
  rebuild the files, and attaches the sdist, wheel, `sbom.cdx.json` and `SHA256SUMS.txt`. Re-running it on an
  existing release re-uploads the files (`--clobber`) and leaves the notes alone.
- **`pypi`**: publishes to PyPI with **trusted publishing** (no token is stored in GitHub; PyPI trusts this workflow in
  the `pypi` environment). PyPI adds its own PEP 740 attestations. `skip-existing` makes a re-run succeed on files
  PyPI already has.
- **`npm`**: runs `npm test` in `js/`, then `npm publish --provenance --access public`, unless that version is already
  on npm. **It publishes only when an `NPM_TOKEN` secret is set**; without one the job passes and skips publishing
  (manual: add the secret, then re-run the `npm` job).

If a publishing job fails (a network error, an expired setting), re-run it from the Actions page: every job is safe
to re-run.

## 4. Verify provenance

Each file in the GitHub release, and the same files on PyPI, can be checked against the signed provenance:

```sh
gh release download v0.2.0 -R marrkann08-max/palette-thief -D dist
for f in dist/*.whl dist/*.tar.gz; do gh attestation verify "$f" -R marrkann08-max/palette-thief; done
(cd dist && sha256sum -c SHA256SUMS.txt)
```

`gh attestation verify` checks the Sigstore signature and that the file was built by this repository's workflow; add
`--predicate-type https://cyclonedx.org/bom` to check the SBOM attestation of the wheel. To check reproducibility,
rebuild from the tag and compare with `SHA256SUMS.txt`:

```sh
git checkout v0.2.0
SOURCE_DATE_EPOCH=$(git log -1 --format=%ct) python -m build
sha256sum dist/*
```

For npm, `npm audit signatures` in a project that installed `palette-thief` checks the registry signatures and the
provenance attestation.

## 5. Post-release checks (automatic)

The **Published packages** workflow (`published.yml`) starts when the Release workflow completes successfully, runs
weekly (Wednesdays, so a new NumPy or Pillow release that breaks an old version is noticed), and can be started by hand
for any version (Actions, *Published packages*, *Run workflow*, `version`):

- **PyPI** (Linux x86-64, Linux ARM64 and Windows; Python 3.10 and 3.14): installs `palette-thief` from PyPI into a
  clean environment (retrying while a new release reaches the index), runs the command (`--version`, `extract`,
  `transfer`, `contrast`), then downloads that version's sdist and runs its own tests against the installed package.
- **Provenance**: downloads the wheel and sdist from PyPI and runs `gh attestation verify` on each (skipped for 0.1.0,
  which was released before attestations).
- **npm** (Linux and Windows; Node 18 and 24): installs from npm, runs `npm audit signatures`, and checks `palette`
  and `transfer` on a small picture. Skipped while the version is not on npm.

Manual checks after a release:

- The GitHub release has its notes and five files (sdist, wheel, `sbom.cdx.json`, `SHA256SUMS.txt`).
- The Published packages run for the release is green.
- The website (`docs/`) and the package READMEs describe the released version: no release workflow builds or checks
  the website.

## 6. Rollback (manual)

A published version cannot be replaced: PyPI and npm never accept the same version number twice. Undoing a release
means withdrawing it and publishing a fixed one.

1. **Stop users getting it.**
   - PyPI: yank the release (the project's page on pypi.org, *Manage*, *Releases*, *Options*, *Yank*, with a reason).
     A yanked version is skipped by `pip install palette-thief` but still installs when pinned exactly, so pinned
     users are not broken. Delete only in an emergency (such as a leaked secret): a deleted version number can never
     be reused.
   - npm: `npm deprecate palette-thief@0.2.0 "Broken: <reason>. Use 0.2.1."`. If the bad version is `latest`, point
     the tag back: `npm dist-tag add palette-thief@0.1.0 latest`. `npm unpublish` is only allowed within 72 hours and
     is rarely the right tool.
2. **Mark the GitHub release.** Edit it: add a warning at the top of the notes, and mark it as a pre-release or move
   the "latest" label to the previous release:

   ```sh
   gh release edit v0.2.0 -R marrkann08-max/palette-thief --prerelease --latest=false \
     --notes-file notes-with-warning.md
   ```

   Keep the tag: deleting it would break the provenance links and anyone's pinned checkout.
3. **Fix forward.** Revert the faulty change on `main` (`git revert <commit>`, through a pull request), add a
   changelog entry, and release a new patch version (0.2.1) through the steps above. Never move or reuse a tag.
4. **Tell users.** Note the yank in the fixed release's changelog entry and, for a security problem, follow
   `SECURITY.md` (a GitHub security advisory).
5. **Check.** Run the Published packages workflow by hand for the new version.

## Migration guide template

For each breaking change, the changelog's *Changed* section (and, for a large release, a migration guide in the
release notes) says what changed, why, and how to get the old behaviour back. Copy this for each change:

```markdown
### <Short name of the change> (<old version> → <new version>)

**What changed.** <One or two sentences: the function, option or file format, old behaviour, new behaviour.>

**Why.** <The problem the old behaviour caused.>

**Who is affected.** <Who notices: e.g. code that calls `transfer` without `match=`, saved plans from 0.1, the
command line's `--foo`.>

**To keep the old behaviour:**

Python:
    transfer(img, colours, match="rank")        # was the default in 0.1

Command line:
    palette-thief transfer a.png b.png --match rank

JavaScript:
    transfer(rgb, h, w, colours, { match: "rank" })

**To adopt the new behaviour:** <Anything to update, e.g. re-save plans with `save_plan`; regenerate fixtures.>

**Removed in:** <The version where any deprecated name or option goes away, or "not planned".>
```
