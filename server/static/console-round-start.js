"use strict";
function precheckKind(w) {
  const all = new Set(w.flatMap(precheckSigns));
  const nouns = ["link", "slow", "disk"].filter((k) => all.has(k)).map((k) => PRECHECK_NOUN_HE[k]);
  return nouns.length ? `עם ${nouns.join(" או ")}` : "עם אזהרה";
}
function roomPrecheckHtml(r) {
  const w = r.wave_state === "open" && Array.isArray(r.precheck) ? r.precheck : [];
  if (!w.length) return "";
  return UI.note("warn", `<b>לפני ההתחלה — ${w.length === 1 ? "מגירה אחת" : `${w.length} מגירות`} בגל ${precheckKind(w)}</b>${impactList(w.map((x) => ["w", esc(x.text_he)]))}הגל יוצא גם כך, אבל לפני הכתיבה כל מגירה עוברת בדיקת כתיבה: מגירה שתימדד איטית — מתחת למהירות המינימלית לכונן שהשרת קובע, או פחות מחצי מהמגירות האחרות מאותו סוג במחשב — תיכשל בשמה, והשאר ימשיכו. התחלה עם האזהרה נרשמת ביומן.`);
}
/* ‏#65: גל שמחכה ליותר מגירות ממה שהצטרפו — מי חסר ולמה (/room.round.missing), ושלוש הפעולות
   של האפיון: כבה אותו (להחליף בו מגירות) / התחל בכל זאת / בטל. הגל אינו יוצא מקוצר מעצמו. */
function roomMissingHtml(r) {
  const miss = r.wave_state === "open" && Array.isArray(r.missing) ? r.missing : [];
  if (!miss.length) return "";
  const op = roomOperator();
  const rows = impactList(miss.map((x) => ["w", esc(x.text_he) + (x.pxe && x.pxe.state !== "hello" ? ` — ${esc(x.pxe.he)}` : "") + (op && x.can_poweroff
    ? ` <button type="button" class="btn sm" onclick="poweroffMissing(${jsStr(x.mac)})">כבה</button>` : "")]));
  const acts = op ? `<div class="acts"><button type="button" class="btn primary" onclick="startWave()">התחל עכשיו</button><button type="button" class="btn danger" onclick="stopRoom()">עצור סבב…</button></div>` : "";
  return UI.note("warn", `<b>חסרים בגל: ${miss.length === 1 ? "מחשב אחד" : `${miss.length} מחשבים`}</b> — ${r.ready_drives || 0} מגירות מוכנות, והגל לא יוצא מקוצר מעצמו.${rows}${acts}`);
}
function poweroffMissing(mac) {
  const r = roomRound(), x = r && (r.missing || []).find((m) => m.mac === mac);
  if (!roomOperator() || !x) return;
  const name = x.name || x.mac, shown = x.display_name || name;   // ‏#3123: ה-confirm_name הטכני, התצוגה "משכפל-N"
  if (x.local_copy) return localCopyPowerSheet(shown, "כיבוי", async () => {   /* #1367 (Nadav 14/10) */
    await post(`/room/missing/${encodeURIComponent(mac)}/poweroff`, { confirm_name: name, confirm_local_copy: true });
    toast(`בקשת כיבוי נשלחה ל-${shown}`); await loadDeploy(); });
  sheet({ title: `לכבות את ${shown}?`, sub: "כדי להחליף בו מגירות",
    note: impactList([["b", "המחשב נכבה דרך הסוכן ויוצא מהגל הפתוח"], ["w", "אחרי ההחלפה מדליקים אותו (או WoL) — הוא מצטרף לגל לבד"]]),
    danger: true, submitLabel: "כבה",
    onSubmit: async () => { await post(`/room/missing/${encodeURIComponent(mac)}/poweroff`, { confirm_name: name }); toast(`בקשת כיבוי נשלחה ל-${shown}`); await loadDeploy(); } });
}
/* #1367 (Nadav 14/10): the hello says a local clone is writing on this machine. A power-off or
   reboot now leaves the target disk broken; the request goes with confirm_local_copy, and only
   then does the agent act in the middle of the copy (without it the agent drops it, logged). */
function localCopyPowerSheet(name, verb, onSubmit) {
  const off = verb === "כיבוי";
  sheet({ title: off ? `לכבות את ${name}?` : `לאתחל את ${name}?`, sub: "המחשב באמצע שיכפול מקומי",
    note: impactList([["w", `המחשב באמצע שיכפול מקומי — ${off ? "כיבוי" : "אתחול"} עכשיו — דיסק יעד שעדיין לא הושלם יישאר שבור ולא שמיש. ${off ? "לכבות" : "לאתחל"} בכל זאת?`],   /* #2240: נוסח המוקאפ (נדב 31/10) */
      ["b", "הסוכן מסמן את היעדים כנכשלו ומדווח ליומן לפני ש" + (off ? "הוא נכבה" : "הוא מאותחל")]]),
    danger: true, submitLabel: off ? "כבה בכל זאת" : "אתחל בכל זאת", onSubmit });
}
/* ‏#2528 (שלב 1): מחשב שיכפול כבה או אותחל באמצע הסבב וחזר (/room.round.interrupt). השרת אינו כותב בלי תשובה:
   "כתוב מחדש את הדיסקים שלא הושלמו" פותח את הגל הבא — דיסק שהושלם אינו נכתב שוב, בכל מגירה שהוא יושב בה —
   ו"סגור את הסבב" סוגר. הנוסח והכפתורים מהשרת (אותו טקסט בכל מסך), באותה הערה כתומה כמו "חסרים בגל" (#65).
   בקונסולה עונה מנהל (משתמש הפצה עונה ממחשב הבנייה, נדב 12/11); מי שאינו מפעיל רואה את השאלה בלי הכפתורים.
   אחרי תשובה בזמן שהגל עוד רץ — שורה שקטה עד שהוא מסתיים. */
function roomInterruptHtml(r) {
  const q = r.interrupt;
  if (!q) return "";
  const b = q.buttons_he || {};
  if (q.answer) return UI.note("info", `<b>${esc(q.text_he)}</b> התשובה התקבלה ("${esc(b[q.answer] || q.answer)}") — תיושם כשהגל הנוכחי יסתיים.`);
  const at = (p) => typeof p === "string" ? connText(p) : `דיסק ${Number(p)}`;   // ‏#3561: NVMe/SAS — מפתח החיבור
  const where = (d) => d.port == null ? "אינו מחובר עכשיו" : at(d.port) + (d.was_port != null && d.was_port !== d.port ? ` (היה ב${at(d.was_port)})` : "");
  const rows = impactList((q.machines || []).flatMap((m) => (m.disks || []).map((d) => ["w", `${esc(m.name || m.mac)} · ${where(d)} · ${ltr(d.serial)} — לא הושלם`])));
  /* השעון נספר מהמאוחר מבין רגע השאלה לסוף הגל (נדב 13/11): כל עוד הגל רץ במחשבים אחרים הוא עוד לא התחיל */
  const left = q.expires_in_s == null ? "" : q.wave_running
    ? `הגל עוד רץ במחשבים אחרים, והתשובה תיושם כשהוא יסתיים. בלי תשובה בתוך ${fmtEta(q.expires_in_s)} אחרי סוף הגל, הסבב ייסגר ושום דבר לא ייכתב.`
    : `בלי תשובה הסבב ייסגר בעוד ${fmtEta(q.expires_in_s)}, ושום דבר לא ייכתב.`;
  const acts = roomOperator() ? `<div class="acts"><button type="button" class="btn primary" onclick="answerInterrupt('rewrite')">${esc(b.rewrite || "")}</button><button type="button" class="btn danger" onclick="answerInterrupt('close')">${esc(b.close || "")}</button></div>` : "";
  return UI.note("warn", `<b>${esc(q.text_he)}</b> שום דיסק לא נכתב עד שתהיה תשובה.${rows}${left}${acts}`);
}
async function answerInterrupt(choice) {
  if (!roomOperator()) return;
  try {
    const r = roomRound(), q = r && r.interrupt;   // התשובה חלה רק על המכונות שהמסך הציג (סקירה 1-ב)
    await post("/room/interrupt", { answer: choice, machines: ((q && q.machines) || []).map((m) => m.mac) });
    toast(choice === "close" ? "הסבב נסגר" : "הדיסקים שלא הושלמו ייכתבו מחדש");
  } catch (e) { toast("התשובה לא נרשמה: " + e.message, 6000); }   // ‏409 — מישהו אחר כבר ענה
  await loadDeploy();
}
/* #3137: the open wave waits for its image's index (a fresh capture, a copy, an import) -- the server derives it now */
function roomPreparing(r) {
  return !!(r && r.wave_state === "open" && r.preparing && r.preparing.state === "preparing");
}
/* ‏#3569 (מוקאפ ב' פריט 3, הכרעת נדב 01/12: סבב מתחיל לפי מינימום משכפלים או לפי זמן): בגל פתוח — כמה מהמשכפלים שנבחרו
   מחוברים ומי עוד לא. "מחובר" = אותו מצב כרטיס שהחדר מציג (לא "לא מחובר" ולא "דלוק — מחכה ללחיצה"). null = אין גל פתוח שממתין. */
function roomWaiting(r, kids) {
  if (!r || r.state === "failed" || r.wave_state !== "open" || roomPreparing(r)) return null;
  const list = kids || roundMachines(roomMachines(), r);
  const up = list.filter((m) => { const s = roomCardState(m); return !s.off && !s.held; });
  /* #5200: מכונה מוחזקת (דלוק, מחכה ללחיצה) אינה "עוד לא התחברה" — היא נשארת על מסך הסיום ולא תצטרף; הסיבה היא של הכרטיס. */
  const held = list.filter((m) => roomCardState(m).held);
  return { total: list.length, up: up.length,
    missing: list.filter((m) => !up.includes(m) && !held.includes(m)).map((m) => machineName(m) || m.mac),
    held: held.map((m) => ({ name: machineName(m) || m.mac, line: heldLine(m, (roomMachine(m.mac) || {}).held) })) };
}
function roomWaveHint1(r) {
  if (roomPreparing(r)) {
    return UI.note("info", `${esc(r.preparing.he)} — השרת גוזר את האינדקס של האימג' (קליטה טרייה, העתקה או ייבוא). הגל ייצא מעצמו כשההכנה תסתיים והמגירות מוכנות.`);
  }
  if (r.wave_state === "open") {
    const ready = r.ready_drives || 0, need = Math.max(0, (r.remaining_drives || 0) - ready);
    const fc = forecastText(r.forecast, null);   // #1843
    const w = roomWaiting(r), n = w ? w.missing.length : 0, hs = w ? w.held : [];
    if (n || hs.length) {   // #3569: מי חסר, ובכמה זמן הגל יוצא לבד — הספירה רק כשהשרת באמת מתחיל לפי זמן (`wait.remaining_s`, בצל אין)
      const secs = r.wait && r.wait.remaining_s != null ? hmsClock(r.wait.remaining_s) : null;
      const left = secs ? `, או בעוד ${secs} דקות (כך קבע המוח)` : "";
      const names = n < 2 ? w.missing[0] : `${w.missing.slice(0, -1).join(", ")} ו${w.missing[n - 1]}`;
      /* #5200: מוחזק הוא לא "עוד לא התחבר": אותו נוסח כמו בכרטיס שלו (HELD_HE + הסיבה), והגל לא מבטיח התחלה "כשכולם מחוברים" — הוא לא יתחבר */
      const parts = [
        n ? `${esc(names)} עוד לא ${n === 1 ? "התחבר" : "התחברו"}.` : "",
        ...hs.map((h) => `${esc(h.name)}: ${esc(HELD_HE)} — ${esc(h.line)}. הלחיצה היא על המסך שלו (או "כבה" בכרטיס שלו); בלעדיה הוא לא יצטרף לגל.`),
        !hs.length ? `הגל יתחיל לבד כשכולם מחוברים${left}.` : secs ? `הגל יתחיל לבד בעוד ${secs} דקות (כך קבע המוח).` : "",
        "אפשר להתחיל עכשיו עם מי שמחובר."];
      return UI.note("info", `<b>הגל ממתין למשכפלים:</b> ${parts.filter(Boolean).join(" ")}${fc ? ` · ${esc(fc)}` : ""}`);
    }
    return UI.note("info", `הגל ממתין: ${ready} מגירות מוכנות, צריך עוד ${need} — או "התחל עכשיו". החלפתם מגירות? הדליקו את המכונות והן יצטרפו.${fc ? ` · ${fc}` : ""}`);
  }
  return "";
}
/* #3638/#3667 (נדב 01/12, מוקאפ ב' פריט 4): זמן הסיום כטווח, לא כמספר חד -- "בערך 6 עד 11 דקות". הטווח של השרת (`round.eta_range_s`,
   הוא מחשב אותו); לקונסולה אין חשבון משלה. מעגל החוצה: התחתון כלפי מטה, העליון כלפי מעלה, ומתחת לדקה -- "פחות מדקה". */
function etaRangeHe(g) {
  if (g.high_s < 60) return "פחות מדקה";
  const lo = Math.max(1, Math.floor(g.low_s / 60)), hi = Math.max(lo, Math.ceil(g.high_s / 60));
  return lo === hi ? `בערך ${hi === 1 ? "דקה" : `${hi} דקות`}` : `בערך ${lo} עד ${hi} דקות`;
}
/* "כדקה וחצי" -- שניות בחצאי דקות (90 -> דקה וחצי; 120 -> שתי דקות) */
function aboutMinutesHe(s) {
  const m = Math.round(s / 30) / 2, whole = Math.floor(m), half = m % 1 !== 0 ? " וחצי" : "";
  return "כ" + (whole === 0 ? "חצי דקה" : whole === 1 ? `דקה${half}` : whole === 2 ? `שתי דקות${half}` : `${whole} דקות${half}`);
}
/* עד שה-ETA נמדד: "עוד לא נמדד" ובתחילת הגל גם מתי -- מה שהשרת אמר (`round.eta_min_sample_s`), לא קבוע של הקונסולה */
function etaNotMeasuredHe(r) {
  const min = r.eta_min_sample_s;
  return Number.isFinite(min) && min > 0 && r.elapsed_s != null && r.elapsed_s < min
    ? `זמן הסיום עוד לא נמדד, יחושב אחרי ${aboutMinutesHe(min)} של שידור` : "זמן הסיום עוד לא נמדד";
}
function roomWaveRunning(r) {
  if (r.wave_state !== "running") return "";
  const parts = [];
  if (r.elapsed_s != null) parts.push(`עבר ${hmsClock(r.elapsed_s)}`);
  if (r.rate_bps != null && r.rate_bps > 0) parts.push(ltr(`${fmtBytes(r.rate_bps)}/שנ'`));
  if (r.eta_s != null && r.rate_bps != null && r.rate_bps > 0) parts.push(r.eta_range_s ? `נותרו ${etaRangeHe(r.eta_range_s)}` : `נותרו ~${hmsClock(r.eta_s)}`);   // שרת ישן בלי טווח: המספר כמו שהיה
  else if (r.forecast && r.forecast.seconds != null) parts.push(forecastText(r.forecast, null));   // #1843: עד שהקצב נמדד
  else if (parts.length) parts.push(etaNotMeasuredHe(r));
  return `הגל משדר — ${parts.length ? parts.join(" · ") : "זמן וקצב טרם נמדדו"}. מכונה שסיימה — מכבים, מחליפים מגירות, מדליקים.`;
}
/* #3667 (נדב 01/12, מוקאפ ב' פריט 4): שלוש שורות ההתראה של המוח מתחת לחדר -- משכפל שלא מתעורר, קפיצה באיבוד חבילות, המלצת חיווט.
   הטקסט והצבע של השרת (`/room.brain_notes[]`: kind, level warn|info, lead_he, text_he); הקונסולה רק מציירת, באותו עיצוב כמו שאר
   ההערות (UI.note). המוח מציע ולא פוסל. אין ממצא = אין שורה; שדה שחסר (שרת ישן) = אין שורות. */
function roomBrainNotes() {
  const notes = ROOM && Array.isArray(ROOM.brain_notes) ? ROOM.brain_notes : [];
  const out = notes.filter((n) => n && typeof n.text_he === "string" && ["warn", "info"].includes(n.level)).map((n) =>
    UI.note(n.level, `${n.lead_he ? `<b>${esc(n.lead_he)}</b> ` : ""}${esc(n.text_he)}`));
  return out.length ? `<div class="c12 rnotes">${out.join("")}</div>` : "";
}
/* ‏#1954: דיסק שנבחר כשהמשכפל היה כבוי, ובחריץ שלו נמצא דיסק אחר (או אף דיסק) כשהוא עלה — השרת הוציא
   אותו מהסבב (round.target_slots[].wake_skipped) ולא כתב אליו. נאמר בגלוי, לא נעלם מהכרטיס בשקט. */
function roomWakeSkipped(kids, r) {
  const out = [];
  for (const t of r && Array.isArray(r.target_slots) ? r.target_slots : []) {
    const m = kids.find((k) => k.mac === t.mac) || { mac: t.mac };
    for (const w of Array.isArray(t.wake_skipped) ? t.wake_skipped : []) {
      const found = w.found ? `דיסק אחר (${ltr(w.found)})` : "אין דיסק";
      const at = w.key ? (w.key.startsWith("nvme:") ? { pci: w.key.slice(5) } : { scsi: w.key.slice(5) }) : { port: w.port };   // #3561: an NVMe/SAS drawer has a key, not a port
      out.push(UI.note("warn", `<b>${esc(machineName(m))} · ${esc(diskLabel(m, at))}</b> — נבחר כשהמשכפל היה כבוי (${ltr(w.serial)}); כשעלה, בחריץ ${found}. <b>המגירה דולגה ולא נכתבה.</b>`));
    }
  }
  return out.length ? `<div class="c12 rnotes">${out.join("")}</div>` : "";
}
/* ‏#1269: מה קרה לדרייברים של כל מגירה (drawer_list[].drivers). ‏#1331 (מוקאפ 17/10, גרסה 2): השורה
   של כל דיסק יושבת עכשיו מתחת לפס שלו (roundDskHtml); כאן — סיכום אחד, ומתחתיו הערה לכל דיסק שדורש
   יד: אדום = דרייבר האחסון לא הוגדר (עלול לא לעלות), כתום = לא הונחו (#856: השחזור הושלם). */
function roomDriversResults(kids) {
  const r = roomRound(), out = [];
  let staged = 0, failed = 0, noModel = 0;
  for (const m of kids) {
    for (const s of r ? roundSlots(m, r) : []) {
      const o = s.live && s.disk.drivers;
      if (!o || !o.state) continue;
      const where = `<b>${esc(machineName(m))} · ${esc(slotLabel(m, s.n, s.disk))}</b>`;
      if (o.state === "staged") staged++;
      else if (o.state === "failed") failed++;
      else if (o.reason === "no_model") noModel++;
      if (driversTone(o) === "bad") out.push(UI.note("err", `<span>${where} — ${esc(bootStorageText(o.boot))}. <b>${BOOT_RISK_HE}.</b></span>`));
      if (o.state === "failed") out.push(UI.note("warn", `<span>${where} — דרייברים לא הונחו — ${esc(o.error || "סיבה לא ידועה")}. המחשב יעלה בלי הדרייברים של הדגם; השחזור עצמו הושלם.</span>`));
    }
  }
  const counts = [staged ? `${staged} ${staged === 1 ? "מגירה הונחה" : "מגירות הונחו"}` : "", failed ? `${failed} ${failed === 1 ? "לא הונחה" : "לא הונחו"}` : "",
    noModel ? `${noModel} בלי דגם` : ""].filter(Boolean).join(", ");
  if (!counts && !out.length) return "";
  const over = r && r.wave_state && !["open", "running"].includes(r.wave_state)
    ? `גל ${r.wave_number} הסתיים — נכתבו ${r.written_drives || 0} מתוך ${r.target_drives || 0}. ` : "";
  return `<div class="c12 rnotes">${counts ? UI.note("info", `${over}דרייברים: ${counts}.`) : ""}${out.join("")}</div>`;
}
/* #1376 (נדב 17/10, גרסה ב׳ — אותה צורה כמו מסך השיכפול בגואי ודף "מחשבי שיכפול"): כרטיס לכל מחשב שבסבב,
   שורה לכל מגירה שנבחרה — "דיסק N", פס, מצב ואחוז. רק מה ש-round.target_slots (‏{mac, ports}) מנה;
   בלי בחירה (סבב ישן, null) — כל המגירות של המחשב. סיבת כשל נאמרת על המגירה, לא רק ב-tooltip. */
