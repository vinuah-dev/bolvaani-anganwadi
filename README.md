# BolVaani Anganwadi — bolo, register apne aap bharega

**Voice-first registers for Anganwadi workers.** A worker speaks one sentence in Hindi, Marathi or code-mixed Hinglish during a home visit. BolVaani turns it into structured register entries, reads the entry back for a spoken "haan", checks the child's weight against WHO growth standards, and flags low weights for supervisor review.

> Theme: **Healthcare access**. Built for the *India Runs on Voice* hackathon (Scaler × Wispr Flow).

```
"Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai."
        │
        ▼  speech-to-text (browser, hi-IN / mr-IN / en-IN)
        ▼  extraction (rule-based parser, or Claude if a key is set)
        ▼  match beneficiary  →  read back  →  "haan" / "nahi, vazan 8.8 kilo"
        ▼
 Growth register: Pari · 8.5 kg · z −2.5 · underweight (flag for review)
 Immunisation:    MR-2 given today
 Ration:          due next month
```

## Run it

```bash
docker compose up --build
```

Open **http://localhost:8000** in **Chrome or Edge** (desktop or Android). That's it — no keys, no `.env`.

* The microphone works on `localhost` or HTTPS only (browser rule).
* Speech recognition uses the browser's built-in Web Speech API (Chrome/Edge). Firefox has none — you can still type in the box under the mic.
* The app ships with **20 synthetic beneficiaries** (14 children, 3 pregnant, 3 lactating women across 2 centres) so the demo works immediately. **No real personal data.**

Without Docker: `python app/server.py` (Python 3.10+, no packages needed).

**Live demo:** https://bolvaani-anganwadi.vercel.app (Vercel). On serverless hosting the demo database lives in `/tmp`, so it resets to the synthetic data on every cold start and is not shared between instances. `app/wsgi.py` adapts the same request handler to WSGI for this; `vercel.json` ships the WHO tables and static files with the function.

### Optional: AI extraction

```bash
cp .env.example .env   # then set ANTHROPIC_API_KEY
docker compose up --build
```

With a key, Claude extracts fields from the transcript (structured JSON output). Without one — or if the call fails — the built-in rule-based parser does it. The UI shows which engine is active in Settings.

## Try these (hold the mic, or type)

| Say | What happens |
|---|---|
| `Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai` | Reads back, flags underweight (WHO −2 SD), records MR-2, sets ration due |
| `सुनीता की बेटी परी वजन साढ़े आठ किलो` | Same in Devanagari; "साढ़े आठ" → 8.5 |
| `सुनीताची मुलगी परी वजन 8.5 किलो` (Marathi mode) | Marathi parsing and Marathi reply |
| `nahi, vazan 8.8 kilo` (while confirming) | Changes only the weight, reads back again |
| `haan` / `हाँ` / `होय` | Saves the entry |
| `Riya vazan 11 kilo` | Two Riyas → "first or second?" → say `doosra` |
| `Pari vazan 25 kilo` | Unrealistic → "Did you say 25 kilo? Please say again" |
| `Rekha ka beta Aman` | Missing weight → asks only for the weight |
| `Seema ki beti Tara 8 mahine vazan 7.5 kilo` | Unknown child → "Add as new?" |
| `Is hafte kiska teeka baaki hai?` | Speaks the list of children with vaccines due |
| `kitne bachon ka kam vazan hai` | Speaks the flagged children |
| `pichli entry hatao` | Undoes the last entry (within 5 minutes) |

## What's in the prototype

**Voice flow (Home)** — hold-to-speak mic with live level meter and interim transcript → server interprets → spoken read-back in the selected language → hands-free listening for "haan"/correction → save. Buttons mirror every voice action.

**Error handling**
* *Noise*: results with recogniser confidence < 0.7 are rejected ("Awaaz saaf nahi aayi…"); nothing low-confidence is saved without confirmation.
* *Misheard numbers*: weight and height are read back separately; values outside realistic ranges or beyond ±5 SD trigger a re-ask.
* *Accents / mixed language*: accepts Devanagari and romanised input, Hindi/Marathi/English number words, fractions (`saadhe`, `dedh`, `dhai`, `साढ़े`, `अडीच`), Devanagari digits, "8 point 5".
* *Names*: fuzzy matching in both scripts; guardian name disambiguates; ties are asked as "pehla / doosra".
* *Missing info*: asks only for the missing field.
* *Undo*: "pichli entry hatao".

