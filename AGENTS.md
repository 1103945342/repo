# Fxt workspace

- This is a static Sileo source, not a deb build. Use Python 3.9+, `xz` and `dpkg-deb --field` from the project root. No dependency install is needed on ubuntu-24.04.
- Offline tests: `python3 -m unittest discover -s scripts -v`. Tests mock the GitHub transport and control extractor, and exercise index writing in a temporary directory.
- Online build: `python3 scripts/build.py --url https://example.org/apt/` (replace the example with the actual Pages URL including subpath). The cold build streams all selected release files; prefer the GitHub workflow for this to avoid large mobile data transfers. Local preview after a build: `python3 -m http.server 8000 --bind 127.0.0.1 --directory _site`.
- `manifest.json` is the trusted repository allowlist. Only publish `_site/` via the Pages workflow. Never commit generated indexes, cache, device configuration or deb files. Verify the deployed Release, Packages.xz and absolute upstream URLs, then try adding and refreshing in Sileo. See README.md for onboarding.