function roundSlots(m, r) {
  const t = r && Array.isArray(r.target_slots) ? r.target_slots.find((x) => x.mac === m.mac) : null;
  const ports = t && Array.isArray(t.ports) ? new Set(t.ports) : null;
  const keys = t && Array.isArray(t.keys) ? new Set(t.keys) : new Set();   // #3561: מגירות NVMe/SAS שנבחרו, לפי מפתח החיבור
  // #2201: חריץ שנבחר ולא היה בו דיסק — השרת סגר אותו לסבב (target_slots[].no_disk) והוציא אותו מ-ports.
  // השורה נשארת בכרטיס, כנכשלת בשמה — גם כשהחריץ ריק עכשיו (s.disk null).
  const noDisk = new Set(t && Array.isArray(t.no_disk) ? t.no_disk.map(Number) : []);
  const portOf = (s) => (s.disk && s.disk.port != null ? Number(s.disk.port) : /^sata:\d+$/.test(s.key || "") ? Number(s.key.slice(5)) : null);
  const slots = machineSlots(m).slots.map((s) => (noDisk.has(portOf(s)) ? { ...s, noDisk: true } : s));
  return ports ? slots.filter((s) => s.noDisk || (s.disk && (ports.has(s.disk.port) || keys.has(connKey(s.disk))))) : slots;
}
/* שורת דיסק בכרטיס המשכפל — המוקאפ (P.deploy, ‏.dsk): "דיסק N" · פס · אחוז. הכול מ-drawer_list של /room:
   אחוז = bytes_written/bytes_total (‏done = 100); אין דיווח = "—", לא 0% (עיקרון 5); נכשל = "נכשל" בפס אדום
   מלא; אדום שלא נכתב בסבב (SMART, #1732) = "דולג". המצב המילולי והסיבה הגולמית — בריחוף (diskTitle).
   ‏#1386: "בטל…" על שורה שכותבת, למפעיל סבבים — מופיע בריחוף/פוקוס מעל האחוז (בלי ריחוף — תמיד). ‏#1331: שורת
   הדרייברים מתחת לשורה, רק כשהדיסק דיווח. */
function roundDskHtml(m, s) {
  const d = s.disk, label = s.n != null ? slotLabel(m, s.n, d) : rowLabel(m, s);
  const live = !!(d && s.live && d.state), red = !!d && slotClass(s) === "err";
  const gone = live && d.state === "cancelled", going = live && d.state === "writing" && !!d.cancel;
  let pct = 0, bar = "", text, rc = "";
  if (s.noDisk) { text = "נכשל"; bar = "err"; pct = 100; rc = " bad"; }   // #2201: נבחר ולא היה בו דיסק — נכשל, לא "ריק"
  else if (!d) { text = "ריק"; rc = " vacant"; }
  else if (!live && s.live && d.cancelled_round) { text = "בוטל"; rc = " cancelled"; }   // #1936: בוטל בגל קודם — סגור בסבב, לא נכתב
  else if (!live && s.live && d.fresh === false && !d.skipped_red) { text = "נכתב"; bar = "ok"; pct = 100; }   // #1790: נכתב בגל קודם בסבב — אינו יעד בגל הזה
  else if (!live) { text = red ? "דולג" : "—"; bar = red ? "err" : ""; rc = red ? " bad" : ""; }
  else if (gone) { text = "בוטל"; rc = " cancelled"; }
  else if (going) { text = "מבטל…"; bar = "warn"; rc = " cancelling"; }
  else if (drawerPulled(d)) { pct = d.bytes_total > 0 ? Math.round(100 * (d.bytes_written || 0) / d.bytes_total) : 0; text = "נשלף"; bar = "idle"; rc = " pulled"; }   // #3209: grey, as the cloner screen
  else if (d.state === "failed") { text = "נכשל"; bar = "err"; pct = 100; rc = " bad"; }
  else {
    pct = d.bytes_total > 0 ? Math.round(100 * (d.bytes_written || 0) / d.bytes_total) : d.state === "done" ? 100 : 0;
    bar = d.state === "done" ? "ok" : slotClass(s) === "warn" || stallText(d) ? "warn" : ""; text = `${pct}%`;
  }
  const meter = live && !gone && !going && d.state !== "failed" ? ` role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct}"` : "";
  const act = live && d.state === "writing" && !going && d.dev && roomOperator()
    ? `<button type="button" class="btn sm danger dx" onclick="cancelDrawer('${encodeId(m.mac)}',${Number(s.n)})" aria-label="בטל את הכתיבה ל${esc(label)}">בטל…</button>` : "";
  const drv = live && d.drivers && d.drivers.state ? `<span class="dline ${driversTone(d.drivers)}">${esc(driversOutcomeText(d.drivers))}</span>` : "";
  const rb = live && d.state !== "failed" ? readbackLine(d) : "";   // #1805
  const tl = live ? stagesLine(d) : "";   // #1883
  const warn = live && d.state === "done" && d.error ? `<span class="dline warn" title="${esc(d.error)}">${esc(d.error_short || d.error)}</span>` : "";   // #2987: the short words; the whole one in the hover   // #2042: done with a warning (an orange disk's "SMART: …"), as the cloner screen's "הושלם — …"
  const note = live && d.state === "done" && d.note ? `<span class="dline">${esc(d.note)}</span>` : "";   // #3167: a note, grey -- the row stays green
  const stl = live && !going && stallText(d) ? `<span class="dline warn">${esc(stallText(d))}</span>` : "";   // #2988
  const pld = live && !gone && !going && drawerPulled(d) ? `<span class="dline">${PULLED_HE}</span>` : "";   // #3209
  const nod = s.noDisk ? `<span class="dline bad">${esc(`אין דיסק ב${s.n != null ? `מגירה ${s.n}` : label} — לא נכתבה בסבב הזה`)}</span>` : "";   // #2201
  return `<div class="dsk${rc}${s.noDisk ? " bay-emphasis err" : bayEmphasis(s)}" data-slot="${s.n ?? ""}"${d ? ` title="${esc(diskTitle(m, s, d))}"` : ""}><span>${esc(label)}</span><div class="bar ${bar}"${meter}><i style="--w:${pct}%"></i></div><b>${esc(text)}</b>${act}${stl}${pld}${nod}${warn}${note}${drv}${rb}${tl}</div>`;
}
/* ‏#3209 (נדב 14/11, מסך המשכפל #3304; הצבע והנוסח כמו שם): מגירה שנשלפה והסבב עוד מחכה לה — `drawer_list[].pulled`
   (השרת, `room._pulled`: היעד failed, הסוכן אמר pulled, והמכונה עוד writing). אפור, מצב תהליך, לא פסק דין: "נשלף · ממתין
   להחזרה". `state` נשאר failed (השרת וההחלטות קוראים אותו), ולכן כל מקום שקורא `state === "failed"` שואל קודם כאן. */
const PULLED_HE = "נשלף · ממתין להחזרה";
function drawerPulled(d) {
  return !!d && d.state === "failed" && d.pulled === true;
}
/* ‏#2988 (מוקאפ 06-bay-states, נדב 12/11): מגירה שעומדת באמצע הכתיבה -- מהסוכן (‏drawer_list[].stall, ‏agent/lib/restore/stall.sh)
   תוך שניות, לא כשהתקרה נגמרת. ‏#3726 (הכרעת נדב 12/11, ‏#2997): מציגים **רק את הזמן שעבר** (‏stall_s), בלי "ייכשל אחרי" ובלי "עד":
   התקרה (‏stall_limit_s) נשארת בחוט וביומן ואינה מוצגת, כי המספר הזה בדרך כלל אינו מה שקורה (#3035). ההכרעה עצמה לא השתנתה. */
function stallText(d) {
  if (!d || d.state !== "writing" || d.stall_s == null) return "";
  if (d.stall === "waiting_disk") return `ממתין לדיסק… הכתיבה עומדת ${d.stall_s} ש'`;
  if (d.stall === "waiting_net") return `הרשת נותקה — ממתין ${d.stall_s} ש' · הדיסק לא נמחק`;
  return "";
}
/* ‏#1883: כמה זמן ארך כל שלב במגירה (‏drawer_list[].stages, ‏[{stage, seconds}]) — שורה מתחת לפס, אחרי
   שהמגירה הסתיימה. ‏null = לא נמדד: אין שורה (לא "0"). */
const STAGE_HE = { gpt: "טבלה", expand: "הרחבה", readback: "אימות", grow: "הגדלה" };
function stagesLine(d) {
  if (!Array.isArray(d.stages) || !d.stages.length) return "";
  const parts = d.stages.map((s) => `${/^p\d+$/.test(s.stage) ? "מחיצה " + s.stage.slice(1) : STAGE_HE[s.stage] || s.stage} ${hmsClock(Math.round(s.seconds))}`);
  return `<span class="dline" title="זמן כל שלב, לפי שעון המחשב">${esc("שלבים: " + parts.join(" · "))}</span>`;
}
/* כרטיס משכפל — המוקאפ: שם + תגית ("מחובר" / "לא מחובר" / "דיסק אדום"), שורת משנה (IP; לא מחובר — "לא הצטרף
   לסבב"; אדום — איזה דיסק ולמה, ומה כן נכתב), ושורה לכל דיסק שהסבב כותב אליו (round.target_slots). אדום = רקע
   אדום, לא מחובר = מקווקו. WoL למשכפל כבוי (#984) — בריחוף/פוקוס. ה-MAC בריחוף על הכרטיס. */
function roomMachHtml(m, r) {
  const st = roomCardState(m), rm = roomMachine(m.mac), slots = roundSlots(m, r), net = netFor(m.mac);
  const failed = slots.filter((s) => s.noDisk || (s.disk && slotClass(s) === "err"));   // #2201: נבחר ולא היה בו דיסק — נכשל
  const done = slots.filter((s) => s.live && s.disk.state === "done");
  const gone = slots.filter((s) => s.live && s.live.state === "cancelled");   // #1386
  const bootRisk = slots.filter((s) => s.live && s.disk.drivers && driversTone(s.disk.drivers) === "bad");   // ‏#1331: הדיסק עלול לא לעלות
  const red = failed.length > 0 || bootRisk.length > 0;
  const name = (s) => slotLabel(m, s.n, s.disk);
  // #2987: a failed disk says the agent's short sentence (error_short); the diagnosis (error) stays in the hover
  const why = (s) => s.noDisk ? "אין דיסק במגירה" : s.disk.state === "failed" ? drawerDisplayError(s.disk) : s.fail && s.fail.cause === "readonly" ? failureCauseText(s.fail)
    : slotRule(s).target_reason_short_he || "SMART נכשל";   // #2848: the rule's reason, short on the card -- the brain's words (#3666)
  let sub;
  // #2987 (Nadav 12/11): a line per disk, not one paragraph
  if (failed.length) sub = failed.map((s) => `<div class="ms-line">${esc(`${name(s)} — ${why(s)}`)}</div>`).join("") + (done.length ? `<div class="ms-line">${esc(`${done.map(name).join(", ")} ${done.length === 1 ? "משוחזר" : "משוחזרים"}`)}</div>` : "");
  else if (st.held) sub = esc(`${HELD_HE} — ${heldLine(m, rm.held)}`);   // #2031
  else if (st.off) sub = r.wave_state === "open" ? "הגל יתחיל כשיתחבר" : "לא מחובר — לא הצטרף לסבב";   // #3569
  else sub = (net && net.ip ? `<bdi dir="ltr">${esc(net.ip)}</bdi>` : "כתובת לא ידועה") + (rm && rm.awake && !rm.joined && r.wave_state === "running" ? " · לא הצטרף לגל" : "");
  const reds = failed.length + bootRisk.filter((s) => !failed.includes(s)).length;   // #2987: "2 דיסקים אדומים", not "2 דיסק אדום"
  const pill = red ? UI.pill("err", reds > 1 ? `${reds} דיסקים אדומים` : "דיסק אדום")
    : st.off && r.wave_state === "open" ? UI.pill("info", "מחכה לחיבור") : UI.pill(st.cls, st.text);   // #3569: לא "לא מחובר" — הגל מחכה לו
  const wol = st.held ? heldButton(m) : st.off && roomOperator() ? `<button class="btn sm wx" onclick="wakeMachine('${encodeId(m.mac)}')" title="WoL למכונה הזו בלבד (#984)">WoL</button>` : "";
  const notes = bootRisk.map((s) => `<div class="mach-note err">${esc(name(s))} — ${BOOT_RISK_HE}</div>`).join("")   // ‏#1331
    + gone.map((s) => `<div class="mach-note">${esc(rowLabel(m, s))} — <bdi>${esc((s.live.cancel && s.live.cancel.text_he) || "בוטל")}</bdi> · ${esc(s.live.error || "טבלת המחיצות נמחקה, הדיסק יוצג ריק")}</div>`).join("");
  return `<div class="mach${red ? " err" : st.off ? " off" : ""}" data-mac="${esc(m.mac)}" title="${esc(m.mac)}"><div class="mt"><span>${esc(machineName(m) || m.mac)}</span>${pill}${wol}</div><div class="ms">${sub}</div><div class="dsks">${slots.map((s) => roundDskHtml(m, s)).join("")}</div>${notes}</div>`;
}
/* #1386 (נדב 17/10): "בטל דיסק זה" — חלון ה-danger הרגיל של הקונסולה (sheet + impactList), כמו בשאר הדפים.
   היציאה היא "המשך לכתוב" ולא "ביטול" — בחלון שכל עניינו ביטול, "ביטול" ליד "בטל" הוא תאונה. האישור הוא הכפתור האדום בלבד (#1270). */
function cancelDrawer(macEnc, n) {
  if (!roomOperator()) return;
  const mac = decodeURIComponent(macEnc), m = findMachine(mac) || { mac };
  const s = machineSlots(m).slots.find((x) => x.n === n && x.disk && x.disk.dev);
  if (!s) { toast("המגירה לא נמצאה בסבב — רעננו את המסך", 6000); return; }
  const d = s.disk, dev = d.dev, label = slotLabel(m, s.n, d);
  const pct = d.bytes_total > 0 ? Math.round(100 * (d.bytes_written || 0) / d.bytes_total) : null;
  const sub = [machineName(m) || mac, `מגירה ${s.n}`, d.model || "", d.size_bytes ? fmtBytes(d.size_bytes) : "",
    pct != null ? `עכשיו ב-${pct}%` : ""].filter(Boolean).join(" · ");
  sheet({ title: `לבטל את הכתיבה ל${label}?`, sub, danger: true,
    note: impactList([["b", "<b>הכתיבה לדיסק הזה נעצרת מיד.</b> מה שכבר נכתב — נזרק."],
      ["b", "<b>טבלת המחיצות שלו נמחקת</b> והוא יוצג ריק, בלי מערכת. הפעולה אינה הפיכה."],
      ["ok", "<b>שאר המגירות ממשיכות</b> באותו זרם, בלי עצירה."],
      ["ok", "בסבב הבא הדיסק ייבחר ככתיבה רגילה (ירוק). לא נחשב כשל."]]),
    hint: `יירשם ביומן: בוטל על ידי ${ME ? ME.username : ""}`,
    cancelLabel: "המשך לכתוב", submitLabel: `בטל את ${label}`,
    onSubmit: async () => { await post("/room/drawer/cancel", { mac, dev }); toast(`${label} — מבטל; שאר הדיסקים ממשיכים`); await loadDeploy(); } });
}
/* ‏#1331: מגירה כלשהי בסבב דיווחה מה קרה לדרייברים שלה — כמו dv_any בגואי הנייטיבי. */
function roomAnyDrivers(kids, r) {
  return kids.some((m) => roundSlots(m, r).some((s) => s.live && s.disk.drivers && s.disk.drivers.state));
}
/* מוקאפ console-full.html (P.deploy), אחד-לאחד: כרטיס "חדר המשכפלים" — בסבב, כרטיס לכל משכפל שבסבב;
   בלי סבב, מצב ריק עם "התחל סבב" (הגריד המלא של החדר מוצג בחלון פתיחת הסבב). "כיבוי כל המשכפלים…"
   בפעולות הכרטיס — למנהל בלבד (‏poweroffRoom), ובזמן סבב פעיל השרת מסרב והחלון אומר זאת. */
function roomGridCard(kids) {
  const r = roomRound(), admin = isAdmin(), op = roomOperator();
  /* ‏#3123 (מוקאפ ב' פריט 5): "השאר דלוקים…" ליד "כבה את כל המשכפלים…" — שניהם מכבים מחשבים, ולכן טקסט אדום עם מסגרת */
  const acts = admin ? `<button class="btn sm danger" onclick="keepOnRoom()">השאר דלוקים…</button><button class="btn sm danger" onclick="poweroffRoom('${encodeId("grp_CLONERS")}')">כבה את כל המשכפלים…</button>` : "";
  const legend = r && roomAnyDrivers(kids, r) ? `<div class="drv-legend">מתחת לכל דיסק — מה קרה לדרייברים שלו: אפור = הונחו או אין חבילה · כתום = לא הונחו (המחשב יעלה בלעדיהם) · אדום = דרייבר האחסון לא הוגדר (הדיסק עלול לא לעלות)</div>` : "";
  const body = !kids.length
    ? UI.empty("אין מחשבי שיכפול רשומים — הוסיפו אותם במחשבים (MAC + שם) לפני שפותחים סבב.", admin ? `<button class="btn primary" onclick="openClass('grp_CLONERS')">למחשבי השיכפול</button>` : "")
    : r ? `${legend}<div class="rgrid round">${kids.map((m) => roomMachHtml(m, r)).join("")}</div>${roomFootHtml(r)}`
    : UI.empty("בחרו אימג' ומחשבי יעד כדי להתחיל. מחשבים כבויים יידלקו דרך WoL.", op ? `<button class="btn primary" onclick="openRoomRound()">התחל סבב</button>` : "", "אין סבב פעיל");
  return UI.card({ title: "חדר המשכפלים", small: r ? "כשל במחשב אחד לא עוצר את השאר" : "", acts, cls: "c12", body });
}
/* השאלה הפתוחה למפעיל — בדף, לא במודאל. הצבע = מה קורה בלי תשובה (הכרעת נדב 16/09):
   כתום ממשיך לכתוב, אדום מדלג. הפעולות: מוניטור (לענות ליד המסך), "נקה" על רשומת אדום
   (אחרי החלפת דיסק/כבל). ‏#2044: אין שאלת SMART שעונים עליה מכאן. */
