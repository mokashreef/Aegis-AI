# Aegis AI

**An open-source, local-first desktop AI assistant for Windows, macOS and
Linux — in Arabic and English.**

Summon Aegis anywhere with a global hotkey (default `Alt + Space`), ask by
voice or text, and let it act on your machine: open apps and sites, answer
questions about your screen and documents, and automate everyday desktop
tasks. Your data stays on your device.

- **Local-first by design** — runs with local models (Ollama-first); no
  mandatory subscription and no required paid API key.
- **Arabic / English** — bilingual interface and natural-language commands in
  both languages, with RTL support.
- **Cross-platform** — one Tauri 2 desktop shell for Windows, macOS and Linux
  (a legacy Windows pywebview shell remains available).
- **Private storage** — conversations, documents and settings live locally
  (SQLite); nothing is sent to a cloud unless you configure a provider.

## Download

Latest release: **v2.3.0** —
https://github.com/mokashreef/Aegis-AI/releases/latest

| Platform | Package |
| --- | --- |
| Windows x64 | `AegisAI_2.3.0_x64-setup.exe` |
| macOS Apple Silicon | `AegisAI_2.3.0_aarch64.dmg` |
| macOS Intel | `AegisAI_2.3.0_x64.dmg` |
| Linux x64 | `AegisAI_2.3.0_amd64.AppImage` / `.deb` |

Verify downloads against `SHA256SUMS.txt` in the release.

## Tech stack

| Layer | Choice |
| --- | --- |
| Desktop shell | Tauri 2 |
| Frontend | React 18 + TypeScript (`apps/desktop-ui/`) |
| Backend | Python 3.11+ (`backend/`, entry `aegis.py`) |
| Local AI | Ollama-first, provider-agnostic |
| Storage | Local SQLite |

## Run from source

```bash
git clone https://github.com/mokashreef/Aegis-AI.git
cd Aegis-AI
# Backend
python -m pip install -r backend/requirements.txt
python aegis.py
# Desktop UI (separate terminal)
cd apps/desktop-ui && npm install && npm run tauri dev
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [ROADMAP.md](ROADMAP.md) and
[`docs/`](docs/) for details.

## Links

- Website: https://mokashreef.github.io/Aegis-AI/
- Author: **mohammad abu kashreef**, founder of Code Elta6ur
  (https://mohammad.code-elta6ur.com/)

## License

Apache-2.0 — see [LICENSE](LICENSE).
