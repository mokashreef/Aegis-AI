# Aegis AI v2.1.0 vs AYO — honest feature comparison

Status key: **pass** = implemented and covered by automated tests here;
**unverified** = implemented but still needs the real-Windows acceptance
run on Mohammad's machine; **missing** = not present / not claimed.
Build success alone never counts as working.

Mohammad tested v2.0.0 on Windows: much better, still weak vs AYO, with
screenshot/settings/wake-word/hearing defects. v2.1.0 core targets
exactly those.

| Capability | AYO (heyayo.com) | Aegis v2.1.0 | Status |
|---|---|---|---|
| Platforms | Windows only | Windows / macOS (Intel+Apple Silicon) / Linux | pass (bundles), unverified (mac/Linux install) |
| Languages | English speech only | Arabic + English UI/TTS/STT, full RTL | unverified (Windows voice) |
| Price | Paid plans / credits | Free, open source (Apache-2.0), no mandatory keys | pass |
| Overlay UX | Polished floating assistant | Glass overlay, live states, streaming, cancel | unverified (visual on Windows) |
| Startup speed | Cloud-fast | Core answers health/WS/commands immediately; whisper model + Ollama probe run in background with queryable progress (`stt_status` downloading/loading/ready/error + percent in `/api/health`) | pass (tests), unverified (Windows timing) |
| Tool replies | Natural | Natural Arabic replies in the user's language (English if asked in English); latency/provider/resolution are metadata only, never reply text. «صور الشاشة» → «تم، صوّرت الشاشة» + thumbnail in result data | pass (tests), unverified (Windows screenshot) |
| Voice input | English voice | Push-to-talk Arabic/English; whisper **base** (~145MB) is now the default for better Arabic (tiny/small selectable in settings), downloads once in background, recording during download returns a clear Arabic notice with progress instead of hanging | unverified (Windows mic) |
| Wake word | Yes (English) | Opt-in openWakeWord, English-only, non-blocking enable, adjustable sensitivity, honest state (disabled/starting/listening/error + Arabic reason). **Arabic wake word missing**: no ready free local model exists and none is promised; alternatives are push-to-talk + global hotkey + hey_jarvis | unverified (Windows mic); Arabic wake word **missing** |
| Settings | Cloud account | Every accepted setting is validated, persisted in SQLite, applied immediately and re-applied after restart; unknown/fake options rejected with an Arabic reason; desired vs actual state reported separately (wake word, startup, STT) | pass (tests), unverified (Windows registry/hotkey) |
| Voice output | English | Arabic/English edge-tts in bundle; voice + rate settings actually applied and restored | unverified (audible Arabic) |
| Screen awareness | Yes | Short structured Arabic summary from OCR + active window (app/window, top visible lines), thumbnail in data, explicit Arabic failure, no hallucination | pass (tests), unverified (Windows OCR) |
| Computer control | Apps/sites/actions | Wide natural Arabic/English commands, confirmation for dangerous actions | pass (routing tests), unverified (Windows execution) |
| Multi-step chains | Some | «افتح كروم ثم صوّر الشاشة» runs sequentially with a visible plan event + per-step results; a sensitive step blocks everything until confirmed; a failed step stops the chain | pass (tests), unverified (Windows execution) |
| Routines/macros | Some | Teachable routines: «احفظ روتين صباحي: افتح كروم ثم صوّر الشاشة», «شغّل روتين صباحي», list/delete, SQLite storage, known commands only (unknown steps rejected), confirmation for dangerous steps, plan + per-step results | pass (tests), unverified (Windows execution) |
| Speed | Cloud-fast | Deterministic commands instant; no cloud probe before streaming, cached 0.8s Ollama probe, 30s first-token deadline; model replies still depend on provider | partial — free fallback can be slow |
| Model choice | Their cloud | Ollama local → optional BYOK → free fallback with Arabic-natural concise prompt. One-step optional background pull of **qwen2.5:1.5b** (~1GB; chosen over llama3.2:1b for clearly better Arabic at smaller size) via `/api/models/recommended/pull` or «نزّل موديل الذكاء المحلي», with progress status, never mandatory/blocking | pass (tests), unverified (real pull on Windows) |
| Memory | Cloud account | Local SQLite, searchable, deletable | pass (tests) |
| Plugins/MCP | Limited | Plugin loader exists; **MCP deferred** (not in v2.1.0): a safe MCP client needs per-server consent, tool allow-listing and confirmation UX design; shipping it rushed would weaken the confirmation model. Revisit after routines/chains prove out on Windows | missing (deferred, documented) |
| Signed installers | Yes | Unsigned (SmartScreen/Gatekeeper warnings) | missing (cost) |

## Acceptance gate before calling v2.1.0 "AYO-level"
On Mohammad's real Windows PC: install over the running version, zero
terminal windows, no forced always-on-top, core health answers while
the whisper base model is still downloading, «صور الشاشة» replies
«تم، صوّرت الشاشة» with a visible thumbnail (no raw ms/resolution
text), «افتح لي موقع ريديت» opens Reddit, «افتح الملفات على قرص الدي»
opens D:\, «شو على شاشتي؟» gives a short correct Arabic summary,
push-to-talk Arabic is transcribed (base model) and answered in Arabic
voice, wake word enables without freezing and reports its real state,
settings survive a restart, «احفظ روتين صباحي: افتح كروم ثم صوّر
الشاشة» then «شغّل روتين صباحي» runs both steps with a visible plan,
cancel stops a reply instantly, quit kills the core process.