function roomNotes(kids, st, hint = "") {
  const admin = isAdmin(), out = hint ? [hint] : [], asked = new Set(st.prompts.map((m) => m.mac));
  const clears = (items) => admin ? items.filter((x) => x.s.fail).map((x) => UI.link(`נקה כשל קודם — ${machineName(x.m)} · ${slotLabel(x.m, x.s.n, x.s.disk)}`, `clearDiskFailure(${Number(x.s.fail.id)})`)) : [];
  for (const m of st.prompts) {
    const red = st.red.filter((x) => x.m.mac === m.mac), warn = st.warn.filter((x) => x.m.mac === m.mac);
    const fate = red.length ? `<b>אדום — בלי תשובה הסוכן מדלג</b> על ${esc(whereList(red))}` : warn.length ? `<b>כתום — בלי תשובה הסוכן ממשיך לכתוב</b> על ${esc(whereList(warn))}` : "<b>ממתין לתשובה ליד המכונה</b>";
    const acts = [admin ? UI.link("לענות ליד המסך — דף המוניטור", `selectPageById('monitor')`) : "", ...clears(red),
      `תשובה מהקונסולה אינה זמינה לשאלה הזאת — עונים ליד המכונה (תפריט טקסט, או סוכן ישן שאינו מציע אותה)`].filter(Boolean).join(" · ");
    out.push(UI.note(red.length ? "err" : "warn", `<b>${esc(machineName(m))}</b> ממתין למפעיל: <span dir="${/[א-ת]/.test(promptHe(m.prompt)) ? "rtl" : "ltr"}">${esc(promptHe(m.prompt))}</span>. ${fate}. ${acts}. השאלה חייבת תשובה מאדם — שיכפול תמיד עם מישהו ליד המחשבים.`));
  }
  if (roomRound()) {
    const warn = st.warn.filter((x) => !asked.has(x.m.mac)), red = st.red.filter((x) => !asked.has(x.m.mac));
    if (warn.length) out.push(UI.note("warn", `<b>${esc(whereList(warn))}</b> — ${SMART_HALF_HE} / CRC שעלה / קישור איטי: <b>הסוכן ממשיך לכתוב</b> (כתום = כותב), והדיסק ייבדק שוב באימות. דילוג מרחוק — <b title="השרת עדיין לא מאפשר לדלג על מגירה מרחוק">עדיין לא זמין</b>.${clears(warn).length ? " " + clears(warn).join(" · ") : ""}`));
    /* ‏#1767: אדום הוא שלוש סיבות שונות (slotClass) — הכתיבה בסבב נכשלה, קריאה בלבד (#1742), SMART נכשל.
       הערה לכל סיבה, בסיבה שלה; רק ל-SMART נכשל "לא כותבים... מדולג" — דיסק שהכתיבה אליו נכשלה כן נכתב. */
    const redWhy = (s) => s.disk.state === "failed" ? (s.disk.error ? `הכתיבה בסבב נכשלה: ${drawerDisplayError(s.disk)}` : "הכתיבה בסבב נכשלה")
      : s.fail && s.fail.cause === "readonly" ? failureCauseText(s.fail) : null;
    const byWhy = new Map();
    red.forEach((x) => { const k = redWhy(x.s); if (!byWhy.has(k)) byWhy.set(k, []); byWhy.get(k).push(x); });
    for (const [why, items] of byWhy) {
      const tail = why == null ? ` (#1732: מדולג בגלוי, בלי שאלה)` : "";
      out.push(UI.note("err", `<b>${esc(whereList(items))}</b> — אדום: <b>${esc(why == null ? SMART_RED_HE : why)}</b>${tail}. ${[...clears(items), "החלפת דיסק או כבל — ליד המכונה"].join(" · ")}.`));
    }
  }
  return out.length ? `<div class="c12 rnotes">${out.join("")}</div>` : "";
}
/* ‏#1732: אדום = SMART תקול (fail) — לעולם אינו יעד. אותו משפט כמו בסוכן (smartgate.sh) ובשרת (room.py). */
const SMART_RED_HE = "SMART נכשל — לא כותבים על הדיסק הזה; אפשר להעתיק ממנו או לחלץ לשרת";
/* ‏#1275: בחירת הדיסקים לפתיחת סבב — אותו גריד שנדב אישר במוקאפ מחשב הבנייה (native-full.html) ובגואי
   (screens_room.c): כרטיס לכל משכפל, מלבן לכל דיסק, לחיצה מחליפה בחירה (טבעת + ‏✓), "N נבחרו",
   "בחר / נקה הכל". ניתן לבחור רק דיסק קיים (עם port ו-serial); חריץ ריק — לא. ‏#1954 (נדב 22/10): דיסק של
   משכפל כבוי ניתן לבחירה לפי הדיווח האחרון שלו — "יידלק ב-WoL"; השרת קושר אותו ל-serial, ודיסק אחר בחריץ
   כשהמשכפל עולה מדולג בגלוי (`wake_skipped`).
   דיסק אדום אינו ניתן לבחירה; הצבע מתאר התאמה, והמסגרת הכחולה מתארת בחירה.
   בלי ברירת מחדל — אין סבב בלי דיסק אחד לפחות. המפתח "mac@port" הוא גם מפתח הדרייברים. */
function roomPickSlots(kids) {
  const image = (IMAGES || []).find((i) => i.id === DEPLOY.form.image) || null;
  const need = image && Number(image.min_target_bytes);
  return kids.flatMap((m) => {
    const rm = roomMachine(m.mac), awake = !!(rm && rm.awake);
    return machineSlots(m).slots.map((s) => {
      const d = s.disk, key = d && d.port != null ? `${m.mac}@${d.port}` : d && connKey(d) ? `${m.mac}@${connKey(d)}` : "";   // #3561: NVMe/SAS by its connection key
      const health = d ? slotClass({ disk: d, fail: s.fail }) : "empty";
      const rule = d ? slotRule({ disk: d, fail: s.fail }) : null;   // #2848: the server's own decision (room.py)
      const tooSmall = !!(d && Number.isFinite(need) && need > 0 && Number(d.size_bytes) < need);
      const red = health === "err" || tooSmall || !!(rule && !rule.target);
      // #1485: כונן שאינו ממופה (‏s.n null) אינו יעד — השרת מקבל רק פורט שבמיפוי
      return { m, s, d, awake, key, health, rule, tooSmall, red, wol: !awake, ok: !!d && !!d.serial && (d.port != null || !!connKey(d)) && s.n != null && !red };
    });
  });
}
/* יעד הדיסקים כשלא הוקלד: מה שסומן; בלי סימון — המגירות המוכנות עכשיו (כמו "ready || …" של הגואי,
   screens_room.c); בלי אלה — החריצים שהוגדרו בחדר. תמיד ≥ 1. */
function roomTargetDefault(kids) {
  const nsel = roomSelected(kids).length, ready = roomPickSlots(kids).filter((x) => x.ok).length;
  const declared = kids.reduce((n, m) => n + (Number(m.drawer_count) || 0), 0);
  if (nsel) return { n: nsel, why: "הדיסקים שסומנו" };
  if (ready) return { n: ready, why: "מגירות מוכנות" };
  return { n: Math.max(1, declared), why: declared ? "חריצים שהוגדרו בחדר" : "דיסק אחד לפחות" };
}
function roomSelected(kids) { return roomPickSlots(kids).filter((x) => x.ok && DEPLOY.form.sel[x.key]); }
function roomPick(key) {
  const x = roomPickSlots(roomMachines()).find((y) => y.ok && y.key === key);
  if (!x) return;
  if (DEPLOY.form.sel[key]) delete DEPLOY.form.sel[key]; else DEPLOY.form.sel[key] = true;
  rsEdited(); DEPLOY.err = ""; roomRoundRender();
}
function roomPickSet(list, on) { list.forEach((x) => { if (on) DEPLOY.form.sel[x.key] = true; else delete DEPLOY.form.sel[x.key]; }); rsEdited(); DEPLOY.err = ""; roomRoundRender(); }
function roomPickMachine(mac) {
  const list = roomPickSlots(roomMachines()).filter((x) => x.ok && x.health !== "warn" && x.health !== "yel" && x.m.mac === mac);
  roomPickSet(list, true);
}
function roomPickClearMachine(mac) { roomPickSet(roomPickSlots(roomMachines()).filter((x) => x.m.mac === mac), false); }
function roomPickAll() {
  roomPickSet(roomPickSlots(roomMachines()).filter((x) => x.ok && x.health !== "warn" && x.health !== "yel"), true);
}
function roomPickClearAll() { roomPickSet(roomPickSlots(roomMachines()), false); }
/* ‏#2848 (מוקאפ disk-colors, נדב 11/11): המגירות בחלון הן כרטיסי המגירה של המסך המקומי (bayCardHtml) —
   צבע מלא, ובכל כרטיס [יעד][דלג] כמו בגואי. "יעד" של מגירה אדומה (או קטנה מהאימג') מושבת, והסיבה כתובה. */
function roomPickTo(key, on) {
  if (!!DEPLOY.form.sel[key] !== on) roomPick(key);
}
/* ‏#3181 (נדב 15/11, המוקאפ המאושר handoffs/open-distribution-mockup-1114): המגירות בחלון הן טבלה — שורה לכל מגירה:
   מגירה · SATA, דיסק, תג SMART, "נכנס", [יעד][דלג] + נורה. אותם צבעים ואותן החלטות (roomPickSlots / slotRule); רק התצוגה. */
const RN_DISK_ICON = '<svg class="rn-ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="7" width="18" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><circle cx="17" cy="12" r="1.2" fill="currentColor"/></svg>';
function rnTag(tone, text) { return `<span class="tg ${tone}"><i></i>${esc(text)}</span>`; }
/* ‏#2217 (חבילת 01/12, פריט 5; הכרעת נדב 20/11): "כתיבה לא הושלמה" הוא צהוב בלבד, הדיסק תקין. כיעד — שורת הסבר מתחת לצ'יפ
   ובחירה חופשית; כמקור — אותו צהוב, נעול, "לא שמיש כמקור". הצבע והחסימה מהכלל של השרת (`disk.rule`), לא מחושבים כאן. */
const WRITE_INCOMPLETE_TARGET_HE = "הכתיבה הקודמת נקטעה, הדיסק ייכתב מחדש";
const WRITE_INCOMPLETE_SOURCE_HE = "לא שמיש כמקור: הכתיבה אליו לא הסתיימה";
function roomIncomplete(s) { const r = slotRule(s); return r.color === "yellow" && r.source_reason === "write_incomplete"; }
/* דיסק של מחשב בנייה שלא מותר כמקור: null = מותר (או שהכלל לא נקרא — השרת מסרב בפתיחה, כמו קודם) */
function roomSourceLock(d) {
  const r = d && d.rule;
  if (!r || typeof r !== "object" || r.source !== false) return null;
  const inc = r.source_reason === "write_incomplete";
  return { chip: r.source_reason_short_he || (inc ? "כתיבה לא הושלמה" : "לא מקור"), why: inc ? WRITE_INCOMPLETE_SOURCE_HE : r.source_reason_he || "לא מותר כמקור" };
}
function roomSourceDisk(builder) { const dev = DEPLOY.form.disk || (builder && builder.disks[0] && builder.disks[0].dev); return builder && builder.disks.find((d) => d.dev === dev) || null; }
function roomSourceLockNote(builder) {
  const lk = roomSourceLock(roomSourceDisk(builder));
  return lk ? `<div class="hn rn-lock">${rnTag("yl", lk.chip)} <span>${esc(lk.why)} · נעול כמקור</span></div>` : "";
}
function roomPickRow(x, selectedImage) {
  if (!x.d) return `<tr class="dr emp"><td>${esc(`מגירה ${x.s.n != null ? x.s.n : "—"} · `)}${ltr(rowConn(x.s))}</td><td colspan="4" class="mut">${x.s.optical ? "כונן CD/DVD · לא יעד" : "ריקה"}</td></tr>`;
  const on = x.ok && !!DEPLOY.form.sel[x.key], label = rowLabel(x.m, x.s), [ctone, ctext] = bayChip(x.s);
  const tone = x.red ? "red" : BAY_TONE[slotClass(x.s)] || "";
  const fitWhy = x.tooSmall ? imageFitReason(selectedImage, { name: machineName(x.m), port: x.s.n, label: slotLabel(x.m, x.s.n, x.s.disk), size_bytes: Number(x.d.size_bytes) }) : null;
  const lines = [];
  if (fitWhy) lines.push(["bad", fitWhy]);
  if (x.s.n == null) lines.push(["bad", "לא ממופה — אינו יעד"]);   // #1485: the server takes only a mapped port
  else if (x.ok && x.wol) lines.push(["muted", "לפי הדיווח האחרון — דיסק אחר בחריץ ידולג"]);   // #1954
  if (!x.red && x.d && !x.d.serial) lines.push(["muted", "אין מספר סידורי — אינו יעד"]);
  const state = x.red ? "" : x.wol ? "יידלק ב-WoL" : x.ok ? "נכנס" : "";
  const bay = bayLines(x.s).filter((l) => !(l[0] === "warn" && ctone === "orange" && l[1] === smartText(x.d)));   // כתום: התג והצבע אומרים הכול (המוקאפ)
  const one = (bold) => ([, t]) => bold ? `<span class="bd">${ltrRuns(t)}${/[.:]$/.test(t) ? "" : "."}</span>` : `<span>${ltrRuns(t)}</span>`;   // המוקאפ: המשפט הראשון באדום מודגש, ההסבר אחריו באפור
  const inc = ctone === "yellow" && roomIncomplete(x.s);   // ‏#2217: הסבר תחת הצ'יפ, לא שורה נפרדת
  // @ts-ignore -- #4187: a tuple the signature wants, an array that is passed
  const sub = [...bay.filter((l) => !(inc && l[0] === "yel")).map((l) => one(l[0] === "red")(l)), ...lines.map((l) => one(l[0] === "bad")(l))].join(" ");
  const seg = `<span class="tsg" role="group" aria-label="${esc(label)}"><button type="button" aria-pressed="${on}"${x.ok ? ` onclick="roomPickTo(${jsStr(x.key)},true)"` : ` disabled title="${esc(x.red ? "לא יכול להיות יעד" : "אינו ניתן לבחירה")}"`}>יעד</button><button type="button" aria-pressed="${!on}"${x.ok ? ` onclick="roomPickTo(${jsStr(x.key)},false)"` : ""}>דלג</button></span>`;
  const led = `<span class="lcb ${tone}" aria-hidden="true"><i></i><b></b><b></b></span>`;
  const cls = `dr${tone === "orange" ? " dwn" : ""}${tone === "red" ? " dbd" : ""}${sub ? " hs" : ""}`;
  const sz = x.d.size_bytes ? ltr(marketedDiskSize(x.d.size_bytes)) : "—";
  const row = `<tr class="${cls}" data-key="${esc(x.key)}" title="${esc(diskTitle(x.m, x.s, x.d))}"><td>${esc(`מגירה ${x.s.n != null ? x.s.n : "—"} · `)}${ltr(rowConn(x.s))}${on ? ` ${rnTag("m", "יעד").replace("<i></i>", "")}` : ""}</td>`
    + `<td><span class="dk">${RN_DISK_ICON}<span><span class="sz">${sz}</span><br><span class="md mono">${esc(x.d.model || "דגם לא ידוע")}</span></span></span></td>`
    + `<td>${rnTag(ctone === "green" ? "ok" : ctone === "orange" ? "or" : ctone === "red" ? "tbad" : ctone === "yellow" ? "yl" : "gr", ctext)}${inc ? `<div class="rn-why">${esc(WRITE_INCOMPLETE_TARGET_HE)}</div>` : ""}</td>`
    + `<td><span class="mut">${esc(state)}</span></td><td><span class="sgc">${seg}${led}</span></td></tr>`;
  return row + (sub ? `<tr class="dr sb2${tone === "orange" ? " dwn" : ""}${tone === "red" ? " dbd" : ""}"><td colspan="5">${sub}</td></tr>` : "");
}
/* ‏#3665 (S20, חבילת 01/12 פריט 6): אזהרת "קישור נמוך" לפני פתיחת סבב -- המוח שופט (`/room[].machines[].link`, `/room/link-warn`),
   הקונסולה מציירת: כתום ולא חוסם; לא נקרא = צ'יפ אפור, לעולם לא "תקין"; המוח לא החליט = המדידה בלבד. */
function linkEtaHe(sec) {
  if (!Number.isFinite(sec) || sec < 0) return null;
  const m = Math.max(1, Math.round(sec / 60));
  if (sec < 90) return `${Math.max(1, Math.round(sec))} שניות`;
  if (m < 60) return `${m} דקות`;
  const h = Math.floor(m / 60), r = m % 60;
  return `${h === 1 ? "שעה" : h + " שעות"}${r ? ` ו-${r} דקות` : ""}`;
}
function roomLinkChip(m) {
  const rm = roomMachine(m.mac), l = rm && rm.link;
  if (!l || typeof l !== "object") return "";
  if (l.state === "low") return " " + rnTag("or", ltrPlain(`קישור ${l.mbps}Mb/s`)).replace("<i></i>", "");
  if (l.state === "undecided" && l.mbps != null) return " " + rnTag("m", ltrPlain(`קישור ${l.mbps}Mb/s`)).replace("<i></i>", "");
  return l.state === "unread" && rm.awake ? " " + rnTag("gr", "קישור לא נקרא").replace("<i></i>", "") : "";
}
function roomLinkBrainInner() {
  const names = new Set(roomMachines().map((m) => m.mac)), w = ((DEPLOY.linkWarn || {}).machines || []).filter((x) => names.has(x.mac));
  return w.map((x) => {
    const eta = linkEtaHe(x.eta_s), normal = linkEtaHe(x.normal_eta_s);
    return `<div class="rn-lnk" role="note"><span class="tx"><b>${esc(x.name)}: קישור נמוך, ${ltr(x.mbps + "Mb/s")}.</b> הגל כולו ירוץ בקצב שלו`
      + `${eta ? ` ובסבב הזה ייקח כ-${esc(eta)}${normal ? ` במקום כ-${esc(normal)}` : ""}` : ""}. לבדוק כבל ויציאה בסוויץ'. אפשר להמשיך; המגירות שלו לא יוחרגו מהשידור.</span></div>`;
  }).join("");
}
async function roomLinkWarnLoad() {
  const image = DEPLOY.form.image || "";
  try {
    const r = await api("/room/link-warn" + (image ? "?image_id=" + encodeURIComponent(image) : ""));
    DEPLOY.linkWarn = { image, machines: Array.isArray(r && r.machines) ? r.machines : [] };
  } catch (e) { DEPLOY.linkWarn = { image, machines: [] }; }   // לא נקרא: אין אזהרה של המוח, והמדידה (הצ'יפ) נשארת
  const box = document.getElementById("rn-link-brain");
  if (box) box.innerHTML = roomLinkBrainInner();
}
function roomPickGrid(kids) {
  const all = roomPickSlots(kids), ready = all.filter((x) => x.ok), nsel = ready.filter((x) => DEPLOY.form.sel[x.key]).length;
  const selectedImage = (IMAGES || []).find((i) => i.id === DEPLOY.form.image) || {};
  const body = kids.map((m) => {
    const mine = all.filter((x) => x.m.mac === m.mac), awake = mine.length ? mine[0].awake : !!(roomMachine(m.mac) || {}).awake;
    const pick = mine.filter((x) => x.ok), n = pick.filter((x) => DEPLOY.form.sel[x.key]).length;
    const head = `<tr class="g" data-mac="${esc(m.mac)}"><td colspan="5"><span class="gh"><b>${esc(machineName(m))}</b>${rnTag("m", !awake ? "כבוי · יידלק ב-WoL" : "ער").replace("<i></i>", "")}${roomLinkChip(m)}`
      + `<span class="mut rn-cnt" aria-live="polite">${n} מתוך ${pick.length} נבחרו</span><span class="gb"><button class="btn sm" type="button" onclick="roomPickMachine(${jsStr(m.mac)})">בחר הכול</button><button class="btn sm" type="button" onclick="roomPickClearMachine(${jsStr(m.mac)})">נקה</button></span></span></td></tr>`;
    return head + (mine.map((x) => roomPickRow(x, selectedImage)).join("") || `<tr class="dr emp"><td colspan="5" class="mut">לא דווחו מגירות</td></tr>`);
  }).join("");
  const tg = (t, tone, why) => `<span class="it">${rnTag(tone, t)} ${why}</span>`;
  const legend = `<div class="lgd">${tg("SMART תקין", "ok", "שורה רגילה · מקור ויעד")}${tg("SMART חצי תקין", "or", "מקור (חלון הודעה) ויעד")}${tg("SMART לא תקין", "tbad", "איטי בסבב הזה · קישור SATA איטי: מקור בלבד")}${tg("SMART לא נבדק", "gr", "לא נחשב תקין")}</div>`
    + `<div class="note">"בחר הכול" מסמן רק מגירות שהן SMART תקין או שלא נבדקו; כתומה מסומנת בנפרד. מחשב כבוי יידלק ב-WoL כשהסבב נפתח. CRC היסטורי הוא הערה ולא צבע. "איטי" נמדד מחדש בכל סבב. הצבע לא לבד: בכל שורה כתובים המילים והסיבה.</div>`;
  return `<div class="card tb rn-pick"><div class="th">מחשבים ומגירות<span class="s">${ready.length} מגירות ניתנות לבחירה · <b>${nsel} נבחרו</b></span><span class="acts"><button type="button" class="btn sm" onclick="roomPickAll()">בחר הכול</button><button type="button" class="btn sm" onclick="roomPickClearAll()">נקה הכול</button></span></div>`
    + (kids.length ? `<table class="rn-tbl"><colgroup><col style="width:150px"><col style="width:160px"><col style="width:190px"><col style="width:60px"><col></colgroup>${body}</table>` : `<div class="note">אין משכפלים בחדר</div>`) + legend + `</div>`;
}
/* חלון סבב חדר חדש: אימג' ("נכנס לדיסק מ-X GB"; #953: מה שלא נכנס למגירה
   הקטנה מושבת עם הסיבה — לא מוסתר) → מקור (ספרייה / דיסק מחשב בנייה, #715) → פתח סבב
   (‏POST /room) → ואז "התחל גל". הערכים נשמרים ב-DEPLOY.form כי הדף מצטייר מחדש כל 2 ש'. */
