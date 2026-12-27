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
   Each bundle embeds the `aegis-core` Python sidecar, voice stack
   included (faster-whisper STT, edge-tts, wake word ship in
   `backend/requirements.txt` since v2.0.0; only Piper offline TTS is an
   opt-in extra, and whisper model weights download on first use).
4. A single publish job collects the bundles that **succeeded**, writes
   `SHA256SUMS.txt`, and creates a **draft** GitHub Release. This is a
   partial publish by design (`fail-fast: false`, publish runs unless the
   workflow was cancelled): if one OS build fails or its runner starves
   in queue, the draft still appears, missing that OS's bundle, and
   `SHA256SUMS.txt` covers only the assets actually included. Before
   publishing the draft manually, check it contains all four bundles
   (Windows NSIS, macOS arm64 + x64 DMG, Linux DEB + AppImage); add any
   missing bundle to the release later instead of announcing a release
   that silently lacks a platform.
5. Publishing the draft triggers `.github/workflows/packages.yml`, which
   pushes the container image to GHCR (`ghcr.io/mokashreef/aegis-ai`,
   tagged `latest` only for real releases, plus version/SHA tags) and
   publishes the desktop UI package to the GitHub npm registry (skipped
   if that version already exists). A manual `workflow_dispatch` run of
   that workflow does not move `latest`.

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