**Offline-first**
* Speech recognition and AI extraction need internet — the app never pretends otherwise.
* Offline, the mic records **raw audio** (MediaRecorder → IndexedDB) and says "Entry save ho gayi hai. Internet aane par process hogi." Back online, the worker plays each recording and says it again.
* A confirmed entry that can't reach the server goes to an **outbox** in IndexedDB marked *Pending sync*, and syncs automatically (idempotent `client_id`, so retries never duplicate).
* A service worker caches the app shell so it opens without a connection.

**Growth monitoring** — weight-for-age z-scores computed with the **WHO Child Growth Standards (2006) LMS tables**, by sex and exact age (from date of birth), 0–60 months. Below −2 SD → *underweight* (yellow); below −3 SD → *severe* (red). It is a **flag for review, not a diagnosis**. Tables in `app/data/who_wfa_lms.json`; unit tests check the published cut-offs (girls 24 m: 8.1 / 9.0 kg; boys 24 m: 8.6 / 9.7 kg).

**Registers** — Growth, Immunisation (doses resolved against a simplified UIP schedule), Ration, Women (pregnant/lactating), Home visits.

**Supervisor dashboard (read-only)** — entries per centre per day, flagged measurements, overdue vaccines, ration pending, voice entries, same-day recording rate, pending-sync count on this device.

**Languages** — UI and spoken replies in Hindi, Marathi, English. Recognition languages `hi-IN`, `mr-IN`, `en-IN` (Bhojpuri speakers use Hindi mode).

**Privacy** — consent screen before the mic is used; synthetic data only; "Delete data on this phone" clears IndexedDB/localStorage; "Reset demo data" reseeds the server; supervisor view is read-only; no keys or personal data in the repo.

## Architecture

```
Browser (PWA)                                   Server (Python stdlib, SQLite)
───────────────────────────────                 ────────────────────────────────────
Web Speech API  ─ transcript ─▶  POST /api/interpret ─▶ parser.py (rules) │ llm.py (Claude, optional)
speechSynthesis ◀─ reply text ─                         replies.py (match + hi/mr/en replies)
IndexedDB outbox ─ POST /api/entries (client_id) ─▶     db.py (entries, vaccinations)
IndexedDB audio (offline)                               growth.py (WHO LMS z-scores)
Service worker (app shell)       GET /api/due, /registers/*, /dashboard, /beneficiaries
```

| Path | Purpose |
|---|---|
| `app/server.py` | HTTP server, JSON API, static files, conversation state machine |
| `app/parser.py` | Rule-based extraction + intent detection (Hinglish, Hindi, Marathi) |
| `app/llm.py` | Optional Claude extraction with JSON-schema output, falls back to rules |
| `app/replies.py` | Spoken replies in 3 languages; beneficiary matching |
| `app/growth.py` | WHO weight-for-age z-scores |
| `app/schedule.py` | Simplified immunisation schedule for "due this week" |
| `app/db.py` | SQLite schema, synthetic seed, registers, dashboard |
| `app/static/` | PWA: `index.html`, `app.js`, `i18n.js`, `style.css`, `sw.js` |
| `tests/` | 27 unit + end-to-end API tests |

## Tests

```bash
python -m unittest discover -s tests -v
```

## Third-party dependencies

| Dependency | Used for | Cost | Risk / fallback |
|---|---|---|---|
| Browser Web Speech API (Chrome/Edge → Google/Microsoft speech service) | Speech-to-text | Free to us | Needs internet; vendor may change it. Plan: Bhashini or Sarvam STT server-side. Fallback today: offline audio capture + typing |
| Browser speechSynthesis | Spoken replies | Free | Marathi voice depends on device; falls back to Hindi voice |
| Anthropic Claude API (optional) | Better extraction on messy speech | Per-token | Off by default; rules work without it |
| WHO Child Growth Standards | z-scores | Free, public | Bundled offline |

## Limits (honest)

* Speech recognition quality depends on the browser's speech service; rural accents and Bhojpuri are not separately tuned.
* Offline audio is kept, but turning it into text still needs the worker to re-speak it when online (server-side STT is on the roadmap).
* The immunisation schedule is simplified for the demo; it is not a clinical tool.
* Poshan Tracker integration is not built; the data model keeps fields compatible for a future authorised integration.

## Roadmap

Server-side Indian-language STT (Bhashini / Sarvam) so offline audio is transcribed automatically · on-device recognition · growth charts · CSV/PDF export · Bengali, Tamil, Telugu · authorised Poshan Tracker integration · supervisor review workflow.