function roomNewWindow(kids) {
  const f = DEPLOY.form, floor = ROOM.disk_floor || null, op = roomOperator();
  /* ‏folder-first כמו בגואי (widgets.c, בקשת נדב 10/10): קודם תיקייה — "שם (מספר)" — ואז האימג'ים שבה בלבד.
     אימג' שנבחר קובע את התיקייה; "-" הוא התיקייה הריקה ("ללא תיקייה"), "" = עוד לא נבחרה. */
  const images = (IMAGES || []).slice().sort((a, b) => String(a.name).localeCompare(String(b.name)));
  const folders = [...new Set(images.map((i) => i.folder || ""))].sort((a, b) => a.localeCompare(b));
  const chosen = images.find((i) => i.id === f.image) || null;
  const folder = chosen ? (chosen.folder || "") : (f.folder != null && folders.includes(f.folder) ? f.folder : null);
  const folderOpts = `<option value="">— בחר תיקייה —</option>` + folders.map((fo) =>
    `<option value="${esc(fo || "-")}"${folder === fo ? " selected" : ""}>${esc(fo || "ללא תיקייה")} (${images.filter((i) => (i.folder || "") === fo).length})</option>`).join("");
  const opts = `<option value="">${folder == null ? "— בחר קודם תיקייה —" : "— בחר אימג' —"}</option>` + (folder == null ? [] : images.filter((i) => (i.folder || "") === folder)).map((img) => {
    const blocked = imageDeployBlock(img), reason = blocked ? null : imageFitReason(img, floor), g = gbCeil(img.min_target_bytes);
    return `<option value="${esc(img.id)}"${blocked || reason ? " disabled" : ""}${img.id === f.image ? " selected" : ""}>${esc(img.name)}${g != null ? ` · נכנס לדיסק מ-${ltrPlain(g + " GB")}` : " · גודל נדרש לא ידוע"}${imageHibernated(img) ? " · " + HIB_TAG : ""}${imageBitLocker(img) ? " · " + BL_TAG : ""}${imageNtfsInconsistent(img) ? " · " + NI_TAG : ""}${blocked ? " — לא ניתן לפרוס: " + esc(blocked) : reason ? " — לא נכנס: " + esc(ltrPlain(reason)) : ""}</option>`;
  }).join("");
  const floorNote = floor ? `המגירה הקטנה ביותר בחדר: ${marketedDiskSize(floor.size_bytes)} (${esc(floor.port != null ? portLabel(findMachine(floor.mac), floor.port) : `דיסק ${floor.dev}`)} במחשב ${esc(floor.name)}).` : "גודל הדיסקים לא ידוע — יסורב במכונה אם לא ייכנס.";
  const builders = (MACHINES || []).filter((m) => machineRole(m) === "build" && Array.isArray(m.disks) && m.disks.length);
  const builder = builders.find((m) => m.mac === f.builder) || builders[0] || null;
  const direct = f.src === "build_disk";
  const dflt = roomTargetDefault(kids), target = f.target !== "" ? f.target : String(dflt.n);
  const source = `<div class="n-seg rn-src" role="group" aria-label="מקור הסבב"><button type="button" aria-pressed="${!direct}" onclick="roomFormSet('src','library')">מהשרת (הספרייה)</button><button type="button" aria-pressed="${direct}" onclick="roomFormSet('src','build_disk')"${builders.length ? "" : " disabled"}>מדיסק מחשב בנייה (הפצה ישירה)</button></div>${builders.length ? "" : `<div class="muted">אין מחשב בנייה שדיווח על דיסקים</div>`}`;
  const lineHelp = roomLineHelp(kids);
  const floorWhere = floor ? `דיסק ${floor.port != null ? esc(String(floor.port)) : esc(String(floor.dev))} ב${esc(floor.name)} · ${ltr(marketedDiskSize(floor.size_bytes))}.` : "";
  const fields = direct && builder
    ? `<h3>מקור</h3><label class="f">מחשב בנייה<select id="rn-builder" onchange="roomFormSet('builder',this.value)">${builders.map((m) => `<option value="${esc(m.mac)}"${m.mac === builder.mac ? " selected" : ""}>${esc(machineName(m))}</option>`).join("")}</select></label>
       <label class="f">דיסק המקור<select id="rn-disk" onchange="roomFormSet('disk',this.value)">${builder.disks.map((d, i) => `<option value="${esc(d.dev)}"${(f.disk || builder.disks[0].dev) === d.dev ? " selected" : ""}${roomSourceLock(d) && (f.disk || builder.disks[0].dev) !== d.dev ? " disabled" : ""}>${esc(diskLabel(builder, d))} · ${marketedDiskSize(d.size_bytes)} · ${esc(d.model || "")}${roomSourceLock(d) ? " · נעול כמקור" : ""}</option>`).join("")}</select></label>
       ${roomSourceLockNote(builder)}
       <div class="hn">היעד: הדיסקים שסומנו בגריד — הפצה ישירה דורשת בחירה מפורשת. סבב יחיד, לא מצטבר.</div>`
    : `<h3>אימג'</h3><label class="f">תיקייה<select id="rn-folder" onchange="roomFormSet('folder',this.value)">${folderOpts}</select></label>
       <label class="f">אימג'<select id="rn-image" onchange="roomFormSet('image',this.value)"${folder == null ? " disabled" : ""}>${opts}</select></label>
       ${roomHibNote(chosen)}${roomLinkNote(chosen, kids)}
       <div class="hn">${chosen && gbCeil(chosen.min_target_bytes) != null ? `האימג' נכנס לדיסק מ-<b>${ltr(gbCeil(chosen.min_target_bytes) + " GB")}</b>. ` : ""}אימג' שלא נכנס למגירה הקטנה ביותר בחדר מושבת ברשימה, עם הסיבה.</div>
       <label class="f">גרסה<select id="rn-version"><option>הנוכחית (ברירת מחדל)</option></select></label>
       <div class="div"></div><h3>יעד</h3>
       <div class="f"><span>כמה דיסקים בסך הכול (בכל הגלים)<span id="rn-line-chip">${lineHelp.chip}</span></span>${rsStepper(target)}</div>
       <div class="hn" id="rn-target-help">${lineHelp.text}</div>
       <div class="ln2"><span class="hn">המגירה הקטנה ביותר בחדר</span><span class="val">${floor ? ltr(marketedDiskSize(floor.size_bytes)) : "לא ידוע"}</span></div>
       <div class="hn">${floor ? floorWhere : floorNote}</div>`;
  const err = DEPLOY.err ? UI.note("err", `הסבב לא נפתח: ${esc(DEPLOY.err)}`) : "";
  const submit = op ? "" : `<div class="muted">פתיחת סבב — למנהל או למפעיל הפצה.</div>`;
  return `<div class="rnew rn2">${err}<div class="src">${source}</div><div class="rn-cols"><div class="card pn">${fields}</div><div class="rn-right">${direct ? "" : rsCard()}<div id="rn-link-brain">${roomLinkBrainInner()}</div>${roomPickGrid(kids)}</div></div>${roomDriversBlock(kids, direct)}${roomNamesBlock(kids, direct)}${submit}</div>`;
}
/* ‏#3181: "פס ייצור" ליד "כמה דיסקים" והטקסט מתחתיו — אותו כלל של הסבב עצמו (plIsLine): יותר דיסקים מהמגירות, בלי מתג.
   בלי דיסק מסומן אין "מגירות" למנות (plDrawers סופר רק את המסומנות), ולכן אין פס — ברירת המחדל כמו קודם. */
function roomLineHelp(kids) {
  const dflt = roomTargetDefault(kids), nsel = roomSelected(kids).length;
  if (nsel && plIsLine(kids)) return { line: true, chip: ` <span class="tg w"><i></i>פס ייצור</span>`, text: `${nsel} דיסקים סומנו, והיעד גדול ממספר המגירות: הסבב ייכנס לפס ייצור לבד.` };
  return { line: false, chip: "", text: `ברירת המחדל = ${dflt.n} ${dflt.why}.` };
}
function roomLineSync() {
  const kids = roomMachines(), h = roomLineHelp(kids), c = document.getElementById("rn-line-chip"), t = document.getElementById("rn-target-help");
  if (c) c.innerHTML = h.chip;
  if (t) t.innerHTML = h.text;
  roomFooterSync(kids);
}
/* ‏#1485 (נדב 16/10, המוקאפ S350): הפעולה הראשית בשורת התחתית של החלון — תמיד גלויה, גם כשהגריד ארוך —
   ולצידה הסיכום ("נבחרו N דיסקים ב-M מחשבים · משוער K גלים"). ‏null = אין מה לפתוח (לא מפעיל). */
/* שורת התחתית של החלון: "פתח סבב" ממתין לדיסק מסומן (פעולה שעוד אין לה קלט — לא "דורש API"). */
function roomFooterSync(kids) {
  const st = roomSubmitState(kids), ok = document.getElementById("modalOk"), hint = document.getElementById("modalHint");
  if (ok) { ok.disabled = !st.n || !!st.bad || !!DEPLOY.busy; if (ok.setAttribute) ok.setAttribute("aria-busy", String(!!DEPLOY.busy)); }   // #2786: שם שלא ייכתב חוסם
  if (hint) {   // ‏#3181: שתי שורות כמו המוקאפ — הסיכום, ומתחתיו (קטן) הגלים / "פס ייצור"
    hint.textContent = st.text;
    if (st.sub) { const sm = document.createElement("small"); sm.textContent = st.sub; hint.appendChild(document.createElement("br")); hint.appendChild(sm); }
    hint.className = "n-hint rn-sum" + (st.n && !st.bad ? "" : " need"); if (hint.setAttribute) hint.setAttribute("aria-live", "polite");
  }
}
function roomSubmitState(kids) {
  const f = DEPLOY.form, nsel = roomSelected(kids).length, direct = f.src === "build_disk";
  const target = f.target !== "" ? f.target : String(roomTargetDefault(kids).n);
  const machines = new Set(roomSelected(kids).map((x) => x.m.mac)).size, waves = nsel ? Math.ceil((direct ? nsel : Number(target) || nsel) / nsel) : 0;
  const nm = nsel ? nmSummary(kids) : { bad: "", text: "" };   // #2786
  if (nm.bad) return { n: nsel, bad: true, text: `${nm.bad}. הסבב לא ייפתח` };
  if (!nsel) return { n: nsel, text: "יש לסמן לפחות דיסק אחד" };
  if (direct) {   // ‏#2217: דיסק מקור נעול — "פתח סבב" כבוי, והסיבה כתובה (השרת מסרב באותו טקסט)
    const bs = (MACHINES || []).filter((m) => machineRole(m) === "build" && Array.isArray(m.disks) && m.disks.length);
    const lk = roomSourceLock(roomSourceDisk(bs.find((m) => m.mac === f.builder) || bs[0]));
    if (lk) return { n: nsel, bad: true, text: `דיסק המקור נעול: ${lk.why}` };
  }
  const who = `נבחרו ${nsel} ${nsel === 1 ? "דיסק" : "דיסקים"} ב-${machines} ${machines === 1 ? "מחשב" : "מחשבים"}`;
  if (!direct && plIsLine(kids)) return { n: nsel, text: `${who} · ${nmTarget(kids)} דיסקים בסך הכול`, sub: "פס ייצור: הסבב ייכנס אליו לבד" };   // ‏#3181
  return { n: nsel, text: who, sub: `${waves === 1 ? "משוער גל אחד" : `משוער ${waves} גלים`}${rsWolNote(kids)}${nm.text}` };
}
/* ‏#1269: דרייברים לפי דגם, לכל דיסק יעד — אופציונלי, כבוי כברירת מחדל. אין "אוטומטי": החומרה
   שזוהתה היא של המשכפל, לא של המכונה שתקבל את הדיסק (interfaces.md §17) — דגם מפורש או "בלי".
   היעדים הם המגירות המחוברות (serial + port), כמו בהפצה ישירה: השרת קושר דגם רק לדיסק שנבחר כיעד,
   ולכן עם דרייברים גם סבב מהספרייה נשלח עם target_slots — ונאמר במפורש. */
function roomDriverSlots(kids) {   // ‏#1275: רק הדיסקים שנבחרו בגריד — אותה בחירה, בלי רשימה שנייה
  return roomSelected(kids).map((x) => ({ m: x.m, d: x.d, slot: x.d.port != null ? x.d.port : connKey(x.d), key: x.key }));   // ‏#3561: slot = ה-port (SATA), או מפתח החיבור של NVMe/SAS
}
function roomDriversOn() { return !!DEPLOY.form.drv && Array.isArray(DRIVER_MODELS) && DRIVER_MODELS.length > 0; }
/* "דרייברים: X ← 2 דיסקים ב-מחשב 1 · בלי ← מחשב 2" — לפי מכונה, מקובץ לפי דגם */
function roomDriversSummary(slots) {
  const parts = [], byMachine = new Map();
  slots.forEach((s) => { if (!byMachine.has(s.m.mac)) byMachine.set(s.m.mac, []); byMachine.get(s.m.mac).push(s); });
  for (const list of byMachine.values()) {
    const groups = new Map(), name = machineName(list[0].m);
    list.forEach((s) => { const c = DEPLOY.form.drvMap[s.key]; const k = c ? c.model : ""; groups.set(k, (groups.get(k) || 0) + 1); });
    for (const [model, n] of groups) parts.push(model ? `${model} ← ${n === 1 ? "דיסק אחד" : n + " דיסקים"} ב-${name}` : `בלי ← ${name}`);
  }
  const any = slots.some((s) => DEPLOY.form.drvMap[s.key]);
  return `דרייברים: ${any ? parts.join(" · ") : "אף דיסק לא קיבל דגם"}`;
}
function roomDriversBlock(kids, direct) {
  if (!driversOn()) return "";
  const models = DRIVER_MODELS;
  const why = models == null ? "רשימת הדגמים לא נקראה מהשרת" : !models.length ? "אין בספרייה חבילת דרייברים עם דגם מחשב — מוסיפים חבילה בדף הדרייברים" : "";
  const on = roomDriversOn();
  const sw = `<label><input type="checkbox" id="rn-drv"${on ? " checked" : ""}${why ? " disabled" : ""} onchange="roomFormSet('drv',this.checked)"> להוסיף דרייברים</label> <span class="muted">${esc(why || (on ? "החבילות שבשרת לדגם שנבחר יונחו על הדיסק אחרי השחזור" : "כבוי — לא יונחו דרייברים"))}</span>`;
  if (!on) return `<details class="full rn-drv"><summary>דרייברים לפי דגם <small>(אופציונלי)</small></summary><div class="rn-db">${sw}</div></details>`;
  const opts = (cur) => `<option value=""${cur ? "" : " selected"}>בלי</option>` + models.map((m, i) =>
    `<option value="${i}"${cur && cur.vendor === m.vendor && cur.model === m.model ? " selected" : ""}>${esc(m.vendor + " " + m.model)}</option>`).join("");
  const slots = roomDriverSlots(kids);
  const all = `<label>דגם לכל הדיסקים<select id="rn-drv-all" onchange="roomDrvAll(this.value)"><option value="-" selected>— להחיל על כולם —</option>${opts({})}</select></label>`;
  const rows = slots.map(({ m, d, key }) => `<label>${esc(machineName(m))} · ${esc(diskLabel(m, d))}<select data-drv="${esc(key)}" onchange="roomDrvSet(${jsStr(key)},this.value)">${opts(DEPLOY.form.drvMap[key])}</select></label>`).join("");
  const scope = "";
  return `<details class="full rn-drv" open><summary>דרייברים לפי דגם <small>(אופציונלי)</small></summary><div class="rn-db">${sw}<div class="rn-drivers">${slots.length ? all + rows : `<div class="muted">סמנו דיסקים בגריד כדי לבחור להם דגם</div>`}<div class="muted">${esc(roomDriversSummary(slots))}${esc(scope)}</div></div></div></details>`;
}
function roomDrvSet(key, value) {
  const m = value === "" ? null : (DRIVER_MODELS || [])[Number(value)];
  if (m) DEPLOY.form.drvMap[key] = { vendor: m.vendor, model: m.model }; else delete DEPLOY.form.drvMap[key];
  renderCurrent();
}
function roomDrvAll(value) {
  if (value === "-") return;
  roomDriverSlots(roomMachines()).forEach((s) => { const m = value === "" ? null : (DRIVER_MODELS || [])[Number(value)]; if (m) DEPLOY.form.drvMap[s.key] = { vendor: m.vendor, model: m.model }; else delete DEPLOY.form.drvMap[s.key]; });
  renderCurrent();
}
/* מה שנשלח: ‏null = המתג כבוי (הגוף כמו לפני #1269); אחרת היעדים לפי מכונה והדגם לכל דיסק שקיבל אחד */
function roomDriverChoice(kids) {
  if (!roomDriversOn()) return null;
  const by = new Map(), models = [];
  for (const { m, slot, key } of roomDriverSlots(kids)) {
    if (!by.has(m.mac)) by.set(m.mac, []);
    by.get(m.mac).push(slot);
    const c = DEPLOY.form.drvMap[key];
    if (c) models.push({ mac: m.mac, ...(typeof slot === "string" ? { key: slot } : { port: slot }), vendor: c.vendor, model: c.model });   // ‏#3561: NVMe/SAS לפי מפתח החיבור
  }
  return { slots: [...by].map(([mac, ports]) => ({ mac, ports })), models };
}
/* ---------- ‏#2786 (נדב 09/11, המוקאפ המאושר ב-PR #2788): שמות מחשב בפתיחת סבב ----------
   המתג כבוי = השם שבאימג' נשאר (הגוף כמו לפני ה-Issue). "תבנית": קידומת, ‏"-INS" לדיסק הראשון כש"הוסף
   דיסק מרצה" מסומן, ו-"-01"… לשאר; "פרטני": שם לכל דיסק. הסדר: משכפל לפי המספר בשמו, ובתוכו SATA 0, 1,
   2 — אותו סדר בתצוגה ובמה שנשלח (שם לכל mac+port, ‏`hostnames` ב-POST /room). הכלל הוא של Windows
   ולינוקס יחד, וזהה לזה שבשרת (‏`hostname_rule.computer_name_refusal`): תו אסור לא נכנס לשדה בכלל,
   והקידומת מוגבלת מראש ל-15 פחות הסיומת הארוכה ביותר שתתווסף בסבב הזה (נדב 09/11). */
const NM_MAX = 15, NM_CHARS_HE = "רק אותיות באנגלית, ספרות ומקף", NM_BAD = /[^A-Za-z0-9-]/g;
const NM_CHARS_HINT = `אותיות באנגלית, ספרות ומקף. השם המלא עד ${NM_MAX} תווים (מגבלת Windows).`;
const nmLtr = (s) => `⁦${s}⁩`;   // ‏שם באנגלית בתוך משפט בעברית (textContent): "-INS" לא הופך ל-"INS-"
let NM_FILTERED = false;   // ‏ההקלדה האחרונה ניסתה תו אסור — ההודעה הקצרה מתחת לשדה
function cloneNameRefusal(name) {
  if (!name) return "ריק";
  if (name.length > NM_MAX) return `ארוך מ-${NM_MAX} תווים`;
  if (/[^A-Za-z0-9-]/.test(name)) return "עם תווים לא מותרים";
  if (/^-|-$/.test(name)) return "מתחיל או נגמר במקף";
  if (/^[0-9]+$/.test(name)) return "כולו ספרות — Windows אינו מקבל שם כזה";
  return "";
}
function nmForm() {
  const f = DEPLOY.form;
  if (!f.nm) f.nm = { on: false, mode: "tmpl", prefix: "", ins: false, indiv: {}, os: { windows: true, linux: true } };
  return f.nm;
}
function nmCfg() { const c = (ROOM && ROOM.clone_names) || {}; return { pad: Number(c.pad) || 2, suf: c.instructor || "INS" }; }
function nmPad(n, w) { return String(n).padStart(w, "0"); }
/* הדיסקים שסומנו, בסדר השמות: משכפל לפי המספר בשמו (משכפל 2 לפני משכפל 10), ואז SATA לפי הפורט */
function nmDisks(kids) {
  const name = (x) => String(machineName(x.m));
  return roomSelected(kids).slice().sort((a, b) => name(a).localeCompare(name(b), "en", { numeric: true }) || smapCmp(connKey(a.d), connKey(b.d)));   // ‏#3561: SATA לפי הפורט, ואחריו NVMe ו-SAS
}
function nmTemplate(n, nm, cfg) {
  const out = [];
  for (let i = 0, k = 0; i < n; i++) out.push(nm.ins && i === 0 ? `${nm.prefix}-${cfg.suf}` : `${nm.prefix}-${nmPad(++k, cfg.pad)}`);
  return out;
}
/* ‏#3181: כמה שמות בסבב — בפס ייצור (יותר דיסקים ממגירות) שם לכל דיסק שביקשו, לא רק לדיסקים שסומנו */
function nmCount(kids) { return plIsLine(kids) ? Math.max(nmTarget(kids), nmDisks(kids).length) : nmDisks(kids).length; }
/* הסיומת הארוכה ביותר שתתווסף לקידומת בסבב הזה: "-INS" (כשמסומן) או "-" + המספר הגבוה אחרי ריפוד */
function nmTail(n, nm, cfg) {
  const students = n - (nm.ins ? 1 : 0), a = nm.ins && n > 0 ? `-${cfg.suf}` : "", b = students > 0 ? `-${nmPad(students, cfg.pad)}` : "";
  return b.length >= a.length ? b : a;
}
function nmPrefixMax(n, nm, cfg) { return Math.max(1, NM_MAX - nmTail(n, nm, cfg).length); }
function nmNames(kids) {
  const nm = nmForm(), disks = nmDisks(kids), n = nmCount(kids);
  /* ‏#3181: בפס ייצור, אחרי הדיסקים שסומנו — שורות "בתור" (x: null) עד מספר הדיסקים שביקשו */
  const rows = [...disks, ...Array.from({ length: n - disks.length }, (_, i) => ({ key: `q:${i}`, queued: i + 1 }))];
  const names = nm.mode === "tmpl" ? (nm.prefix ? nmTemplate(n, nm, nmCfg()) : rows.map(() => "")) : rows.map((x) => nm.indiv[x.key] || "");
  return rows.map((x, i) => ({ x: x.queued ? null : x, key: x.key, q: x.queued || 0, name: names[i] }));
}
function nmDual() {
  const img = (IMAGES || []).find((i) => i.id === DEPLOY.form.image), roles = new Set(((img && img.expand_partitions) || []).map((p) => p.role));
  return roles.has("windows") && roles.has("linux");
}
function nmTarget(kids) { const f = DEPLOY.form; return f.target !== "" ? Number(f.target) || 0 : roomTargetDefault(kids).n; }
/* הקידומת ארוכה מדי לסבב הזה — אחרי שינוי במספר הדיסקים, בסיומת או בריפוד: מסומנת ומוסברת, לא מקוצרת */
function nmPrefixWhy(kids) {
  const nm = nmForm(), n = nmCount(kids), tail = nmTail(n, nm, nmCfg());
  return nm.prefix && nm.prefix.length + tail.length > NM_MAX ? `עם ${nmLtr(tail)} השם יהיה ${nm.prefix.length + tail.length} תווים` : "";
}
/* למה הסבב לא ייפתח בגלל השמות; "" = אין סיבה (או שהמתג כבוי) */
function nmProblem(kids) {
  const nm = nmForm(), rows = nmNames(kids);
  if (!nm.on || !rows.length) return "";
  if (!plIsLine(kids) && nmTarget(kids) > rows.length) return 'שמות מחשב רק לסבב של גל אחד — "כמה דיסקים בסך הכול" גדול ממספר הדיסקים שסומנו';
  if (nm.mode === "tmpl" && !nm.prefix) return "חסרה קידומת";
  const why = nm.mode === "tmpl" ? nmPrefixWhy(kids) : "";
  if (why) return `${why} — עד ${NM_MAX}`;
  const names = rows.map((r) => r.name), empty = names.filter((s) => !s).length;
  if (empty) return `חסר שם ל-${empty} ${empty === 1 ? "דיסק" : "דיסקים"}`;
  const long = names.filter((s) => s.length > NM_MAX).length;
  if (long) return `יש ${long} שמות ארוכים מ-${NM_MAX} תווים`;
  const bad = names.find((s) => cloneNameRefusal(s));
  if (bad) return `השם ${nmLtr(bad)} ${cloneNameRefusal(bad)}`;
  if (nmDual() && !nm.os.windows && !nm.os.linux) return "סמנו לפחות מערכת הפעלה אחת";
  return "";
}
function nmRowsHtml(kids, part) {   // ‏#3181: part = "now" (במגירות עכשיו) / "q" (בתור) בפס ייצור; בלי — הכול
  const nm = nmForm(), rows = nmNames(kids).filter((r) => part === "now" ? r.x : part === "q" ? !r.x : true), n = rows.length, cut = nm.mode === "tmpl" && n > 10;
  return rows.map((r, i) => {
    if (cut && i === 7) return `<tr class="gap"><td colspan="3">· · · עוד ${n - 9} דיסקים בגלילה · · ·</td></tr>`;
    if (cut && i > 7 && i < n - 2) return "";
    const ins = nm.mode === "tmpl" && nm.ins && i === 0;
    const cell = nm.mode === "indiv"
      ? `<input class="nm-in${r.name && !cloneNameRefusal(r.name) ? "" : " bad"}" dir="ltr" maxlength="${NM_MAX}" value="${esc(r.name)}" data-key="${esc(r.key)}" oninput="nmIndivInput(this)" aria-label="שם לדיסק ${i + 1}"><span class="miss"${r.name ? " hidden" : ""}>חסר שם</span>`
      : r.name ? `<span class="lbl${ins ? " ins" : ""}">${esc(r.name)}</span>${ins ? `<small class="insn">מרצה</small>` : ""}` : `<span class="miss">חסרה קידומת</span>`;
    if (!r.x) return `<tr><td><span class="tg m">בתור</span></td><td class="muted">—</td><td>${cell}</td></tr>`;   // ‏#3181
    return `<tr><td>${esc(machineName(r.x.m))}</td><td><b>${r.x.d.port != null ? Number(r.x.d.port) - 1 : esc(connText(connKey(r.x.d)))}</b> <span class="muted">· ${esc(rowLabel(r.x.m, r.x.s))}</span></td><td>${cell}</td></tr>`;
  }).join("");
}
function nmRuleText(kids) {
  const nm = nmForm(), cfg = nmCfg(), stu = nmCount(kids) - (nm.ins ? 1 : 0);
  return stu > 0 ? `מספור התלמידים: <bdi dir="ltr">${nmPad(1, cfg.pad)}–${nmPad(stu, cfg.pad)}</bdi>` : "";
}
function nmNoteHtml(kids) {
  const nm = nmForm(), names = nmNames(kids).map((r) => r.name);
  if (nm.mode === "indiv") return "דיסק שנכשל שומר את השם שכתבתם לו, והשמות של שאר הדיסקים לא זזים.";
  return `דיסק שנכשל שומר את המספר שלו: אם ${ltr(names[1] || "…")} ייכשל, ${ltr(names[2] || "…")} נשאר עם שמו והמספר לא עובר לדיסק אחר, כדי שהשם יתאים למדבקה.`;
}
function nmLeftText(kids) {
  const nm = nmForm(), left = nmPrefixMax(nmCount(kids), nm, nmCfg()) - nm.prefix.length;
  return `נשארו ${Math.max(0, left)} תווים`;
}
function nmCharsHtml() { return NM_FILTERED ? NM_CHARS_HE : NM_CHARS_HINT; }
/* ‏#3181: בפס ייצור התצוגה המקדימה בשתי טבלאות — מה שבמגירות עכשיו, ומה שבתור (המוקאפ המאושר) */
function nmPreview(kids, n) {
  const th = `<thead><tr><th>משכפל</th><th>SATA</th><th>שם שייכתב</th></tr></thead>`, empty = `<tr><td colspan="3" class="muted">סמנו דיסקים בגריד כדי לראות את השמות</td></tr>`;
  const nowN = nmNames(kids).filter((r) => r.x).length, qN = n - nowN;
  if (!qN || !nowN) return `<div class="nm-scroll"><table class="nm-tbl">${th}<tbody id="nm-rows">${n ? nmRowsHtml(kids) : empty}</tbody></table></div>`;
  const half = (title, cnt, id, part) => `<div class="nm-half"><div class="hd2">${title}<span>${cnt} ${cnt === 1 ? "דיסק" : "דיסקים"}</span></div><div class="nm-scroll"><table class="nm-tbl">${th}<tbody id="${id}">${nmRowsHtml(kids, part)}</tbody></table></div></div>`;
  return `<div class="pre">${half("במגירות עכשיו", nowN, "nm-rows", "now")}${half("בתור", qN, "nm-rows-q", "q")}</div>`;
}
function roomNamesBlock(kids, direct) {
  if (direct) return "";   // ‏הפצה ישירה: השרת מסרב לשמות שם (room_names) — הקטע אינו מוצג
  const nm = nmForm(), cfg = nmCfg(), tmpl = nm.mode === "tmpl";
  const sw = `<label class="n-sw nm-sw"><input type="checkbox" role="switch" id="nm-on"${nm.on ? " checked" : ""} aria-label="לכתוב שמות מחשב חדשים" onchange="nmSet('on',this.checked)"><span class="track"></span></label>`;
  const head = `<div class="nm-h">${sw}<h5>שמות מחשב</h5>${nm.on ? `<b>לכתוב לכל דיסק שם מחשב חדש</b>${tmpl ? "" : `<span class="sub">דיסק בלי שם חוסם את פתיחת הסבב</span>`}` : `<span class="sub">כבוי: כל מחשב נשאר עם השם שבאימג'</span>`}</div>`;
  if (!nm.on) return `<div class="full nm" id="nm">${head}</div>`;
  const n = nmCount(kids), why = tmpl ? nmPrefixWhy(kids) : "";
  const left = tmpl
    ? `<div><span class="lab">קידומת <small class="nm-left-n" id="nm-left-n">${esc(nmLeftText(kids))}</small></span><input class="nm-in nm-prefix${!nm.prefix || why ? " bad" : ""}" id="nm-prefix" dir="ltr" maxlength="${nmPrefixMax(n, nm, cfg)}" value="${esc(nm.prefix)}" oninput="nmPrefixInput(this)" aria-label="קידומת" aria-describedby="nm-prefix-why"></div>`
      + `<p class="hint2 bad" id="nm-prefix-why"${why ? "" : " hidden"}>${esc(why)}</p>`
      + `<label class="chk"><input type="checkbox"${nm.ins ? " checked" : ""} onchange="nmSet('ins',this.checked)">הוסף דיסק מרצה <small>הדיסק הראשון מקבל ${ltr(cfg.suf)}</small></label>`
      + `<p class="hint2" id="nm-rule">${nmRuleText(kids)}</p>`
    : `<p class="hint2 ink">כותבים שם לכל דיסק בטבלה. הסדר כמו בתבנית: משכפל, ואז SATA.</p>`;
  const chars = `<p class="hint2${NM_FILTERED ? " bad" : ""}" id="nm-chars" aria-live="polite">${nmCharsHtml()}</p>`;
  const os = nmDual() ? `<div class="nm-os"><b>לכתוב את השם ל:</b><label class="chk"><input type="checkbox"${nm.os.windows ? " checked" : ""} onchange="nmSet('windows',this.checked)">Windows</label><label class="chk"><input type="checkbox"${nm.os.linux ? " checked" : ""} onchange="nmSet('linux',this.checked)">לינוקס</label><p class="hint2">באימג' הזה יש שתי מערכות הפעלה. ברירת המחדל: שם אחד לשתיהן. אפשר לסמן רק אחת.</p></div>` : "";
  return `<div class="full nm on" id="nm">${head}<div class="nm-body"><div class="nm-left"><div class="n-seg nm-mode" role="group" aria-label="איך לתת שמות"><button type="button" aria-pressed="${tmpl}" onclick="nmSet('mode','tmpl')">תבנית</button><button type="button" aria-pressed="${!tmpl}" onclick="nmSet('mode','indiv')">פרטני</button></div>${left}${chars}</div>`
    + `<div class="nm-right"><h6>תצוגה מקדימה <small id="nm-count">· ${n} ${n === 1 ? "דיסק" : "דיסקים"}</small></h6>${nmPreview(kids, n)}</div></div>`
    + `<div class="nm-foot"><p class="nm-note" id="nm-note">${nmNoteHtml(kids)}</p></div>${os}</div>`;
}
/* לחיצה (מתג, מצב, מרצה, מערכת): החלון נבנה מחדש — אין שדה שמקלידים בו באמצע */
function nmSet(key, value) {
  const nm = nmForm();
  if (key === "windows" || key === "linux") nm.os[key] = !!value; else nm[key] = value;
  NM_FILTERED = false; DEPLOY.err = ""; roomRoundRender();
}
/* הקלדה: רק מה שתלוי בה מתעדכן במקום — השדה שמקלידים בו לא נבנה מחדש ולא מאבד את הסמן */
function nmRefresh() {
  const kids = roomMachines(), nm = nmForm(), set = (id, html) => { const el = document.getElementById(id); if (el) el.innerHTML = html; return el; };
  if (nm.on && nm.mode === "tmpl") {
    const split = !!document.getElementById("nm-rows-q");
    set("nm-rows", nmRowsHtml(kids, split ? "now" : undefined)); if (split) set("nm-rows-q", nmRowsHtml(kids, "q")); set("nm-left-n", esc(nmLeftText(kids))); set("nm-rule", nmRuleText(kids)); set("nm-note", nmNoteHtml(kids));
    const why = nmPrefixWhy(kids), w = set("nm-prefix-why", esc(why)), pre = document.getElementById("nm-prefix");
    if (w) w.hidden = !why;
    if (pre) pre.classList.toggle("bad", !nm.prefix || !!why);
  }
  const chars = set("nm-chars", nmCharsHtml());
  if (chars) chars.classList.toggle("bad", NM_FILTERED);
  roomFooterSync(kids);
}
/* התו האסור לא נכנס לשדה: מסוננים לפני שנשמרים, וההודעה הקצרה אומרת למה */
function nmClean(el) { const raw = String(el.value), clean = raw.replace(NM_BAD, ""); if (clean !== raw) el.value = clean; NM_FILTERED = clean !== raw; return clean; }
function nmPrefixInput(el) { nmForm().prefix = nmClean(el); nmRefresh(); }
function nmIndivInput(el) {
  const v = nmClean(el), key = el.getAttribute("data-key");
  if (v) nmForm().indiv[key] = v; else delete nmForm().indiv[key];
  el.classList.toggle("bad", !v || !!cloneNameRefusal(v));
  const miss = el.parentNode && el.parentNode.querySelector ? el.parentNode.querySelector(".miss") : null;
  if (miss) miss.hidden = !!v;
  nmRefresh();
}
/* מה שנשלח: ‏null = המתג כבוי; אחרת שם לכל mac+port, ו-os רק לאימג' עם שתי מערכות */
function nmChoice(kids) {
  const nm = nmForm();
  if (!nm.on) return null;
  const problem = nmProblem(kids);
  if (problem) return { problem };
  const rows = nmNames(kids), hostnames = { names: rows.filter((r) => r.x).map((r) => ({ mac: r.x.m.mac, ...(r.x.d.port != null ? { port: r.x.d.port } : { key: connKey(r.x.d) }), name: r.name })) };   // ‏#3561: NVMe/SAS לפי מפתח החיבור
  if (rows.some((r) => !r.x)) hostnames.queue = rows.filter((r) => !r.x).map((r) => r.name);   // ‏#3181: פס ייצור
  if (nmDual()) hostnames.os = ["windows", "linux"].filter((k) => nm.os[k]);
  return { hostnames };
}
/* שורת הסיכום בתחתית החלון: "· שמות: X עד Y", או למה הסבב לא ייפתח */
function nmSummary(kids) {
  const nm = nmForm();
  if (!nm.on || DEPLOY.form.src === "build_disk") return { bad: "", text: "" };
  const bad = nmProblem(kids), names = nmNames(kids).map((r) => r.name);
  return { bad, text: bad || !names.length ? "" : ` · שמות: ${nmLtr(names[0])} עד ${nmLtr(names[names.length - 1])}` };
}
/* ‏#2053: השורה הכתומה מתחת לבחירת האימג' — רק מודיעה: "פתח סבב" לא נחסם ואין שאלה. המיכל תמיד
   קיים (מוסתר כשאין מה לומר), כדי שבחירה ברשימה תעדכן אותו במקום — בלי לבנות את החלון מחדש. */
