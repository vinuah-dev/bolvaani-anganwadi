# BolVaani Anganwadi — bolo, register apne aap bharega

**Voice-first registers for Anganwadi workers.** During a home visit the worker speaks one sentence in Hindi, Marathi, English or Hinglish. BolVaani fills the registers from it, reads the entry back so she can say "haan", checks the child's weight against the WHO growth standards, and flags low weights for her supervisor to review.

> Theme: **Healthcare access** · Built for *India Runs on Voice* (Scaler × Wispr Flow)
>
> **Live demo:** https://bolvaani-anganwadi.vercel.app · **Demo video:** https://youtu.be/AYGcyBVnHwY

```
"Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai."
        │
        ▼  speech-to-text in the browser (hi-IN / mr-IN / en-IN)
        ▼  extraction (rule-based parser; Claude if an API key is set)
        ▼  find Pari  →  read back  →  "haan"  or  "nahi, vazan 8.6 kilo"
        ▼
 Growth register: Pari · 8.5 kg · z −2.5 · underweight → flagged for review
 Immunisation:    MR-2 given today
 Ration:          due next month
```

---

## Contents

1. [Try it in 2 minutes](#1-try-it-in-2-minutes)
2. [Run it on your machine](#2-run-it-on-your-machine)
3. [How to use the app](#3-how-to-use-the-app)
4. [Things you can say](#4-things-you-can-say)
5. [Troubleshooting](#5-troubleshooting)
6. [What's inside](#6-whats-inside)
7. [Architecture and code map](#7-architecture-and-code-map)
8. [Tests](#8-tests)
9. [Third-party dependencies](#9-third-party-dependencies)
10. [Limits and roadmap](#10-limits-and-roadmap)

---

## 1. Try it in 2 minutes

1. Open **https://bolvaani-anganwadi.vercel.app** in **Chrome** (laptop or Android phone).
2. Tap **I agree** on the consent screen. Allow the microphone when the browser asks.
3. Pick a language at the top: **हिंदी**, **मराठी** or **English**.
4. **Press and hold** the orange mic and say:
   > *Sunita ki beti Pari, 2 saal, vazan saadhe aath kilo, aaj MR ka teeka laga, agle mahine ration lena hai*
5. Let go. The app reads the entry back and shows a card with Pari's details and a WHO growth gauge.
6. Say **"haan"** (or tap **Yes, save**). The entry is saved and Pari is flagged for review.
7. Open **Supervisor** at the bottom to see the flag on the dashboard.

No microphone? Type the same sentence in the box under the mic and press **Send**. Everything else works the same.

The app comes with **20 synthetic beneficiaries** (14 children, 3 pregnant and 3 lactating women across 2 centres). **No real personal data.** To start over, open Settings ⚙ → **Reset demo data**.

---

## 2. Run it on your machine

### With Docker (recommended)

```bash
git clone https://github.com/vinuah-dev/bolvaani-anganwadi.git
cd bolvaani-anganwadi
docker compose up --build
```

Open **http://localhost:8000** in Chrome or Edge. No keys and no `.env` file are needed.

### Without Docker

Needs Python 3.10 or newer. No packages are required.

```bash
python app/server.py
```

Then open **http://localhost:8000**.

### Optional: AI extraction with Claude

The built-in rule-based parser works without any key. To let Claude extract fields from messy speech instead:

```bash
cp .env.example .env      # then set ANTHROPIC_API_KEY in .env
docker compose up --build
```

If the key is missing or a call fails, the app falls back to the rule-based parser. Settings ⚙ shows which engine is active.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | empty | Turns on Claude extraction (optional) |
| `ANTHROPIC_MODEL` | `claude-opus-5-5` | Model used for extraction (`claude-haiku-5-5` is cheaper) |
| `PORT` / `HOST` | `8000` / `0.0.0.0` | Where the server listens |
| `BOLVAANI_DB` | `data/bolvaani.db` | SQLite database file |

> The microphone only works on `localhost` or over HTTPS. This is a browser rule.

---

## 3. How to use the app

The app has four screens, reached from the bottom bar on a phone or the left sidebar on a laptop.

### Speak (home)

| Part of the screen | What it does |
|---|---|
| **Orange mic** | **Hold** it while you speak and let go when you finish. Short pauses are fine. Or **tap** it once and speak; it stops by itself when you go quiet. |
| Status line + waveform | Shows *Hold and speak*, *Listening…* or *Understanding…* |
| Conversation | Your words on the right, the app's replies on the left. Every reply is also spoken aloud. |
| **Confirmation card** | Appears after you speak. Shows name, guardian, age, gender, weight, height, vaccines and ration. For children it also shows the **WHO gauge** (z-score with the −2 SD and −3 SD weights) and the **next follow-up**: pending doses, next dose, next weighing and the ration date. |
| **Yes, save** | Saves the entry. Saying "haan" does the same. |
| **Edit** | Opens a form to fix weight, height, vaccines or ration by hand. Unrealistic numbers are refused. The gauge and the read-back update before you save. |
| **Correct** | Opens the mic so you can say only the part to change, for example *nahi, vazan 8.6 kilo*. |
| **Cancel** | Drops the entry. Nothing is saved. |
| Type box | Type instead of speaking. |
| Quick buttons | *Whose vaccine is due?* and *Who is underweight?* ask the same questions you can ask by voice. |
| Today's overview | Entries today, children who need review, vaccines due this week, entries waiting to sync. |
| Quick actions | Jump to Beneficiaries, Registers, Follow-ups or Supervisor. |
| Due this week | Children to re-weigh, vaccines due (red = overdue) and ration due. |

**Nothing is saved without your confirmation.** After the read-back, the app listens for "haan" or a correction. You can also use the buttons.

### Beneficiaries

* Search by name or guardian, or tap the small mic to search by voice.
* Filter: **All · Child · Pregnant · Lactating**.
* Tap a card to open the **profile**: age, gender, date of birth, last weight, visits, growth status, next follow-up, weight-trend chart, vaccines given, ration history and the full visit history.

### Registers

Five registers fill themselves from the voice entries: **Growth, Immunisation, Ration, Women, Home visits**. Tap **Download CSV** to export the open register.

### Supervisor (read-only)

Entries today, total beneficiaries, children flagged for review, overdue vaccines, ration pending, voice entries, same-day recording rate, and entries waiting to sync. Below that: a chart of entries per day for each centre, the flagged list and the overdue vaccines. Supervisors can look but cannot change anything.

### Settings ⚙

* The engine in use (rule-based parser, or Claude when a key is set).
* **Reset demo data** reloads the 20 synthetic beneficiaries.
* **Delete data on this phone** clears the offline queue and settings in this browser.

### Working offline

* Speech recognition needs the internet; the app does not pretend otherwise. Without internet, the mic **records the audio** and says *"Entry save ho gayi hai. Internet aane par process hogi."* When you are back online, play the recording and say it again.
* If you confirm an entry while the server cannot be reached, it waits on the phone as **Pending sync** and syncs by itself later. It is never saved twice.

---

## 4. Things you can say

| Say | What happens |
|---|---|
| `Sunita ki beti Pari, 2 saal, vazan 8.5 kilo, aaj MR ka teeka laga, agle mahine ration lena hai` | Reads back, flags underweight (below WHO −2 SD), records MR-2, sets ration for next month |
| `सुनीता की बेटी परी वजन साढ़े आठ किलो` | Same in Devanagari; "साढ़े आठ" becomes 8.5 |
| `सुनीताची मुलगी परी वजन साडे आठ किलो` (Marathi selected) | Marathi parsing and a Marathi reply |
| `nahi, vazan 8.6 kilo` (while confirming) | Changes only the weight and reads back again |
| `haan` / `हाँ` / `होय` | Saves the entry |
| `Riya vazan 11 kilo` | Two children called Riya → "first or second?" → say `doosra` |
| `Kavita ki beti Riya vazan 12 kilo` | The guardian's name picks the right Riya |
| `Rekha ka beta Aman` | Weight missing → asks only for the weight |
| `Pari vazan 25 kilo` | Unrealistic → "Did you say 25 kilo? Please say it again" |
| `Seema ki beti Tara 8 mahine vazan 7.5 kilo` | Unknown child → "Add as a new child?" → `haan` |
| `Kavya 6 mahine ki garbhvati hai, vazan 52 kilo` | Unknown woman → "Add as a new pregnant woman?" → `haan` |
| `नई महिला सुमन, गर्भवती, 4 महीने, वजन 49 किलो` | Same, in Hindi |
| `Is hafte kiska teeka baaki hai?` | Speaks the children with vaccines due this week |
| `kitne bachon ka kam vazan hai` | Speaks the children flagged for review |
| `pichli entry hatao` | Undoes the last entry (within 5 minutes) |

Numbers can be digits, words or fractions: `saadhe`, `dedh`, `dhai`, `सवा`, `पौने`, `साढ़े`, `अडीच`, Devanagari digits, or "8 point 5".

---

## 5. Troubleshooting

| Problem | Fix |
|---|---|
| Mic button does nothing | Use **Chrome** or **Edge**. Firefox and some in-app browsers have no speech recognition; type in the box instead. |
| "Microphone permission was denied" | Allow the mic: click the lock icon next to the address bar → Microphone → Allow, then reload. |
| Listening stops before you finish | **Hold** the mic for the whole sentence; it keeps listening until you let go. |
| "I could not hear clearly" | Speak closer to the phone and say it again. Correct any misheard part by voice or with **Edit**. |
| Mic does not work on your own server | The browser only allows the mic on `localhost` or HTTPS. |
| Old screens after an update | Reload the page once (the app caches itself for offline use). |
| Your entries disappeared on the live demo | The Vercel demo keeps its database in `/tmp`, so it resets to the synthetic data now and then. Run it locally to keep data. |

---

## 6. What's inside

**Voice flow.** Hold-to-speak or tap-to-speak mic, interim transcript, spoken read-back in the selected language, hands-free listening for "haan" or a correction, and buttons for every voice action. On Android the recogniser keeps the microphone to itself, and words it has not marked final are still kept.

**Error handling**
* *Noise:* near-certain noise is rejected ("Awaaz saaf nahi aayi…"). Everything else is read back before it is saved.
* *Misheard numbers:* values outside realistic ranges (or beyond ±5 SD) trigger a re-ask; the Edit form refuses them too.
* *Accents and mixed language:* Devanagari and romanised input; Hindi, Marathi and English number words and fractions.
* *Names:* fuzzy matching in both scripts; an exact name beats a near miss (Riya vs Priya); the guardian's name breaks ties; otherwise the app asks "pehla / doosra". An entry about a woman never matches a child.
* *Missing info:* asks only for the missing field.
* *Switching person:* starting a sentence about someone else drops the earlier question.
* *Undo:* "pichli entry hatao".

**Growth monitoring.** Weight-for-age z-scores from the **WHO Child Growth Standards (2006) LMS tables**, by sex and exact age, 0–60 months. Below −2 SD is *underweight* (yellow), below −3 SD is *severe* (red). This is a **flag for review, not a diagnosis**. The tables are in `app/data/who_wfa_lms.json`, and the tests check the published cut-offs (girls at 24 months: 8.1 / 9.0 kg; boys: 8.6 / 9.7 kg).

**Follow-ups.** Doses already due but not given, the next scheduled dose (simplified UIP schedule), next weighing (30 days) and next ration date.

**Languages.** UI and spoken replies in Hindi, Marathi and English. Recognition in `hi-IN`, `mr-IN`, `en-IN`.

**Privacy.** Consent screen before the mic is used; synthetic data only; read-only supervisor view; "Delete data on this phone"; no keys or personal data in the repo.

---

## 7. Architecture and code map

```
Browser (PWA)                                   Server (Python standard library + SQLite)
───────────────────────────────                 ─────────────────────────────────────────
Web Speech API  ─ transcript ─▶  POST /api/interpret ─▶ parser.py (rules) │ llm.py (Claude, optional)
speechSynthesis ◀─ reply text ─                         replies.py (matching + hi/mr/en replies)
Edit form       ─ fields ─────▶  POST /api/preview      growth.py (WHO z-scores), schedule.py
IndexedDB outbox ─ POST /api/entries (client_id) ─▶     db.py (beneficiaries, entries, vaccinations)
IndexedDB audio (offline)        GET /api/due, /api/registers/*, /api/dashboard, /api/beneficiaries
Service worker (app shell)
```

| Path | Purpose |
|---|---|
| `app/server.py` | HTTP server, JSON API, static files, conversation state machine |
| `app/parser.py` | Rule-based extraction and intent detection (Hinglish, Hindi, Marathi) |
| `app/llm.py` | Optional Claude extraction with JSON-schema output; falls back to rules |
| `app/replies.py` | Spoken replies in 3 languages; beneficiary matching |
| `app/growth.py` | WHO weight-for-age z-scores |
| `app/schedule.py` | Simplified immunisation schedule, dues and follow-ups |
| `app/db.py` | SQLite schema, synthetic seed data, registers, dashboard |
| `app/wsgi.py` | Runs the same handler as a WSGI app for serverless hosting (Vercel) |
| `app/static/` | The PWA: `index.html`, `app.js`, `i18n.js`, `style.css`, `sw.js` |
| `docs/` | Pitch deck (PDF and HTML source) and demo script |
| `tests/` | Unit and end-to-end API tests |

**API**

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/interpret` | One utterance in, next conversation state and reply out |
| POST | `/api/preview` | Re-check hand-edited fields (nothing is saved) |
| POST | `/api/entries` | Save a confirmed entry (idempotent on `client_id`) |
| POST | `/api/undo` | Undo the last entry (within 5 minutes) |
| POST | `/api/reset` | Reload the synthetic demo data |
| GET | `/api/beneficiaries`, `/api/beneficiaries/{id}` | List, or one profile with history and follow-up |
| GET | `/api/due`, `/api/flagged`, `/api/dashboard` | Due this week, flagged children, supervisor numbers |
| GET | `/api/registers/{growth\|immunisation\|ration\|women\|visits}` | Register rows |
| GET | `/api/health`, `/api/config` | Health check; languages and active engine |

**Deployment.** `Dockerfile` + `compose.yaml` for local and server use. On Vercel, `app/server.py` is the entrypoint (it exposes a WSGI `app` when `VERCEL` is set), and `vercel.json` ships the WHO tables and static files with the function.

---

## 8. Tests

```bash
python -m unittest discover -s tests -v
```

32 tests: parser (numbers, fractions, scripts, intents), WHO cut-offs, and end-to-end API flows (read-back, correction, save, duplicate sync, undo, two Riyas, new child, new pregnant woman, hand edits, follow-ups, registers, dashboard, Marathi).

---

## 9. Third-party dependencies

| Dependency | Used for | Cost | Risk and fallback |
|---|---|---|---|
| Browser Web Speech API (Chrome/Edge → Google/Microsoft speech service) | Speech-to-text | Free to us | Needs internet; the vendor may change it. Plan: Bhashini or Sarvam STT on the server. Today: offline audio capture and typing |
| Browser speechSynthesis | Spoken replies | Free | Marathi voice depends on the device; falls back to a Hindi voice |
| Anthropic Claude API (optional) | Better extraction from messy speech | Per token | Off by default; the rule-based parser works without it |
| WHO Child Growth Standards | z-scores | Free, public | Bundled, works offline |

---

## 10. Limits and roadmap

**Limits**
* Recognition quality depends on the browser's speech service; rural accents and Bhojpuri are not separately tuned.
* Offline audio is kept, but turning it into text still needs the worker to say it again once online.
* The immunisation schedule is simplified for the demo. This is not a clinical tool.
* Poshan Tracker integration is not built; the data model keeps compatible fields for a future authorised integration.

**Roadmap:** server-side Indian-language STT (Bhashini / Sarvam) so offline audio is transcribed automatically · on-device recognition · WHO height and MUAC checks · Bengali, Tamil, Telugu · authorised Poshan Tracker integration · supervisor review workflow.
