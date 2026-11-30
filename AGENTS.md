# Notes for coding agents

## Releasing

- Set `version` in `plugin/__init__.py`, commit, then push a signed tag `vX.Y.Z` that matches it.
- CI (`.github/workflows/ci.yml`) runs the tests, builds `kindle-popup-footnotes-X.Y.Z.zip` and creates the GitHub release with that zip. Never create the release by hand. To set the release notes, wait until the CI run for the tag has finished, then run `gh release edit vX.Y.Z --notes-file <file>`.
- calibre's plugin index installs the zip attached to the first post of the plugin's MobileRead thread, so each release also needs the new zip there.