function roomHibBody(img) {
  return (imageHibernated(img) ? `<span class="n-chip w">${esc(HIB_TAG)}</span><span>${esc(HIB_ROUND)}</span>` : "")
    + (imageBitLocker(img) ? `<span class="n-chip w">${esc(BL_TAG)}</span><span>${esc(BL_NOTE)}</span>` : "")   // ‏#1840
    + (imageNtfsInconsistent(img) ? `<span class="n-chip w">${esc(NI_TAG)}</span><span>${esc(NI_NOTE)}</span>` : "");   // ‏#2972
}
function roomHibNote(img) {
  return `<div class="full rn-hib" id="rn-hib" aria-live="polite"${roomHibBody(img) ? "" : " hidden"}>${roomHibBody(img)}</div>`;
}
function roomHibSync() {
  const box = document.getElementById("rn-hib"), img = (IMAGES || []).find((i) => i.id === DEPLOY.form.image) || null;
  if (!box) return;
  box.hidden = !roomHibBody(img);
  box.innerHTML = roomHibBody(img);
}
function roomFormSet(key, value) {
  if (key === "folder") { DEPLOY.form.image = ""; value = value === "" ? null : value === "-" ? "" : value; }   // ‏תיקייה אחרת = אימג' חדש
  DEPLOY.form[key] = value;
  if (key === "image") { roomHibSync(); roomLinkWarnLoad(); }   // ‏#2053; ‏#3665: ה-ETA תלוי בגודל האימג'
  if (key === "target") { if (nmForm().on) nmRefresh(); roomLineSync(); rsSchedule(); }   // ‏#3897: הצעת השרת לכמות   // ‏#2786: יותר מגל אחד חוסם שמות — נאמר מיד
  if (key === "image" && nmForm().on) roomRoundRender();   // ‏#2786: אימג' עם שתי מערכות — תיבות Windows / לינוקס
  if (key === "src" || key === "builder" || key === "drv" || key === "folder") roomRoundRender();
}
function roomRoundRender() {
  renderCurrent();
  const body = document.getElementById("modalBody");
  if (body && body.querySelector && body.querySelector(".rnew")) openRoomRound();
}
async function openRoomRoundSubmit() {
  if (!roomOperator() || DEPLOY.busy) return;
  const f = DEPLOY.form; DEPLOY.err = "";
  let body;
  const picked = roomSelected(roomMachines()), by = new Map(), drawn = new Map();
  picked.forEach((x) => {
    if (!by.has(x.m.mac)) { by.set(x.m.mac, { ports: [], keys: [] }); drawn.set(x.m.mac, []); }
    const sata = x.d.port != null;   // ‏#3561: SATA לפי port; NVMe ו-SAS/SCSI לפי מפתח החיבור שלהם, בצד
    (sata ? by.get(x.m.mac).ports : by.get(x.m.mac).keys).push(sata ? x.d.port : connKey(x.d));
    // ‏#3092: מה שהכרטיס צייר בחריץ — השרת מסרב אם המלאי שלו השתנה מאז
    drawn.get(x.m.mac).push({ ...(sata ? { port: x.d.port } : { key: connKey(x.d) }), serial: x.d.serial, size_bytes: Number.isInteger(x.d.size_bytes) && x.d.size_bytes > 0 ? x.d.size_bytes : null });
  });
  const target_slots = [...by].map(([mac, p]) => ({ mac, ports: p.ports, ...(p.keys.length ? { keys: p.keys } : {}), displayed: drawn.get(mac) }));   // ‏#1275: כמו room_slots_json של הגואי
  if (!target_slots.length) DEPLOY.err = "יש לסמן לפחות דיסק אחד";
  if (f.src === "build_disk") {
    const builders = (MACHINES || []).filter((m) => machineRole(m) === "build" && Array.isArray(m.disks) && m.disks.length);
    const builder = builders.find((m) => m.mac === f.builder) || builders[0];
    if (!builder && !DEPLOY.err) DEPLOY.err = "אין מחשב בנייה שדיווח על דיסקים";
    body = { source: { kind: "build_disk", mac: builder ? builder.mac : "", disk: f.disk || (builder ? builder.disks[0].dev : "") }, target_slots };
  } else {
    const target = f.target !== "" ? Number(f.target) || 0 : roomTargetDefault(roomMachines()).n;
    if (!f.image && !DEPLOY.err) DEPLOY.err = "בחר אימג'";
    else if (target < picked.length && !DEPLOY.err) DEPLOY.err = `היעד (${target}) קטן ממספר הדיסקים שסומנו (${picked.length})`;
    body = { image_id: f.image, target_drives: target, target_slots };
  }
  const drv = DEPLOY.err ? null : roomDriverChoice(roomMachines());   // ‏#1269
  if (drv && !drv.models.length) DEPLOY.err = 'לא נבחר דגם לאף דיסק — בחרו דגם, או כבו את "להוסיף דרייברים"';
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  else if (drv) body.driver_models = drv.models;
  const names = DEPLOY.err || f.src === "build_disk" ? null : nmChoice(roomMachines());   // ‏#2786
  if (names && names.problem) DEPLOY.err = names.problem;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  else if (names) body.hostnames = names.hostnames;
  if (DEPLOY.err) { roomRoundRender(); return; }
  DEPLOY.busy = true;
  try {
    await post("/room", body);
    toast("הסבב נפתח — החדר הוער ב-WoL");
    DEPLOY.form.image = ""; DEPLOY.form.folder = null; DEPLOY.form.target = ""; DEPLOY.form.drv = false; DEPLOY.form.drvMap = {}; DEPLOY.form.sel = {}; DEPLOY.form.nm = null;
    closeModal();
    await loadDeploy();
  } catch (e) {
    DEPLOY.err = e.message;   // ‏409: "כבר יש סבב" / fit_refusal (#953) — אותה מחרוזת שהאפשרות המושבתת מציגה
  } finally { DEPLOY.busy = false; }
  if (DEPLOY.err) roomRoundRender();
  else if (current === "deploy") renderCurrent();
}
async function startWave() {
  if (!roomOperator()) return;
  const go = async () => { await post("/room/start"); toast("הגל התחיל"); await loadDeploy(); };
  const r = roomRound(), warn = (r && Array.isArray(r.precheck)) ? r.precheck : [];
  if (warn.length) {   // ‏#432: כתום שואל — חלון עם המגירות, "התחל בכל זאת"; ביטול = הגל ממשיך לחכות
    sheet({ title: "להתחיל את הגל למרות האזהרה?", sub: "קישור איטי מהפורט או CRC שעלה — בדרך כלל כבל או מגירה",
      note: impactList(warn.map((x) => ["w", esc(x.text_he)])), submitLabel: "התחל בכל זאת", onSubmit: go });
    return;
  }
  try { await go(); }
  catch (e) { toast("הגל לא התחיל: " + e.message, 6000); }   // ‏409 — אף משכפל לא הצטרף / המניפסט טרם הגיע
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
startWave = guarded("startWave", startWave);   // ‏#2840: לחיצה כפולה = בקשה אחת
async function reopenRoom() {
  const r = roomRound();
  if (!roomOperator() || !r || r.state !== "failed") return;
  try {
    await post("/room", { image_id: r.image_id, target_drives: r.target_drives,
      target_slots: r.target_slots, expand_partition: r.expand_partition, hostnames: r.hostnames || null });   // #2786: אותם שמות
    toast("הסבב נפתח מחדש");
    await loadDeploy();
  } catch (e) { toast("הסבב לא נפתח מחדש: " + e.message, 6000); }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
reopenRoom = guarded("reopenRoom", reopenRoom);   // ‏#2840: לחיצה כפולה = בקשה אחת
function stopRoom() {
  const r = roomRound();
  if (!roomOperator() || !r) return;
  const name = r.image_name || r.image_id || "";
  sheet({ title: "לעצור את הסבב?", sub: `הסבב על "${name}" ייעצר`,
    note: impactList([["b", "השידור נפסק והגל נסגר"], ["w", "מגירות שלא נכתבו נשארות טריות"]]),
    danger: true, submitLabel: "עצור סבב",
    onSubmit: async () => { await post("/room/close", { confirm_name: name }); toast("הסבב נעצר"); await loadDeploy(); } });
}
/* לשונית "כיתה": קוד ה-session הקיים כמו שהוא (סבב כיתה = v2) — שורת הסבב, התחלה/עצירה,
   התחנות (memberRow + stuckNote), החסרות מרשימת הכיתה (נקראה בכניסה לדף), משיכות unicast. */
function deployClassView() {
  if (!OVERVIEW) return UI.card({ title: "סבב כיתה", cls: "c12", body: UI.noteTech("warn", "הסבב לא נקרא", "/overview", " — הסבב לא ידוע.") });
  const s = OVERVIEW.session, pulls = OVERVIEW.pulls || [];
  // הגל של חדר המשכפלים הוא session על grp_CLONERS (‏/overview.session) — הוא שייך ללשונית החדר, לא לכיתה.
  const wave = s && (s.group_id === "grp_CLONERS" || (OVERVIEW.room && s.prefix === "ROOM"));
  if (!s || wave) return UI.card({ title: "סבב כיתה", small: "v2", cls: "c12", body: UI.empty(wave ? "אין סבב כיתה — הסבב הפעיל הוא גל בחדר המשכפלים (הלשונית הראשונה)." : "אין סבב כיתה פתוח. סבב כיתה נפתח ממסך התחנה; מחשבי כיתה בקונסולה — v2.") + (pulls.length ? `<div style="margin-top:12px">${pullsHtml(pulls, false)}</div>` : "") });
  const img = sessionImage(s), pct = sessionProgressPct(s);
  const bar = pct == null ? "—" : `<div class="progress" style="width:150px"><i style="width:${pct}%"></i></div>`;
  const table = `<table class="table"><thead><tr><th>סבב</th><th>אימג׳</th><th>כיתה</th><th>מחוברים</th><th>התקדמות</th><th>סטטוס</th></tr></thead><tbody><tr><td><strong>${esc(s.group_label || s.prefix || img)}</strong></td><td>${esc(img)}</td><td>${esc(sessionGroup(s))}</td><td>${s.joined || 0} / ${sessionExpected(s)}</td><td>${bar}</td><td><span class="status ${stateClass(s.state)}"><i></i>${esc(sessionStateText(s))}${s.state === "open" && s.starts_in_seconds != null ? ` · מתחיל בעוד ${s.starts_in_seconds} ש'` : ""}</span></td></tr></tbody></table>`;
  const op = roomOperator();
  const acts = op ? `<div class="acts">${s.state === "failed" ? `<button class="btn primary" onclick="reopenRound()">פתח מחדש</button>` : s.state === "open" ? `<button class="btn primary" onclick="startRound()">התחל עכשיו</button>` : ""}<button class="btn danger" onclick="stopRound()">עצור סבב…</button></div>` : "";
  const roster = s.roster ? new Set(s.roster) : null, byMac = new Map((s.members || []).map((m) => [m.mac, m]));
  let rows = (s.members || []).map((m) => memberRow(m, s, stuckNote(s.stuck, m.mac))).join("");
  const machines = s.single ? [] : (SESSION_MACHINES.group === s.group_id ? SESSION_MACHINES.list : null);
  for (const m of machines || []) if ((!roster || roster.has(m.mac)) && !byMac.has(m.mac)) rows += `<div class="member"><b>${esc((s.prefix || "") + "-" + m.suffix)}</b><div class="sub">${esc(stuckNote(s.stuck, m.mac) || "טרם הצטרפה")}</div></div>`;
  const next = (machines || []).filter((m) => roster && !roster.has(m.mac)).map((m) => m.suffix);
  const note = machines === null && !s.single ? UI.note("warn", "רשימת הכיתה לא נקראה — תחנות חסרות אינן מוצגות.") : "";
  return UI.card({ title: "סבב כיתה", small: "v2 — כפי שקיים היום", cls: "c12", body: `<div class="table-wrap">${table}</div>${acts}` })
    + UI.card({ title: "תחנות בסבב", cls: "c12", body: note + (rows ? `<div class="list">${rows}</div>` : UI.empty("אין תחנות מצורפות")) + (next.length ? `<div class="notice">הסבב הבא: ${esc(next.join(", "))}</div>` : "") + pullsHtml(pulls, true) });
}
/* טעינת הדף: /overview (הפולינג הקיים), /room, /images, ורשומות המחשבים (שם/prompt/דיסקים
   אדומים/IP) — deploy קורא את כולם (GET בלבד; הכתיבה היא של room_operator). */
async function loadDeploy() {
  const jobs = [refreshStatus()];
  jobs.push(api("/room").then((v) => { ROOM = v && Array.isArray(v.machines) ? v : null; DEPLOY.roomErr = ROOM ? "" : "תשובה שאינה חדר"; })
    .catch((e) => { ROOM = null; DEPLOY.roomErr = e.message; }));
  jobs.push(api("/images").then((v) => { if (Array.isArray(v)) IMAGES = v; }).catch(() => {}));
  jobs.push(api("/room/history").then((v) => { ROOM_HISTORY = Array.isArray(v) ? v : null; }).catch(() => { ROOM_HISTORY = null; }));   // ‏#980 §3
  jobs.push(api("/room/driver-models").then((v) => { DRIVER_MODELS = Array.isArray(v) ? v : null; }).catch(() => { DRIVER_MODELS = null; }));   // ‏#1269
  jobs.push(loadNetSenses());   // #4546
  jobs.push(Promise.allSettled([api("/machines"), api("/groups"), api("/disk-failures"), api("/net")]).then(([m, g, f, n]) => {
    if (m.status === "fulfilled" && Array.isArray(m.value)) MACHINES = m.value;
    if (g.status === "fulfilled" && Array.isArray(g.value)) GROUPS = g.value;
    if (f.status === "fulfilled" && Array.isArray(f.value)) DISK_FAILURES = f.value;
    if (n.status === "fulfilled" && Array.isArray(n.value)) NET = n.value;
  }));
  await Promise.all(jobs);
  const s = OVERVIEW && OVERVIEW.session;
  if (s && !s.single && s.group_id) await sessionClassMachines(s.group_id);
  ROOM_KEY = JSON.stringify([ROOM, netSensesKey(), (MACHINES || []).map((m) => [m.mac, m.prompt])]);
  if (current === "deploy") renderCurrent();
}

/* ---------- ספריית אימג'ים (#954 גל 2) ----------
   נבנה לפי docs/design/console-redesign/images.md — דפדפן datastore: עץ
   תיקיות, טבלת התיקייה, מגירת אימג'. מה-API הקיים בלבד: ‏/images, ‏/folders,
   ‏/overview (אחסון, "בשימוש"), ‏/tasks (קליטות), ‏/journal (היסטוריה, admin),
   ‏POST /images/{id}/scrub (אימות חוזר). ‏#972: ‏GET /images/{id} (המניפסט
   הציבורי — מחיצות, כיווץ, boot_ca) למגירה, ו-last_scrub / rounds_30d ב-/images.
   ‏IMAGES_FOLDER: ‏null = כל האימג'ים · "" = ללא תיקייה · "שם" = תיקייה. */
const imgInit = () => ({ sel: new Set(), filter: "", scrub: {}, history: {}, manifest: {}, tasksKey: "" });
let IMG = imgInit();
/* ‏#3185: סיכום האימג'ים שנמחקו (GET /images/deleted). ‏null = לא נקרא — לא "אין אימג'ים שנמחקו" (עיקרון 5). */
let DELETED_IMAGES = null;
async function loadDeletedImages() {
  try { const got = await api("/images/deleted"); DELETED_IMAGES = Array.isArray(got) ? got : null; } catch (e) { DELETED_IMAGES = null; }
}

/* ‏#404: הלשונית הרביעית "ISO" — iso.js; בלעדיו (או בהקשר שרת משנה, שאין לו ספריית ISO) שלוש הלשוניות כמקודם. */
function imagesTabs() {
  const tabs = ["קבצים", "קליטות", "נמחקו", "אחסון"];   // ‏#3185: "נמחקו" לפי מוקאפ 10/12 (בין קליטות לאחסון)
  // ‏#3025: ‏ISO — בתצוגה המתקדמת בלבד
  return typeof isoTabs === "function" && isoTabs() && (typeof viewAdvanced !== "function" || viewAdvanced()) ? tabs.concat("ISO") : tabs;
}

/* ‏GB עשרוני כלפי מעלה (#953) — "נכנס לדיסק מ-X GB"; הבייטים ב-tooltip. */
function gbCeil(bytes) {
  const n = Number(bytes);
  return bytes == null || !Number.isFinite(n) || n <= 0 ? null : Math.ceil(n / 1e9);
}
function fitsDisk(bytes) {
  const n = Number(bytes);
  if (bytes == null || !Number.isFinite(n) || n <= 0) return "—";
  const sizes = [[128e9, "128 GB"], [256e9, "256 GB"], [500e9, "500 GB"],
    [512e9, "512 GB"], [1e12, "1 TB"], [2e12, "2 TB"], [4e12, "4 TB"]];
  // @ts-ignore -- #4187: compare of number and string|number
  const match = sizes.find(([size]) => n <= size);
  return match ? match[1] : "> 4 TB";
}
/* ‏#1300 (console-full.html fitsDisk): "256 GB ומעלה" בשורה אחת, "נדרש לפחות N GB" מתחת.
   ‏drive — שורת "כונן מינימלי" במגירה: הכונן הקטן ביותר שהאימג' נכנס אליו, בלי "ומעלה". */
function imgFits(r, drive = false) {
  const g = gbCeil(r.min_target_bytes);
  if (g == null) return `<span class="muted">${drive ? "לא ידוע" : "—"}</span>`;
  const fit = fitsDisk(r.min_target_bytes);
  const main = fit === "> 4 TB" ? `<span class="danger-text">גדול מ-${ltr("4 TB")}</span>` : `<b>${ltr(fit)}</b>${drive ? "" : " ומעלה"}`;
  return `<span class="fit" title="${esc(r.min_target_bytes)} bytes">${main}</span><span class="sub muted">נדרש לפחות ${ltr(g + " GB")}</span>`;
}
/* ‏#1896 (נדב 22/10): אימג' ישן ששתי מחיצות ה-windows שלו שוות, ולא נשמר בקליטה איזו היא C: — "לא נבדק"
   עם קישור לסימון, עד שמסמנים. הסימון נשמר במניפסט של האימג' (השרת), ואחריו "נכנס לדיסק מ-X" כרגיל. */
function sysUncheckedCell(r) {
  return `<span class="fit" title="${esc(r.min_free_unchecked || "")}">${UI.status("warn", "לא נבדק")}</span>`
    + `<span class="sub"><a role="link" tabindex="0" onclick="markSystemPartition('${encodeId(r.id)}')">סמנו איזו מחיצה היא C:</a></span>`;
}
function markSystemPartition(id) {
  const img = findImage(id);
  if (!img || !(img.system_candidates || []).length) return;
  const gb = (b) => (b == null ? "לא ידוע" : ltrPlain(`${(b / 1e9).toFixed(1)} GB`));
  const marked = img.system_candidates.find((c) => c.system);
  sheet({ title: "איזו מחיצה היא C:?", sub: img.name,
    note: UI.note("", "באימג' הזה יש מחיצות Windows באותו גודל, ולא נשמר בקליטה איזו מהן היא מחיצת המערכת. הבחירה נשמרת באימג', ולפיה נבדק המקום הפנוי ונכתב שם המחשב."),
    fields: [{ id: "index", label: "מחיצת המערכת", type: "radio", value: marked ? String(marked.index) : "",
      options: img.system_candidates.map((c) => ({ value: String(c.index), label: `מחיצה ${c.index}`,
        hint: `${gb(c.size_bytes)} · ${gb(c.used_bytes)} בשימוש` })) }],
    submitLabel: "שמור",
    onSubmit: async (v) => {
      if (!v.index) throw new Error("בחרו מחיצה");
      await post(`/images/${encodeId(img.id)}/system-partition`, { index: Number(v.index) });
      toast(`מחיצה ${v.index} סומנה כ-C: — נשמר באימג'`, 2600, "ok");
      await loadImages();
    } });
}
/* "בשימוש" — סבב פעיל / סבב שיכפול מ-/overview. הספירה ל-30 יום — imgRounds (#972). */
function imgUsage(id) {
  const o = OVERVIEW || {}, out = [];
  if (o.session && o.session.image_id === id) out.push(`סבב ${sessionStateText(o.session)} · ${sessionGroup(o.session)}`);
  if (o.room && o.room.image_id === id) out.push(`סבב שיכפול · גל ${o.room.wave_number || 1}`);
  return out;
}
/* סבבים ב-30 יום (#972, ‏sessions + סבבי חדר). ‏null / שדה חסר = לא ידוע, לא 0. */
function imgRounds(r) {
  const n = r.rounds_30d;
  if (n == null) return `<span class="muted">סבבים ב-30 הימים האחרונים: לא ידוע</span>`;
  return esc(n === 0 ? "אין סבבים ב-30 הימים האחרונים" : n === 1 ? "סבב אחד ב-30 הימים האחרונים" : `${n} סבבים ב-30 הימים האחרונים`);
}
/* אימות: אימג' בספרייה = כל sha256 אומת בכניסה (עיקרון 6; מניפסט נכנס רק
   אחרי אימות). תוצאת scrub מהישיבה הזו גוברת, אחריה השמורה (last_scrub, #972). */
/* #1215: אימג' במיקום אחסון לא זמין — השרת לא הצליח לבדוק אותו. זה לא
   "תקין" וגם לא "לא תואם" (עיקרון 5): הוא לא פגום, הוא לא נבדק. */
const SCRUB_UNAVAILABLE = "המיקום לא זמין · לא נבדק";
function imgVerify(r) {
  const s = IMG.scrub[r.id], saved = r.last_scrub;
  if (s && s.state === "unavailable") return UI.status("warn", SCRUB_UNAVAILABLE);
  if (s) {
    const bad = (s.files || []).filter((f) => f.state !== "ok").map((f) => f.file);
    return s.state === "intact" ? UI.status("ok", "sha256 תקין · אומת עכשיו") : UI.status("err", "sha256 לא תואם: " + bad.join(", "));
  }
  if (saved) return saved.state === "intact" ? UI.status("ok", "sha256 תקין · " + fmtDate(saved.ts)) : UI.status("err", "sha256 לא תואם · " + fmtDate(saved.ts));
  return `<span title="כל sha256 אומת בכניסה לספרייה (קליטה או העלאה); אימות חוזר לא הורץ מאז">${UI.status("ok", "sha256 אומת")}</span>`;
}

// The only imagesVisible: folder and text filter (#4232; an earlier folder-only copy was shadowed by this one and removed).
function imagesVisible() {
  const all = IMAGES || [];
  let list = IMAGES_FOLDER == null ? all : all.filter((m) => (m.folder || "") === IMAGES_FOLDER);
  const q = IMG.filter.trim().toLowerCase();
  if (q) list = list.filter((m) => [m.name, m.description, m.folder].some((v) => String(v || "").toLowerCase().includes(q)));
  return list;
}
function selectImagesFolder(key) {
  IMAGES_FOLDER = key == null ? null : decodeURIComponent(key);
  IMG.sel.clear();
  if (current === "images") renderCurrent();
}
function imagesFilter(value) {
  IMG.filter = value || "";
  const box = document.getElementById("img-table");
  if (box) box.innerHTML = imagesTableHtml();
}

/* עץ התיקיות (220px): כל האימג'ים → תיקיות (מונה) → ללא תיקייה. גרירת אימג'
   על תיקייה = העברה; גרירת תיקייה על תיקייה = סדר. Enter/רווח בוחרים. */
function imagesTree() {
  const all = IMAGES || [], admin = isAdmin();
  const node = (label, key, cnt, opts = {}) => {
    const on = IMAGES_FOLDER === key;
    const keyJs = key == null ? "null" : `'${encodeId(key)}'`;
    const drag = opts.drag ? ` draggable="true" ondragstart="folderDragStart(event,'${encodeId(key)}')"` : "";
    const drop = opts.drop ? ` ondragover="imgDragOver(event)" ondragleave="this.classList.remove('over')" ondrop="imgDrop(event,${keyJs})"` : "";
    return `<div class="f${on ? " on" : ""}${opts.muted ? " muted" : ""}" role="treeitem" tabindex="0" aria-selected="${on}" onclick="selectImagesFolder(${keyJs})" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();selectImagesFolder(${keyJs})}"${drag}${drop}>${uiIcon("folder")}<span>${esc(label)}</span><span class="cnt">${cnt}</span></div>`;
  };
  const folders = (FOLDERS || []).map((f) => node(f.name, f.name, f.images || 0, { drag: admin, drop: admin })).join("");
  const none = all.filter((m) => !m.folder).length;
  return `<div class="ftree" role="tree" aria-label="תיקיות">${node("כל האימג'ים", null, all.length)}<div class="kids">${folders}${node("ללא תיקייה", "", none, { muted: true, drop: admin })}</div></div>`
    + (admin ? `<div class="muted" style="margin-top:16px;font-size:12px">גרירת אימג' על תיקייה = העברה. סדר התיקיות והאימג'ים נקבע בגרירה (סדר התצוגה בתחנה).</div>` : "");
}

/* #2053 (מוקאפ docs/design/mockups-1104/2053-hibernated.html, נדב 04/11): תג "מצב שינה" לאימג' שנקלט
   ממקור מושהה — נגזר מ-`src_unhib` הקיים במניפסט (#2213, interfaces.md). בלי השדה אין תג, ואין
   גם טענה הפוכה: אימג' שנקלט לפני #2213 פשוט לא נבדק (עיקרון 5). כתום, לא חוסם ולא שואל. */
const HIB_TAG = "מצב שינה";
const HIB_TIP = "המקור היה במצב שינה של Windows (Fast Startup). ההשהיה בוטלה בעותק בזמן הקליטה; המקור לא נכתב.";
const HIB_ROUND = "האימג' נקלט ממקור שהיה במצב שינה של Windows (Fast Startup). ההשהיה בוטלה בעותק בזמן הקליטה, והאימג' אומת.";
const HIB_SRC = "Windows במקור לא כובה עד הסוף (Fast Startup). בעותק בוטלה ההשהיה (עלייה מלאה)";   // ‏LC_NTFS_UNHIB, agent/lib/capture/hibernation.sh
function imageHibernated(img) { const v = img && img.src_unhib; return v === "unhibernated" || v === "unhibernated_logfile"; }
/* ‏#1840 (הכרעת נדב 07/11): כרך BitLocker נקלט סקטור-אחר-סקטור — `fs: "BitLocker"` במניפסט, והשרת
   מעביר את המחיצות ב-`bitlocker` (interfaces.md). כתום, לא חוסם ולא שואל — אותם רכיבים כמו "מצב שינה". */
const BL_TAG = "BitLocker";
const BL_NOTE = "מוצפן ב-BitLocker: יועתק כמו שהוא, בלי כיווץ; במחשב אחר יידרש מפתח שחזור";   // ‏CAPTURE_BITLOCKER_NOTE, agent/lib/capture/hibernation.sh
function imageBitLocker(img) { return !!(img && Array.isArray(img.bitlocker) && img.bitlocker.length); }
function imageBitLockerRow(img) {
  return imageBitLocker(img) ? ["הצפנה", `<span class="hib-src">מחיצה ${esc(img.bitlocker.join(", "))} — ${esc(BL_NOTE)}</span>`] : null;
}
/* ‏#2972 (נדב 12/11, "כמו Clonezilla"): מחיצת NTFS ש-ntfsresize מצא לא עקבית נקלטה בגודלה המלא, בלי
   כיווץ — `ntfs_inconsistent` ב-/api/console/images. כתום, לא חוסם ולא שואל — אותם רכיבים כמו BitLocker. */
const NI_TAG = "NTFS לא נסגר";
const NI_NOTE = "NTFS לא נסגר כראוי (לא עקבי) — לא כווץ; Windows יריץ chkdsk באתחול הראשון";   // ‏CAPTURE_NTFS_NOTE, agent/lib/capture/captureview.sh
function imageNtfsInconsistent(img) { return !!(img && Array.isArray(img.ntfs_inconsistent) && img.ntfs_inconsistent.length); }
function imageNtfsRow(img) {
  return imageNtfsInconsistent(img) ? ["NTFS", `<span class="hib-src">מחיצה ${esc(img.ntfs_inconsistent.join(", "))} — ${esc(NI_NOTE)}</span>`] : null;
}
/* ‏#2527 (נדב 02/12, "כמו Clonezilla/FOG"): אימג' חלקי מדיסק גוסס מותר בספרייה — `partial` ב-/api/console/images,
   ‏`[{index, ranges, unread_bytes}]`, ‏`[]` = שלם או לא נרשם. תג כתום בשורת האימג' בלבד, בלי לחסום ובלי לשאול;
   המגירה ובחירת האימג' לסבב ממתינות למוקאפ מאושר. */
const PARTIAL_TAG = "חלקי";
function imagePartial(img) { return !!(img && Array.isArray(img.partial) && img.partial.length); }
function imagePartialNote(img) {
  const parts = img.partial.map((p) => `מחיצה ${p.index}: ${p.ranges} טווחים, ${p.unread_bytes} בייט`).join("; ");
  return `אימג' חלקי — טווחים שלא נקראו מהדיסק נכתבו כאפסים (${parts})`;
}
/* שורת "המקור בקליטה" בלשונית "סקירה" של המגירה; ‏null = אין שורה */
function imageHibSourceRow(img) {
  if (!imageHibernated(img)) return null;
  const log = img.src_unhib === "unhibernated_logfile" ? " גם יומן ה-NTFS ($LogFile) נוקה בעותק." : "";
  return ["המקור בקליטה", `<span class="hib-src">${esc(HIB_SRC + log)}</span><br><span class="muted">המקור עצמו לא נכתב.</span>`];
}
/* ‏#2533 (הכרעת נדב 12/11): אימג' שהשרת אינו מפיץ בגלל הפורמט — `format_problem` ב-GET /images
   (`legacy_format` = נקלט לפני פורמט החתיכות; `index_mismatch` = הקובץ אינו מה שנקלט), והנוסח להצגה
   ב-`format_reason`. שניהם מתנהגים אותו דבר: תג, התראה עם פעולה ("קלוט מחדש") והפצה כבויה עם הסיבה.
   בלי השדה אין סימון ואין חסימה (שרת שעוד לא חושף אותו): חסר ≠ ישן. */
const FMT_TAGS = { legacy_format: ["warn", "w", "פורמט ישן"], index_mismatch: ["err", "d", "אימג' פגום"] };
const FMT_REASONS = { legacy_format: "פורמט ישן — יש לקלוט מחדש" };
const FMT_WHY = { legacy_format: "האימג' נקלט לפני פורמט החתיכות, ולכן השרת אינו מפיץ אותו.",
  index_mismatch: "הקובץ שבספרייה אינו תואם למה שנקלט, ולכן השרת אינו מפיץ אותו." };
function imageFormatProblem(img) { const c = img && img.format_problem; return typeof c === "string" && c ? c : null; }
function imageFormatTag(img) { return FMT_TAGS[imageFormatProblem(img)] || ["err", "d", "לא ניתן להפצה"]; }
function imageFormatReason(img) {
  const code = imageFormatProblem(img);
  if (!code) return null;
  return typeof img.format_reason === "string" && img.format_reason ? img.format_reason : FMT_REASONS[code] || "האימג' אינו ניתן להפצה";
}
/* ההתראה (#3032: כשיש פעולה — אייקון, משפט וכפתור). ‏btn = HTML של הכפתור, או "" כשאין למשתמש פעולה. */
function fmtAlert(cls, html, btn = "") {
  return `<div class="bar-warn fmt-alert ${esc(cls)}" role="status">${uiIcon("warn")}<span class="b">${html}</span>${btn}</div>`;
}
function imageFormatAlert(img) {
  const code = imageFormatProblem(img);
  if (!code) return "";
  const admin = isAdmin();
  const next = admin ? "קלטו אותו מחדש מאותו מחשב בנייה, ומחקו את זה אחרי שהחדש נכנס לספרייה." : "קליטה מחדש נעשית בידי מנהל המערכת.";
  return fmtAlert(imageFormatTag(img)[0], `<b>${esc(imageFormatReason(img))}.</b> ${esc((FMT_WHY[code] || "השרת אינו מפיץ אותו.") + " " + next)}`,
    admin ? `<button class="btn sm" onclick="recaptureImage('${encodeId(img.id)}')">קלוט מחדש</button>` : "");
}
/* מעל הטבלה: כמה אימג'ים בתצוגה אינם מופצים. אחד — הכפתור קולט אותו; כמה — הפעולה בתפריט ⋯ של כל שורה. */
function imagesFormatBanner(list) {
  const bad = list.filter(imageFormatProblem);
  if (!bad.length) return "";
  const admin = isAdmin(), one = bad.length === 1 ? bad[0] : null;
  const cls = bad.some((r) => imageFormatTag(r)[0] === "err") ? "err" : "warn";
  const head = one ? `<b><bdi dir="rtl">${esc(one.name)}</bdi></b>: ${esc(imageFormatReason(one))}.` : `<b>${bad.length} אימג'ים אינם מופצים</b> עד שייקלטו מחדש.`;
  const how = !admin ? " קליטה מחדש נעשית בידי מנהל המערכת." : one ? " מחקו אותו אחרי שהחדש נכנס לספרייה." : " לכל אחד: תפריט ⋯ בשורה ← \"קלוט מחדש\", ומחיקת הישן אחרי שהחדש נכנס לספרייה.";
  return fmtAlert(cls, head + esc(how), admin && one ? `<button class="btn sm" onclick="recaptureImage('${encodeId(one.id)}')">קלוט מחדש</button>` : "");
}
/* "קלוט מחדש": חלון הקליטה הרגיל, עם השם, התיאור והתיקייה של האימג' הישן, ומחשב הבנייה שממנו נקלט
   (כשמשימת הקליטה שלו עדיין ב-/tasks). הישן אינו נמחק כאן. */
function recaptureImage(idEnc) {
  const img = findImage(idEnc);
  if (!img || !isAdmin()) return;
  const task = (CAPTURE_TASKS || []).find((t) => t.image_id === img.id && t.mac);
  closeDrawer();
  return openCapture(task ? encodeId(task.mac) : "", { name: img.name, description: img.description || "", folder: img.folder || "" }).catch((e) => toast(e.message));
}
function imageRow(r) {
  const idEnc = encodeId(r.id), admin = isAdmin(), sel = IMG.sel.has(r.id);
  const drag = admin ? ` draggable="true" ondragstart="imgDragStart(event,'${idEnc}')" ondragover="imgDragOver(event)" ondragleave="this.classList.remove('over')" ondrop="imgDropOnRow(event,'${idEnc}')"` : "";
  return {
    attrs: `class="${sel ? "sel" : ""}" data-id="${esc(r.id)}"${drag}`,
    cells: [
      `<input type="checkbox" aria-label="בחירת ${esc(r.name)}" ${sel ? "checked" : ""} onchange="toggleImgSel('${idEnc}',this.checked)">`,
      `<span class="dskico">${uiIcon("storage")}</span><a role="link" tabindex="0" class="name" onclick="openImageDetail('${idEnc}')">${esc(r.name)}</a>${r.available === false ? ` ${UI.pill("err", "לא זמין")}` : ""}${imageFormatProblem(r) ? ` <span title="${esc(imageFormatReason(r))}">${UI.pill(imageFormatTag(r)[0], imageFormatTag(r)[2])}</span>` : ""}${imageHibernated(r) ? ` <span title="${esc(HIB_TIP)}">${UI.pill("warn", HIB_TAG)}</span>` : ""}${imageBitLocker(r) ? ` <span title="${esc(BL_NOTE)}">${UI.pill("warn", BL_TAG)}</span>` : ""}${imageNtfsInconsistent(r) ? ` <span title="${esc(NI_NOTE)}">${UI.pill("warn", NI_TAG)}</span>` : ""}${imagePartial(r) ? ` <span title="${esc(imagePartialNote(r))}">${UI.pill("warn", PARTIAL_TAG)}</span>` : ""}`,   // ‏#1066: המיקום לא נגיש — רשום, לא נמחק. ‏#1300: בלי תיאור מתחת לשם (הוא במגירה)
      esc(imageOsLabel(r.os)), ltr(fmtBytes(r.total_compressed_bytes)), r.system_unmarked ? sysUncheckedCell(r) : imgFits(r), r.folder ? esc(r.folder) : `<span class="muted">ללא תיקייה</span>`, imgVerify(r), imgUpdatedCell(r),
      UI.rowMenu(r.name, [["פרטים", `openImageDetail('${idEnc}')`], imageFormatProblem(r) ? [`הפץ — לא זמין: ${imageFormatTag(r)[2]}`, "", "disabled"] : ["הפץ", `deployImage('${idEnc}')`]]
        .concat(admin && imageFormatProblem(r) ? [["קלוט מחדש…", `recaptureImage('${idEnc}')`]] : [])   // ‏#2533
        .concat((r.system_candidates || []).length ? [["סימון מחיצת המערכת (C:)…", `markSystemPartition('${idEnc}')`]] : [])   // ‏#1896
        .concat(admin && typeof vmuImageMenuItem === "function" ? [vmuImageMenuItem(r)].filter(Boolean) : [])   // ‏#1334
        .concat(admin ? [["שנה שם…", `renameImage('${idEnc}')`], ["העבר לתיקייה…", `moveImage('${idEnc}')`]] : [])
        .concat(admin && typeof branchTransferMenuItems === "function" ? branchTransferMenuItems(idEnc) : [])   // ‏#1781: העבר לשרת משנה… / משוך משרת משנה…
        .concat(admin ? [["מחק…", `deleteImage('${idEnc}')`, "danger"]] : [])),
    ],
  };
}
/* התקדמות קליטה — Progress בלבד (‏#435: מכנה אפס = "לא ידוע", לא 0%).
   ‏#1254: בלי מכנה — כמה כבר נכתב לשרת, במספר (דחוס, מונה ה-pv); לא "נקראו בייטים" בלי מספר. */
/* #1470: `verifying` — מחשב הבנייה שוחרר, והשרת קורא שוב כל קובץ מהדיסק לפני שהאימג' נכנס לספרייה.
   בתהליך (מוצג כפעיל, עם התקדמות) — אבל אינו ניתן לביטול ואינו תופס את מחשב הבנייה. */
const VERIFYING_LABEL = "מאמת";
/* ‏#2845: ‏/tasks מחזיר כל סוג משימה (capture, direct_send, ...). בדף האימג'ים ובפעילות
   "קליטה" היא רק `capture` — שיכפול ישיר (`direct_send`) לא נשמר בשרת ולא עולה אליו;
   הוא סבב, ומופיע כסבב. */
function capturesOnly(tasks) { return (tasks || []).filter((t) => t.type === "capture"); }
function captureInFlight(t) { return t.state === "pending" || t.state === "running" || t.state === "verifying"; }
function captureProgressCell(t, prefix = "") {
  const v = Progress.view(t), n = t.bytes_written;
  const mapping = !!t.capture_detail && t.capture_detail.phase === "map" && t.state === "running";   // #2974: v.label says so
  const label = v.percent == null && !mapping && typeof n === "number" && n > 0
    ? `<bdi dir="ltr">${esc(fmtBytes(n))}</bdi> נכתבו לשרת · הסך לא ידוע` : esc(v.label);
  return Progress.bar(t) + `<span class="sub">${esc(prefix)}${label}</span>`;
}
/* קליטה בתהליך = שורה אפורה בטבלה (images.md), לא בר מעל. ‏/tasks אינו
   מחזיר תיקייה (#968) — מוצגת תחת "כל האימג'ים". */
function captureRowHtml(t) {
  const waiting = t.state === "pending", verifying = t.state === "verifying";
  const who = t.machine || t.mac || "";
  const sub = waiting ? `קליטה בתהליך — ממתין שמחשב הבנייה ${who} יעלה ב-PXE`
    : verifying ? "מאמת — כל מחיצה נקראת שוב מדיסק השרת; האימג' ייכנס לספרייה כשהאימות יעבור"
    : `קליטה בתהליך — ${who}${t.disk ? " · " + t.disk : ""}`;
  const cancel = isAdmin() && !verifying ? `<div class="acts always"><button class="btn sm danger" onclick="cancelCapture(decodeURIComponent('${encodeId(t.id)}'))">בטל קליטה…</button></div>` : "";
  // ‏#1254: ההתקדמות בעמודת "בשימוש" (המצב של השורה); "אימות" נשאר ל-sha256, שנבדק בכניסה לספרייה.
  const verify = verifying ? UI.status("run", VERIFYING_LABEL)
    : `<span class="muted" title="sha256 של כל מחיצה נבדק כשהאימג' נכנס לספרייה">בסוף הקליטה</span>`;
  return `<tr class="task"><td></td><td>${UI.name(t.name || "", sub)}<div class="cap-prog">${waiting ? UI.status("run", "ממתין") + captureProgressCell(t) : captureProgressCell(t, verifying ? "מאמת… " : "נקלט… ")}</div></td><td class="c-opt">—</td><td>${ltr(fmtBytes(t.bytes_written))}</td><td>—</td><td class="c-opt">—</td><td>${verify}</td><td class="c-opt">${ltr(fmtDate(t.created_at))}</td><td>${cancel}</td></tr>`;
}
function imagesSelBar(list) {
  const n = IMG.sel.size;
  if (!n) return "";
  const admin = isAdmin(), one = n === 1 ? encodeId([...IMG.sel][0]) : null;
  return `<div class="dg-bar foot"><span class="n">${n === 1 ? "נבחר 1" : `נבחרו ${n}`} מתוך ${list.length}</span><span class="sp"></span>`
    + (admin ? `<button class="btn sm" onclick="bulkMove()">העבר לתיקייה…</button>` : "")
    + `<button class="btn sm" onclick="bulkDownload()">הורד</button>`
    + (admin && one ? `<button class="btn sm" onclick="renameImage('${one}')">שנה שם</button>` : "")
    + (admin ? `<button class="btn sm danger" onclick="bulkDelete()">מחק…</button>` : "")
    + `<button class="btn sm flat" onclick="imgSelClear()">נקה בחירה</button></div>`;
}
/* הקליטות בדרך שטבלת האימג'ים מציגה (בשורש בלבד, לפי הסינון). */
function imagesTasksVisible() {
  const q = IMG.filter.trim().toLowerCase();
  return IMAGES_FOLDER == null
    ? capturesOnly(CAPTURE_TASKS).filter((t) => captureInFlight(t) && (!q || String(t.name || "").toLowerCase().includes(q)))
    : [];
}
/* #3032 (החלטה 10/12): כשהמצב הריק מציע את אותה פעולה, הכפתור בו נשאר הראשי והכפתור בכותרת אינו ראשי. IMAGES שלא נקרא:
   אין מצב ריק, והכותרת נשארת ראשית. רק בלשונית הקבצים, שבה המצב הריק מצוייר. */
function imagesEmptyOffersCapture(tab) {
  return tab === 0 && isAdmin() && Array.isArray(IMAGES) && !IMAGES.length && !imagesTasksVisible().length;
}
function imagesTableHtml() {
  const list = imagesVisible(), admin = isAdmin(), all = IMAGES || [];
  const tasks = imagesTasksVisible();
  if (!all.length && !tasks.length) {
    return UI.empty("אין אימג'ים בספרייה — קלוט ממחשב בנייה או העלה קובץ tar.",
      admin ? `<button class="btn primary" onclick="openCapture().catch(e => toast(e.message))">+ קליטה ממחשב בנייה</button> <button class="btn" onclick="openImageIngest()">העלה קובץ tar</button>` : "");
  }
  if (!list.length && !tasks.length) {
    return IMG.filter ? UI.empty("אין אימג'ים שתואמים לסינון") : UI.empty("גררו אליה אימג', או בחרו אותה בקליטה הבאה.", "", "התיקייה ריקה");
  }
  const allSel = list.length > 0 && list.every((r) => IMG.sel.has(r.id));
  const columns = [{ html: `<input type="checkbox" aria-label="בחירת הכול" ${allSel ? "checked" : ""} onchange="toggleImgSelAll(this.checked)">` },
    "שם", "מערכת", "גודל", "מתאים לדיסק", "תיקייה", "מצב", { html: `<span title="עודכן לאחרונה">עודכן</span>` }, { html: `<span class="sr">פעולות</span>` }];
  // ‏console-full.html imgCols: מערכת, תיקייה ונקלט — עמודות משניות (נעלמות בטבלה צרה). "בשימוש" — בראש מגירת האימג' (#1300).
  return UI.datagrid({ columns, cls: "kebab-col", opt: [2, 5, 7], rows: list.map(imageRow).concat(tasks.map((t) => ({ html: captureRowHtml(t) }))) }) + imagesSelBar(list);
}
/* ‏#2551 (מוקאפ m2551-v2, נדב 22/11): "עודכן" = התאריך של הגרסה האחרונה בשושלת (`updated`, מהשרת);
   "ב-VM" כשהיא נשמרה מעדכון ב-VM. בלי "התיישן" ובלי סף (הכרעת נדב 06/11). שרת ישן בלי השדה — `created`. */
function imgUpdatedWord(r) { return r.updated_origin === "vm" ? "עודכן ב-VM" : "עודכן"; }
function imgUpdatedCell(r) {
  return ltr(fmtDate(r.updated || r.created)) + (r.updated_origin === "vm" ? `<span class="sub muted">ב-VM</span>` : "");
}
/* ‏#954 גל 2: הדף נצבע מחדש רק כשרשימת /tasks השתנתה — אחרת הבחירה
   והסינון היו נמחקים בכל דגימה (2 שניות). */
function imagesTasksChanged(all) {
  const key = JSON.stringify(all.map((t) => [t.id, t.state, t.bytes_written, t.error, t.source_progress, t.verify_bytes]));   // ‏#1254: גם האחוז; ‏#1470: גם האימות
  if (key === IMG.tasksKey) return false;
  IMG.tasksKey = key;
  return current === "images";
}
function imagesFilesCard() {
  const admin = isAdmin();
  const folder = IMAGES_FOLDER ? (FOLDERS || []).find((f) => f.name === IMAGES_FOLDER) : null;
  const crumb = IMAGES_FOLDER == null ? `<b>כל האימג'ים</b>`
    : `<a role="link" tabindex="0" onclick="selectImagesFolder(null)">כל האימג'ים</a><span>/</span><b>${esc(IMAGES_FOLDER === "" ? "ללא תיקייה" : IMAGES_FOLDER)}</b>`;
  const desc = folder && folder.description ? `<span class="muted">— ${esc(folder.description)}</span>` : "";
  const edit = admin && folder
    ? `<button class="btn sm" onclick="editFolderSheet(FOLDERS.find(f=>f.name===decodeURIComponent('${encodeId(folder.name)}')))">עריכת תיקייה</button>`
      + (folder.images ? "" : `<button class="btn sm danger" onclick="deleteFolder('${encodeId(folder.name)}')">מחק תיקייה…</button>`)
    : "";
  // ‏#1300: "כל האימג'ים" — כותרת בולטת של הטבלה (.fcrumb, console-full.html), לא שביל פירורים קטן.
  const bar = `<div class="dg-bar"><span class="fcrumb">${crumb}</span>${desc}<span class="sp"></span><input type="search" value="${esc(IMG.filter)}" placeholder="חיפוש אימג'" aria-label="סינון אימג'ים" oninput="imagesFilter(this.value)" style="width:180px">${edit}</div>`;
  const warned = capturesOnly(CAPTURE_TASKS).filter((t) => t.state === "done" && t.error).map(captureWarningHtml).join("");
  const title = IMAGES_FOLDER == null ? "אימג'ים" : IMAGES_FOLDER === "" ? "ללא תיקייה" : IMAGES_FOLDER;
  return `<div class="c12 card"><div class="card-h"><span>${esc(title)}</span></div><div class="split"><div class="side">${imagesTree()}</div><div><div id="capture-bar">${warned}</div>${imagesFormatBanner(imagesVisible())}${bar}<div id="img-table">${imagesTableHtml()}</div></div></div></div>`;
}

/* לשונית "קליטות": 20 המשימות האחרונות מ-/tasks. */
function captureStateView(t) {
  const cls = t.state === "failed" ? "err" : t.state === "done" ? (t.error ? "warn" : "ok") : t.state === "pending" ? "warn" : t.state === "cancelled" ? "" : "run";
  const label = t.state === "pending" ? "ממתין שהמחשב יעלה ב-PXE" : t.state === "running" ? "קולט" : t.state === "verifying" ? VERIFYING_LABEL
    : t.state === "done" ? (t.error ? "הושלם עם אזהרה" : "הושלם") : t.state === "failed" ? "נכשל" : t.state === "cancelled" ? "בוטל" : t.state;
  return { cls, label };
}
function imagesCapturesCard() {
  const tasks = capturesOnly(CAPTURE_TASKS);
  const rows = tasks.map((t) => {
    const v = captureStateView(t);
    const active = t.state === "pending" || t.state === "running";   // ניתן לביטול — לא `verifying` (#1470)
    const acts = [];
    if (t.image_id && findImage(t.image_id)) acts.push(["פרטים", `openImageDetail('${encodeId(t.image_id)}')`]);
    const cancel = isAdmin() && active ? `<div class="acts always"><button class="btn sm danger" onclick="cancelCapture(decodeURIComponent('${encodeId(t.id)}'))">בטל קליטה…</button></div>` : "";
    return [UI.name(t.machine || t.mac || "", t.group_label || ""), `<span class="mono">${esc(t.disk || "—")}</span>`, UI.nameHtml(t.name || "", ltr(fmtDate(t.created_at) + " " + fmtClock(t.created_at))),
      UI.status(v.cls, v.label), captureInFlight(t) ? captureProgressCell(t) : ltr(fmtBytes(t.bytes_written)),
      t.error ? `<span class="${t.state === "failed" ? "muted" : "muted"}">${esc(t.error)}</span>` : "", (acts.length ? UI.acts(acts) : "") + cancel];
  });
  return UI.card({ title: "קליטות", small: "20 האחרונות", flush: true,
    body: UI.datagrid({ columns: ["מחשב בנייה", "דיסק", "אימג'", "מצב", "התקדמות", "הערה", ""], rows, empty: "אין קליטות עדיין — \"+ קליטה ממחשב בנייה\" פותח את הראשונה" }) });
}

/* לשונית "נמחקו" (#3185, מוקאפ 10/12): אימג' שנמחק נשאר ידע — שם, גודל, יחס דחיסה, "מתאים לדיסק", מתי ומי. אין פעולות על שורה
   (אין מה להפעיל), לכן אין צבע אדום. ערך שלא נמדד (BitLocker) = "לא ידוע", לא 0. זמן הכנה לשידור ובדיקת אתחול: אין להם מקור, לא מוצגים. */
function deletedRowHtml(d) {
  const unknown = (why) => `<span class="muted"${why ? ` title="${esc(why)}"` : ""}>לא ידוע</span>`;
  const when = `${ltr(fmtDate(d.deleted_at))}${d.deleted_by ? `<span class="sub muted">${esc(d.deleted_by)}</span>` : ""}`;
  if (d.unreadable) return [UI.name(d.id, "הסיכום לא נקרא"), "—", "—", "—", "—", when];
  const ratio = typeof d.compression_ratio === "number"
    ? ltr(d.compression_ratio.toFixed(1) + " : 1") : unknown("לא נמדד כמה נתונים היו באימג' (למשל דיסק מוצפן ב-BitLocker)");
  return [UI.name(d.name || d.id, d.name ? d.id : ""), esc(d.os || "—"), d.size_bytes == null ? "—" : ltr(fmtBytes(d.size_bytes)), ratio,
    d.min_target_bytes == null ? unknown("") : imgFits(d), when];
}
function imagesDeletedTable() {
  const q = (IMG.delFilter || "").trim().toLowerCase();
  const rows = (DELETED_IMAGES || []).filter((d) => !q || String(d.name || d.id).toLowerCase().includes(q));
  return UI.datagrid({ columns: ["שם", "מערכת", "גודל", "יחס דחיסה", "מתאים לדיסק", "נמחק"], opt: [1, 5], rows: rows.map(deletedRowHtml),
    empty: q ? "אין אימג'ים שנמחקו שתואמים לחיפוש" : "עוד לא נמחק אימג'. אימג' שיימחק יישאר כאן בסיכום." });
}
function imagesDeletedFilter(value) {
  IMG.delFilter = value || "";
  const box = document.getElementById("del-table");
  if (box) box.innerHTML = imagesDeletedTable();
}
function imagesDeletedCard() {
  if (DELETED_IMAGES == null) return UI.note("warn", "רשימת האימג'ים שנמחקו לא נקראה. זה אינו אומר שלא נמחק אימג'. רעננו את הדף.");
  const note = UI.note("info", "הקבצים של האימג'ים האלה נמחקו מהדיסק. נשאר רק סיכום, כדי שתדעו מה היה: גודל, יחס דחיסה והדיסק הקטן ביותר שהאימג' נכנס בו. הסיכום נשמר תמיד.");
  const bar = `<div class="dg-bar"><span class="sp"></span><input type="search" value="${esc(IMG.delFilter || "")}" placeholder="חיפוש אימג' שנמחק" aria-label="חיפוש אימג' שנמחק" oninput="imagesDeletedFilter(this.value)" style="width:180px"></div>`;
  return note + UI.card({ title: "אימג'ים שנמחקו", flush: true, body: bar + `<div id="del-table">${imagesDeletedTable()}</div>` });
}


/* לשונית "אחסון": storage מ-/overview + אימות (scrub) של הספרייה. */
function imagesStorageCard() {
  const st = OVERVIEW && OVERVIEW.storage;
  const read = !!(OVERVIEW && st);
  const total = read ? st.total_bytes : null, free = read ? st.free_bytes : null;
  const used = total != null && free != null ? total - free : null;
  const pct = total ? Math.round(100 * used / total) : null;
  const all = IMAGES || [];
  const lib = all.reduce((s, r) => s + (Number(r.total_compressed_bytes) || 0), 0);
  const kpis = `<div class="c12 kpis">`
    + UI.kpi({ cls: read ? (pct != null && pct >= 90 ? "warn" : "ok") : "", label: "פנוי בדיסק האימג'ים", value: read ? fmtBytes(free) : "—", sub: read ? `${ltr(fmtBytes(used))} בשימוש מתוך ${ltr(fmtBytes(total))}` : (OVERVIEW ? "אין נתון אחסון" : "לא נקרא"), bar: pct, barPct: true })
    + UI.kpi({ cls: "info", label: "הספרייה", value: fmtBytes(lib), sub: `${all.length} ${all.length === 1 ? "אימג'" : "אימג'ים"} · ${(FOLDERS || []).length} תיקיות` })
    + `</div>`;
  const results = Object.entries(IMG.scrub);
  const rows = results.map(([id, s]) => {
    const img = findImage(id);
    const bad = (s.files || []).filter((f) => f.state !== "ok");
    const shown = s.state === "intact" ? ["ok", "sha256 תקין"] : s.state === "unavailable" ? ["warn", SCRUB_UNAVAILABLE] : ["err", "sha256 לא תואם"];
    return [UI.name(img ? img.name : id, id), UI.status(...shown),
      esc(`${(s.files || []).length} קבצים`), bad.length ? esc(bad.map((f) => `${f.file}: ${f.state}${f.error ? " — " + f.error : ""}`).join(" · ")) : ""];
  });
  const scrub = isAdmin()
    ? UI.card({ title: "אימות הספרייה", small: "sha256 של כל קובץ מחיצה מול המניפסט", acts: `<button class="btn sm" onclick="scrubLibrary()">אמת את כל הספרייה</button>`, flush: true,
      body: UI.datagrid({ columns: ["אימג'", "תוצאה", "קבצים", "פרטים"], rows, empty: "לא הורץ אימות בישיבה הזו. התוצאה השמורה האחרונה לכל אימג' — בעמודת \"אימות\" בטבלת הקבצים." }) })
    : "";
  return kpis + scrub;
}

function images(tab = 0) {
  const tabs = imagesTabs(), admin = isAdmin(), all = IMAGES || [];
  const st = OVERVIEW && OVERVIEW.storage;
  const sub = [`${all.length} ${all.length === 1 ? "אימג'" : "אימג'ים"}`, `${(FOLDERS || []).length} תיקיות`]
    .concat(st ? [`${ltr(fmtBytes(st.total_bytes - st.free_bytes))} בשימוש`, `${ltr(fmtBytes(st.free_bytes))} פנוי`] : []).join(" · ");
  const isoTab = tab === 4 && tabs.length > 4;   // ‏#404: בלשונית ISO הכפתורים של ה-ISO (iso.js)
  const actions = isoTab ? isoActions() : (admin
    ? `<button class="btn${imagesEmptyOffersCapture(tab) ? "" : " primary"}" onclick="openCapture().catch(e => toast(e.message))">+ קליטה ממחשב בנייה</button><button class="btn" onclick="openImageIngest()">העלה קובץ tar</button><button class="btn" onclick="addFolderSheet()">+ תיקייה</button>`
    : "") + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "מלאי" }, { label: "אימג'ים" }],
    icon: "t-images", name: "ספריית אימג'ים", sub, actions, tab,
    tabs: IMAGES ? [[tabs[0], all.length], [tabs[1], capturesOnly(CAPTURE_TASKS).filter(captureInFlight).length], DELETED_IMAGES ? [tabs[2], DELETED_IMAGES.length] : tabs[2], tabs[3]].concat(tabs.length > 4 ? [isoTabEntry()] : []) : tabs });
  let body;
  if (!IMAGES) body = `<div class="c12">${pagePlaceholder()}</div>`;
  else if (tab === 1) body = imagesCapturesCard();
  else if (tab === 2) body = imagesDeletedCard();
  else if (tab === 3) body = imagesStorageCard();
  else if (isoTab) body = isoTabCard();
  else body = imagesFilesCard();
  return `<div class="page aligned">${header}<div class="body">${body}</div></div>`;
}

