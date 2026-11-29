/* BolVaani Anganwadi – voice-first client.
 * Speech-to-text: browser Web Speech API (no key). Text-to-speech: speechSynthesis.
 * Offline: transcripts/audio are kept in IndexedDB; confirmed entries queue in an outbox and sync later.
 */
(() => {
  "use strict";
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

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

  // ---------- i18n ----------
  function applyI18n() {
    document.documentElement.lang = S.lang;
    $$("[data-t]").forEach((el) => { const v = T()[el.dataset.t]; if (v !== undefined) el.textContent = v; });
    $$("[data-tp]").forEach((el) => { el.placeholder = T()[el.dataset.tp] || ""; });
    $("#langSelect").value = S.lang;
    const note = S.config.llm ? `${T().aiOn} (${S.config.model})` : T().aiOff;
    $("#engineNote").textContent = note;
    $("#engineNote2").textContent = note;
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
    const b = $("#netBadge");
    const out = (await dbAll("outbox")) || [];
    const online = navigator.onLine;
    b.textContent = (online ? T().online : T().offline) + (out.length ? ` · ${out.length} ${T().pendingSync}` : "");
    b.classList.toggle("off", !online || out.length > 0);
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
        if (e.status === 400) await dbDel("outbox", item.client_id); // unrecoverable; drop with log
        break;
      }
    }
    updateNet();
    if (items.length) refreshDue();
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
        <span>${esc(new Date(r.time).toLocaleTimeString())} ${r.text ? "· " + esc(r.text) : ""}</span>
        <span class="row">
          ${r.audio ? `<button data-act="play">▶ ${esc(T().play)}</button>` : ""}
          <button data-act="redo" class="primary">${r.text ? "✓" : "🎙"} ${esc(r.text ? T().send : T().redo)}</button>
          <button data-act="del">✕</button>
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

  // ---------- microphone level meter ----------
  let meterStream = null, meterCtx = null, meterRaf = 0, meterOk = true;
  async function startMeter() {
    if (!meterOk || !navigator.mediaDevices) return;
    try {
      meterStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      meterCtx = new (window.AudioContext || window.webkitAudioContext)();
      const an = meterCtx.createAnalyser(); an.fftSize = 512;
      meterCtx.createMediaStreamSource(meterStream).connect(an);
      const buf = new Uint8Array(an.fftSize);
      const bar = $("#meterBar");
      const tick = () => {
        an.getByteTimeDomainData(buf);
        let sum = 0; for (const x of buf) { const d = (x - 128) / 128; sum += d * d; }
        const level = Math.min(1, Math.sqrt(sum / buf.length) * 4);
        bar.style.width = `${Math.round(level * 100)}%`;
        bar.classList.toggle("loud", level > 0.85);
        meterRaf = requestAnimationFrame(tick);
      };
      tick();
    } catch { stopMeter(); }
  }
  function stopMeter() {
    cancelAnimationFrame(meterRaf);
    if (meterStream) meterStream.getTracks().forEach((t) => t.stop());
    if (meterCtx) meterCtx.close().catch(() => {});
    meterStream = meterCtx = null;
    $("#meterBar").style.width = "0";
  }

  // ---------- speech recognition ----------
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let rec = null, listening = false, pressStart = 0, gotResult = false, listenMode = "entry", auto = false;
  let forceAudio = false; // speech service unreachable: record raw audio instead

  function startListening(mode = "entry", isAuto = false) {
    if (!consented()) return showConsent();
    if ((!navigator.onLine || forceAudio) && mode === "entry") return isAuto ? null : startOfflineRecording();
    if (!SR) { setReply(T().noSpeechApi); $("#typeInput").focus(); return; }
    if (listening) return;
    speechSynthesis && speechSynthesis.cancel();
    listenMode = mode; auto = isAuto; gotResult = false;
    rec = new SR();
    rec.lang = T().speechLang;
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    rec.continuous = false;
    rec.onresult = (ev) => {
      let interim = "", final = "", conf = 0;
      for (let i = ev.resultIndex; i < ev.results.length; i++) {
        const r = ev.results[i];
        if (r.isFinal) { final += r[0].transcript; conf = r[0].confidence; } else interim += r[0].transcript;
      }
      $("#transcript").textContent = final || interim;
      if (final) {
        gotResult = true;
        if (listenMode === "search") { $("#searchInput").value = final.trim(); renderPeople(); }
        else handleText(final.trim(), conf);
      }
    };
    rec.onerror = (ev) => {
      if (ev.error === "audio-capture" && meterOk) { meterOk = false; } // meter and recogniser fighting for the mic
      if (ev.error === "not-allowed" || ev.error === "service-not-allowed") setReply(T().micBlocked);
      else if (ev.error === "no-speech" && !auto) setReply(T().noSpeech);
      else if (ev.error === "network") { forceAudio = true; setReply(`${T().offline}: ${T().holdToSpeak}`); }
    };
    rec.onend = () => {
      listening = false; stopMeter();
      $("#micBtn").classList.remove("live");
      $("#micHint").textContent = S.state === "confirming" ? T().tapToConfirm : T().holdToSpeak;
      if (!gotResult && auto) S.autoListens++;
    };
    try {
      rec.start();
      listening = true;
      $("#micBtn").classList.add("live");
      $("#micHint").textContent = T().listening;
      $("#transcript").textContent = "";
      startMeter();
    } catch { listening = false; }
  }
  function stopListening() { if (rec && listening) rec.stop(); }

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
        $("#micBtn").classList.remove("live");
        if (blob.size > 0) {
          await dbPut("recordings", { id: `${Date.now()}`, time: new Date().toISOString(), audio: blob, lang: S.lang });
          setReply(T().offlineRecorded); speak(T().offlineRecorded); renderRecordings();
        }
      };
      mediaRec.start();
      $("#micBtn").classList.add("live");
      $("#micHint").textContent = T().listening;
    } catch { setReply(T().micBlocked); }
  }

  const mic = $("#micBtn");
  mic.addEventListener("pointerdown", (e) => { e.preventDefault(); pressStart = Date.now(); S.autoListens = 0; startListening("entry"); });
  const release = () => {
    if (!pressStart) return;
    const held = Date.now() - pressStart; pressStart = 0;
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
  mic.addEventListener("pointerleave", release);
  mic.addEventListener("contextmenu", (e) => e.preventDefault());
  document.addEventListener("keydown", (e) => { if (e.code === "Space" && document.activeElement === document.body) { e.preventDefault(); if (!listening) startListening("entry"); } });
  $("#searchMic").addEventListener("click", () => startListening("search"));

  // ---------- conversation ----------
  function setReply(text) {
    const r = $("#reply");
    r.textContent = text || "";
    r.classList.toggle("hidden", !text);
  }

  function localIso(d = new Date()) {
    const p = (n) => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
  }

  async function handleText(text, confidence = 1, recordedAt = null) {
    if (!text) return;
    if (confidence > 0 && confidence < 0.7) { setReply(T().noisy); await speak(T().noisy); return; }
    $("#transcript").textContent = text;
    $("#micBtn").classList.add("busy");
    $("#micHint").textContent = T().thinking;
    let r;
    try {
      r = await api("/api/interpret", { text, lang: S.lang, state: S.state, pending: S.pending });
    } catch {
      // No server: keep the transcript so it can be processed later.
      await dbPut("recordings", { id: `${Date.now()}`, time: recordedAt || new Date().toISOString(), text, lang: S.lang });
      $("#micBtn").classList.remove("busy");
      setReply(T().offlineRecorded); speak(T().offlineRecorded); renderRecordings();
      return;
    }
    $("#micBtn").classList.remove("busy");
    S.state = r.state; S.pending = r.pending || {};
    if (recordedAt) S.pending.recorded_at = recordedAt;
    S.beneficiary = r.beneficiary || null; S.preview = r.preview || null;
    if (r.state === "save") return saveEntry();
    if (r.created) toast(T().created);
    renderCard(r);
    renderChoices(r);
    setReply(r.reply);
    if (r.data && r.intent === "query_due") renderDue(r.data);
    await speak(r.reply);
    if (["confirming", "asking", "choosing", "new"].includes(S.state) && S.autoListens < 2) startListening("entry", true);
    else $("#micHint").textContent = T().holdToSpeak;
  }

  async function saveEntry() {
    const p = S.pending, b = S.beneficiary;
    const body = {
      beneficiary_id: p.beneficiary_id, fields: p.fields, transcript: p.transcript, lang: S.lang,
      source: p.source || "rules", client_id: (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`),
      recorded_at: p.recorded_at ? localIso(new Date(p.recorded_at)) : localIso(),
    };
    const preview = S.preview;
    resetConvo();
    try {
      const r = await api("/api/entries", body);
      renderSaved(r.beneficiary, r.entry);
      setReply(r.reply); await speak(r.reply);
      refreshDue();
    } catch {
      body.display = `${b ? (S.lang === "en" ? b.name : b.name_local || b.name) : ""} · ${p.fields && p.fields.weight_kg ? p.fields.weight_kg + " kg" : ""}`;
      await dbPut("outbox", body);
      let msg = T().offlineQueued;
      if (preview && preview.flag !== "normal") msg += " " + T().offlineFlag;
      setReply(msg); await speak(msg);
      updateNet();
    }
  }

  function resetConvo() {
    S.state = "idle"; S.pending = {}; S.beneficiary = null; S.preview = null; S.autoListens = 0;
    $("#card").classList.add("hidden"); $("#choices").classList.add("hidden");
    $("#micHint").textContent = T().holdToSpeak;
  }

  function nameOf(b) { return S.lang === "en" ? b.name : (b.name_local || b.name); }
  function guardianOf(b) { return S.lang === "en" ? b.guardian : (b.guardian_local || b.guardian); }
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

  function renderCard(r) {
    const card = $("#card");
    const b = r.beneficiary;
    if (!b || !["confirming", "asking"].includes(r.state)) { card.classList.add("hidden"); return; }
    const f = (r.pending && r.pending.fields) || {};
    const pv = r.preview;
    const rows = [];
    if (b.type === "child") rows.push([T().age, ageText(b.age_months ?? f.age_months) + (b.dob_approx ? ` (${T().approxAge})` : "")]);
    else rows.push(["", T()[b.type] + (f.pregnancy_months || b.pregnancy_months ? ` · ${f.pregnancy_months || b.pregnancy_months} m` : "")]);
    if (f.weight_kg != null) rows.push([T().weight, `${f.weight_kg} kg ${pv ? flagChip(pv.flag, pv.z_score) : ""}`]);
    if (f.height_cm != null) rows.push([T().height, `${f.height_cm} cm`]);
    if (f.vaccines_given && f.vaccines_given.length) rows.push([T().vaccines, esc(f.vaccines_given.join(", "))]);
    if (f.ration_given) rows.push([T().ration, "✓"]);
    if (f.ration_next_month) rows.push([T().ration, "→ " + (S.lang === "en" ? "next month" : S.lang === "mr" ? "पुढच्या महिन्यात" : "अगले महीने")]);
    const sd = pv && pv.flag !== "normal" ? `<p class="muted small">WHO: −2 SD = ${pv.minus2sd_kg} kg, −3 SD = ${pv.minus3sd_kg} kg</p>` : "";
    card.innerHTML = `
      <div class="who">${esc(nameOf(b))} <span class="muted small">${b.guardian ? "· " + esc(T().guardian) + ": " + esc(guardianOf(b)) : ""}</span></div>
      <dl>${rows.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v.includes("<span") ? v : esc(v)}</dd>`).join("")}</dl>${sd}
      ${r.state === "confirming" ? `<div class="row">
        <button class="primary" id="cYes">✓ ${esc(T().yesSave)}</button>
        <button id="cFix">🎙 ${esc(T().correct)}</button>
        <button id="cNo">✕ ${esc(T().cancel)}</button></div>` : ""}`;
    card.classList.remove("hidden");
    if (r.state === "confirming") {
      $("#cYes").onclick = () => { stopListening(); saveEntry(); };
      $("#cFix").onclick = () => { S.autoListens = 0; startListening("entry"); };
      $("#cNo").onclick = () => { stopListening(); speechSynthesis && speechSynthesis.cancel(); resetConvo(); setReply(""); };
    }
  }

  function renderSaved(b, e) {
    const card = $("#card");
    card.innerHTML = `<div class="who">✓ ${esc(nameOf(b))}</div>
      <p>${e.weight_kg != null ? esc(e.weight_kg) + " kg " : ""}${flagChip(e.growth_flag, e.z_score)}
      ${e.vaccines && e.vaccines.length ? " · " + esc(e.vaccines.join(", ")) : ""}</p>`;
    card.classList.remove("hidden");
  }

  function renderChoices(r) {
    const box = $("#choices");
    if (r.state === "choosing" && r.candidates) {
      const words = ["pehla", "doosra", "teesra"];
      box.innerHTML = r.candidates.map((c, i) =>
        `<button data-say="${words[i]}"><b>${i + 1}. ${esc(nameOf(c))}</b> · ${esc(guardianOf(c) || "")} · ${esc(ageText(c.age_months))}</button>`).join("");
    } else if (r.state === "new") {
      box.innerHTML = `<button data-say="haan" class="primary">✓ ${esc(S.lang === "en" ? "Yes, add" : S.lang === "mr" ? "होय, जोडा" : "हाँ, जोड़ें")}</button>
        <button data-say="nahi">✕ ${esc(T().cancel)}</button>`;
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

  // ---------- due list ----------
  async function refreshDue() {
    try { renderDue(await api("/api/due")); } catch { /* offline */ }
  }
  function renderDue(due) {
    const byChild = {};
    for (const v of due.vaccines) (byChild[v.beneficiary_id] ||= { v, doses: [] }).doses.push(v);
    const vac = Object.values(byChild).map(({ v, doses }) => `<div class="due-item">
      <span>${esc(S.lang === "en" ? v.name : v.name_local || v.name)} <span class="muted small">${esc(v.guardian || "")}</span></span>
      <span>${doses.map((d) => `<span class="tag ${d.overdue ? "over" : ""}">${esc(d.dose)}</span>`).join(" ")}</span></div>`).join("");
    const ration = due.ration.map((r) => esc(S.lang === "en" ? r.name : r.name_local || r.name)).join(", ");
    $("#dueList").innerHTML = `<div class="due-group"><b>💉 ${esc(T().vaccinesDue)} (${Object.keys(byChild).length})</b>${vac || "—"}</div>
      <div class="due-group"><b>🥣 ${esc(T().rationDue)} (${due.ration.length})</b><span class="small">${ration || "—"}</span></div>`;
  }

  // ---------- beneficiaries ----------
  let people = [];
  async function loadPeople() {
    try { people = await api("/api/beneficiaries"); } catch { /* offline */ }
    renderPeople();
  }
  function renderPeople() {
    const q = $("#searchInput").value.trim().toLowerCase();
    const list = people.filter((b) => !q || [b.name, b.name_local, b.guardian, b.guardian_local].some((x) => (x || "").toLowerCase().includes(q)));
    $("#peopleList").innerHTML = list.map((b) => `<button class="person" data-id="${b.id}">
      <div class="top"><b>${esc(nameOf(b))}</b>${b.last_weight ? flagChip(b.type === "child" ? b.last_weight.growth_flag : null) : ""}</div>
      <div class="sub">${esc(T()[b.type])}${b.type === "child" ? " · " + esc(ageText(b.age_months)) : ""}${b.guardian ? " · " + esc(guardianOf(b)) : ""} · ${esc(b.centre)}
      ${b.last_weight ? " · " + esc(T().lastWeight) + " " + esc(b.last_weight.weight_kg) + " kg" : ""}</div></button>`).join("");
  }
  $("#searchInput").addEventListener("input", renderPeople);
  $("#peopleList").addEventListener("click", async (e) => {
    const btn = e.target.closest(".person"); if (!btn) return;
    const b = await api(`/api/beneficiaries/${btn.dataset.id}`);
    const out = ((await dbAll("outbox")) || []).filter((o) => o.beneficiary_id === b.id);
    const rows = [...out.map((o) => ({ recorded_at: o.recorded_at, weight_kg: o.fields.weight_kg, vaccines: o.fields.vaccines_given || [], pending: true })), ...b.history];
    const d = $("#personDetail");
    d.innerHTML = `<h3>${esc(nameOf(b))} <span class="muted small">${esc(T()[b.type])}</span></h3>
      <p class="small">${b.guardian ? esc(T().guardian) + ": " + esc(guardianOf(b)) + " · " : ""}${b.type === "child" ? esc(T().age) + ": " + esc(ageText(b.age_months)) + " · " : ""}${esc(T().centre)}: ${esc(b.centre)}</p>
      ${b.type === "child" ? `<p class="small"><b>${esc(T().vaccinesGiven)}:</b> ${esc((b.vaccines_given || []).join(", ") || "—")}</p>` : ""}
      <h3>${esc(T().history)}</h3>
      <div class="table-wrap"><table><tr><th>${esc(T().date)}</th><th>${esc(T().weight)}</th><th>${esc(T().flag)}</th><th>${esc(T().vaccines)}</th><th>${esc(T().status)}</th></tr>
      ${rows.map((h) => `<tr><td>${esc((h.recorded_at || "").replace("T", " ").slice(0, 16))}</td><td>${h.weight_kg ?? ""}</td>
        <td>${b.type === "child" ? flagChip(h.growth_flag, h.z_score) : ""}</td><td>${esc((h.vaccines || []).join(", "))}</td>
        <td>${h.pending ? `<span class="tag">${esc(T().pendingSync)}</span>` : "✓ " + esc(T().synced)}</td></tr>`).join("")}</table></div>`;
    d.classList.remove("hidden");
    d.scrollIntoView({ behavior: "smooth" });
  });

  // ---------- registers ----------
  let currentReg = "growth";
  async function loadRegister(kind = currentReg) {
    currentReg = kind;
    $$("#regTabs button").forEach((b) => b.classList.toggle("on", b.dataset.reg === kind));
    let rows = [];
    try { rows = await api(`/api/registers/${kind}`); } catch { /* offline */ }
    const n = (r) => esc(S.lang === "en" ? r.name : r.name_local || r.name);
    const d = (s) => esc((s || "").replace("T", " ").slice(0, 16));
    const t = T();
    const cols = {
      growth: [[t.date, (r) => d(r.recorded_at)], [t.navPeople, n], [t.weight, (r) => r.weight_kg], [t.height, (r) => r.height_cm ?? ""], [t.zscore, (r) => r.z_score ?? ""], [t.flag, (r) => flagChip(r.growth_flag)], [t.centre, (r) => esc(r.centre)]],
      immunisation: [[t.date, (r) => esc(r.given_on)], [t.navPeople, n], [t.vaccines, (r) => esc(r.dose)], [t.guardian, (r) => esc(r.guardian || "")], [t.centre, (r) => esc(r.centre)]],
      ration: [[t.date, (r) => d(r.recorded_at)], [t.navPeople, n], [t.ration, (r) => (r.ration_given ? "✓" : r.ration_given === 0 ? "✕" : "")], ["→", (r) => esc(r.ration_next_due || "")], [t.centre, (r) => esc(r.centre)]],
      women: [[t.date, (r) => d(r.recorded_at)], [t.navPeople, n], ["", (r) => esc(t[r.btype])], [t.weight, (r) => r.weight_kg ?? ""], [t.ration, (r) => (r.ration_given ? "✓" : "")]],
      visits: [[t.date, (r) => d(r.recorded_at)], [t.navPeople, n], [t.weight, (r) => r.weight_kg ?? ""], [t.vaccines, (r) => esc((r.vaccines || []).join(", "))], [t.source, (r) => esc(r.source)], ["", (r) => esc((r.transcript || "").slice(0, 60))]],
    }[kind];
    $("#regTable").innerHTML = `<tr>${cols.map(([h]) => `<th>${esc(h)}</th>`).join("")}</tr>` +
      rows.map((r) => `<tr>${cols.map(([, f]) => `<td>${f(r)}</td>`).join("")}</tr>`).join("");
  }
  $("#regTabs").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) loadRegister(b.dataset.reg); });

  // ---------- supervisor ----------
  async function loadDashboard() {
    let d; try { d = await api("/api/dashboard"); } catch { return; }
    const t = T();
    const out = ((await dbAll("outbox")) || []).length;
    const k = [[d.beneficiaries, t.kBenef], [d.flagged.length, t.kFlag], [d.overdue_vaccines.length, t.kOverdue],
      [d.ration_pending, t.kRation], [d.voice_entries, t.kVoice], [d.same_day_rate == null ? "—" : Math.round(d.same_day_rate * 100) + "%", t.kSameDay],
      [out, t.pendingSync]];
    $("#kpis").innerHTML = k.map(([v, l]) => `<div class="kpi"><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("");
    const max = Math.max(1, ...Object.values(d.entries_per_day).flat());
    $("#perDay").innerHTML = `<div class="bars">${d.centres.map((c) => `<div class="bar-row"><span class="lbl">${esc(c)}</span>
      <div class="bar-cols">${d.entries_per_day[c].map((n, i) => `<div title="${esc(d.days[i])}: ${n}" style="height:${Math.max(3, (n / max) * 100)}%"><span>${n || ""}</span></div>`).join("")}</div></div>`).join("")}</div>`;
    $("#flagTable").innerHTML = `<table><tr><th>${esc(t.navPeople)}</th><th>${esc(t.weight)}</th><th>${esc(t.zscore)}</th><th>${esc(t.flag)}</th><th>${esc(t.date)}</th><th>${esc(t.centre)}</th></tr>
      ${d.flagged.map((f) => `<tr><td>${esc(S.lang === "en" ? f.name : f.name_local || f.name)}</td><td>${f.weight_kg} kg</td><td>${f.z_score}</td><td>${flagChip(f.flag)}</td><td>${esc((f.recorded_at || "").slice(0, 10))}</td><td>${esc(f.centre)}</td></tr>`).join("")}</table>`;
    $("#overdueTable").innerHTML = `<table><tr><th>${esc(t.navPeople)}</th><th>${esc(t.vaccines)}</th><th>${esc(t.date)}</th></tr>
      ${d.overdue_vaccines.map((v) => `<tr><td>${esc(S.lang === "en" ? v.name : v.name_local || v.name)}</td><td>${esc(v.dose)}</td><td>${esc(v.due)}</td></tr>`).join("")}</table>`;
  }

  // ---------- navigation, consent, settings ----------
  function show(view) {
    $$(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
    $$(".tabbar button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
    if (view === "people") loadPeople();
    if (view === "registers") loadRegister();
    if (view === "supervisor") loadDashboard();
    if (view === "home") refreshDue();
    window.scrollTo(0, 0);
  }
  $$(".tabbar button").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));

  const consented = () => store.get("bv_consent", "") === "1";
  function showConsent() { const d = $("#consent"); if (!d.open) d.showModal(); }
  $("#consentOk").addEventListener("click", () => { store.set("bv_consent", "1"); $("#consent").close(); });

  $("#langSelect").addEventListener("change", (e) => {
    S.lang = e.target.value; store.set("bv_lang", S.lang);
    applyI18n(); resetConvo(); setReply("");
    const active = ($(".view.active") || {}).id || "view-home";
    show(active.replace("view-", ""));
  });
  $("#settingsBtn").addEventListener("click", () => $("#settings").showModal());
  $("#closeSettings").addEventListener("click", () => $("#settings").close());
  $("#deleteLocal").addEventListener("click", async () => {
    if (!confirm(T().deleteLocal + "?")) return;
    try { if (idb) idb.close(); indexedDB.deleteDatabase("bolvaani"); localStorage.clear(); } catch { /* ignore */ }
    toast(T().deleted); setTimeout(() => location.reload(), 900);
  });
  $("#resetDemo").addEventListener("click", async () => {
    if (!confirm(T().resetDemo + "?")) return;
    try { await api("/api/reset", {}); toast(T().resetDone); refreshDue(); } catch { toast(T().offline); }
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
    refreshDue();
    syncOutbox();
    setInterval(syncOutbox, 20000);
    if (!consented()) showConsent();
    if (window.speechSynthesis) speechSynthesis.onvoiceschanged = () => {};
    if (!SR) setReply(T().noSpeechApi);
    if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  })();

  // Expose a tiny hook for automated UI tests.
  window.BolVaani = { handleText, state: () => ({ state: S.state, pending: S.pending }) };
})();
