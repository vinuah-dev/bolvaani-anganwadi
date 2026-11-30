/* BolVaani Anganwadi – voice-first client.
 * Speech-to-text: browser Web Speech API (no key). Text-to-speech: speechSynthesis.
 * Offline: transcripts/audio are kept in IndexedDB; confirmed entries queue in an outbox and sync later.
 */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const icon = (id, cls = "") => `<svg class="${cls}"><use href="#i-${id}"/></svg>`;

  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  const S = {
    lang: store.get("bv_lang", "hi"),
    state: "idle",
    pending: {},
    beneficiary: null,
    preview: null,
    config: { llm: false },
    autoListens: 0,
  };
  const T = () => window.I18N[S.lang];
  const locale = () => ({ hi: "hi-IN", mr: "mr-IN", en: "en-IN" }[S.lang]);

  // ---------- i18n ----------
  function applyI18n() {
    document.documentElement.lang = S.lang;
    $$("[data-t]").forEach((el) => { const v = T()[el.dataset.t]; if (v !== undefined) el.textContent = v; });
    $$("[data-tp]").forEach((el) => { el.placeholder = T()[el.dataset.tp] || ""; });
    $$(".langSelect").forEach((s) => { s.value = S.lang; });
    const note = S.config.llm ? `${T().aiOn} · ${S.config.model}` : T().aiOff;
    $("#engineNote").textContent = note;
    $("#engineNote2").textContent = note;
    $("#todayLabel").textContent = new Date().toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long" });
    updateNet();
  }

  // ---------- network + IndexedDB ----------
  let idb;
  function openDb() {
    return new Promise((resolve) => {
      try {
        const req = indexedDB.open("bolvaani", 1);
        req.onupgradeneeded = () => {
          req.result.createObjectStore("outbox", { keyPath: "client_id" });
          req.result.createObjectStore("recordings", { keyPath: "id" });
        };
        req.onsuccess = () => { idb = req.result; resolve(idb); };
        req.onerror = () => resolve(null);
      } catch { resolve(null); }
    });
  }
  function tx(storeName, mode, fn) {
    return new Promise((resolve) => {
      if (!idb) return resolve(mode === "readonly" ? [] : null);
      try {
        const t = idb.transaction(storeName, mode);
        const st = t.objectStore(storeName);
        const r = fn(st);
        t.oncomplete = () => resolve(r && r.result !== undefined ? r.result : null);
        t.onerror = () => resolve(null);
      } catch { resolve(null); }
    });
  }
  const dbAll = (s) => tx(s, "readonly", (st) => st.getAll());
  const dbPut = (s, v) => tx(s, "readwrite", (st) => st.put(v));
  const dbDel = (s, k) => tx(s, "readwrite", (st) => st.delete(k));

  async function api(path, body) {
    const opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const res = await fetch(path, opts);
    if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status });
    return res.json();
  }

  async function updateNet() {
    const out = (await dbAll("outbox")) || [];
    const online = navigator.onLine;
    $$(".netBadge").forEach((b) => {
      b.textContent = (online ? T().online : T().offline) + (out.length ? ` · ${out.length} ${T().pendingSync}` : "");
      b.classList.toggle("off", !online || out.length > 0);
    });
    renderOutbox(out);
    renderRecordings();
  }

  async function syncOutbox() {
    if (!navigator.onLine) return;
    const items = (await dbAll("outbox")) || [];
    for (const item of items) {
      try {
        await api("/api/entries", item);
        await dbDel("outbox", item.client_id);
      } catch (e) {
        if (e.status === 400) await dbDel("outbox", item.client_id); // unrecoverable; drop
        break;
      }
    }
    updateNet();
    if (items.length) refreshHome();
  }

  function renderOutbox(items) {
    $("#outboxBox").classList.toggle("hidden", !items.length);
    $("#outboxCount").textContent = items.length;
    $("#outboxList").innerHTML = items.map((i) =>
      `<li><span>${esc(i.display || "")}</span><span class="tag">${esc(T().pendingSync)}</span></li>`).join("");
  }

  async function renderRecordings() {
    const recs = ((await dbAll("recordings")) || []).sort((a, b) => a.id.localeCompare(b.id));
    $("#offlineBox").classList.toggle("hidden", !recs.length);
    $("#recList").innerHTML = recs.map((r) => `
      <li data-id="${esc(r.id)}">
        <span>${esc(new Date(r.time).toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" }))} ${r.text ? "· " + esc(r.text) : ""}</span>
        <span class="row">
          ${r.audio ? `<button class="btn" data-act="play">${icon("play")}${esc(T().play)}</button>` : ""}
          <button data-act="redo" class="btn primary">${icon(r.text ? "check" : "mic")}${esc(r.text ? T().send : T().redo)}</button>
          <button class="btn" data-act="del" aria-label="${esc(T().remove)}">${icon("trash")}</button>
        </span>
      </li>`).join("");
  }

  $("#recList").addEventListener("click", async (ev) => {
    const btn = ev.target.closest("button"); if (!btn) return;
    const id = btn.closest("li").dataset.id;
    const rec = ((await dbAll("recordings")) || []).find((r) => r.id === id);
    if (!rec) return;
    if (btn.dataset.act === "play" && rec.audio) new Audio(URL.createObjectURL(rec.audio)).play();
    if (btn.dataset.act === "del") { await dbDel("recordings", id); renderRecordings(); }
    if (btn.dataset.act === "redo") {
      if (!navigator.onLine) return toast(T().offline);
      if (rec.text) { await dbDel("recordings", id); renderRecordings(); handleText(rec.text, 1, rec.time); }
      else { await dbDel("recordings", id); renderRecordings(); if (rec.audio) new Audio(URL.createObjectURL(rec.audio)).play(); startListening("entry"); }
    }
  });

  // ---------- text-to-speech ----------
  function pickVoice() {
    const voices = window.speechSynthesis ? speechSynthesis.getVoices() : [];
    const want = T().speechLang;
    return voices.find((v) => v.lang === want) || voices.find((v) => v.lang.startsWith(want.slice(0, 2)))
      || (S.lang === "mr" ? voices.find((v) => v.lang.startsWith("hi")) : null) || null;
  }
  function speak(text) {
    return new Promise((resolve) => {
      if (!text || !window.speechSynthesis) return resolve();
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = T().speechLang;
      const v = pickVoice(); if (v) { u.voice = v; u.lang = v.lang; }
      u.rate = 0.95;
      let done = false;
      const finish = () => { if (!done) { done = true; resolve(); } };
      u.onend = finish; u.onerror = finish;
      setTimeout(finish, Math.min(30000, 2500 + text.length * 95));
      speechSynthesis.speak(u);
    });
  }

  // ---------- listening animation ----------
  // The recogniser must own the microphone: on Android a second getUserMedia stream (for a level meter)
  // starves speech recognition, so the waveform is driven by the recogniser's own speech events instead.
  let meterTimer = 0, speaking = false;
  const wave = $("#wave");
  function startMeter() {
    wave.classList.add("on");
    clearInterval(meterTimer);
    meterTimer = setInterval(() => {
      wave.style.setProperty("--lvl", (speaking ? 0.45 + Math.random() * 0.55 : 0.08 + Math.random() * 0.1).toFixed(2));
    }, 110);
  }
  function stopMeter() {
    clearInterval(meterTimer); speaking = false;
    wave.classList.remove("on");
    wave.style.setProperty("--lvl", "0");
  }

  function setMicLive(on) {
    $("#micBtn").classList.toggle("live", on);
    $("#micStage").classList.toggle("live", on);
  }
  function setHint(text) { $("#micHint").textContent = text; }

  // ---------- speech recognition ----------
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null, listening = false, pressStart = 0, holding = false, listenMode = "entry", auto = false;
  let forceAudio = false; // speech service unreachable: record raw audio instead
  // One "utterance" can span several recogniser sessions: while the button is held, a session that ends on a
  // pause is restarted and the text is accumulated. The text is sent once, when listening really stops.
  let heard = "", interimText = "", minConf = 1, fatal = false;

  function startListening(mode = "entry", isAuto = false) {
    if (!consented()) return showConsent();
    if ((!navigator.onLine || forceAudio) && mode === "entry") return isAuto ? null : startOfflineRecording();
    if (!SR) { setReply(T().noSpeechApi); $("#typeInput").focus(); return; }
    if (listening) return;
    if (window.speechSynthesis) speechSynthesis.cancel();
    listenMode = mode; auto = isAuto;
    heard = ""; interimText = ""; minConf = 1; fatal = false;
    $("#transcript").textContent = "";
    setMicLive(true);
    setHint(T().listening);
    startMeter();
    startSession();
  }

  function startSession() {
    rec = new SR();
    rec.lang = T().speechLang;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.continuous = false;
    rec.onspeechstart = () => { speaking = true; };
    rec.onspeechend = () => { speaking = false; };
    rec.onresult = (ev) => {
      let interim = "";
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const r = ev.results[i];
        if (r.isFinal) {
          heard = `${heard} ${r[0].transcript}`.trim();
          if (r[0].confidence > 0) minConf = Math.min(minConf, r[0].confidence);
        } else interim += r[0].transcript;
      }
      interimText = interim.trim();
      $("#transcript").textContent = `${heard} ${interimText}`.trim();
    };
    rec.onerror = (ev) => {
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") { fatal = true; setReply(T().micBlocked); }
      else if (ev.error === "network") { fatal = true; forceAudio = true; setReply(`${T().offline}: ${T().holdToSpeak}`); }
      else if (ev.error === "audio-capture") { fatal = true; setReply(T().micBlocked); }
    };
    rec.onend = () => {
      // Android often ends a session at a pause, or without marking the last words final.
      if (interimText) { heard = `${heard} ${interimText}`.trim(); interimText = ""; }
      if (holding && !fatal && listenMode === "entry") {
        try { startSession(); return; } catch { /* fall through and finish */ }
      }
      finishListening();
    };
    try { rec.start(); listening = true; } catch { listening = false; finishListening(); }
  }

  function finishListening() {
    listening = false; stopMeter(); setMicLive(false);
    if (!$("#micBtn").classList.contains("busy")) setHint(S.state === "confirming" ? T().tapToConfirm : T().holdToSpeak);
    const text = heard.trim();
    heard = "";
    if (!text) {
      if (auto) S.autoListens++;
      else if (!fatal) setReply(T().noSpeech);
      return;
    }
    if (listenMode === "search") { $("#searchInput").value = text; renderPeople(); return; }
    handleText(text, minConf);
  }
  function stopListening() { holding = false; if (rec && listening) rec.stop(); }

  // Offline: keep the raw audio so nothing is lost.
  let mediaRec = null, chunks = [];
  async function startOfflineRecording() {
    if (mediaRec) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      chunks = [];
      mediaRec = new MediaRecorder(stream);
      mediaRec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      mediaRec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        const blob = new Blob(chunks, { type: mediaRec.mimeType || "audio/webm" });
        mediaRec = null;
        setMicLive(false); setHint(T().holdToSpeak);
        if (blob.size > 0) {
          await dbPut("recordings", { id: `${Date.now()}`, time: new Date().toISOString(), audio: blob, lang: S.lang });
          setReply(T().offlineRecorded); speak(T().offlineRecorded); renderRecordings();
        }
      };
      mediaRec.start();
      setMicLive(true);
      setHint(T().listening);
    } catch { setReply(T().micBlocked); }
  }

  const mic = $("#micBtn");
  mic.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    try { mic.setPointerCapture(e.pointerId); } catch { /* not supported */ }
    pressStart = Date.now(); holding = true; S.autoListens = 0;
    if (listening) auto = false; // took over an automatic listen
    startListening("entry");
  });
  const release = () => {
    if (!pressStart) return;
    const held = Date.now() - pressStart; pressStart = 0; holding = false;
    if (mediaRec && mediaRec.state === "recording") {
      // A tap records for up to 8 seconds; holding records until release.
      if (held < 600) setTimeout(() => mediaRec && mediaRec.state === "recording" && mediaRec.stop(), 8000);
      else mediaRec.stop();
      return;
    }
    if (held < 600) return; // a tap: let the recogniser stop on silence
    stopListening();
  };
  mic.addEventListener("pointerup", release);
  mic.addEventListener("pointercancel", release);
  mic.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("keydown", (e) => { if (e.code === "Space" && document.activeElement === document.body) { e.preventDefault(); if (!listening) startListening("entry"); } });
  $("#searchMic").addEventListener("click", () => startListening("search"));

  // ---------- conversation thread ----------
  function addMsg(role, text, tone = "") {
    if (!text) return;
    const th = $("#thread");
    $("#threadEmpty").classList.add("hidden");
    const el = document.createElement("div");
    el.className = `msg ${role} ${tone}`;
    el.innerHTML = role === "bot" ? `<span class="av">${icon(tone === "good" ? "check" : "spark")}</span><span>${esc(text)}</span>` : esc(text);
    th.appendChild(el);
    while (th.querySelectorAll(".msg").length > 12) th.querySelector(".msg").remove();
    th.scrollTop = th.scrollHeight;
  }
  function setReply(text, tone = "") { if (text) addMsg("bot", text, tone); }
  function clearThread() { $$("#thread .msg").forEach((m) => m.remove()); $("#threadEmpty").classList.remove("hidden"); }

  function localIso(d = new Date()) {
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  async function handleText(text, confidence = 1, recordedAt = null) {
    if (!text) return;
    // Hindi/Marathi recognition often reports modest confidence; the read-back is the real check, so only
    // near-certain noise is rejected here.
    if (confidence > 0 && confidence < 0.3) { addMsg("me", text); setReply(T().noisy); await speak(T().noisy); return; }
    addMsg("me", text);
    $("#transcript").textContent = "";
    $("#micBtn").classList.add("busy");
    setHint(T().thinking);
    let r;
    try {
      r = await api("/api/interpret", { text, lang: S.lang, state: S.state, pending: S.pending });
    } catch {
      // No server: keep the transcript so it can be processed later.
      await dbPut("recordings", { id: `${Date.now()}`, time: recordedAt || new Date().toISOString(), text, lang: S.lang });
      $("#micBtn").classList.remove("busy");
      setReply(T().offlineRecorded); speak(T().offlineRecorded); renderRecordings();
      setHint(T().holdToSpeak);
      return;
    }
    $("#micBtn").classList.remove("busy");
    S.state = r.state; S.pending = r.pending || {};
    if (recordedAt) S.pending.recorded_at = recordedAt;
    S.beneficiary = r.beneficiary || null; S.preview = r.preview || null;
    if (r.state === "save") return saveEntry();
    if (r.created) toast(T().created);
    S.editing = false;
    if (r.state === "idle") S.edited = false;
    renderCard(r);
    renderChoices(r);
    setReply(r.reply);
    if (r.data && r.intent === "query_due") renderDue(r.data);
    setHint(S.state === "confirming" ? T().tapToConfirm : T().holdToSpeak);
    await speak(r.reply);
    if (["confirming", "asking", "choosing", "new"].includes(S.state) && S.autoListens < 2) startListening("entry", true);
  }

  async function saveEntry() {
    const p = S.pending, b = S.beneficiary;
    const body = {
      beneficiary_id: p.beneficiary_id, fields: p.fields, transcript: p.transcript, lang: S.lang,
      source: (p.source || "rules") + (S.edited ? "+edit" : ""), client_id: (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`),
      recorded_at: p.recorded_at ? localIso(new Date(p.recorded_at)) : localIso(),
    };
    const preview = S.preview;
    resetConvo();
    try {
      const r = await api("/api/entries", body);
      renderSaved(r.beneficiary, r.entry);
      setReply(r.reply, "good"); await speak(r.reply);
      refreshHome();
    } catch {
      body.display = `${b ? nameOf(b) : ""} · ${p.fields && p.fields.weight_kg ? p.fields.weight_kg + " kg" : ""}`;
      await dbPut("outbox", body);
      let msg = T().offlineQueued;
      if (preview && preview.flag !== "normal") msg += " " + T().offlineFlag;
      setReply(msg); await speak(msg);
      updateNet();
    }
  }

  function resetConvo() {
    S.state = "idle"; S.pending = {}; S.beneficiary = null; S.preview = null; S.autoListens = 0;
    S.editing = false; S.edited = false; S.card = null;
    $("#card").classList.add("hidden"); $("#choices").classList.add("hidden");
    setHint(T().holdToSpeak);
  }

  // ---------- formatting helpers ----------
  function nameOf(b) { return S.lang === "en" ? b.name : (b.name_local || b.name); }
  function guardianOf(b) { return S.lang === "en" ? b.guardian : (b.guardian_local || b.guardian); }
  function initial(b) { return Array.from(nameOf(b) || "?")[0]; }
  function avatar(b, big = false) { return `<span class="avatar ${esc(b.type || b.btype || "child")} ${big ? "lg" : ""}">${esc(initial(b))}</span>`; }
  function ageText(m) {
    if (m == null) return "";
    const mm = Math.round(m), y = Math.floor(mm / 12), r = mm % 12;
    const w = { hi: ["साल", "महीने"], mr: ["वर्षे", "महिने"], en: ["y", "m"] }[S.lang];
    return [y ? `${y} ${w[0]}` : "", r || !y ? `${r} ${w[1]}` : ""].filter(Boolean).join(" ");
  }
  function flagChip(flag, z) {
    if (!flag) return "";
    return `<span class="flag ${esc(flag)}">${esc(T()[flag])}${z != null ? ` · z ${Number(z).toFixed(1)}` : ""}</span>`;
  }
  function fmtDate(s, withTime = true) {
    if (!s) return "";
    const d = new Date(s.length <= 10 ? s + "T00:00:00" : s);
    if (isNaN(d)) return esc(s);
    const opt = withTime ? { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" } : { day: "numeric", month: "short", year: "numeric" };
    return esc(d.toLocaleString(locale(), opt));
  }
  const nextMonth = () => (S.lang === "en" ? "next month" : S.lang === "mr" ? "पुढच्या महिन्यात" : "अगले महीने");

  function gauge(pv) {
    if (!pv || pv.z_score == null) return "";
    const z = Number(pv.z_score);
    const pos = Math.max(0, Math.min(1, (z + 4) / 7)) * 100;
    const ticks = [-4, -3, -2, -1, 0, 1, 2, 3].map((n) => `<span>${n > 0 ? "+" + n : n === 0 ? "0" : "−" + Math.abs(n)}</span>`).join("");
    const sd = pv.minus2sd_kg != null ? `<span>−2 SD <b>${esc(pv.minus2sd_kg)} kg</b> · −3 SD <b>${esc(pv.minus3sd_kg)} kg</b></span>` : "";
    return `<div class="gauge">
      <div class="gauge-top"><span><b>${esc(T().whoGauge)}</b></span>${sd}</div>
      <div class="gauge-track"><div class="gauge-mark" style="left:${pos}%"><span>z ${z.toFixed(1)}</span></div></div>
      <div class="gauge-scale">${ticks}</div>
    </div>`;
  }

  const FAMILIES = ["BCG", "OPV", "Hep B", "Penta", "Rota", "IPV", "MR", "Vitamin A", "DPT"];
  const genderText = (s) => (s === "F" ? T().girl : s === "M" ? T().boy : "");

  function followUpHtml(fu) {
    if (!fu) return "";
    const rows = [];
    if (fu.pending_doses && fu.pending_doses.length) rows.push(["alert", T().pendingDoses, fu.pending_doses.map((d) => `<span class="tag over">${esc(d)}</span>`).join(" ")]);
    if (fu.next_dose) rows.push(["syringe", T().nextDose, `<span class="tag neutral">${esc(fu.next_dose)}</span> ${fmtDate(fu.next_dose_date, false)}`]);
    if (fu.next_visit) rows.push(["scale", T().nextVisit, fmtDate(fu.next_visit, false)]);
    if (fu.ration_next) rows.push(["bowl", T().ration, fmtDate(fu.ration_next, false)]);
    if (!rows.length) return "";
    return `<div class="followup"><h4>${icon("calendar")}${esc(T().nextFollowUp)}</h4>
      ${rows.map(([ic, k, v]) => `<div class="fu-row"><span class="k">${icon(ic)}${esc(k)}</span><span class="v">${v}</span></div>`).join("")}</div>`;
  }

  function editFormHtml(b, f) {
    const given = new Set(f.vaccines_given || []);
    const num = (v) => (v == null ? "" : esc(v));
    return `<form class="edit-form" id="editForm" novalidate>
      <label>${esc(T().weight)} (kg)<input name="weight_kg" type="number" inputmode="decimal" step="0.1" min="0" value="${num(f.weight_kg)}"></label>
      ${b.type === "child" ? `<label>${esc(T().height)} (cm)<input name="height_cm" type="number" inputmode="decimal" step="0.5" min="0" value="${num(f.height_cm)}"></label>` : ""}
      ${b.type === "child" ? `<fieldset class="full"><legend>${esc(T().vaccinesToday)}</legend><div class="vchips">
        ${FAMILIES.map((v) => `<label class="vchip"><input type="checkbox" name="vac" value="${esc(v)}" ${given.has(v) ? "checked" : ""}><span>${esc(v)}</span></label>`).join("")}</div></fieldset>` : ""}
      <label class="check full"><input type="checkbox" name="ration_given" ${f.ration_given ? "checked" : ""}> ${esc(T().rationToday)}</label>
      <label class="check full"><input type="checkbox" name="ration_next_month" ${f.ration_next_month ? "checked" : ""}> ${esc(T().rationNext)}</label>
      <p class="form-err full hidden" id="editErr"></p>
      <div class="actions two full">
        <button class="btn primary big" type="submit">${icon("check")}${esc(T().applyEdit)}</button>
        <button class="btn big" type="button" id="editCancel">${icon("x")}${esc(T().cancel)}</button>
      </div>
    </form>`;
  }

  function renderCard(r) {
    const card = $("#card");
    const b = r.beneficiary;
    if (!b || !["confirming", "asking"].includes(r.state)) { card.classList.add("hidden"); S.editing = false; return; }
    S.card = r;
    const f = (r.pending && r.pending.fields) || {};
    const pv = r.preview;
    const confirming = r.state === "confirming";
    const editing = confirming && S.editing;
    const facts = [];
    if (b.type === "child") {
      facts.push(["calendar", T().age, esc(ageText(b.age_months ?? f.age_months)) + (b.dob_approx ? ` <small class="muted">(${esc(T().approxAge)})</small>` : "")]);
      if (b.sex) facts.push(["users", T().gender, esc(genderText(b.sex))]);
    } else facts.push(["users", T()[b.type], f.pregnancy_months || b.pregnancy_months ? `${esc(f.pregnancy_months || b.pregnancy_months)} m` : "✓"]);
    facts.push(["scale", T().weight, f.weight_kg != null ? `${esc(f.weight_kg)} kg` : `<span class="missing">—</span>`]);
    if (b.type === "child") facts.push(["chart", T().height, f.height_cm != null ? `${esc(f.height_cm)} cm` : `<span class="muted">—</span>`]);
    facts.push(["syringe", T().vaccines, f.vaccines_given && f.vaccines_given.length ? esc(f.vaccines_given.join(", ")) : `<span class="muted">—</span>`]);
    facts.push(["bowl", T().ration, f.ration_given ? "✓ " + esc(T().today) : f.ration_next_month ? "→ " + esc(nextMonth()) : `<span class="muted">—</span>`]);
    card.className = "confirm";
    card.innerHTML = `
      <div class="cf-head">${avatar(b)}
        <div class="who"><b>${esc(nameOf(b))}</b><span>${b.guardian ? esc(T().guardian) + ": " + esc(guardianOf(b)) + " · " : ""}${esc(T()[b.type])}</span></div>
        <span class="cf-state">${icon(confirming ? "edit" : "alert")}${esc(confirming ? T().checkLbl : T().missingLbl)}</span>
      </div>
      <div class="cf-body">
        ${S.edited ? `<p class="edited">${icon("edit")}${esc(T().editedByHand)}</p>` : ""}
        ${editing ? editFormHtml(b, f) : `
          <div class="facts">${facts.map(([ic, k, v]) => `<div class="fact"><small>${icon(ic)}${esc(k)}</small><b>${v}</b></div>`).join("")}</div>
          ${pv && b.type === "child" ? `<div style="margin-top:10px">${flagChip(pv.flag)}${pv.flag !== "normal" ? ` <span class="muted small">${esc(T().reviewNote)}</span>` : ""}</div>${gauge(pv)}` : ""}
          ${confirming ? followUpHtml(r.follow_up) : ""}
          ${confirming ? `<div class="actions">
            <button class="btn primary big" id="cYes">${icon("check")}${esc(T().yesSave)}</button>
            <button class="btn" id="cEdit">${icon("edit")}${esc(T().editFields)}</button>
            <button class="btn" id="cFix">${icon("mic")}${esc(T().correct)}</button>
            <button class="btn" id="cNo">${icon("x")}${esc(T().cancel)}</button></div>` : ""}`}
      </div>`;
    card.classList.remove("hidden");
    if (editing) {
      $("#editCancel").onclick = () => { S.editing = false; renderCard(S.card); };
      $("#editForm").onsubmit = (e) => { e.preventDefault(); applyEdit(e.target, b); };
      $("#editForm input").focus();
    } else if (confirming) {
      $("#cYes").onclick = () => { stopListening(); addMsg("me", T().yesSave); saveEntry(); };
      $("#cEdit").onclick = () => { stopListening(); if (window.speechSynthesis) speechSynthesis.cancel(); S.editing = true; renderCard(S.card); };
      $("#cFix").onclick = () => { S.autoListens = 0; startListening("entry"); };
      $("#cNo").onclick = () => { stopListening(); if (window.speechSynthesis) speechSynthesis.cancel(); resetConvo(); setReply(T().cancelled); };
    }
  }

  async function applyEdit(form, b) {
    const val = (n) => { const el = form.elements[n]; if (!el || el.value.trim() === "") return null; const x = Number(el.value); return Number.isFinite(x) ? x : NaN; };
    const fields = { ...S.pending.fields, weight_kg: val("weight_kg"), height_cm: b.type === "child" ? val("height_cm") : S.pending.fields.height_cm,
      ration_given: form.elements.ration_given.checked, ration_next_month: form.elements.ration_next_month.checked };
    if (b.type === "child") fields.vaccines_given = $$('input[name="vac"]:checked', form).map((x) => x.value);
    const err = $("#editErr");
    if ([fields.weight_kg, fields.height_cm].some((x) => Number.isNaN(x))) { err.textContent = T().checkNumbers; err.classList.remove("hidden"); return; }
    if (b.type === "child" && fields.weight_kg == null) { err.textContent = T().weightNeeded; err.classList.remove("hidden"); return; }
    let p;
    try { p = await api("/api/preview", { beneficiary_id: b.id, fields, lang: S.lang }); } catch { err.textContent = T().offline; err.classList.remove("hidden"); return; }
    if (p.problems.length) { err.textContent = T().checkNumbers; err.classList.remove("hidden"); return; }
    S.pending.fields = p.fields; S.preview = p.preview; S.edited = true; S.editing = false;
    renderCard({ ...S.card, pending: S.pending, preview: p.preview, follow_up: p.follow_up });
    setReply(p.readback);
    speak(p.readback);
  }

  function renderSaved(b, e) {
    const card = $("#card");
    card.className = "confirm saved";
    const facts = [];
    if (e.weight_kg != null) facts.push(["scale", T().weight, `${esc(e.weight_kg)} kg`]);
    if (e.vaccines && e.vaccines.length) facts.push(["syringe", T().vaccines, esc(e.vaccines.join(", "))]);
    card.innerHTML = `
      <div class="cf-head">${avatar(b)}
        <div class="who"><b>${esc(nameOf(b))}</b><span>${b.guardian ? esc(T().guardian) + ": " + esc(guardianOf(b)) : esc(T()[b.type])}</span></div>
        <span class="cf-state">${icon("check")}${esc(T().savedLbl)}</span>
      </div>
      <div class="cf-body">
        <div class="facts">${facts.map(([ic, k, v]) => `<div class="fact"><small>${icon(ic)}${esc(k)}</small><b>${v}</b></div>`).join("")}</div>
        ${e.growth_flag ? `<div style="margin-top:10px">${flagChip(e.growth_flag, e.z_score)}</div>` : ""}
      </div>`;
    card.classList.remove("hidden");
  }

  function renderChoices(r) {
    const box = $("#choices");
    if (r.state === "choosing" && r.candidates) {
      const words = ["pehla", "doosra", "teesra"];
      box.innerHTML = r.candidates.map((c, i) =>
        `<button data-say="${words[i]}"><span class="num">${i + 1}</span>${avatar(c)}<span><b>${esc(nameOf(c))}</b>
          <small>${c.guardian ? esc(T().guardian) + ": " + esc(guardianOf(c)) + " · " : ""}${esc(ageText(c.age_months))}</small></span></button>`).join("");
    } else if (r.state === "new") {
      box.innerHTML = `<div class="actions" style="grid-template-columns:1fr 1fr;margin:0">
        <button data-say="haan" class="btn primary big">${icon("check")}${esc(T().yesAdd)}</button>
        <button data-say="nahi" class="btn big">${icon("x")}${esc(T().cancel)}</button></div>`;
    } else { box.classList.add("hidden"); return; }
    box.classList.remove("hidden");
    $$("button", box).forEach((btn) => btn.onclick = () => { stopListening(); handleText(btn.dataset.say); });
  }

  $("#typeForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("#typeInput").value.trim();
    if (!v) return;
    if (!consented()) return showConsent();
    $("#typeInput").value = "";
    S.autoListens = 2; // typed input: don't open the mic automatically
    handleText(v);
  });
  $$("[data-ask]").forEach((b) => b.addEventListener("click", () => { resetConvo(); S.autoListens = 2; handleText(T()[b.dataset.ask]); }));

  // ---------- home: due list + today ----------
  function refreshHome() { refreshDue(); refreshToday(); }
  async function refreshDue() {
    try { renderDue(await api("/api/due")); } catch { /* offline */ }
  }
  const entriesToday = (d) => Object.values(d.entries_per_day).reduce((s, arr) => s + (arr[arr.length - 1] || 0), 0);
  async function refreshToday() {
    let d, due; try { [d, due] = await Promise.all([api("/api/dashboard"), api("/api/due")]); } catch { return; }
    const out = ((await dbAll("outbox")) || []).length;
    const kidsDue = new Set(due.vaccines.map((v) => v.beneficiary_id)).size;
    $("#todayKpis").innerHTML = [
      ["mic", entriesToday(d), T().todayEntries, "tone-brand"],
      ["alert", d.flagged.length, T().needsReview, "tone-warn"],
      ["syringe", kidsDue, T().vaccinesDueWeek, "tone-bad"],
      ["cloud", out, T().pendingSync, "tone-info"],
    ].map(([ic, v, l, tone]) => `<div class="mini ${tone}"><div class="ic">${icon(ic)}</div><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("");
    $("#reweighList").innerHTML = d.flagged.length ? `<div class="due-group"><div class="due-title">${icon("scale")}${esc(T().reweigh)} <span class="count warn">${d.flagged.length}</span></div>
      ${d.flagged.map((f) => `<div class="due-item">${avatar({ ...f, type: "child" })}<div class="nm"><b>${esc(nameOf(f))}</b><span>${esc(f.weight_kg)} kg · ${fmtDate(f.recorded_at, false)}</span></div><div class="doses">${flagChip(f.flag)}</div></div>`).join("")}</div>` : "";
  }
  $$("[data-go]").forEach((b) => b.addEventListener("click", () => {
    if (b.dataset.go === "followups") { $("#duePanel").scrollIntoView({ behavior: "smooth", block: "start" }); return; }
    show(b.dataset.go);
  }));
  function renderDue(due) {
    const byChild = {};
    for (const v of due.vaccines) (byChild[v.beneficiary_id] ||= { v, doses: [] }).doses.push(v);
    const kids = Object.values(byChild);
    const vac = kids.map(({ v, doses }) => `<div class="due-item">
      ${avatar({ ...v, type: "child" })}
      <div class="nm"><b>${esc(nameOf(v))}</b><span>${v.guardian ? esc(guardianOf(v)) : ""}</span></div>
      <div class="doses">${doses.map((d) => `<span class="tag ${d.overdue ? "over" : ""}">${esc(d.dose)}</span>`).join("")}</div></div>`).join("");
    const ration = due.ration.map((r) => `<span class="tag neutral">${esc(nameOf(r))}</span>`).join("");
    $("#dueList").innerHTML = `
      <div class="due-group"><div class="due-title">${icon("syringe")}${esc(T().vaccinesDue)} <span class="count">${kids.length}</span></div>${vac || `<p class="muted small">—</p>`}</div>
      <div class="due-group"><div class="due-title">${icon("bowl")}${esc(T().rationDue)} <span class="count">${due.ration.length}</span></div><div class="ration-chips">${ration || "—"}</div></div>`;
  }

  // ---------- beneficiaries ----------
  let people = [], typeFilter = "";
  async function loadPeople() {
    try { people = await api("/api/beneficiaries"); } catch { /* offline */ }
    renderPeople();
  }
  function renderPeople() {
    const q = $("#searchInput").value.trim().toLowerCase();
    const list = people.filter((b) => (!typeFilter || b.type === typeFilter)
      && (!q || [b.name, b.name_local, b.guardian, b.guardian_local].some((x) => (x || "").toLowerCase().includes(q))));
    $("#peopleCount").textContent = `${people.length} ${T().kBenef} · Kendra 1 & 2`;
    $("#peopleList").innerHTML = list.length ? list.map((b) => `<button class="person" data-id="${b.id}">
      ${avatar(b)}
      <div class="info"><b>${esc(nameOf(b))}</b>
        <span>${esc(T()[b.type])}${b.type === "child" ? " · " + esc(ageText(b.age_months)) : ""}${b.guardian ? " · " + esc(guardianOf(b)) : ""}</span>
        <span>${icon("pin", "xs")} ${esc(b.centre)}</span></div>
      <div class="end">${b.type === "child" && b.last_weight ? flagChip(b.last_weight.growth_flag) : ""}
        ${b.last_weight ? `<small>${esc(b.last_weight.weight_kg)} kg</small>` : ""}</div></button>`).join("")
      : `<div class="empty">${esc(T().noResults)}</div>`;
  }
  $("#searchInput").addEventListener("input", renderPeople);
  $("#typeFilter").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    typeFilter = b.dataset.type;
    $$("#typeFilter button").forEach((x) => x.classList.toggle("on", x === b));
    renderPeople();
  });

  function trendSvg(points) {
    if (points.length < 2) return "";
    const W = 520, H = 170, P = { l: 34, r: 16, t: 14, b: 24 };
    const ws = points.map((p) => p.w), lo = Math.floor(Math.min(...ws) - 0.5), hi = Math.ceil(Math.max(...ws) + 0.5);
    const x = (i) => P.l + (i / (points.length - 1)) * (W - P.l - P.r);
    const y = (w) => P.t + (1 - (w - lo) / (hi - lo || 1)) * (H - P.t - P.b);
    const line = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.w).toFixed(1)}`).join(" ");
    const area = `${line} L${x(points.length - 1).toFixed(1)},${H - P.b} L${x(0).toFixed(1)},${H - P.b} Z`;
    const colour = { normal: "var(--ok)", moderate: "#e9a23b", severe: "var(--bad)" };
    const grid = [lo, (lo + hi) / 2, hi].map((g) => `<line class="grid" x1="${P.l}" x2="${W - P.r}" y1="${y(g)}" y2="${y(g)}"/><text x="${P.l - 6}" y="${y(g) + 4}" text-anchor="end">${+g.toFixed(1)}</text>`).join("");
    const dots = points.map((p, i) => `<circle class="dot" cx="${x(i)}" cy="${y(p.w)}" r="5" fill="${colour[p.flag] || "var(--brand)"}"/>
      <text x="${x(i)}" y="${H - 6}" text-anchor="middle">${fmtDate(p.d, false).replace(/\s?\d{4}$/, "")}</text>`).join("");
    return `<svg class="trend" viewBox="0 0 ${W} ${H}" style="stroke:none">${grid}<path class="area" d="${area}"/><path class="line" d="${line}"/>${dots}</svg>`;
  }

  $("#peopleList").addEventListener("click", async (e) => {
    const btn = e.target.closest(".person"); if (!btn) return;
    const b = await api(`/api/beneficiaries/${btn.dataset.id}`);
    const out = ((await dbAll("outbox")) || []).filter((o) => o.beneficiary_id === b.id);
    const rows = [...out.map((o) => ({ recorded_at: o.recorded_at, weight_kg: o.fields.weight_kg, vaccines: o.fields.vaccines_given || [],
      ration_given: o.fields.ration_given, pending: true })), ...b.history];
    const rationRows = b.history.filter((h) => h.ration_given != null || h.ration_next_due);
    const pts = b.history.filter((h) => h.weight_kg != null).slice().reverse().map((h) => ({ w: Number(h.weight_kg), d: h.recorded_at, flag: h.growth_flag }));
    const last = b.history.find((h) => h.weight_kg != null);
    const facts = [];
    if (b.type === "child") facts.push(["calendar", T().age, esc(ageText(b.age_months))]);
    if (b.type === "child" && b.sex) facts.push(["users", T().gender, esc(genderText(b.sex))]);
    if (b.type === "child" && b.dob) facts.push(["calendar", T().dob, fmtDate(b.dob, false) + (b.dob_approx ? ` <small class="muted">(${esc(T().approxAge)})</small>` : "")]);
    if (last) facts.push(["scale", T().lastWeight, `${esc(last.weight_kg)} kg`]);
    facts.push(["pin", T().centre, esc(b.centre)]);
    facts.push(["home", T().visits, esc(b.history.length)]);
    $("#personDetail").innerHTML = `
      <div class="sheet-head">${avatar(b, true)}
        <div class="who"><b>${esc(nameOf(b))}</b><span>${esc(T()[b.type])}${b.guardian ? " · " + esc(T().guardian) + ": " + esc(guardianOf(b)) : ""}</span></div>
        <button class="icon-btn" id="closeSheet" aria-label="${esc(T().close)}">${icon("x")}</button>
      </div>
      <div class="sheet-body">
        <div class="facts">${facts.map(([ic, k, v]) => `<div class="fact"><small>${icon(ic)}${esc(k)}</small><b>${v}</b></div>`).join("")}</div>
        ${b.type === "child" && last && last.growth_flag ? `<div>${flagChip(last.growth_flag, last.z_score)}</div>` : ""}
        ${followUpHtml(b.follow_up)}
        ${pts.length >= 2 ? `<div><h4>${esc(T().weightTrend)}</h4>${trendSvg(pts)}</div>` : ""}
        ${b.type === "child" ? `<div><h4>${esc(T().vaccinesGiven)}</h4><div class="dose-chips">${(b.vaccines_given || []).map((v) => `<span class="tag ok">${esc(v)}</span>`).join("") || "—"}</div></div>` : ""}
        <div><h4>${esc(T().rationHistory)}</h4>${rationRows.length ? `<div class="dose-chips">${rationRows.map((h) =>
          `<span class="tag ${h.ration_given ? "ok" : "neutral"}">${fmtDate(h.recorded_at, false)} · ${h.ration_given ? "✓" : "→ " + fmtDate(h.ration_next_due, false)}</span>`).join("")}</div>` : `<p class="muted small">—</p>`}</div>
        <div><h4>${esc(T().history)}</h4>
          <div class="panel flush"><div class="table-wrap"><table><thead><tr><th>${esc(T().date)}</th><th>${esc(T().weight)}</th><th>${esc(T().flag)}</th><th>${esc(T().vaccines)}</th><th>${esc(T().ration)}</th><th>${esc(T().status)}</th></tr></thead><tbody>
          ${rows.map((h) => `<tr><td>${fmtDate(h.recorded_at)}</td><td class="num">${h.weight_kg != null ? esc(h.weight_kg) + " kg" : ""}</td>
            <td>${b.type === "child" ? flagChip(h.growth_flag) : ""}</td><td>${esc((h.vaccines || []).join(", "))}</td>
            <td>${h.ration_given ? "✓" : ""}</td>
            <td>${h.pending ? `<span class="tag">${esc(T().pendingSync)}</span>` : `<span class="tag ok">✓ ${esc(T().synced)}</span>`}</td></tr>`).join("")}
          </tbody></table></div></div></div>
      </div>`;
    const sheet = $("#personSheet");
    sheet.showModal();
    $("#closeSheet").onclick = () => sheet.close();
  });
  $("#personSheet").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });

  // ---------- registers ----------
  let currentReg = "growth", regRows = [], regCols = [];
  async function loadRegister(kind = currentReg) {
    currentReg = kind;
    $$("#regTabs button").forEach((b) => b.classList.toggle("on", b.dataset.reg === kind));
    let rows = [];
    try { rows = await api(`/api/registers/${kind}`); } catch { /* offline */ }
    const n = (r) => `<span class="nm">${esc(S.lang === "en" ? r.name : r.name_local || r.name)}</span>`;
    const t = T();
    const src = (r) => `<span class="src ${r.source === "seed" ? "seed" : ""}">${r.source === "seed" ? esc(t.paper) : icon("mic") + esc(r.source)}</span>`;
    // [header, html cell, plain value for CSV]
    regCols = {
      growth: [[t.date, (r) => fmtDate(r.recorded_at), (r) => r.recorded_at], [t.navPeople, n, (r) => r.name], [t.weight, (r) => r.weight_kg != null ? `${r.weight_kg} kg` : "", (r) => r.weight_kg],
        [t.height, (r) => r.height_cm != null ? `${r.height_cm} cm` : "", (r) => r.height_cm], [t.zscore, (r) => r.z_score ?? "", (r) => r.z_score], [t.flag, (r) => flagChip(r.growth_flag), (r) => r.growth_flag], [t.centre, (r) => esc(r.centre), (r) => r.centre]],
      immunisation: [[t.date, (r) => fmtDate(r.given_on, false), (r) => r.given_on], [t.navPeople, n, (r) => r.name], [t.vaccines, (r) => `<span class="tag ok">${esc(r.dose)}</span>`, (r) => r.dose],
        [t.guardian, (r) => esc(r.guardian || ""), (r) => r.guardian], [t.centre, (r) => esc(r.centre), (r) => r.centre]],
      ration: [[t.date, (r) => fmtDate(r.recorded_at), (r) => r.recorded_at], [t.navPeople, n, (r) => r.name],
        [t.ration, (r) => (r.ration_given ? `<span class="tag ok">✓</span>` : r.ration_given === 0 ? `<span class="tag over">✕</span>` : ""), (r) => r.ration_given],
        [t.nextDue, (r) => fmtDate(r.ration_next_due, false), (r) => r.ration_next_due], [t.centre, (r) => esc(r.centre), (r) => r.centre]],
      women: [[t.date, (r) => fmtDate(r.recorded_at), (r) => r.recorded_at], [t.navPeople, n, (r) => r.name], [t.type, (r) => esc(t[r.btype]), (r) => r.btype],
        [t.weight, (r) => r.weight_kg != null ? `${r.weight_kg} kg` : "", (r) => r.weight_kg], [t.ration, (r) => (r.ration_given ? `<span class="tag ok">✓</span>` : ""), (r) => r.ration_given]],
      visits: [[t.date, (r) => fmtDate(r.recorded_at), (r) => r.recorded_at], [t.navPeople, n, (r) => r.name], [t.weight, (r) => r.weight_kg != null ? `${r.weight_kg} kg` : "", (r) => r.weight_kg],
        [t.vaccines, (r) => esc((r.vaccines || []).join(", ")), (r) => (r.vaccines || []).join(" ")], [t.source, src, (r) => r.source],
        [t.said, (r) => `<span class="q" title="${esc(r.transcript || "")}">${esc(r.transcript || "")}</span>`, (r) => r.transcript]],
    }[kind];
    regRows = rows;
    $("#regCount").textContent = `${rows.length} ${t.records}`;
    $("#regTable").innerHTML = `<thead><tr>${regCols.map(([h]) => `<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>` +
      (rows.length ? rows.map((r) => `<tr>${regCols.map(([, f]) => `<td>${f(r)}</td>`).join("")}</tr>`).join("")
        : `<tr><td colspan="${regCols.length}" class="empty">${esc(t.noResults)}</td></tr>`) + "</tbody>";
  }
  $("#regTabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) loadRegister(b.dataset.reg); });
  $("#exportCsv").addEventListener("click", () => {
    const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const csv = [regCols.map(([h]) => cell(h)).join(","), ...regRows.map((r) => regCols.map(([, , p]) => cell(p(r))).join(","))].join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
    a.download = `bolvaani-${currentReg}-${localIso().slice(0, 10)}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  // ---------- supervisor ----------
  async function loadDashboard() {
    let d; try { d = await api("/api/dashboard"); } catch { return; }
    const t = T();
    const out = ((await dbAll("outbox")) || []).length;
    const k = [["mic", entriesToday(d), t.todayEntries, "tone-brand"], ["users", d.beneficiaries, t.kBenef, "tone-brand"], ["alert", d.flagged.length, t.kFlag, "tone-warn"], ["syringe", d.overdue_vaccines.length, t.kOverdue, "tone-bad"],
      ["bowl", d.ration_pending, t.kRation, "tone-info"], ["mic", d.voice_entries, t.kVoice, "tone-brand"],
      ["check", d.same_day_rate == null ? "—" : Math.round(d.same_day_rate * 100) + "%", t.kSameDay, "tone-ok"], ["cloud", out, t.pendingSync, "tone-info"]];
    $("#kpis").innerHTML = k.map(([ic, v, l, tone]) => `<div class="kpi ${tone}"><div class="ic">${icon(ic)}</div><div><b>${esc(v)}</b><span>${esc(l)}</span></div></div>`).join("");

    const colours = ["var(--c1)", "var(--c2)"];
    $("#chartLegend").innerHTML = d.centres.map((c, i) => `<span><i style="background:${colours[i % 2]}"></i>${esc(c)}</span>`).join("");
    const max = Math.max(1, ...Object.values(d.entries_per_day).flat());
    $("#perDay").innerHTML = `<div class="chart">${d.days.map((day, i) => `<div class="day ${i === d.days.length - 1 ? "today" : ""}">
      <div class="cols">${d.centres.map((c, ci) => { const n = d.entries_per_day[c][i]; return `<div class="col" title="${esc(c)} · ${esc(day)}: ${n}" style="height:${Math.max(2, (n / max) * 100)}%;background:${colours[ci % 2]}"><span>${n || ""}</span></div>`; }).join("")}</div>
      <span class="lbl">${i === d.days.length - 1 ? esc(t.today) : esc(new Date(day + "T00:00:00").toLocaleDateString(locale(), { weekday: "short", day: "numeric" }))}</span></div>`).join("")}</div>`;

    const nm = (f) => esc(S.lang === "en" ? f.name : f.name_local || f.name);
    $("#flagTable").innerHTML = d.flagged.length ? `<ul class="list">${d.flagged.map((f) => `<li>
      <div style="display:flex;gap:10px;align-items:center;min-width:0">${avatar({ ...f, type: "child" })}<div><b>${nm(f)}</b><div class="muted small">${esc(f.weight_kg)} kg · z ${esc(f.z_score)} · ${fmtDate(f.recorded_at, false)} · ${esc(f.centre)}</div></div></div>
      ${flagChip(f.flag)}</li>`).join("")}</ul>` : `<p class="muted">—</p>`;
    const od = {};
    for (const v of d.overdue_vaccines) (od[v.beneficiary_id ?? v.name] ||= { v, doses: [] }).doses.push(v);
    $("#overdueTable").innerHTML = d.overdue_vaccines.length ? `<ul class="list">${Object.values(od).map(({ v, doses }) => `<li>
      <div style="display:flex;gap:10px;align-items:center;min-width:0">${avatar({ ...v, type: "child" })}<div><b>${nm(v)}</b><div class="muted small">${esc(t.dueSince)} ${fmtDate(doses[0].due, false)}</div></div></div>
      <span class="doses">${doses.map((x) => `<span class="tag over">${esc(x.dose)}</span>`).join(" ")}</span></li>`).join("")}</ul>` : `<p class="muted">—</p>`;
  }

  // ---------- navigation, consent, settings ----------
  function show(view) {
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
    $$("[data-view]").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
    if (view === "people") loadPeople();
    if (view === "registers") loadRegister();
    if (view === "supervisor") loadDashboard();
    if (view === "home") refreshHome();
    window.scrollTo(0, 0);
  }
  $$("[data-view]").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

  const consented = () => store.get("bv_consent", "") === "1";
  function showConsent() { const d = $("#consent"); if (!d.open) d.showModal(); }
  $("#consentOk").addEventListener("click", () => { store.set("bv_consent", "1"); $("#consent").close(); syncConsentHint(); });
  function syncConsentHint() { $("#consentHint").classList.toggle("hidden", consented()); }
  $("#consent").addEventListener("cancel", (e) => e.preventDefault());

  $$(".langSelect").forEach((sel) => sel.addEventListener("change", (e) => {
    S.lang = e.target.value; store.set("bv_lang", S.lang);
    applyI18n(); resetConvo(); clearThread();
    const active = ($(".view.active") || {}).id || "view-home";
    show(active.replace("view-", ""));
  }));
  $$(".settingsBtn").forEach((b) => b.addEventListener("click", () => $("#settings").showModal()));
  $("#closeSettings").addEventListener("click", () => $("#settings").close());
  $("#deleteLocal").addEventListener("click", async () => {
    if (!confirm(T().deleteLocal + "?")) return;
    try { if (idb) idb.close(); indexedDB.deleteDatabase("bolvaani"); localStorage.clear(); } catch { /* ignore */ }
    toast(T().deleted); setTimeout(() => location.reload(), 900);
  });
  $("#resetDemo").addEventListener("click", async () => {
    if (!confirm(T().resetDemo + "?")) return;
    try {
      await api("/api/reset", {}); toast(T().resetDone);
      resetConvo(); clearThread();
      const active = ($(".view.active") || {}).id || "view-home";
      show(active.replace("view-", ""));
      $("#settings").close();
    } catch { toast(T().offline); }
  });

  let toastTimer;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.classList.remove("hidden");
    clearTimeout(toastTimer); toastTimer = setTimeout(() => t.classList.add("hidden"), 3000);
  }

  window.addEventListener("online", () => { forceAudio = false; updateNet(); syncOutbox(); });
  window.addEventListener("offline", updateNet);

  // ---------- boot ----------
  (async () => {
    await openDb();
    try { S.config = await api("/api/config"); } catch { /* offline */ }
    applyI18n();
    refreshHome();
    syncOutbox();
    setInterval(syncOutbox, 20000);
    syncConsentHint();
    if (!consented()) showConsent();
    if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};
    if (!SR) setReply(T().noSpeechApi);
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  })();

  // Expose a tiny hook for automated UI tests.
  window.BolVaani = { handleText, state: () => ({ state: S.state, pending: S.pending }) };
})();
