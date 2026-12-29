# Security policy

## Supported versions

Security fixes go into the latest release on PyPI and the current browser demo.

## Reporting a vulnerability

Please report security problems privately through GitHub: on the repository's **Security** tab choose **Report a vulnerability** ([direct link](https://github.com/marrkann08-max/palette-thief/security/advisories/new)). Don't open a public issue.

Include what an attacker could do, the version, and the smallest file or steps that show it. You'll get an answer within a week. Once it's fixed, a release goes out and you'll be credited in the advisory unless you'd rather not be.

## What counts

Palette Thief opens image files that may come from anyone, so the interesting cases are:

- a crafted image that crashes the process in a way that isn't a clear error, exhausts memory far beyond its size, or runs code (images are decoded by [Pillow](https://pillow.readthedocs.io/en/stable/releasenotes/); problems in Pillow itself belong upstream, but tell us if Palette Thief's use of it makes them worse);
- the command writing anywhere other than the output it was given;
- the browser demo sending a picture off the device (it is meant to do everything locally) or running script from an uploaded file.

The browser demo is a static page with no server side and no cookies. The package has no network access except in the benchmark scripts, which download a fixed, SHA-256-checked photo set.
