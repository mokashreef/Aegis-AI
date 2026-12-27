# Releasing Aegis AI

Releases are built entirely by GitHub Actions (`.github/workflows/release.yml`).
Nothing is built or uploaded from a maintainer's machine.

## Cut a release

1. Bump the version in **all five** copies: `apps/desktop-ui/src-tauri/tauri.conf.json`,
   `apps/desktop-ui/package.json`, `apps/desktop-ui/src-tauri/Cargo.toml`,
   `backend/pyproject.toml` and `app_version` in `backend/aegis_core/config.py`
   (the last is what `/api/health` reports).
2. Tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`.
   The workflow fails fast, naming the drifting file, if the tag or any of
   the five copies disagree.
3. Each OS runner builds natively (PyInstaller cannot cross-compile):
   - Windows x64: NSIS installer (`*-setup.exe`)
   - macOS Apple Silicon + Intel: `.dmg`
   - Linux x64: `.deb` + `.AppImage`
   Each bundle embeds the `aegis-core` Python sidecar (light core only; the
   voice stack stays an opt-in download).
4. A single publish job collects all bundles, writes `SHA256SUMS.txt`, and
   creates a **draft** GitHub Release. If any OS build fails, nothing is
   published. Review the draft, then publish it manually.

## Signing status (honest)

Bundles are currently **unsigned**: no paid Apple Developer notarization and
no Windows code-signing certificate yet. Consequences users will see:

- **Windows**: SmartScreen "Windows protected your PC" → *More info → Run anyway*.
- **macOS**: Gatekeeper may refuse a quarantined download → right-click →
  *Open*, or `xattr -dr com.apple.quarantine /Applications/AegisAI.app`.
  The app is ad-hoc signed (`signingIdentity: "-"`) so it can run on Apple
  Silicon at all.
- **Linux**: AppImage needs FUSE2 (`sudo apt install libfuse2` on Ubuntu);
  the `.deb` depends on `libwebkit2gtk-4.1-0`.

Verify downloads against `SHA256SUMS.txt` from the same release.
Signed/notarized distribution is Roadmap Phase 6 (funding-blocked, not
code-blocked). The Tauri updater stays disabled until signing keys exist.