/* --- בחירה מרובה --- */
function toggleImgSel(id, on) {
  id = decodeURIComponent(id);
  if (on) IMG.sel.add(id); else IMG.sel.delete(id);
  imagesFilter(IMG.filter);
}
function toggleImgSelAll(on) {
  for (const r of imagesVisible()) { if (on) IMG.sel.add(r.id); else IMG.sel.delete(r.id); }
  imagesFilter(IMG.filter);
}
function imgSelClear() { IMG.sel.clear(); imagesFilter(IMG.filter); }
function bulkMove() {
  if (!isAdmin() || !IMG.sel.size) return;
  const ids = [...IMG.sel];
  sheet({
    title: "העברה לתיקייה", sub: ids.length === 1 ? "" : `${ids.length} אימג'ים נבחרו.`,
    fields: [{ id: "folder", label: "תיקייה", type: "select", value: IMAGES_FOLDER || "",
      options: [{ value: "", label: "ללא תיקייה" }].concat((FOLDERS || []).map((f) => ({ value: f.name, label: f.name }))) }],
    submitLabel: "העבר",
    onSubmit: async (v) => { await moveImages(ids, v.folder); },
  });
}
function bulkDownload() {
  if (secondaryReadOnly()) { toast(SECONDARY_READ_ONLY); return; }   // ‏#1179: הקובץ היה של הראשי
  for (const id of IMG.sel) {
    const a = document.createElement("a");
    a.href = "/api/console/images/" + encodeId(id) + "/download";
    a.download = id + ".tar";
    document.body.appendChild(a); a.click(); a.remove();
  }
}
/* מחיקה מרובה: חלון אישור אחד עם הרשימה (#1270); confirm_name נשלח מהשם הידוע — השרת מאמת כל שם בנפרד. */
function bulkDelete() {
  if (!isAdmin() || !IMG.sel.size) return;
  const imgs = [...IMG.sel].map((id) => findImage(id)).filter(Boolean);
  if (imgs.length === 1) { deleteImage(encodeId(imgs[0].id)); return; }
  sheet({
    title: `למחוק ${imgs.length} אימג'ים?`, danger: true, submitLabel: `מחק ${imgs.length} אימג'ים`,
    sub: imgs.map((m) => m.name).join(" · "),
    note: impactList([["b", "האימג'ים וכל קבציהם יימחקו מהספרייה"], ["b", "הפעולה אינה הפיכה"], ["ok", "יישמר סיכום של כל אחד בלשונית 'נמחקו'"]]),
    onSubmit: async () => {
      for (const m of imgs) await post("/images/" + encodeId(m.id) + "/delete", { confirm_name: m.name });
      IMG.sel.clear(); closeDrawer(); toast(`${imgs.length} אימג'ים נמחקו`); await loadImages();
    },
  });
}

