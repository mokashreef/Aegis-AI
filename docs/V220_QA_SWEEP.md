# Aegis AI v2.2.0 — QA sweep (generic, open-source for everyone)

Aegis is a general public app. No individual's name, sites, or links are
hardcoded; personal shortcuts are per-user settings (`favorite_sites`).

| Area | Checked | Fixed in v2.2.0 | Honest limit |
|---|---|---|---|
| Unknown site names | Arabic personal/brand names | Fuzzy normalized matching + user favorites + suggestion reply (URL/search/save favorite), never raw failure | Needs user's real Windows test |
| Simple questions | date/time/identity/greeting | Deterministic instant replies, never reach the model | — |
| Arabic-spoken apps | e.g. «انتيجرافيتي» → Antigravity | General Arabic→Latin transliteration + fuzzy index match; never executes raw text; candidates on miss | Index quality varies by install |
| UI intents | «محادثة جديدة» / clear chat | `ui_action` event end-to-end | — |
| Installer | One-Click builder | Removed from app + API (was broken in bundle, raw Temp error) | Official installer = release package |
| Technical data | provider/model/latency in bubbles | Developer mode resets OFF on upgrade (versioned key); raw errors/paths sanitized | Developer mode still available opt-in |
| Duplicate bubbles | failure bubble + card, error+stream_end | Short pointer bubble, dedup in WS hook | — |
| TTS | first word only, Piper→edge invalid voice, preview 500 | Full-duration playback, unique temp file, Piper falls back to edge voice, preview 503 Arabic, SAPI injection fixed | Audibility needs Windows test |
| Wake word | start/stop flapping, tray toggle | Lock + generation token, pending-start cancel, tray `is_running()`, chosen model only | English-only models; no free Arabic model |
| STT | 0 chars, VAD dead in UI | VAD loop starts after recorder; retry without VAD; language preference; unique temp file | Mic quality varies |
| Settings | theme system 400, STT key rejected, rate 0% | Contract fixed + aliases + favorite_sites | Global hotkey change still needs restart honesty check on Windows |
| Memory panel | empty query showed nothing | Empty = latest | — |
| Quick actions | disabling all resurrected defaults | Explicit list respected | — |
| Action cards | raw English tool names/URLs | Localized titles for all tools; raw summary hidden unless developer mode | — |

Tests: pytest 280 passed, 7 skipped; frontend build (tsc+vite) green.
Windows behavior (voice audibility, wake word, mic, window) remains
unverified until tested on a real Windows machine.
