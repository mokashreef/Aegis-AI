# Aegis AI v2.0.0 vs AYO — honest feature comparison

Status key: **pass** = implemented and covered by automated tests here;
**unverified** = implemented but still needs the real-Windows acceptance
run on Mohammad's machine; **missing** = not present / not claimed.
Build success alone never counts as working.

| Capability | AYO (heyayo.com) | Aegis v2.0.0 | Status |
|---|---|---|---|
| Platforms | Windows only | Windows / macOS (Intel+Apple Silicon) / Linux | pass (bundles), unverified (mac/Linux install) |
| Languages | English speech only | Arabic + English UI/TTS/STT, full RTL | unverified (Windows voice) |
| Price | Paid plans / credits | Free, open source (Apache-2.0), no mandatory keys | pass |
| Overlay UX | Polished floating assistant | Glass overlay, live states, streaming, cancel | unverified (visual on Windows) |
| Voice input | English voice | Push-to-talk Arabic/English (faster-whisper in bundle, model downloads once) | unverified (Windows mic) |
| Wake word | Yes (English) | Opt-in openWakeWord, English-only models, honestly labelled | unverified; Arabic wake word **missing** (no free model) |
| Voice output | English | Arabic/English edge-tts in bundle | unverified (audible Arabic) |
| Screen awareness | Yes | Screenshot + OCR (ar/en) + active window, no hallucination on failure | unverified (Windows OCR) |
| Computer control | Apps/sites/actions | Wide natural Arabic/English commands, confirmation for dangerous actions | pass (routing tests), unverified (Windows execution) |
| Speed | Cloud-fast | Deterministic commands instant; model replies depend on provider (local Ollama/BYOK/free fallback), latency shown | partial — free fallback can be slow |
| Memory | Cloud account | Local SQLite, searchable, deletable | pass (tests) |
| Model choice | Their cloud | Ollama local → optional BYOK → free fallback | pass (tests) |
| Plugins/MCP | Limited | Plugin loader exists; MCP **missing** | missing |
| Routines/macros | Some | Reminders/notes only; teachable routines **missing** | missing |
| Signed installers | Yes | Unsigned (SmartScreen/Gatekeeper warnings) | missing (cost) |

## Acceptance gate before calling v2.0.0 "AYO-level"
On Mohammad's real Windows PC: install over the running version, zero
terminal windows, no forced always-on-top, «افتح لي موقع ريديت» opens
Reddit, «افتح الملفات على قرص الدي» opens D:\, long Arabic answer fully
formatted, «شو على شاشتي؟» describes the active window briefly and
correctly, push-to-talk Arabic is transcribed and answered in Arabic
voice, cancel stops a reply instantly, quit kills the core process.
