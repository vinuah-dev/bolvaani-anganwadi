# Demo video script (max 3:00)

Record a screen capture of Chrome at phone width (DevTools → device toolbar → 390×844), with your mic on.
Speak the lines in **bold** into the app. Keep the app's spoken replies audible. Upload to YouTube as **Unlisted**.

Before recording: open http://localhost:8000, accept the consent screen, Settings ⚙ → **Reset demo data**, language **हिंदी**.

| Time | On screen | Narration / what you say |
|---|---|---|
| 0:00–0:20 | Home screen | "India has 14 lakh Anganwadi centres. Each worker writes every visit twice — in paper registers and again in an app built for typing. BolVaani lets her just speak." |
| 0:20–0:50 | Hold mic | **"Sunita ki beti Pari, 2 saal, vazan saadhe aath kilo, aaj MR ka teeka laga, agle mahine ration lena hai."** Let the app read it back. Point at the card: weight, MR, ration, yellow *कम वज़न* chip with WHO cut-offs. |
| 0:50–1:05 | Correction | App is listening for confirmation → say **"nahi, vazan 8.6 kilo"**. Only the weight changes; it reads back again. |
| 1:05–1:20 | Confirm | Say **"haan"**. App speaks: saved, flagged for review, shows on supervisor dashboard. Point at MR-2 recorded. |
| 1:20–1:40 | Two Riyas | Hold mic: **"Riya vazan 11 kilo"** → app asks *pehla ya doosra*. Say **"doosra"**. Then say **"haan"**. |
| 1:40–1:55 | Noise / wrong number | Hold mic: **"Sunita ki beti Pari vazan 25 kilo"** → app: "Vazan 25 kilo bola? Kripya dobara batayein." Say **"8.6"**, then tap ✕ Cancel. |
| 1:55–2:10 | Voice question | Hold mic: **"Is hafte kiska teeka baaki hai?"** → app speaks the list. |
| 2:10–2:25 | Marathi | Switch language to मराठी. Hold mic: **"सुनीताची मुलगी परी वजन साडे आठ किलो"** → Marathi read-back. Cancel. |
| 2:25–2:45 | Supervisor tab | Show read-only dashboard: entries per day, Pari in *flagged for review*, overdue vaccines. "Flags are for review, not diagnosis — WHO weight-for-age standards." |
| 2:45–3:00 | Offline (optional) | DevTools → Network → Offline. Badge turns *ऑफ़लाइन*; hold mic and speak → "Entry save ho gayi hai. Internet aane par process hogi." Close: "Bolo, register apne aap bharega. Runs with docker compose up, no keys needed." |

Tips
* If the mic mishears, just correct by voice — that is part of the demo.
* Keep under 3:00; YouTube links longer than 3 minutes are rejected.
* Use only the synthetic names above. Do not record real beneficiaries.