/* --- גרירה: אימג' → תיקייה = העברה; תיקייה → תיקייה = סדר; אימג' → אימג' = סדר בתיקייה --- */
function imgDragStart(ev, id) {
  id = decodeURIComponent(id);
  const ids = IMG.sel.has(id) ? [...IMG.sel] : [id];
  ev.dataTransfer.setData("application/x-imagesrv-images", JSON.stringify(ids));
  ev.dataTransfer.effectAllowed = "move";
}
function folderDragStart(ev, name) {
  ev.dataTransfer.setData("application/x-imagesrv-folder", decodeURIComponent(name));
  ev.dataTransfer.effectAllowed = "move";
}
function imgDragOver(ev) {
  if (!isAdmin()) return;
  ev.preventDefault();
  ev.currentTarget.classList.add("over");
}
async function imgDrop(ev, folder) {
  ev.preventDefault(); ev.currentTarget.classList.remove("over");
  folder = folder == null ? null : decodeURIComponent(folder);
  const ids = ev.dataTransfer.getData("application/x-imagesrv-images");
  if (ids) { await moveImages(JSON.parse(ids), folder); return; }
  const name = ev.dataTransfer.getData("application/x-imagesrv-folder");
  if (name && folder && name !== folder) await reorderFolderBefore(name, folder);
}
async function imgDropOnRow(ev, targetId) {
  ev.preventDefault(); ev.currentTarget.classList.remove("over");
  const ids = ev.dataTransfer.getData("application/x-imagesrv-images");
  if (!ids) return;
  const [id] = JSON.parse(ids);
  await reorderImageBefore(id, decodeURIComponent(targetId));
}
async function moveImages(ids, folder) {
  try {
    for (const id of ids) await put("/images/" + encodeId(id), { folder: folder || "" });
    IMG.sel.clear();
    toast(ids.length === 1 ? "הועבר." : `${ids.length} אימג'ים הועברו.`);
    await loadImages();
  } catch (e) { toast(e.message); }
}
async function reorderFolderBefore(name, before) {
  const names = (FOLDERS || []).map((f) => f.name).filter((n) => n !== name);
  const i = names.indexOf(before);
  names.splice(i < 0 ? names.length : i, 0, name);
  try { await post("/folders/order", { names }); await loadImages(); } catch (e) { toast(e.message); }
}
async function reorderImageBefore(id, beforeId) {
  const img = findImage(id), target = findImage(beforeId);
  if (!img || !target || img === target || (img.folder || "") !== (target.folder || "")) return;
  const list = (IMAGES || []).filter((m) => (m.folder || "") === (img.folder || "") && m !== img);
  list.splice(list.indexOf(target), 0, img);
  try {
    for (let n = 0; n < list.length; n++) await put("/images/" + encodeId(list[n].id), { sort: n + 1 });
    await loadImages();
  } catch (e) { toast(e.message); }
}
