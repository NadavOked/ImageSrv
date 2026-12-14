"use strict";

function settingDd(r) {
  if (r.key === "learning_enabled" && typeof learningRowHtml === "function") return learningRowHtml(r);   // #2028
  if (r.type === "switch") return settingSwitchHtml(r) + settingSuggestionHtml(r);   // #3675 (חלק 3)
  if (r.type === "idleswitch")
    return `<label class="msw solo" id="srow-idle"><input type="checkbox" role="switch" aria-label="${esc(r.label)}"${idleSecondsNow() > 0 ? " checked" : ""} onchange="idleSwitch(this)"><span class="track"></span></label>`;
  if (r.type === "idleminutes") return `<span class="sv">${esc(idleMinutesText(idleSecondsNow()))}</span> ${ghostBtn("שנה…", "idleMinutesSheet()")}`;
  if (r.type === "agenttime") return agentTimeRowHtml(r);   // #2056/#2059
  if (r.type === "usbdefaults") return usbDefaultsRowHtml();   // #4985
  if (r.type === "lockedrule") return `<span class="lock">${uiIcon("lock")}כלל קבוע, לא הגדרה</span>`;
  if (r.type === "brainmode") return `<span class="sv">${esc(brainModeLabel(settingCurrent(r.key)))}</span> ${ghostBtn("שנה…", "brainModeSheet()")}`;   // #3064
  if (r.type === "tls") return tlsRowHtml();
  if (r.type === "timezone") return timezoneRow(r)[1];   // #1447
  if (r.type === "ntpsource") return ntpSourceHtml();
  if (r.type === "ntpstatus") return ntpStatusHtml();
  if (r.type === "ups") return upsRowHtml();   // #1973
  if (r.type === "grubpw") return grubPasswordRowHtml();   // #2450
  if (r.type === "name") {
    const v = settingCurrent(r.key);
    const btn = SERVER_CTX ? `<button class="btn sm flat" type="button" disabled title="שם של שרת משנה משנים מהקונסולה שלו — השינוי מפעיל אותו מחדש">שנה שם…</button>` : ghostBtn("שנה שם…", "hostnameSheet()");
    return `${v ? `<span class="sv mono" dir="ltr">${esc(v)}</span>` : `<span class="muted">לא נקרא</span>`} ${btn}`;
  }
  if (r.type === "version") {
    if (updateError) return settingUnreadHtml(updateError);
    const u = HEALTH_UPDATE;
    return u && u.current ? `<span class="sv mono" dir="ltr">${esc(u.current)}</span>` : `<span class="muted">לא ידועה (אין תגית git על העץ)</span>`;
  }
  if (r.type === "lastcheck") return `<span class="sv">${updateLastCheckHtml(HEALTH_UPDATE)}</span> ${ghostBtn("בדוק עכשיו", "healthUpdateCheck()")}`;
  if (r.type === "reboot") return `<span class="sv">${esc(autoRebootText())}</span> ${ghostBtn("שנה…", "autoRebootSheet()")}`;
  if (r.type === "backup") return ghostBtn("הורד…", "confirmSettingsBackup()");
  if (r.type === "backuptarget") return backupTargetRowHtml();   // #1956
  if (r.type === "backuppolicy") return backupPolicyRowHtml();   // #1956
  if (r.type === "backupswitch") return backupSwitchHtml(r);   // #2865
  const v = settingCurrent(r.key), learned = typeof learningChip === "function" ? learningChip(r.key) : "";   // #2028
  return `<span class="sv">${r.type === "number" ? settingNumberText(r, v) : (v ? esc(v) : `<span class="muted">לא נקבע</span>`)}${learned}</span> ${ghostBtn("שנה…", `settingsValueSheet('${r.key}')`)}${settingSuggestionHtml(r)}`;
}
/* ‏#3675 (חלק 3, מוקאפ m3675, נדב 20/11): המוח מציע ערך להגדרה שהמשתמש מחליט -- צ'יפ "המוח מציע <ערך>" וכפתור "אמץ" בשורה.
   ההצעה היא של השרת (‏`brain_suggestions` ב-GET /settings): הקונסולה אינה מחשבת ואינה ממציאה הצעה. "אמץ" הוא הכתיבה הרגילה של
   הערך המוצע (POST /settings), והשרת הוא שרושם שהיא אימצה את ההצעה וסוגר אותה. אין אימוץ אוטומטי, ורק מנהל רואה את הכפתור. */
function settingSuggestion(key) {
  const s = SETTINGS && SETTINGS.brain_suggestions && SETTINGS.brain_suggestions[key];
  return s && typeof s.value === "string" && s.value !== "" ? s : null;
}
function settingSuggestionHtml(r) {
  const s = settingSuggestion(r.key);
  if (!s || !isAdmin()) return "";
  const shown = r.type === "number" ? settingNumberText(r, s.value) : `<bdi>${r.type === "switch" ? (s.value === "true" ? "דלוק" : "כבוי") : esc(s.value)}</bdi>`;
  const why = s.why ? ` title="${esc(s.why)}"` : "";
  return ` <span class="set-sug"${why}><span class="n-chip act">המוח מציע ${shown}</span> <button class="btn sm primary" type="button" onclick="settingsAdopt('${r.key}')">אמץ</button></span>`;
}
async function settingsAdopt(key) {
  const r = settingRow(key), s = settingSuggestion(key);
  if (!r || !s || !isAdmin()) return;
  try {
    await post("/settings", { [key]: s.value });
    toast(`${r.label}: ההצעה אומצה — נשמר ונרשם ביומן`);
    await loadSettingsData();
  } catch (e) { toast(e.message); }
}
/* ‏#3675 (חלק 6, מוקאפ m3675 חלון 3): "היסטוריית החלטות" של הגדרה שהמשתמש מחליט -- מגירה עם מתי / שינוי / מי החליט, מהערוץ האחיד
   (`GET /brain/decisions?kind=settings&key=`). כפתור לכל שורה של ההגדרות שהמוח רושם (המוקאפ מראה מגירה אחת של הגדרה אחת, והכרטיס מחזיק
   כמה). המגירה רק קוראת: היא אינה כותבת הגדרה. */
const SETTING_HISTORY_KEYS = ["hdd_support", "tail_shrink_enabled", "min_free_gb", "lost_wait_seconds", "gui_idle_poweroff_seconds",
  "gui_end_poweroff_seconds", "drawer_disk_wait_seconds", "drawer_net_wait_seconds", "intersite_rate_cap_mbps"];
function settingHistoryBtn(r) {
  return isAdmin() && SETTING_HISTORY_KEYS.includes(r.key) ? " " + ghostBtn("היסטוריה", `settingHistorySheet('${r.key}')`) : "";
}
function settingHistoryRows(rows) {
  const ev = (row) => Object.fromEntries((row.evidence || []).filter((e) => typeof e === "string" && e.includes("=")).map((e) => [e.slice(0, e.indexOf("=")), e.slice(e.indexOf("=") + 1)]));
  return (rows || []).filter((d) => d.action === "SETTING_CHANGE").map((d) => {
    const e = ev(d);
    const who = e.adopts ? `<span class="n-chip act">אומצה הצעת המוח</span>` : `<span class="n-chip">משתמש</span>`;
    const old = e.old === "default" ? `<span class="muted">ברירת מחדל</span>` : `<s>${esc(e.old || "?")}</s>`;
    return [esc(fmtWhen(d.at)), `${old} ← <b><bdi>${esc(e.new || "?")}</bdi></b>`, `${who} <small>${esc(e.by || "לא נרשם")}</small>`];
  });
}
async function settingHistorySheet(key) {
  const r = settingRow(key);
  if (!r || !isAdmin()) return;
  let rows;
  try { rows = await api(`/brain/decisions?kind=settings&key=${encodeURIComponent(key)}&limit=200`); }
  catch (e) { toast("ההיסטוריה לא נקראה: " + e.message); return; }
  const body = UI.datagrid({ columns: ["מתי", "שינוי", "מי החליט"], rows: settingHistoryRows(rows), empty: "ההגדרה לא שונתה מאז ההתקנה" });
  sheet({ title: `החלטות: ${r.label}`, sub: "הגדרה", submitLabel: "סגור", cancelLabel: "סגור", size: "mid",
    note: `<div class="sheet-note">ההיסטוריה הזו היא אותה היסטוריה של <b>שאלות המוח</b>, מסוננת לפי "הגדרה". המוח קורא אותה כקלט, ואינו כותב אליה ערך בלי אדם.</div>`,
    fields: [{ type: "html", html: body }], onSubmit: async () => {} });
}
function settingRowVisible(r) {
  if (r.key === "class_deploy_enabled") return classroomsOn();
  if (r.key === "learning_enabled") return !SERVER_CTX;   // #2028: כל שרת לומד לבד, מהקונסולה שלו
  if (r.type === "idleminutes") return idleSecondsNow() > 0;   // "אחרי N דקות" — רק כשהניתוק פעיל
  // ‏"בדיקה אחרונה" רק כשהמתג דלוק — בלעדיו השרת אינו בודק (404).
  if (r.type === "lastcheck") return !!(HEALTH_UPDATE && HEALTH_UPDATE.enabled);
  return true;
}
function settingsGroupHtml(g) {
  const rows = SETTING_ROWS.filter((r) => r.card === g.card && settingRowVisible(r))
    .map((r) => [r.label, settingDd(r) + settingHistoryBtn(r), r.more ? ` title="${esc(r.more)}"` : "", r.sub]);
  const extra = g.card === "update" ? updateActionsHtml() : g.card === "modelshare" && typeof modelShareHtml === "function" ? modelShareHtml() : "";
  const acts = g.card === "update" && updateUpToDate() ? UI.pill("ok", "✓ מעודכן") : "";
  return `<section class="set-grp">${UI.card({ title: g.title, small: g.small || "", acts, body: settingsKv(rows) + extra })}${g.foot ? `<p class="set-foot">${esc(g.foot)}</p>` : ""}</section>`;
}
/* מתג נשמר מיד. כיבוי של מתג confirmOff — קודם חלון אישור (כפתור אדום); עד האישור המתג חוזר למצבו. */
function settingsSwitch(key, input) {
  const r = settingRow(key), want = !!(input && input.checked);
  if (!r || !isAdmin()) return;
  const save = async () => {
    await post("/settings", { [key]: want ? "true" : "false" });
    toast(`${r.label}: ${want ? "דלוק" : "כבוי"} — נשמר ונרשם ביומן`);
    await loadSettingsData();
    if (key === "learning_enabled" && want && typeof openLearning === "function") openLearning();   // #2028
  };
  if (r.confirmOff && !want) {
    input.checked = true;
    confirmSheet(`להשבית: ${r.label}?`, r.more || "", "השבת", save, [["w", "השינוי חל מיד ונרשם ביומן"]], true);   // #4454: מתג confirmOff = כיבויו מסוכן (שומר אבטחה / IGMP), נשאר אדום
    return;
  }
  input.disabled = true;
  save().catch((e) => { input.checked = !want; input.disabled = false; toast(e.message); });
}
/* ‏#2056/#2059 (מוקאפ 05): זמן המתנה/כיבוי. הערך נשמר בשניות; ‏unit "min" = הממשק בדקות שלמות.
   מתחתיו "הוחל ב-N מתוך M" -- רק מה שהסוכן החזיר ב-hello (‏agent_timing_applied). שרת שלא שלח את השדה
   = בלי שורה (לא "הוחל"); אין מכונות מחוברות = "אין מכונות מחוברות". */
function agentTimeAppliedHtml(r) {
  const a = SETTINGS && SETTINGS.agent_timing_applied && SETTINGS.agent_timing_applied[r.key];
  if (!a || !Number.isInteger(a.applied) || !Number.isInteger(a.connected)) return "";
  if (a.connected === 0) return `<small class="applied muted">אין מכונות מחוברות</small>`;
  const ok = a.applied === a.connected;
  const noun = r.noun === "משכפלים" ? "משכפלים מחוברים" : "מכונות מחוברות";
  return `<small class="applied ${ok ? "ok" : "warn"}">הוחל ב-${a.applied} מתוך ${a.connected} ${noun}${ok ? "" : " · השאר עובדים עם הערך הקודם"}</small>`;
}
function agentTimeRowHtml(r) {
  const v = settingCurrent(r.key), text = v === "" ? `<span class="muted">לא נקבע</span>` : `<bdi>${esc(r.prefix ? `${r.prefix} ${settingSecondsText(v)}` : settingSecondsText(v))}</bdi>`;
  return `<span class="sv">${text}${agentTimeAppliedHtml(r)}</span> ${ghostBtn("שנה…", `agentTimeSheet('${r.key}')`)}`;
}
function agentTimeSheet(key) {
  const r = settingRow(key);
  if (!r || !isAdmin()) return;
  const div = r.unit === "min" ? 60 : 1, lo = r.min / div, hi = r.max / div, dflt = r.def / div;
  const cur = Number(settingCurrent(key));
  sheet({ title: r.label, sub: r.sheetSub,
    note: r.sheetNote ? UI.note("info", esc(r.sheetNote)) : "",
    fields: [{ id: "v", label: r.fieldLabel, value: String(Number.isFinite(cur) && cur > 0 ? Math.ceil(cur / div) : dflt), dir: "ltr", help: `בין ${lo} ל-${hi}. ברירת המחדל: ${dflt}.` }],
    onSubmit: async (v) => {
      const value = String(v.v == null ? "" : v.v).trim(), n = Number(value);
      if (value === "" || !Number.isInteger(n) || n < lo || n > hi) throw new Error(`${r.label}: מספר שלם, ${lo}–${hi} ${r.fieldLabel}`);
      await post("/settings", { [key]: String(n * div) });
      toast("נשמר — נרשם ביומן");
      await loadSettingsData();
    } });
}
/* ‏#4985 (m3676 סצנה 3): "ברירות הדיסק-און-קי" -- ארבעה ערכים בחלון אחד. הערכים והגבולות הם של השרת (‏usbstick/defaults.py,
   אותם גבולות שהמקל אוכף): הקונסולה לא בודקת גבולות בעצמה, ערך לא תקין מוצג כפי שהשרת ענה (400). ערך שלא הגיע = "לא נקרא",
   לא ברירת מחדל שהקונסולה ממציאה. ‏crc_warn שבמוקאפ לא נבנה: אין לו שדה במקל. */
const USB_READBACK = [{ value: "sample", label: "במדגם" }, { value: "full", label: "מלא" }];
function usbDefaultsValues() {
  const v = (k) => (SETTINGS && SETTINGS[k] != null && SETTINGS[k] !== "" ? String(SETTINGS[k]) : "");
  return { free: v("usb_min_free_gb"), temp: v("usb_temp_warn_c"), off: v("usb_poweroff_s"), mode: v("usb_readback_mode") };
}
function usbDefaultsRowHtml() {
  const d = usbDefaultsValues();
  const read = USB_READBACK.find((o) => o.value === d.mode);
  const text = d.free && d.temp && d.off && read
    ? `<bdi>${esc(d.free)} GB פנויים · ${esc(d.temp)}°C · כיבוי ${d.off === "0" ? "ממתין לאדם" : `אחרי ${esc(d.off)} ש׳`} · אימות ${esc(read.label)}</bdi>`
    : `<span class="muted">לא נקרא</span>`;
  return `<span class="sv">${text}</span> ${ghostBtn("שנה…", "usbDefaultsSheet()")}`;
}
function usbDefaultsSheet() {
  if (!isAdmin()) return;
  const d = usbDefaultsValues();
  sheet({ title: "ברירות הדיסק-און-קי", sub: "הערכים שהדיסק-און-קי משתמש בהם כשאין שרת", submitLabel: "שמירה", hint: "נכתב לדיסק-און-קי בעדכון הבא",
    fields: [
      { id: "free", label: "מקום פנוי מינימלי בדיסק היעד (GB)", value: d.free, dir: "ltr", help: "כמו ״מקום פנוי מינימלי אחרי שחזור״ בשרת." },
      { id: "temp", label: "אזהרת טמפרטורה (°C)", value: d.temp, dir: "ltr" },
      { id: "off", label: "כיבוי אחרי שיכפול מקומי מוצלח (שניות)", value: d.off, dir: "ltr", help: "0 = ממתין לאדם." },
      { id: "mode", type: "segment", label: "אימות אחרי הכתיבה", value: d.mode || "sample", options: USB_READBACK }],
    onSubmit: async (v) => {
      await post("/settings", { usb_min_free_gb: String(v.free).trim(), usb_temp_warn_c: String(v.temp).trim(),
        usb_poweroff_s: String(v.off).trim(), usb_readback_mode: v.mode });
      toast("נשמר — נרשם ביומן");
      await loadSettingsData();
    } });
}
/* #3064 (שלב 2): מתג הווטו של המוח -- שלושה מצבים. ערך חסר או לא מוכר = צל (כמו בשרת). שינוי ל"פעיל" עובר חלון
   אישור בלי הקלדת מילה (נדב: אין הקלדת מילה לאישור), ונרשם ביומן. */
const BRAIN_MODES = [
  { value: "off", label: "כבוי", hint: "המוח לא נבדק ולא רושם. כמו לפני שהמוח נוסף" },
  { value: "shadow", label: "צל (רושם בלבד)", hint: "ברירת המחדל. המוח מחליט ורושם ביומן \"הווטו היה חוסם\", ושום דבר לא נחסם" },
  { value: "enforce", label: "פעיל (חוסם)", hint: "משכפל שעדיין חי לא ייכשל בשמו ויומן הכתיבה שלו לא יימחק, עד התקרה" }];
function brainModeLabel(v) {
  const m = BRAIN_MODES.find((o) => o.value === v) || BRAIN_MODES[1];
  return m.label;
}
async function brainModeSave(mode) {
  await post("/settings", { brain_veto_mode: mode });
  toast(`המוח: ${brainModeLabel(mode)} — נשמר ונרשם ביומן`);
  await loadSettingsData();
}
function brainModeSheet() {
  if (!isAdmin()) return;
  const cur = BRAIN_MODES.some((o) => o.value === settingCurrent("brain_veto_mode")) ? settingCurrent("brain_veto_mode") : "shadow";
  sheet({ title: "המוח של השרת", sub: "מה המוח עושה לפני שהשרת מכשיל גל או מוחק יומן כתיבה של משכפל שאבד",
    fields: [{ id: "mode", label: "מצב", type: "radio", value: cur, options: BRAIN_MODES }],
    onSubmit: async (v) => {
      if (v.mode === cur) return undefined;
      if (v.mode !== "enforce") { await brainModeSave(v.mode); return undefined; }
      return () => confirmSheet("להפעיל את הווטו?", "המוח יחסום פעולה הרסנית של השרת כל עוד יש ראיה שהמשכפל חי.", "הפעל",
        async () => { await brainModeSave("enforce"); }, [["w", "כל החזקה נגמרת בתקרה שבהגדרות, והשינוי נרשם ביומן"]], false);
    } });
}
/* ערך (שם / שניות) — חלון קטן שנשמר מיד, לא שדה פתוח בדף. */
function settingsValueSheet(key) {
  const r = settingRow(key);
  if (!r || !isAdmin()) return;
  sheet({ title: r.label, sub: r.more || "",
    fields: [{ id: "v", label: r.unit ? `${r.label} (${r.unit}, ${r.min}–${r.max})` : `${r.label} (בשניות, ${r.min} לפחות)`, value: settingCurrent(key) }],
    onSubmit: async (v) => {
      const value = String(v.v == null ? "" : v.v).trim();
      const n = Number(value);
      if (value === "" || !Number.isInteger(n) || n < r.min || (r.max != null && n > r.max)) throw new Error(r.rangeText || `${r.label}: מספר שלם, ${r.max != null ? `${r.min}–${r.max}` : `${r.min} לפחות`}`);   // #1802: rangeText = נוסח שנדב אישר
      await post("/settings", { [key]: String(n) });
      toast("נשמר — נרשם ביומן");
      await loadSettingsData();
    } });
}
/* ‏#1956: יעד גיבוי המסד — כונן השרת או תיקייה מעוגנת. השורה: מה נבחר, ובכתום כשזה כונן המסד, כשלא נבדק אם התיקייה
   על כונן אחר, או כשנשאר יעד SMB/NFS ישן. "לא הגיע מהשרת" ≠ "כונן השרת" (עיקרון 5). */
function backupTargetRowHtml() {
  const t = SETTINGS && SETTINGS.backup_target;
  if (!t || !t.type) return settingUnreadHtml("יעד הגיבוי לא הגיע מהשרת");
  const legacy = t.legacy ? ` ${UI.pill("warn", `יעד ${t.legacy.label} הוסר — הגיבויים הישנים נשארו ב-${t.legacy.display}`)}` : "";
  const warn = t.same_disk === true ? ` ${UI.pill("warn", "אותו כונן, לא מגן מתקלת כונן")}`
    : t.same_disk == null ? ` ${UI.pill("warn", "לא נבדק אם על כונן אחר")}` : "";
  const place = t.type === "default" ? esc(t.label) : `${esc(t.label)} · <bdi dir="ltr">${esc(t.display || t.dest)}</bdi>`;
  return `<span class="sv">${place}</span>${warn}${legacy} ${ghostBtn("שנה…", "backupTargetSheet()")}`;
}
/* גוף הבקשה: הנתיב רק בתיקייה. */
function backupTargetBody(kind, v) {
  return { type: kind, params: kind === "local" ? { path: String(v.path == null ? "" : v.path).trim() } : {} };
}
async function backupTargetSave(kind, v) {
  const r = await post("/backup-target", backupTargetBody(kind, v));
  const warn = r.warnings && r.warnings.length ? r.warnings.join(" · ") + " — " : "";
  toast(warn + "קובץ הבדיקה נכתב ונקרא בחזרה — נשמר ונרשם ביומן");
  await loadSettingsData();
}
function backupTargetSheet() {
  if (!isAdmin()) return;
  const t = (SETTINGS && SETTINGS.backup_target) || { type: "default" };
  const options = [
    { value: "default", label: "כונן השרת", hint: "ברירת המחדל. אותו כונן, לא מגן מתקלת כונן" },
    { value: "local", label: "תיקייה מעוגנת", hint: "כונן נוסף או USB מעוגן. על כונן המסד — אותה אזהרה" }];
  sheet({ title: "יעד גיבוי המסד", sub: "אחסון הרשת (SMB, iSCSI) משמש רק לאימג'ים. בשמירה השרת כותב קובץ בדיקה ליעד וקורא אותו בחזרה",
    fields: [{ id: "kind", label: "לאן לגבות", type: "radio", value: t.type, options }],
    submitLabel: "המשך",
    onSubmit: async (v) => {
      if (v.kind === "default") { await backupTargetSave("default", {}); return undefined; }
      return () => backupTargetFolderSheet(t);
    } });
}
function backupTargetFolderSheet(t) {
  sheet({ title: "יעד גיבוי המסד — תיקייה מעוגנת", sub: "השרת יכתוב אליה קובץ בדיקה ויקרא אותו בחזרה. תיקייה שלא עוברת — לא נשמרת",
    fields: [{ id: "path", label: "נתיב התיקייה", value: t.dest || "", placeholder: "/mnt/backup", dir: "ltr", help: "תיקייה קיימת על כונן מעוגן; לא שורש מערכת הקבצים" }],
    submitLabel: "בדוק ושמור", onSubmit: async (v) => { await backupTargetSave("local", v); } });
}
/* ‏#1956: השעה והמקום השמור. התקרה (20% מהכונן) נקבעת בשרת לפי כונן היעד; "לא נקראה" נאמר, לא מוסתר.
   ‏#2865: כשהגיבוי כבוי השורה אפורה — הערכים נשמרים להדלקה. */
function backupPolicyRowHtml() {
  const p = SETTINGS && SETTINGS.backup_policy;
  if (!p || !p.time) return settingUnreadHtml("מדיניות הגיבוי לא הגיעה מהשרת");
  return `<span class="sv${p.enabled === false ? " muted" : ""}">יומי ב-<bdi dir="ltr">${esc(p.time)}</bdi> ובכל שינוי אימג' · ${esc(p.reserve_gb)} GB שמורים</span> ${ghostBtn("שנה…", "backupPolicySheet()")}`;
}
/* ‏#2865: המתג "גיבוי אוטומטי". ‏enabled חסר בתשובה = שרת שלא מכיר את המתג — "לא נקרא", לא "דלוק". */
function backupSwitchHtml(r) {
  const p = SETTINGS && SETTINGS.backup_policy;
  if (!p || typeof p.enabled !== "boolean") return settingUnreadHtml("מצב הגיבוי לא הגיע מהשרת");
  return `<label class="msw" id="srow-${r.key}"><input type="checkbox" role="switch" aria-label="${esc(r.label)}"${p.enabled ? " checked" : ""}${isAdmin() ? "" : " disabled"} onchange="backupSwitch(this)"><span class="track"></span><span class="sv">${p.enabled ? "דלוק" : "כבוי"}</span></label>`;
}
async function backupSwitch(input) {
  const want = !!(input && input.checked);
  if (!isAdmin()) return;
  try {
    await post("/backup-policy", { enabled: want });
    toast(`גיבוי אוטומטי: ${want ? "דלוק" : "כבוי"} — נשמר ונרשם ביומן`);
  } catch (e) { toast("השמירה נכשלה: " + e.message); }
  await loadSettingsData();
  loadHealth();   // the home bar reads /health
}
/* ‏#2865: הפס הכתום "הגיבוי כבוי" — בדף הבית (מ-/health, שורת backup במצב off) ובהגדרות (מ-/settings).
   מנהל בלבד: רק הוא יכול להדליק. */
function backupOffBarHtml(off) {
  if (!off || !isAdmin()) return "";
  return `<div class="c12"><div class="bar-warn" role="status"><b>הגיבוי כבוי</b><span>תקלת כונן תמחק את רשימת המחשבים וההגדרות.</span>`
    + `<button class="btn sm" type="button" onclick="backupTurnOnInSettings()">הדלק בהגדרות</button></div></div>`;
}
function backupOffFromHealth() { return Array.isArray(HEALTH) && HEALTH.some((c) => c.id === "backup" && c.state === "off"); }
function backupOffFromSettings() { return !!(SETTINGS && SETTINGS.backup_policy && SETTINGS.backup_policy.enabled === false); }
async function backupTurnOnInSettings() {
  if (current !== "settings") { currentTab = 0; await selectPageById("settings"); }
  const row = document.getElementById("srow-backup_enabled");
  if (row) { row.scrollIntoView({ block: "center" }); const i = row.querySelector("input"); if (i) i.focus(); }
}
function backupPolicyHelp(p) {
  const cap = p.cap_gb == null ? "גודל הכונן לא נקרא" : `עד ${ltrPlain(p.cap_gb + " GB")}`;
  return `מינימום ${ltrPlain(p.min_gb + " GB")}. לא יותר מ-${p.cap_percent}% מהכונן (${cap}), כדי שיישאר מקום לאימג'ים`;
}
function backupPolicySheet() {
  if (!isAdmin() || !SETTINGS || !SETTINGS.backup_policy) return;
  const p = SETTINGS.backup_policy;
  sheet({ title: "מדיניות גיבוי המסד", sub: "פעם ביום בשעה שנבחרה, ובנוסף מיד בכל העלאה ובכל מחיקה של אימג'",
    fields: [{ id: "time", label: "שעת הגיבוי היומי", type: "time", value: p.time, help: "אם רץ סבב באותה שעה, הגיבוי מחכה לסיומו" },
      { id: "reserve_gb", label: "מקום שמור (GB)", value: String(p.reserve_gb), dir: "ltr", help: backupPolicyHelp(p) }],
    onSubmit: async (v) => {
      await post("/backup-policy", { time: v.time, reserve_gb: String(v.reserve_gb == null ? "" : v.reserve_gb).trim() });
      toast("נשמר — נרשם ביומן");
      await loadSettingsData();
    } });
}
/* ‏#1447: אזור הזמן — "לא נקרא" ≠ ערך (עיקרון 5); מערכת שמדווחת אזור אחר מההגדרה (שרת שהותקן ב-UTC
   ועוד לא עלה מחדש, או timedatectl שנכשל) — נאמר בשורה, לא מוסתר. */
let TZ_STATUS = null, tzError = "";
function timezoneRow(r) {
  const attrs = r.more ? ` title="${esc(r.more)}"` : "";
  if (!TZ_STATUS) return [r.label, settingUnreadHtml(tzError || "לא נטען"), attrs];
  const sys = TZ_STATUS.system;
  const differs = sys === TZ_STATUS.zone ? "" : ` <span class="muted">· מסך השרת: ${sys ? ltr(sys) : "לא נקרא"}</span>`;
  return [r.label, `${ltr(TZ_STATUS.zone)}${differs} ${ghostBtn(r.action, "timezoneSheet()")}`, attrs];
}
function timezoneSheet() {
  if (!isAdmin() || !TZ_STATUS) return;
  sheet({ title: "אזור זמן", sub: "מסך השרת, מסכי התחנות והפעלה מחדש אוטומטית יציגו את השעה לפי האזור הזה",
    fields: [{ id: "zone", label: "אזור זמן", type: "select", value: TZ_STATUS.zone, options: TZ_STATUS.zones.map((z) => ({ value: z, label: z })) }],
    onSubmit: async (v) => {
      await post("/timezone", { zone: v.zone });
      toast("נשמר — נרשם ביומן"); await loadSettingsData();
    } });
}
let NTP_STATUS = null, ntpError = "";
function ntpSourceHtml() {
  if (!NTP_STATUS) return settingUnreadHtml(ntpError || "לא נטען");
  const value = NTP_STATUS.ntp_servers;
  const text = NTP_STATUS.mode === "manual" ? "ידני — בלי שרת זמן"   // #2765
    : value ? `שרת זמן של הארגון: ${value}` : "אוטומטי (שרתי זמן באינטרנט)";
  return `<span class="sv">${esc(text)}</span> ${ghostBtn("שנה…", "timesyncSheet()")}`;
}
/* ‏#2765: "ידני" — המפעיל קבע את השעה, אין מול מה למדוד. מידע, לא אזהרה ולא "לא מתואם"; עיקרון 5 נשמר:
   כתוב במפורש שהשעה לא נמדדת, ומתי הוגדרה (תלות של MFA ושל תוקף תעודת TLS בשעה הזו). */
function ntpManualHtml() {
  const at = NTP_STATUS.manual_at ? fmtDate(NTP_STATUS.manual_at) + " " + fmtClock(NTP_STATUS.manual_at) : "";
  const text = at ? `שעה ידנית · הוגדרה לאחרונה ${at} · לא נמדדת מול שרת זמן` : "שעה ידנית · מועד ההגדרה לא ידוע · לא נמדדת מול שרת זמן";
  return `${UI.pill("info", text)} <span class="muted">אימות דו-שלבי ותעודת TLS נשענים על השעה הזו</span>`;
}
function ntpStatusHtml() {
  if (NTP_STATUS && NTP_STATUS.mode === "manual") return ntpManualHtml();
  if (!NTP_STATUS || !NTP_STATUS.status || NTP_STATUS.status.synchronized == null)
    return `<span class="muted">לא נבדק</span> ${ghostBtn("בדוק עכשיו", "timesyncCheckNow()")}`;
  const s = NTP_STATUS.status;
  if (!s.synchronized)
    return `${UI.pill("warn", "לא מתואם — שרת הזמן טרם סנכרן את השעון")} ${ghostBtn("בדוק עכשיו", "timesyncCheckNow()")}`;
  const when = fmtClock(s.checked_at);   // #1933: the server's clock zone, not the browser's ("—" when unread)
  const offset = s.offset_ms == null ? "—" : Number(s.offset_ms).toFixed(3);
  return `${UI.pill("ok", `● מתואם · ${s.server || "—"} · סטייה ${offset} ms · נבדק ${when}`)} ${ghostBtn("בדוק עכשיו", "timesyncCheckNow()")}`;
}
function timesyncSheet() {
  if (!isAdmin() || !NTP_STATUS) return;
  const custom = !!NTP_STATUS.ntp_servers;
  const now = zoneParts(Date.now());   // ‏#2765: the manual time starts from the server's own clock, in its zone
  sheet({ title: "מקור השעה", submitLabel: "שמור", fields: [
    { id: "mode", type: "radio", value: NTP_STATUS.mode === "manual" ? "manual" : custom ? "custom" : "auto", options: [
      { value: "auto", label: "אוטומטי (שרתי זמן באינטרנט)" },
      { value: "custom", label: "שרת זמן של הארגון" },
      { value: "manual", label: "ידני — בלי שרת זמן", hint: "לשרת בלי אינטרנט. אין מי שיתקן את השעה אחר כך" }] },
    { id: "servers", label: "כתובות (IP או שם, מופרדות ברווח)", value: NTP_STATUS.ntp_servers, dir: "ltr" },
    { id: "time", label: "תאריך ושעה (לפי אזור הזמן של השרת)", value: `${now.y}-${now.mo}-${now.d} ${now.h}:${now.mi}:${now.s}`, dir: "ltr",
      help: "משמש רק ב״ידני״. אימות דו-שלבי (±30 שניות) ותוקף תעודת TLS נשענים על השעה הזו — שעון ידני מתרחק עם הזמן." }],
    onSubmit: async (v) => {
      if (v.mode === "manual") await post("/timesync", { mode: "manual", time: v.time });
      else await post("/timesync", { ntp_servers: v.mode === "custom" ? v.servers : "" });
      toast("נשמר — נרשם ביומן"); await loadHostCfg(); renderCurrent();
    } });
}
async function timesyncCheckNow() {
  try { const status = await post("/timesync/check", {}); NTP_STATUS.status = status; if (status.ok === false) toast(status.error); renderCurrent(); }   // #3973: "could not check" is an answer, said
  catch (e) { toast(e.message); await loadHostCfg(); renderCurrent(); }
}
/* ‏#2450: סיסמת ה-GRUB — מוסתרת עד "הצג…", ואז חלון אחד שמציג אותה (כמו הסיסמה הזמנית, #1268). תשובה בלי
   סיסמה היא כשל גלוי (עיקרון 5), לא חלון ריק. בשרת משנה — מהקונסולה שלו: הנתיב אינו בערוץ בין השרתים. */
function grubPasswordRowHtml() {
  const btn = SERVER_CTX
    ? `<button class="btn sm flat" type="button" disabled title="סיסמת ה-GRUB של שרת משנה מוצגת בקונסולה שלו">הצג…</button>`
    : ghostBtn("הצג…", "grubPasswordSheet()");
  return `<span class="sv muted">מוסתרת</span> ${btn}`;
}
function grubPasswordSheet() {
  if (!isAdmin() || SERVER_CTX) return;
  sheet({ title: "להציג את סיסמת ה-GRUB?", submitLabel: "הצג",
    note: impactList([["w", "הצפייה נרשמת ביומן, עם שם המשתמש שלך"],
      ["b", "עם הסיסמה אפשר לערוך את שורת הקרנל בכל תפריט GRUB של השרת ושל התחנות, ולהעלות את ערך השחזור של השרת"]]),
    onSubmit: async () => {
      const r = await post("/grub-password", {});
      const pw = r && typeof r.password === "string" ? r.password : "";
      if (!pw) throw new Error("השרת לא החזיר סיסמה");
      return () => grubPasswordResult(r.user || "imagesrv", pw);
    } });
}
function grubPasswordResult(user, pw) {
  sheet({ title: "סיסמת GRUB", sub: `משתמש: ${user}`, submitLabel: "העתק", cancelLabel: "סגור",
    note: UI.note("info", "שמור אותה במקום בטוח מחוץ לשרת: כשהשרת לא עונה, ערך השחזור שלו מבקש אותה, והקונסולה לא זמינה כדי להציג אותה. ב-GRUB מקלידים את שם המשתמש ואת הסיסמה; המקלדת שם תמיד באנגלית.")
      + passwordFieldHtml({ id: "sf-grubpw", label: "סיסמה", value: pw, readonly: true, autocomplete: "off" }),
    onSubmit: async () => {
      const clip = navigator.clipboard;
      if (!clip || !clip.writeText) throw new Error("ההעתקה אינה זמינה בדפדפן הזה — לחץ \"הצג\" והעתק ידנית");
      try { await clip.writeText(pw); } catch (e) { throw new Error("ההעתקה נכשלה — לחץ \"הצג\" והעתק ידנית"); }
      toast("הסיסמה הועתקה");
    } });
}
/* ‏#2454: "שמרתי" — מנהל מסמן שהסיסמה הנוכחית נשמרה מחוץ לשרת. הסימון ביומן; שורת הבריאות
   חוזרת לצהוב כשנוצרת סיסמה אחרת (התקנה, שדרוג, החלפה ביד). */
function grubPasswordSavedSheet() {
  if (!isAdmin() || SERVER_CTX) return;
  sheet({ title: "סיסמת ה-GRUB נשמרה מחוץ לשרת?", submitLabel: "שמרתי",
    note: impactList([["w", "הסימון נרשם ביומן, עם שם המשתמש שלך"],
      ["b", "התזכורת בבריאות תיעלם, ותחזור אם הסיסמה תוחלף"]]),
    onSubmit: async () => {
      await post("/grub-password/saved", {});
      return async () => { toast("הסימון נרשם"); await loadHealth(); };
    } });
}
/* ‏#1973: ה-UPS — המצב השמור והקריאה האחרונה של המנטר. "לא נקרא" ≠ "על חשמל" (עיקרון 5). */
let UPS_STATUS = null, upsError = "";
const UPS_PILL = { ok: "ok", warn: "warn", bad: "err" };
function upsRowHtml() {
  if (!UPS_STATUS) return settingUnreadHtml(upsError || "לא נטען");
  const u = UPS_STATUS, btn = ghostBtn("שנה…", "upsSheet()");
  const mode = (u.modes && u.modes[u.mode]) || u.mode;
  const where = u.mode === "net" && u.target ? ` · <span class="mono" dir="ltr">${esc(u.target)}</span>` : "";
  if (u.mode === "none") return `<span class="sv">${esc(mode)}</span> ${btn}`;
  const kind = UPS_PILL[u.state];
  const state = kind ? UI.pill(kind, u.detail || "") : `<span class="muted">לא נבדק${u.detail ? ": " + esc(u.detail) : ""}</span>`;
  return `<span class="sv">${esc(mode)}${where}</span> ${state} ${btn}`;
}
function upsSheet() {
  if (!isAdmin() || !UPS_STATUS) return;
  const u = UPS_STATUS;
  sheet({ title: "UPS (אל-פסק)", sub: "בנפילת חשמל — שורה ביומן; בסוללה נמוכה — עצירה גלויה של מה שרץ, ואז כיבוי מסודר",
    submitLabel: "שמור", fields: [
      { id: "mode", type: "radio", value: u.mode, options: ["none", "usb", "net"].map((m) => ({ value: m, label: u.modes[m] })) },
      { id: "target", label: "שרת NUT (ups@כתובת, למשל ups@10.0.0.5)", value: u.mode === "net" ? u.target : "", dir: "ltr" }],
    onSubmit: async (v) => {
      const r = await post("/ups", { mode: v.mode, target: v.mode === "net" ? v.target : "" });
      const err = r.applied && r.applied.error;
      toast(err ? `נשמר — אבל ה-UPS לא נקרא: ${err}` : "נשמר — נרשם ביומן", err ? 6000 : undefined);
      await loadHostCfg(); renderCurrent();
    } });
}
function autoRebootSheet() {
  if (!isAdmin()) return;
  sheet({ title: "הפעלה מחדש אוטומטית", sub: "לפי השעה המקומית של השרת",
    fields: [
      { id: "mode", label: "תדירות", type: "select", value: settingCurrent("auto_reboot"), options: [{value:"off", label:"כבוי"}, {value:"daily", label:"כל יום"}, {value:"weekly", label:"פעם בשבוע"}] },
      { id: "time", label: "שעה", type: "time", value: settingCurrent("auto_reboot_time") },
      { id: "weekday", label: "יום (בהפעלה שבועית)", type: "select", value: settingCurrent("auto_reboot_weekday"), options: REBOOT_DAYS.map((label, i) => ({ value: String(i), label })) }],
    onSubmit: async (v) => {
      await post("/settings", { auto_reboot: v.mode, auto_reboot_time: v.time, auto_reboot_weekday: v.weekday });
      toast("נשמר — נרשם ביומן"); await loadSettingsData();
    } });
}
/* ‏לשונית "שרתי משנה" (נדב 18/10): רק בראשי/עצמאי ורק ל-admin; בשרת משנה היכולות כבויות — אין לשונית כלל. */
function settingsSecondariesAllowed() {
  return isAdmin() && !SERVER_CTX && !!(ME.capabilities && (ME.capabilities.enroll_secondary || ME.capabilities.interbranch_transfer));
}
function settings() {
  if (!SETTINGS && !settingsError) return pagePlaceholder();
  // ‏#1751: "התראות במייל" — admin בלבד, לא בהקשר שרת משנה (email_alerts.js; בלעדיו — בלי הלשונית)
  const extra = [settingsSecondariesAllowed() && "שרתי משנה", typeof emailAlertsAllowed === "function" && emailAlertsAllowed() && "התראות במייל"].filter(Boolean);
  const tabs = ["כללי", "שמות מחשב", ...extra];   // ‏#2786: "שמות מחשב" — ריפוד וסיומת המרצה
  const tab = tabs.length ? Math.min(currentTab, tabs.length - 1) : 0;
  const sub = SETTINGS ? ["הגדרות השרת", ME && ME.version ? `גרסה ${ME.version}` : "", "כל שינוי נשמר מיד ונרשם ביומן"].filter(Boolean).map(esc).join(" · ") : `‏/settings לא נקרא: ${esc(settingsError)}`;
  const pill = !SETTINGS ? UI.pill("err", "לא נקרא") : "";
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "ניהול" }, { label: "הגדרות" }],
    icon: "t-sliders", name: "הגדרות", sub, pill, tabs, tab });
  const body = !SETTINGS
    ? UI.note("err", `לא הצלחתי לקרוא את ההגדרות: ${esc(settingsError)}`)
    : tabs[tab] === "שמות מחשב" ? settingsNamesTab()
    : tabs[tab] === "שרתי משנה" ? settingsSecondariesTab()
    : tabs[tab] === "התראות במייל" ? emailAlertsTab()
    : `${backupOffBarHtml(backupOffFromSettings())}<div class="set-col">${SETTING_GROUPS.map(settingsGroupHtml).join("")}</div>`;   // #2865
  return `<div class="page aligned settings">${header}<div class="body">${body}</div></div>`;
}
/* ‏#2786: ערכי ברירת המחדל לתבנית השמות בחלון "התחל סבב". ריפוד נשמר בלחיצה; הסיומת — רק אותיות באנגלית
   וספרות (תו אחר לא נכנס לשדה), עד 8, כך שתשאיר לקידומת לפחות 6 מתוך 15 התווים. */
const NM_SUF_MAX = 8;
function settingsNamesTab() {
  const pad = Number(SETTINGS.clone_name_pad) || 2, suf = SETTINGS.clone_name_instructor || "INS", admin = isAdmin();
  const segs = [1, 2, 3, 4].map((n) => `<button type="button" aria-pressed="${n === pad}"${admin ? ` onclick="nmSettingSave('clone_name_pad','${n}')"` : " disabled"}>${n}</button>`).join("");
  const rows = [
    ["מספר ספרות בריפוד", `<div class="n-seg nm-pad" role="group" aria-label="מספר ספרות בריפוד">${segs}</div>`, "", "ברירת מחדל 2, כמו 01. מספר שגדול מהריפוד לא נחתך"],
    ["סיומת הדיסק של המרצה", `<input class="nm-suf" id="nm-suf" dir="ltr" maxlength="${NM_SUF_MAX}" value="${esc(suf)}" aria-label="סיומת המרצה" aria-describedby="nm-suf-why"${admin ? ` oninput="nmSufInput(this)" onchange="nmSettingSave('clone_name_instructor',this.value)"` : " disabled"}><span class="nm-suf-why" id="nm-suf-why">${esc(nmSufLeft(suf))}</span>`, "", "הדיסק הראשון בסבב מקבל אותה במקום מספר. ברירת מחדל INS"],
    ["כך זה ייראה", `<span class="set-ex" id="nm-set-ex">${nmSetExHtml(pad, suf)}</span>`, "", "לפי הערכים למעלה, עם הקידומת 100"],
  ];
  return `<div class="set-col"><section class="set-grp">${UI.card({ title: "שמות מחשב בשיכפול", small: 'ערכי ברירת המחדל לחלון "התחל סבב"', body: settingsKv(rows) })}<p class="set-foot">השינוי חל על סבבים שייפתחו מעכשיו. שמות שכבר נכתבו לדיסקים לא משתנים. סיומת: אותיות באנגלית וספרות, עד ${NM_SUF_MAX} תווים.</p></section></div>`;
}
function nmSetExHtml(pad, suf) { return `<span class="lbl ins">100-${esc(suf || "…")}</span><span class="lbl">100-${nmPad(1, pad)}</span><span class="lbl">100-${nmPad(2, pad)}</span><span class="muted">…</span>`; }
function nmSufLeft(suf) { return `עם ${nmLtr("-" + suf)} נשארים לקידומת עד ${NM_MAX - 1 - suf.length} תווים`; }
function nmSufInput(el) {
  const raw = String(el.value), clean = raw.replace(/[^A-Za-z0-9]/g, "");
  if (clean !== raw) el.value = clean;
  const why = document.getElementById("nm-suf-why"), ex = document.getElementById("nm-set-ex");
  if (why) { why.textContent = clean !== raw ? "רק אותיות באנגלית וספרות" : clean ? nmSufLeft(clean) : "הסיומת ריקה — לא תישמר"; why.classList.toggle("bad", clean !== raw || !clean); }
  el.classList.toggle("bad", !clean);
  if (ex) ex.innerHTML = nmSetExHtml(Number(SETTINGS && SETTINGS.clone_name_pad) || 2, clean);
}
async function nmSettingSave(key, value) {
  if (!isAdmin()) return;
  if (key === "clone_name_instructor" && !/^[A-Za-z0-9]{1,8}$/.test(value)) { toast("סיומת המרצה: אותיות באנגלית וספרות, 1–8 תווים — לא נשמר"); return; }
  try { await post("/settings", { [key]: value }); toast("נשמר — נרשם ביומן"); }
  catch (e) { toast("לא נשמר: " + e.message, 6000); }
  await loadSettingsData();
}
async function loadSettingsData() {
  try { SETTINGS = await api("/settings"); settingsError = ""; }
  catch (e) { SETTINGS = null; settingsError = e.message; toast("טעינת ההגדרות נכשלה: " + e.message); }
  await loadHealthUpdate();   // קבוצת העדכונים
  await loadHostCfg();       // #153: תעודה
  if (typeof loadLearning === "function" && !SERVER_CTX) await loadLearning();   // #2028
  if (typeof loadModelSharing === "function" && isAdmin()) await loadModelSharing();   // #2057
  if (current === "settings") renderCurrent();
  if (settingsSecondariesAllowed()) loadSettingsSecondaries();   // הלשונית "שרתי משנה" — לא חוסמת את שאר העמוד
  if (typeof emailAlertsAllowed === "function" && emailAlertsAllowed()) loadEmailAlerts();   // ‏#1751 — גם היא לא חוסמת
}
/* ---------- #649 שלב 1: ארגז כלים ----------
   הקטלוג (server/tools_catalog.json ← docs/tools/TOOLS-CHOICE.md + CATALOG.md)
   כקבוצה = כרטיס, טבלה אחת לכל קבוצה: ☐ בנייה/שיכפול | ☐ תלמיד | כלי | בינארי |
   סיכון | גודל. שתי בחירות נפרדות (הכרעת נדב 17/09 — תלמיד = v2, הבחירה
   נשמרת כבר עכשיו); מה שמסומן ייארז ל-initrd בשלב 2. הסימון חי ב-TOOLS_DRAFT
   (Set לכל יעד) עד "שמור" (PUT /tools/selection); הכותרת, כפתור השמירה ומוני
   הקבוצות מתעדכנים במקום — בלי לצבוע את הדף מחדש בכל ☐ (הסינון לא מאבד פוקוס). */
let TOOLS = null, toolsError = "", TOOLS_DRAFT = null;
const TOOLS_FILTER = { q: "", risk: "", rec: false, packed: false, scope: "build" };
const TOOLS_TARGETS = ["build", "student"];
const TOOLS_RISK = { ro: ["", "קריאה", "ro — קריאה בלבד: מציג מידע ולא משנה כלום במחשב"],
                     rw: ["warn", "משנה", "rw — משנה משהו הפיך (סדר אתחול, איפוס USB, הערת מחשב)"],
                     destroy: ["err", "מוחק", "destroy — מוחק נתונים: דורש חלון אישור לפני ההרצה"] };

async function loadTools() {
  try {
    TOOLS = await api("/tools/catalog");
    toolsError = "";
    TOOLS_DRAFT = { build: new Set(TOOLS.selection.build), student: new Set(TOOLS.selection.student) };
  } catch (e) {
    TOOLS = null; TOOLS_DRAFT = null;   // לא נקרא ≠ קטלוג ריק (עיקרון 5)
    toolsError = e.message;
    toast("טעינת ארגז הכלים נכשלה: " + e.message);
  }
  if (current === "tools") renderCurrent();
}

function toolsDirty() {
  if (!TOOLS || !TOOLS_DRAFT) return false;
  return TOOLS_TARGETS.some((t) => {
    const saved = TOOLS.selection[t] || [];
    return saved.length !== TOOLS_DRAFT[t].size || saved.some((id) => !TOOLS_DRAFT[t].has(id));
  });
}
/* ספירה וגודל משוער של הסימון — כמו summarize() בשרת: ארוז = 0, בלי מספר = "לא נמדד" (נספר, לא נסכם). */
function toolsSummary(target) {
  const chosen = (TOOLS.tools || []).filter((t) => TOOLS_DRAFT[target].has(t.id));
  const known = chosen.reduce((s, t) => s + (!t.packed && t.size_kb != null ? t.size_kb : 0), 0);
  return { count: chosen.length, size_kb_known: known, size_unknown: chosen.filter((t) => !t.packed && t.size_kb == null).length };
}
function toolsSizeText(kb) { return kb >= 1024 ? `${(kb / 1024).toFixed(1)} MB` : `${kb} kB`; }
function toolsPillText() {
  const b = toolsSummary("build"), s = toolsSummary("student");
  const kb = b.size_kb_known + s.size_kb_known, unknown = b.size_unknown + s.size_unknown;
  return `${b.count} לבנייה · ${s.count} לתלמיד · תוספת משוערת ~${toolsSizeText(kb)}${unknown ? ` (+${unknown} לא נמדדו)` : ""}`;
}
function toolsVisible(t) {
  const f = TOOLS_FILTER, q = f.q.trim().toLowerCase();
  if (q && !`${t.title_he} ${t.what} ${t.binary} ${t.id}`.toLowerCase().includes(q)) return false;
  if (f.risk && t.risk !== f.risk) return false;
  if (f.rec && !t.recommended) return false;
  if (f.packed && !t.packed) return false;
  return true;
}
function toolsFilter(key, value) {
  TOOLS_FILTER[key] = value;
  if (key === "scope") return;
  const box = document.getElementById("tools-groups");
  if (box) box.innerHTML = toolsGroupsHtml();
  const n = document.getElementById("tools-count");
  if (n) n.textContent = toolsCountText();
}
function toolsCountText() {
  const all = TOOLS.tools.length, shown = TOOLS.tools.filter(toolsVisible).length;
  return shown === all ? `${all} כלים` : `${shown} מתוך ${all} כלים`;
}
/* ☐ אחד: מעדכן את הטיוטה ואת מה שתלוי בה — בלי לצבוע מחדש. */
function toolsToggle(id, target, on) {
  if (!TOOLS_DRAFT) return;
  if (on) TOOLS_DRAFT[target].add(id); else TOOLS_DRAFT[target].delete(id);
  toolsRefreshHeader();
}
function toolsRefreshHeader() {
  const pill = document.getElementById("tools-pill"); if (pill) pill.textContent = toolsPillText();
  const dirty = toolsDirty();
  const save = document.getElementById("tools-save"); if (save) save.disabled = !dirty;
  const cancel = document.getElementById("tools-cancel"); if (cancel) cancel.hidden = !dirty;
  const state = document.getElementById("tools-state"); if (state) state.innerHTML = dirty ? UI.pill("warn", "שינויים לא נשמרו") : "";
  (TOOLS.groups || []).forEach((g, i) => { const el = document.getElementById(`tools-grp-${i}`); if (el) el.textContent = toolsGroupCaption(g); });
}
function toolsGroupCaption(group) {
  const list = TOOLS.tools.filter((t) => t.group === group);
  const n = (target) => list.filter((t) => TOOLS_DRAFT[target].has(t.id)).length;
  return `${list.length} כלים · ${n("build")} לבנייה · ${n("student")} לתלמיד`;
}
/* "סמן את המומלצים" / "נקה" לקבוצה — על היעד שנבחר בשורת הסינון (בנייה/תלמיד/שניהם).
   "סמן את המומלצים" מוסיף ואינו מוריד סימון קיים; "נקה" מוריד את כל הקבוצה. */
function toolsGroupMark(groupIndex, mode) {
  const group = TOOLS.groups[groupIndex];
  const targets = TOOLS_FILTER.scope === "both" ? TOOLS_TARGETS : [TOOLS_FILTER.scope];
  for (const t of TOOLS.tools.filter((x) => x.group === group)) {
    for (const target of targets) {
      if (mode === "clear") TOOLS_DRAFT[target].delete(t.id);
      else if (t.recommended) TOOLS_DRAFT[target].add(t.id);
      const box = document.getElementById(`tool-${target}-${t.id}`);
      if (box) box.checked = TOOLS_DRAFT[target].has(t.id);
    }
  }
  toolsRefreshHeader();
}
function toolsCancel() {
  TOOLS_DRAFT = { build: new Set(TOOLS.selection.build), student: new Set(TOOLS.selection.student) };
  renderCurrent();
}
async function toolsSave() {
  if (!TOOLS_DRAFT || !toolsDirty()) return;
  const body = { build: [...TOOLS_DRAFT.build], student: [...TOOLS_DRAFT.student] };
  try {
    const r = await put("/tools/selection", body);
    toast(`הבחירה נשמרה: ${r.summary.build.count} לבנייה · ${r.summary.student.count} לתלמיד`);
  } catch (e) { toast("השמירה נכשלה: " + e.message); return; }
  await loadTools();
}

function toolRowHtml(t) {
  const box = (target, label) => `<input type="checkbox" id="tool-${target}-${esc(t.id)}" aria-label="${esc(label)}: ${esc(t.title_he)}"${TOOLS_DRAFT[target].has(t.id) ? " checked" : ""} onchange="toolsToggle(${jsStr(t.id)},'${target}',this.checked)">`;
  const [cls, label, title] = TOOLS_RISK[t.risk] || ["", t.risk, ""];
  const risk = `<span title="${esc(title)}">${UI.pill(cls, label)}</span>`;
  let size;
  if (t.packed) size = `<span title="${esc(t.size_source)}">${UI.status("ok", "ארוז")}</span>`;
  else if (t.size_kb != null) size = `<span title="${esc(t.size_source)}">${esc(toolsSizeText(t.size_kb))}</span>`;
  else size = `<span class="muted" title="${esc(t.size_source)}">לא נמדד</span>`;
  const rec = t.recommended ? ` <span class="pill info" title="בשורת 'ההמלצה שלי' של הקבוצה">מומלץ</span>` : "";
  const moved = t.moved_from ? `<span class="sub">מקבוצת "${esc(t.moved_from)}" במסמך (הכרעת נדב 17/09)</span>` : "";
  return { attrs: `data-tool="${esc(t.id)}"`, cells: [
    box("build", "בנייה/שיכפול"), box("student", "לתלמיד (v2)"),
    `<span class="name">${esc(t.title_he)}${rec}</span><span class="sub">${esc(t.what)}</span>${moved}`,
    `<span class="mono">${esc(t.binary)}</span>`, risk, size] };
}
function toolsGroupsHtml() {
  const cols = [{ html: `<span title="ייארז ל-initrd של מחשבי הבנייה והשיכפול">בנייה/שיכפול</span>` },
                { html: `<span title="מחשב תלמיד = v2; הבחירה נשמרת כבר עכשיו">לתלמיד (v2)</span>` }, "כלי", "בינארי", "סיכון", "גודל"];
  return TOOLS.groups.map((g, i) => {
    const rows = TOOLS.tools.filter((t) => t.group === g && toolsVisible(t)).map(toolRowHtml);
    const table = UI.datagrid({ cls: "tools", columns: cols, rows, empty: "אין כלים בקבוצה הזו שמתאימים לסינון" });
    const acts = `<button class="btn sm" onclick="toolsGroupMark(${i},'recommended')">סמן את המומלצים</button><button class="btn sm" onclick="toolsGroupMark(${i},'clear')">נקה</button>`;
    return `<div class="c12 card"><div class="card-h"><span>${esc(g)} <small id="tools-grp-${i}">${esc(toolsGroupCaption(g))}</small></span><div class="acts">${acts}</div></div><div class="card-b${rows.length ? " flush" : ""}">${table}</div></div>`;
  }).join("");
}
function toolsBarHtml() {
  const f = TOOLS_FILTER, opt = (v, l, cur) => `<option value="${v}"${v === cur ? " selected" : ""}>${esc(l)}</option>`;
  const risks = [["", "כל הסיכונים"], ["ro", "קריאה בלבד (ro)"], ["rw", "משנה (rw)"], ["destroy", "מוחק (destroy)"]];
  const scopes = [["build", "בנייה/שיכפול"], ["student", "תלמיד"], ["both", "שניהם"]];
  return `<div class="dg-bar"><input type="search" value="${esc(f.q)}" placeholder="חיפוש: שם, מה זה עושה, בינארי…" aria-label="חיפוש כלי" oninput="toolsFilter('q',this.value)" style="width:240px"><select aria-label="סיכון" onchange="toolsFilter('risk',this.value)">${risks.map(([v, l]) => opt(v, l, f.risk)).join("")}</select><label class="chk"><input type="checkbox"${f.rec ? " checked" : ""} onchange="toolsFilter('rec',this.checked)"> רק מומלצים</label><label class="chk"><input type="checkbox"${f.packed ? " checked" : ""} onchange="toolsFilter('packed',this.checked)"> רק ארוזים</label><span class="sp"></span><label class="chk">סמן/נקה קבוצה עבור: <select aria-label="היעד של פעולות הקבוצה" onchange="toolsFilter('scope',this.value)">${scopes.map(([v, l]) => opt(v, l, f.scope)).join("")}</select></label><span class="n" id="tools-count">${esc(toolsCountText())}</span></div>`;
}
function toolsPage() {
  if (!TOOLS && !toolsError) return pagePlaceholder();
  const dirty = toolsDirty();
  const sub = TOOLS
    ? esc(`${TOOLS.tools.length} כלים ב-${TOOLS.groups.length} קבוצות לפי מצב שימוש · מה שמסומן ייארז ל-initrd (שלב 2) · תלמיד = v2, הבחירה נשמרת כבר עכשיו`)
    : `<span title="/tools/catalog">קטלוג הכלים לא נקרא</span>: ${esc(toolsError)}`;
  const pill = TOOLS ? `<span class="pill info" id="tools-pill">${esc(toolsPillText())}</span><span id="tools-state">${dirty ? UI.pill("warn", "שינויים לא נשמרו") : ""}</span>` : UI.pill("err", "לא נקרא");
  const actions = (TOOLS ? `<button class="btn primary" id="tools-save" onclick="toolsSave()"${dirty ? "" : " disabled"}>שמור</button><button class="btn" id="tools-cancel" onclick="toolsCancel()"${dirty ? "" : " hidden"}>בטל שינויים</button>` : "")
    + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "תשתית" }, { label: "ארגז כלים" }],
    icon: "tools", name: "ארגז כלים", sub, pill, actions });
  let body;
  if (!TOOLS) body = UI.note("err", `לא הצלחתי לקרוא את קטלוג הכלים: ${esc(toolsError)}`);
  else body = `<div class="c12 card">${toolsBarHtml()}</div><div id="tools-groups" style="display:contents">${toolsGroupsHtml()}</div>`
    + `<div class="c12">${UI.note("info", `${UI.pill("", "קריאה")} מציג ולא משנה · ${UI.pill("warn", "משנה")} שינוי הפיך · ${UI.pill("err", "מוחק")} מוחק נתונים — יופעל רק אחרי חלון אישור. ${UI.status("ok", "ארוז")} = הבינארי כבר ב-initrd היום (תוספת 0). הגדלים הם גודל חבילה מותקנת <b>עם המקור ב-tooltip</b> — לא תוספת נמדדת ל-initrd הדחוס; "לא נמדד" נספר בנפרד ואינו מקופל ל-0.`)}</div>`;
  return `<div class="page">${header}<div class="body">${body}</div></div>`;
}

let current = "home";
let currentTab = 0;
let searchQuery = "";

function tabRender(pageId, index) {
  const renderers = {};
  const fn = renderers[pageId]?.[index];
  return fn ? fn() : `<div class="card"><div class="card-b">אין תוכן עבור הכרטיס הזה.</div></div>`;
}

/* ‏#1179: בהקשר שרת משנה העמוד מצויר מתשובה של שרת אחר. תשובה בצורה שהעמוד אינו
   מכיר (אובייקט במקום רשימה) לא תשבור את הקונסולה — העמוד אומר "לא נקרא" והסיבה. */
function layout(page, index = 0) {
  if (!SERVER_CTX) return layoutOf(page, index);
  try { return layoutOf(page, index); }
  catch (e) {
    return `<div class="page"><div class="body">${UI.note("err", `לא הצלחתי לצייר את העמוד מהתשובה של ${esc(serverRootName("שרת המשנה"))} — לא נקרא: ${esc(e && e.message)}`)}</div></div>`;
  }
}
function layoutOf(page, index) {
  if (page.own) return page.render(index);   // ‏#954: עמוד שנבנה מחדש מצייר כותרת+לשוניות בעצמו
  const stale = overviewError && ["home","deploy"].includes(current) ? `<div class="notice warn" role="status">${esc(overviewError)}</div>` : "";
  return `<div class="breadcrumbs"><span>${esc(serverRootName("שרת אימג'ים"))}</span><span class="sep">/</span><strong>${page.crumb}</strong></div><div class="toolbar"><div class="title-block"><h1>${page.title}</h1><p>${page.desc}</p></div><div class="toolbar-actions"><button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>${PAGE_ACTIONS[current] ? `<div class="rel"><button class="btn primary" id="pageActionBtn" aria-haspopup="menu" aria-expanded="false" onclick="openAction()">+ פעולה</button><div id="pageActionMenu" class="action-menu" role="menu"></div></div>` : ""}</div></div><div class="vcenter-tabs" role="tablist">${page.tabs.map((t, i) => `<button type="button" class="vcenter-tab ${i === index ? "active" : ""}" role="tab" aria-selected="${i === index}" tabindex="${i === index ? 0 : -1}" onclick="activateTab(${i})">${t}</button>`).join("")}</div><div class="scroll">${stale}${tabRender(current, index)}<div class="footer-note">ImageSrv Console</div></div>`;
}

/* S1 (#829): הצומת של הדף הנוכחי מודגש בעץ. הצמתים הם .inventory-node
   עם data-page; הורים סגורים נפתחים כדי שההדגשה תיראה. */
function markTreeSelection(el, id) {
  document.querySelectorAll(".inventory-node.active, .inventory-node[aria-current], .inventory-node.anc").forEach((x) => {
    x.classList.remove("active", "anc");
    x.removeAttribute("aria-current");
  });
  const node = el || document.querySelector(`.inventory-node[data-page="${id}"]`);
  const repaint = () => (typeof paintTabAlerts === "function" ? paintTabAlerts() : drawRail());   // ‏#3025: גם הקטע הזמני
  if (!node) { repaint(); return; }
  node.classList.add("active");
  node.setAttribute("aria-current", "page");
  for (let box = node.parentElement; box && box.classList; box = box.parentElement) {
    if (!box.classList.contains("inventory-children")) continue;
    if (box.hasAttribute("hidden") || box.style.display === "none") {
      const owner = box.previousElementSibling;
      toggleInventoryGroup(owner && owner.classList.contains("inventory-node") ? owner : null, box.id);
    }
  }
  markTreeAncestor(node);
  repaint();   // ‏#1300: הפס עוקב אחרי אותו סימון
}

/* apple-pending-4 · 2: הלשונית היא המקור והעץ עוקב אחריה. הצומת של הלשונית מסומן במלואו
   (רקע + פס בצד); ‏#1300 (console-full.html hasCur): כל צומת-אב שלו — "רשת", "תשתית", "ניהול", "מחשבים"
   מעל "מחשבי בנייה" — מקבל סימון רך (נקודה + צבע), כך שרואים גם "איפה אני" וגם "באיזה אזור".
   שורת השרת אינה צומת-אב במוקאפ (root) ואינה מסומנת. */
function markTreeAncestor(node) {
  for (let box = node.parentElement; box && box.classList; box = box.parentElement) {
    if (!box.classList.contains("inventory-children")) continue;
    const owner = box.previousElementSibling;
    if (owner && owner !== node && owner.classList && owner.classList.contains("inventory-node") && !owner.classList.contains("server-node")) owner.classList.add("anc");
  }
}

/* מזהה הצומת של הלשונית הנוכחית. התרשים (0) = צומת "תרשים" (כמו במוקאפ); פורטים (3 / דף ports) = צומת הפורטים. */
function treeNodeForTab() {
  const q = (sel) => document.querySelector(sel);
  if (current === "ports") return q('.inventory-node[data-page="ports"]');
  if (current !== "network") return null;
  if (currentTab === 1) return q('.inventory-node[data-net-tab="1"]');   // ‏#1300: עלה, כמו במוקאפ (בלי תת-עץ כרטיסים)
  if (currentTab === 2) return q('.inventory-node[data-net-tab="2"]');
  return q('.inventory-node[data-net-tab="0"]') || q('.inventory-node[data-page="network"]');
}
function syncTreeToTab() {
  const node = treeNodeForTab();
  if (node) markTreeSelection(node, current);
}

function selectPage(el, id) {
  // ‏#1179: צומת של שרת משנה (data-branch-node / שורת השרת) נכנס להקשר שלו. היציאה היא
  // לחיצה על צומת של הראשי (מאזין ה-capture), או עמוד שהוא
  // של הראשי בלבד — לא צומת שפונקציה מתוך העמוד מעבירה (openNetwork, selectMachinesRole
  // מוצאות את הצומת של הראשי); בהקשר שרת משנה הוא מוחלף בצומת של שרת המשנה.
  const ownNode = (x) => !!(x && ((x.dataset && (x.dataset.branchNode || x.dataset.secondary))
    || (x.closest && x.closest("#secondaryServers"))));
  if (el && el.dataset) {
    const nid = el.dataset.branchNode || el.dataset.secondary;
    if (nid) setServerContext(nid, secondaryLabel(nid));
  }
  if (SERVER_CTX && PRIMARY_ONLY_PAGES.includes(id)) setServerContext(null);
  if (SERVER_CTX && !ownNode(el)) {
    el = document.querySelector(`[data-branch-node="${CSS.escape(SERVER_CTX)}"][data-branch-page="${id}"]`)
      || document.querySelector(`[data-secondary="${CSS.escape(SERVER_CTX)}"]`);
  }
  if (id === "drivers" && !driversOn()) { selectPageById("home"); return; }   // #2554: לא דף ריק
  if (!pageAllowed(id)) return;
  markTreeSelection(el, id);
  const page = pages[id];
  if (!page) return;
  if (current === "vmupdate" && id !== "vmupdate" && typeof vmuDisconnect === "function") vmuDisconnect();   // ‏#1334
  current = id;
  currentTab = 0;
  document.getElementById("content").innerHTML = layout(page, 0);
  if (typeof vmuGlobal === "function") vmuGlobal();
  const search = document.getElementById("globalSearch");
  if (search) search.value = searchQuery || "";
  if (id === "network") wireNetPage();
  wireRestoredPage();
  if (page.load) page.load();
  closeSidebar();
}

/* עמודים של הראשי בלבד (של המשתמש או של ניהול הענפים) — פותחים אותם מחוץ להקשר שרת משנה. */
const PRIMARY_ONLY_PAGES = ["account", "branches", "tools", "asks"];
function selectPageById(id) {
  // ‏#1179: בהקשר שרת משנה — העלה של שרת המשנה לאותו עמוד, אם יש; אחרת בלי צומת (ההקשר נשאר).
  selectPage(SERVER_CTX
    ? document.querySelector(`[data-branch-node="${CSS.escape(SERVER_CTX)}"][data-branch-page="${id}"]`)
    : document.querySelector(`.inventory-node[data-page="${id}"]`), id);
}

/* הכרעת נדב: סגירת ענף סוגרת גם כל תת-ענף שבתוכו, כך שפתיחה מחדש מציגה רק את הרמה הראשונה סגורה.
   המצב נקרא מה-DOM (sidebarChildOpen), ולכן גם בנייה מחדש של העץ שומרת את אותו כלל. */
function collapseInventoryDescendants(box) {
  if (!box || !box.querySelectorAll) return;
  box.querySelectorAll(".inventory-children").forEach((inner) => {
    inner.setAttribute("hidden", "");
    const owner = inner.previousElementSibling;
    if (!owner || !owner.classList || !owner.classList.contains("inventory-node")) return;
    owner.setAttribute("aria-expanded", "false");
    const a = owner.querySelector(".tree-arrow");
    if (a) { a.dataset.open = "false"; a.textContent = "▸"; }
  });
}
function toggleInventoryGroup(nodeEl, childId) {
  const box = childId ? document.getElementById(childId) : null;
  const arrow = nodeEl && nodeEl.querySelector(".tree-arrow");
  const opening = box
    ? (box.hasAttribute("hidden") || box.style.display === "none")
    : !!(arrow && (arrow.textContent === "▸" || arrow.textContent === "›"));
  if (box) {
    if (opening) {
      box.removeAttribute("hidden");
      box.style.removeProperty("display");
    } else {
      box.setAttribute("hidden", "");
      box.style.removeProperty("display");
      collapseInventoryDescendants(box);
    }
  }
  if (arrow) arrow.dataset.open = String(opening);
  if (arrow) arrow.textContent = opening ? "▾" : "▸";
  if (nodeEl && nodeEl.setAttribute) nodeEl.setAttribute("aria-expanded", String(opening));
  if (typeof paintTabAlerts === "function") paintTabAlerts();   // ‏#3025: קבוצה מכווצת — הנקודה של ילדיה
}

/* ‏#1300 (נדב 12/10 — "בדיוק כמו המוקאפ", console-full.html ‏#tree click): ענף שהוא גם דף (מחשבים, רשת)
   — לחיצה כשהדף שלו אינו הדף הנוכחי = ניווט + פתיחה; כשכבר בו (הצומת מודגש, או "רשת" כשאחת הלשוניות
   שלו פתוחה) = פתיחה/סגירה. החץ — תמיד פתיחה/סגירה (stopPropagation ב-index.html). ענף בלי דף (מלאי,
   תשתית, ניהול) — toggleInventoryGroup; עלה — ניווט. הסימון הדביק ‏.here שהיה כאן נמחק: הוא נשאר על הצומת
   אחרי שעברנו לדף אחר, ואז לחיצה על "מחשבים" רק פתחה/סגרה ולא נכנסה לדף (הבאג שנדב ראה). */
function treeNavToggle(node, boxId, nav) {
  // "כבר בו" = הצומת הוא הדף הנוכחי; ו"רשת" גם כשאחת הלשוניות שלו פתוחה — כמו המקרה המפורש של
  // המוקאפ (n.id === "network" && S.page === "network"). ‏"מחשבים" מעל "מחשבי בנייה" מסומן רך (anc) אבל
  // אינו "בו" — במוקאפ "מחשבי בנייה" הוא דף אחר, ולחיצה על "מחשבים" נכנסת לכל המחשבים.
  const page = node.dataset && node.dataset.page;
  const onIt = hasClass(node, "active") || (hasClass(node, "anc") && page === "network" && current === "network");
  if (onIt) { toggleInventoryGroup(node, boxId); return; }
  nav.call(node);   // כך ש-this בתוך ה-function הוא השורה
  const box = document.getElementById(boxId);
  if (box && (box.hasAttribute("hidden") || box.style.display === "none")) toggleInventoryGroup(node, boxId);
}

/* S4 (#829): ניווט מקלדת. הלשוניות: חצים (RTL — ימינה=הקודמת, שמאלה=הבאה),
   Home/End. העץ: Enter/Space מפעילים את מה שהעכבר היה מפעיל, חץ למטה/למעלה
   בין צמתים גלויים, שמאלה פותח קבוצה, ימינה סוגר או עולה להורה. */
function tablistKeydown(e) {
  const tab = e.target.closest && e.target.closest('[role="tab"]');
  if (!tab || !tab.parentElement) return;
  const tabs = [...tab.parentElement.querySelectorAll('[role="tab"]')];
  const i = tabs.indexOf(tab);
  const next = {ArrowRight: i - 1, ArrowLeft: i + 1, Home: 0, End: tabs.length - 1}[e.key];
  if (next === undefined || i < 0) return;
  e.preventDefault();
  const target = (next + tabs.length) % tabs.length;
  activateTab(target);
  const focusTo = document.querySelectorAll('[role="tab"]')[target];
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (focusTo && focusTo.focus) focusTo.focus();
}

function treeVisibleNodes(tree) {
  return [...tree.querySelectorAll('.inventory-node[tabindex]')].filter((n) => {
    for (let p = n.parentElement; p && p !== tree; p = p.parentElement) {
      if (p.hasAttribute("hidden") || (p.classList && p.classList.contains("hidden"))) return false;
    }
    return !n.classList.contains("hidden");
  });
}

function treeKeydown(e) {
  const node = e.target.closest && e.target.closest(".inventory-node");
  if (!node) return;
  const tree = e.currentTarget;
  const arrow = node.querySelector(".tree-arrow");
  if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    const clickable = node.getAttribute("onclick") ? node
      : (node.querySelector("span[onclick]:not(.tree-arrow)") || arrow || node);
    clickable.click();
    return;
  }
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    const nodes = treeVisibleNodes(tree);
    const to = nodes[nodes.indexOf(node) + (e.key === "ArrowDown" ? 1 : -1)];
    if (to) to.focus();
    return;
  }
  if (e.key === "ArrowLeft" && arrow && node.getAttribute("aria-expanded") === "false") {
    e.preventDefault();
    arrow.click();
    return;
  }
  if (e.key === "ArrowRight") {
    e.preventDefault();
    if (arrow && node.getAttribute("aria-expanded") === "true") { arrow.click(); return; }
    const box = node.parentElement && node.parentElement.classList.contains("inventory-children") ? node.parentElement : null;
    const owner = box && box.previousElementSibling;
    if (owner && owner.classList.contains("inventory-node") && owner.focus) owner.focus();
  }
}

/* ‏#1300 (נדב 13/10, אושר — C:\ImageCtl-Lab\design-approved\rail\rail.html): ☰ מחליף בין העץ המלא לפס
   אייקונים (264↔56px; מעבר רוחב של עמודת הגריד ב-CSS — לחיצה שנייה באמצע מתהפכת מהערך הנוכחי). הפס
   שטוח כמו ESXi: הקבוצות בלי דף (מלאי / תשתית / ניהול) הופכות למפרידים, וכל דף הוא אייקון. לחיצה = ניווט,
   תמיד; tooltip עם השם; תפריט צף (ריחוף 250ms או ←) רק לצמתים עם רמה שלישית — מחשבים ורשת. בתת-עמוד
   הסימון על ההורה הנראה ("רשת, נבחר: פורטים", aria-current=location). עד 900px הפס הוא ברירת המחדל, ו-☰
   פותח את העץ המלא כמגירה עם מסך מעומעם (Esc / לחיצה על הרקע סוגרים, והפוקוס חוזר ל-☰). הבחירה נשמרת
   רק במסך רחב (localStorage — נוחות בלבד). הפס נבנה מהעץ שב-index.html עצמו: אותם צמתים, אייקונים,
   הרשאות (hidden) ופעולות — אין רשימת ניווט שנייה שתיסחף. */
const NAV_KEY = "imagesrv.nav";
let NAV_PREF = "full", NAV_MQ = null;
function navIsNarrow() { return window.matchMedia("(max-width:900px)").matches; }   // ‏#1300: כמו המוקאפ
function navStored() { try { return localStorage.getItem(NAV_KEY); } catch (e) { return null; } }
function navStore(v) { try { localStorage.setItem(NAV_KEY, v); } catch (e) { /* העדפה בלבד */ } }

/* המגירה (מסך צר בלבד): .open על הסיידבר + המסך המעומעם. במסך רחב .open אינו משנה דבר. */
function toggleSidebar(force) {
  const side = document.getElementById("sidebar");
  if (!side) return;
  const wasOpen = hasClass(side, "open");   // ‏#1300: נקרא גם מ-openDrawer — בלי להניח DOM מלא
  const open = force === undefined ? !wasOpen : !!force;
  if (open === wasOpen) return;
  side.classList.toggle("open", open);
  const backdrop = document.getElementById("sidebarBackdrop");
  if (backdrop) backdrop.classList.toggle("open", open);
  navSyncButton();
  const btn = document.querySelector(".nav-toggle");
  if (open) {
    const first = side.querySelector(".inventory-node.active") || side.querySelector(".inventory-node");
    if (first && first.focus) first.focus();
  } else if (btn && btn.focus && document.activeElement && side.contains && side.contains(document.activeElement)) {
    btn.focus();  // רק כשהמגירה באמת הייתה פתוחה והפוקוס בתוכה
  }
}
function closeSidebar() { toggleSidebar(false); }
/* לחיצה על הרקע המעומעם: סוגרת ומחזירה את הפוקוס ל-☰ (המוקאפ: closeDrawer) */
function closeSidebarFromScrim() {
  closeSidebar();
  const btn = document.querySelector(".nav-toggle");
  if (btn && btn.focus) btn.focus();
}

/* ☰: מצב, תווית ו-aria-expanded — "פתוח" = העץ המלא נראה (במסך צר: המגירה פתוחה). */
function navSyncButton() {
  const narrow = navIsNarrow(), side = document.getElementById("sidebar");
  const app = document.getElementById("app");
  const mode = app && app.getAttribute("data-nav") === "rail" ? "rail" : "full";
  const expanded = narrow ? hasClass(side, "open") : mode === "full";
  const label = narrow ? (expanded ? "סגירת העץ המלא" : "פתיחת העץ המלא") : (mode === "full" ? "כיווץ לפס אייקונים" : "הצגת העץ המלא");
  const btn = document.querySelector(".nav-toggle");
  if (!btn) return;
  btn.setAttribute("aria-expanded", String(expanded));
  btn.setAttribute("aria-label", label);
  btn.setAttribute("title", label);
}
function applyNavMode(remember) {
  const app = document.getElementById("app");
  if (!app) return;
  const narrow = navIsNarrow();
  app.classList.toggle("narrow", narrow);
  if (!narrow) closeSidebar();
  app.setAttribute("data-nav", narrow ? "rail" : NAV_PREF);
  navSyncButton();
  if (remember && !narrow) navStore(NAV_PREF);
  closeNavFly(); hideNavTip();
}
function navButton() {
  if (navIsNarrow()) { toggleSidebar(); return; }
  const side = document.getElementById("sidebar");
  const hadFocus = !!(side && side.contains && document.activeElement && side.contains(document.activeElement));
  NAV_PREF = NAV_PREF === "full" ? "rail" : "full";
  applyNavMode(true);
  // פוקוס שהיה בעמודה עובר לפריט המקביל בצורה החדשה — לא נשאר על אלמנט שנעלם
  if (hadFocus) {
    const t = NAV_PREF === "rail" ? document.querySelector('#rail .ri[tabindex="0"]')
      : (document.querySelector(".sidebar .inventory-node.active") || document.querySelector(".sidebar .inventory-node"));
    if (t && t.focus) t.focus();
  }
}
function restoreNav() {
  NAV_PREF = navStored() === "rail" ? "rail" : "full";
  applyNavMode(false);
  if (!NAV_MQ) {
    NAV_MQ = window.matchMedia("(max-width:900px)");
    if (NAV_MQ && NAV_MQ.addEventListener) NAV_MQ.addEventListener("change", () => applyNavMode(false));
  }
}

/* ---- הפס: נגזר מהעץ ---- */
const RAIL_KIDS = { machines: "machineTree", network: "netTA" };   // רמה שלישית — לתפריט הצף
let RAIL_NODES = [];
const railShown = (el) => !!el && !hasClass(el, "hidden") && !hasClass(el, "view-hide");   // ‏#3025: גם בסיסי
function railLabel(node) {
  const spans = [...(node.children || [])].filter((c) => c.tagName === "SPAN" || c.tagName === "STRONG");
  const last = spans[spans.length - 1];
  return last ? String(last.textContent || "").trim() : "";
}
function railIcon(node) {
  const svg = node.querySelector && node.querySelector("svg");
  return svg && svg.outerHTML ? svg.outerHTML : uiIcon("list");
}
function railKids(node) {
  const box = RAIL_KIDS[node.dataset && node.dataset.page] && document.getElementById(RAIL_KIDS[node.dataset.page]);
  if (!box || !railShown(box)) return [];
  return [...box.children].filter((c) => hasClass(c, "inventory-node") && railShown(c));
}
function railWithin(box, el) { for (let x = el; x; x = x.parentElement) if (x === box) return true; return false; }
/* קבוצות הפס: [ראשי: סקירה, סבב] · [מלאי: …] · [תשתית: …] · [ניהול: …] — הצמתים שיש להם דף, מתוך השרת הראשי */
function railModel() {
  const srv = document.getElementById("srvTA");
  if (!srv) return [];
  const out = [];
  let top = null;
  for (const el of srv.children || []) {
    if (!hasClass(el, "inventory-node") || !railShown(el)) continue;
    if (el.dataset && el.dataset.page) {
      if (!top) { top = { label: "ראשי", items: [] }; out.push(top); }
      top.items.push(el);
    } else if (hasClass(el, "group")) {
      top = null;
      const box = el.nextElementSibling;
      const items = box && railShown(box) ? [...box.children].filter((c) => hasClass(c, "inventory-node") && railShown(c) && c.dataset && c.dataset.page) : [];
      if (items.length) out.push({ label: railLabel(el), items });
    }
  }
  // ‏#3025: הקטע הזמני של התצוגה הבסיסית — קבוצה משלו בתחתית הפס
  const temp = document.getElementById("treeTemp"), tl = document.getElementById("treeTempList");
  const tempItems = temp && tl && typeof temp.hasAttribute === "function" && !temp.hasAttribute("hidden") ? [...(tl.children || [])].filter((c) => hasClass(c, "inventory-node")) : [];
  if (tempItems.length) out.push({ label: "מוצגות זמנית", items: tempItems });
  return out;
}
function railActive() { const srv = document.getElementById("srvTA"); return srv && srv.querySelector ? srv.querySelector(".inventory-node.active") : null; }
function railOwner(node, act) {
  if (!act) return false;
  if (node === act) return true;
  const box = RAIL_KIDS[node.dataset.page] && document.getElementById(RAIL_KIDS[node.dataset.page]);
  return !!box && railWithin(box, act);
}
function drawRail() {
  const rail = document.getElementById("rail");
  if (!rail || typeof rail.querySelector !== "function") return;   // בלי DOM מלא (טסטים)
  const act = railActive(), model = railModel();
  RAIL_NODES = [];
  // תחנת Tab אחת לפס (roving tabindex): האייקון המסומן, ואם אין — הראשון; חצים בתוכו
  const all = model.flatMap((g) => g.items), stop = Math.max(0, all.findIndex((n) => railOwner(n, act)));
  const groups = model.map((g) => `<div class="rgrp" role="group" aria-label="${esc(g.label)}">` + g.items.map((n) => {
    const i = RAIL_NODES.push(n) - 1, kids = railKids(n).length > 0;
    const own = railOwner(n, act), deep = own && act !== n, label = railLabel(n);
    const name = deep ? `${label}, נבחר: ${railLabel(act)}` : label;
    const al = n.dataset && (n.dataset.al === "err" || n.dataset.al === "warn") ? ` al-${n.dataset.al}` : "";   // ‏#3025
    return `<button type="button" class="ri${own ? " cur" : ""}${kids ? " kids" : ""}${al}" data-ri="${i}" tabindex="${i === stop ? 0 : -1}" aria-label="${esc(name)}"`
      + `${own ? (deep ? ' aria-current="location"' : ' aria-current="page"') : ""}${kids ? ' aria-haspopup="menu" aria-expanded="false" aria-controls="navFly"' : ""}>${railIcon(n)}</button>`;
  }).join("") + "</div>");
  const { cls: fcls, text: ftxt } = serverDotState(SERVER_HEALTH[""]);   // נדב 18/10: הנקודה של הראשי (הקופסה בתחתית העץ יצאה)
  rail.innerHTML = groups.join(`<div class="rsep" aria-hidden="true"></div>`)
    + `<div class="rfoot"><span class="rled" role="img" aria-label="${esc(ftxt)}" data-tipx="${esc(ftxt)}"><span class="led ${esc(fcls)}"></span></span></div>`;
}
function railMove(root, sel, from, delta) {
  const items = [...root.querySelectorAll(sel)];
  if (!items.length) return null;
  let i = items.indexOf(from);
  i = delta === "home" ? 0 : delta === "end" ? items.length - 1 : (i + delta + items.length) % items.length;
  items.forEach((b) => { b.tabIndex = -1; });
  items[i].tabIndex = 0; items[i].focus();
  return items[i];
}
const railNode = (btn) => RAIL_NODES[Number(btn && btn.dataset && btn.dataset.ri)];
/* לחיצה על אייקון = ניווט, תמיד (כמו ESXi) — לדף של הצומת, כמו הלחיצה עליו בעץ כשלא נמצאים בו */
function railGo(node) {
  const page = node.dataset.page;
  if (page === "machines") openMachinesPage();
  else if (page === "network") openNetwork(0);
  else node.click();
}
function railFocusNode(node) {
  const rail = document.getElementById("rail"), i = RAIL_NODES.indexOf(node);
  const b = i >= 0 && rail && rail.querySelector ? rail.querySelector(`.ri[data-ri="${i}"]`) : null;
  if (b && b.focus) { [...rail.querySelectorAll(".ri")].forEach((x) => { x.tabIndex = x === b ? 0 : -1; }); b.focus({ preventScroll: true }); }
  return b;
}

/* ---- tooltip: השהיה ראשונה 350ms, ומעבר בין אייקונים מיידי ("חימום"); מיד בפוקוס מקלדת ---- */
let NAV_TIP_T = 0, NAV_TIP_WARM = 0;
function showNavTip(el, now) {
  const tip = document.getElementById("navTip"), rail = document.getElementById("rail");
  if (!tip || !rail) return;
  clearTimeout(NAV_TIP_T);
  const run = () => {
    const n = railNode(el), act = railActive();
    let html = n ? esc(railLabel(n)) : esc(el.dataset.tipx || "");
    if (n && hasClass(el, "cur") && act && act !== n) html += `<small>› ${esc(railLabel(act))}</small>`;
    if (n && hasClass(el, "kids") && el.matches && el.matches(":focus-visible")) html += `<kbd>← תת-עמודים</kbd>`;
    tip.innerHTML = html;
    const r = el.getBoundingClientRect();
    tip.style.right = (window.innerWidth - rail.getBoundingClientRect().left + 6) + "px";
    tip.classList.add("show");
    tip.style.top = (r.top + r.height / 2 - tip.offsetHeight / 2) + "px";
    NAV_TIP_WARM = Date.now();
  };
  (now || Date.now() - NAV_TIP_WARM < 600) ? run() : (NAV_TIP_T = setTimeout(run, 350));
}
function hideNavTip() {
  clearTimeout(NAV_TIP_T);
  const tip = document.getElementById("navTip");
  if (!tip || !tip.classList) return;
  if (hasClass(tip, "show")) NAV_TIP_WARM = Date.now();
  tip.classList.remove("show");
}

/* ---- תפריט צף: תוספת לצמתים עם ילדים בלבד; הלחיצה על האייקון עצמו תמיד מנווטת ---- */
let NAV_FLY_FOR = null, NAV_FLY_OPEN_T = 0, NAV_FLY_CLOSE_T = 0;
function openNavFly(el, focusFirst) {
  const fly = document.getElementById("navFly"), rail = document.getElementById("rail");
  const n = railNode(el);
  if (!fly || !rail || !n) return;
  clearTimeout(NAV_FLY_OPEN_T); clearTimeout(NAV_FLY_CLOSE_T); hideNavTip();
  if (NAV_FLY_FOR && NAV_FLY_FOR !== el) NAV_FLY_FOR.setAttribute("aria-expanded", "false");
  NAV_FLY_FOR = el; el.setAttribute("aria-expanded", "true");
  const label = railLabel(n);
  fly.setAttribute("aria-label", label);
  const item = (k, i, parent) => {
    const here = !parent && hasClass(k, "active");
    return `<button type="button" class="fi${parent ? " parent" : ""}" role="menuitem" tabindex="-1" data-fi="${i}"${here ? ' aria-current="page"' : ""}>${railIcon(k)}<span>${esc(parent ? `כל ה${label}` : railLabel(k))}</span>${here ? `<span class="ck">כאן</span>` : ""}</button>`;
  };
  const kids = railKids(n);
  NAV_FLY_ITEMS = (n.dataset.page === "network" ? [] : [n]).concat(kids);
  const parentRow = n.dataset.page === "network" ? "" : item(n, 0, true) + "<hr>";
  const off = parentRow ? 1 : 0;
  fly.innerHTML = `<div class="fh" aria-hidden="true">${esc(label)}</div>${parentRow}${kids.map((k, i) => item(k, i + off)).join("")}`;
  const r = el.getBoundingClientRect();
  fly.style.right = (window.innerWidth - rail.getBoundingClientRect().left + 6) + "px";
  fly.classList.add("show");
  const top = Math.max(56, Math.min(r.top - 6, window.innerHeight - fly.offsetHeight - 42));
  fly.style.top = top + "px";
  fly.style.transformOrigin = `right ${r.top + r.height / 2 - top}px`;
  if (focusFirst) setTimeout(() => {
    const f = fly.querySelector(".fi[aria-current]") || fly.querySelector(".fi");
    if (f) { f.tabIndex = 0; f.focus(); }
  }, 10);
}
let NAV_FLY_ITEMS = [];
function closeNavFly(returnFocus) {
  clearTimeout(NAV_FLY_OPEN_T); clearTimeout(NAV_FLY_CLOSE_T);
  if (!NAV_FLY_FOR) return;
  const el = NAV_FLY_FOR; NAV_FLY_FOR = null;
  el.setAttribute("aria-expanded", "false");
  const fly = document.getElementById("navFly");
  if (fly && fly.classList) fly.classList.remove("show");
  if (returnFocus && el.focus) el.focus();
}
function scheduleNavFlyClose() { clearTimeout(NAV_FLY_OPEN_T); clearTimeout(NAV_FLY_CLOSE_T); NAV_FLY_CLOSE_T = setTimeout(() => closeNavFly(), 260); }

function wireRail() {
  const rail = document.getElementById("rail"), fly = document.getElementById("navFly"), tip = document.getElementById("navTip");
  if (!rail || !fly || !tip || !rail.addEventListener) return;
  tip.addEventListener("pointerenter", () => clearTimeout(NAV_TIP_T));
  tip.addEventListener("pointerleave", hideNavTip);
  fly.addEventListener("pointerenter", () => clearTimeout(NAV_FLY_CLOSE_T));
  fly.addEventListener("pointerleave", scheduleNavFlyClose);
  fly.addEventListener("click", (e) => {
    const b = e.target.closest(".fi");
    if (!b) return;
    const n = NAV_FLY_ITEMS[Number(b.dataset.fi)], owner = NAV_FLY_FOR && railNode(NAV_FLY_FOR);
    closeNavFly();
    if (!n) return;
    if (owner === n) railGo(n); else n.click();   // "כל המחשבים" = הדף; ילד = הלחיצה עליו בעץ
    if (e.detail === 0 && owner) railFocusNode(owner);
  });
  fly.addEventListener("keydown", (e) => {
    const b = e.target.closest(".fi");
    if (!b) return;
    if (e.key === "ArrowDown") railMove(fly, ".fi", b, 1);
    else if (e.key === "ArrowUp") railMove(fly, ".fi", b, -1);
    else if (e.key === "Home") railMove(fly, ".fi", b, "home");
    else if (e.key === "End") railMove(fly, ".fi", b, "end");
    else if (e.key === "Escape" || e.key === "ArrowRight") closeNavFly(true);
    else if (e.key === "Tab") { const o = NAV_FLY_FOR; closeNavFly(); if (o) o.focus(); return; }
    else return;
    e.preventDefault(); e.stopPropagation();
  });
  rail.addEventListener("pointerover", (e) => {
    const el = e.target.closest(".ri,.rled");
    if (!el || e.pointerType === "touch") return;
    if (hasClass(el, "kids")) {
      clearTimeout(NAV_FLY_CLOSE_T); clearTimeout(NAV_FLY_OPEN_T);
      if (NAV_FLY_FOR === el) return;
      NAV_FLY_OPEN_T = setTimeout(() => openNavFly(el), NAV_FLY_FOR ? 0 : 250);   // כוונה: 250ms; כבר פתוח — מעבר מיידי
      if (!NAV_FLY_FOR) showNavTip(el);
    } else { if (NAV_FLY_FOR) scheduleNavFlyClose(); showNavTip(el); }
  });
  rail.addEventListener("pointerout", (e) => {
    const el = e.target.closest(".ri,.rled");
    if (!el || el.contains(e.relatedTarget)) return;
    clearTimeout(NAV_FLY_OPEN_T);
    if (NAV_FLY_FOR) scheduleNavFlyClose();
    if (!tip.contains(e.relatedTarget)) setTimeout(() => { if (!tip.matches(":hover")) hideNavTip(); }, 120);
  });
  rail.addEventListener("click", (e) => {
    const el = e.target.closest(".ri");
    const n = railNode(el);
    if (!n) return;
    const wasOpen = NAV_FLY_FOR === el;
    closeNavFly(); hideNavTip();
    railGo(n);   // הלחיצה תמיד מנווטת
    const nb = railFocusNode(n);
    // במגע אין ריחוף: הרשימה נפתחת אחרי הניווט; בעכבר — נשארת פתוחה אם כבר הייתה
    if (nb && hasClass(nb, "kids") && (e.pointerType === "touch" || wasOpen)) openNavFly(nb);
  });
  rail.addEventListener("focusin", (e) => { const el = e.target.closest(".ri"); if (el && el.matches(":focus-visible")) showNavTip(el, true); });
  rail.addEventListener("focusout", (e) => { if (!fly.contains(e.relatedTarget)) { hideNavTip(); if (!rail.contains(e.relatedTarget)) closeNavFly(); } });
  rail.addEventListener("keydown", (e) => {
    const el = e.target.closest(".ri");
    if (!el) return;
    const k = e.key;
    if (k === "ArrowDown" || k === "ArrowUp" || k === "Home" || k === "End") {
      closeNavFly();
      const t = railMove(rail, ".ri", el, k === "ArrowDown" ? 1 : k === "ArrowUp" ? -1 : k === "Home" ? "home" : "end");
      if (t) showNavTip(t, true);
    } else if (k === "ArrowLeft" && hasClass(el, "kids")) openNavFly(el, true);   // RTL: ← = פנימה
    else if (k === "Escape") { if (NAV_FLY_FOR) closeNavFly(true); else hideNavTip(); }
    else return;
    e.preventDefault(); e.stopPropagation();
  });
  document.addEventListener("pointerdown", (e) => { if (NAV_FLY_FOR && !fly.contains(e.target) && !rail.contains(e.target)) closeNavFly(); });
  window.addEventListener("resize", () => { closeNavFly(); hideNavTip(); });
}
function paintRailFoot(cls, text) {
  const rail = document.getElementById("rail");
  const r = rail && rail.querySelector ? rail.querySelector(".rled") : null;
  if (!r || !r.setAttribute) return;
  r.setAttribute("aria-label", text); r.setAttribute("data-tipx", text);
  const l = r.querySelector(".led");
  if (l) l.className = "led " + cls;
}

/* ‏console-full.html: הפאנל נפתח בתוך הדוק — כותרת הדוק (משימות · N פעילות · סטטוס) בראש האזור הפתוח, והשורות מתחתיה.
   גובה הפאנל נמדד מהטבלה (עד 260px) ומועבר ל-CSS כ-‎--task-h; ‏body.tasks-open מזיז את הדוק מעל הפאנל. */
function syncTaskPanel() {
  try {   // ‏קוסמטי בלבד — בסביבה בלי DOM מלא (טסטים) לא נופלים
    const panel = document.getElementById("taskPanel");
    if (!panel || !panel.classList.contains("open")) return;
    const wrap = panel.querySelector(".table-wrap");
    const h = Math.max(96, Math.min(260, ((wrap && wrap.scrollHeight) || 0) + 2));
    document.body.style.setProperty("--task-h", h + "px");
  } catch (e) { /* no layout here */ }
}
/* נדב 17/10: הדוק סגור בכל כניסה. מה שהמשתמש פתח נזכר ב-sessionStorage — לאותו סשן בלבד (רענון), ו-showLogin מוחק. */
const DOCK_KEY = "imagesrv.dock.open";
function dockStore(v) { try { if (v) sessionStorage.setItem(DOCK_KEY, "1"); else sessionStorage.removeItem(DOCK_KEY); } catch (e) { /* העדפה בלבד */ } }
function toggleTaskPanel() {
  const panel = document.getElementById("taskPanel");
  panel.classList.toggle("open");
  const open = panel.classList.contains("open");
  document.body.classList.toggle("tasks-open", open);
  dockStore(open);
  syncTaskPanel();
}
function restoreTaskDock() {
  try {
    const panel = document.getElementById("taskPanel");
    if (sessionStorage.getItem(DOCK_KEY) === "1" && panel && !panel.classList.contains("open")) toggleTaskPanel();
  } catch (e) { /* בלי sessionStorage — סגור */ }
}

function activateTab(index) {
  currentTab = Number(index) || 0;
  const page = pages[current];
  if (!page) return;
  document.getElementById("content").innerHTML = layout(page, currentTab);
  const search = document.getElementById("globalSearch");
  if (search) search.value = searchQuery || "";
  if (current === "network") wireNetPage();
  wireRestoredPage();
  syncTreeToTab();   // apple-pending-4 · 2: העץ עוקב אחרי הלשונית
  if (typeof isoTabOpen === "function" && isoTabOpen()) loadIsos();   // ‏#404: הרשימה טרייה בכל פתיחה של "ISO"
  if (typeof sessionsTabOpen === "function" && sessionsTabOpen()) loadSessions();   // ‏#2552: הרשימה טרייה בכל פתיחה של "סשנים"
}

function refreshPage() {
  const page = pages[current];
  if (!page) return;
  if (page.load) { wireRestoredPage(); page.load(); }
  else renderCurrent();
  const search = document.getElementById("globalSearch");
  if (search) search.value = searchQuery || "";
  toast("הנתונים עודכנו");
}

/* ביקורת 10/10: כפתור "+ פעולה" בכותרת הגנרית נפתח לתפריט ריק בשרת המשנה (אין לו רשומה כאן). עכשיו הוא מצויר רק
   לעמוד שיש לו פעולות. */
const PAGE_ACTIONS = {
  images: [["אימג׳ חדש", "openCapture().catch(e => toast(e.message))"], ["קליטת אימג׳", "openImageIngest()"], ["אימות ספרייה", "scrubLibrary()"]],   // ‏#1303: POST /images/scrub
};
function openAction() {
  if (!isAdmin()) { selectPageById("images"); return; }
  const menu = document.getElementById("pageActionMenu");
  if (!menu) return;
  menu.innerHTML = (PAGE_ACTIONS[current] || []).map(([label, fn]) =>
    `<button type="button" role="menuitem" onclick="${fn};closeActionMenu()">${label}</button>`).join("");
  menu.style.display = "block";
  const btn = document.getElementById("pageActionBtn");
  if (btn) btn.setAttribute("aria-expanded", "true");
  const first = menu.querySelector("button");
  if (first && first.focus) first.focus();
}

function closeActionMenu() {
  const menu = document.getElementById("pageActionMenu");
  if (menu) menu.style.display = "none";
  const btn = document.getElementById("pageActionBtn");
  if (btn) btn.setAttribute("aria-expanded", "false");
}

/* מגירה: רוחב קבוע, כותרת + שורת משנה + X, לשוניות, ופס פעולות קבוע בתחתית.
   הבונים (imageDrawerHtml, machineDrawerHtml, storageDrawerHtml…) ממשיכים להחזיר מחרוזת אחת; drawerEnhance
   מחלק אותה בדפדפן אמיתי: .obj-sub -> שורת המשנה, .acts וה-foot -> הפס הקבוע, כל .sec אחרי הראשון -> לשונית. */
let drawerTab = 0;
function openDrawer(title, body, opts = {}) {
  closeSidebar();   // ‏#1300: עלה בעץ (אימג', מכונה) פותח מגירה — בחלון צר שכבת העץ נסגרת לפניה
  dialogRemember();
  drawerGeneration++;
  drawerTab = 0;
  document.getElementById("drawerTitle").textContent = title;
  const sub = document.getElementById("drawerSub");
  if (sub) sub.textContent = opts.sub || "";
  const meta = document.getElementById("drawerMeta");
  if (meta) meta.innerHTML = opts.meta || "";
  setDrawerBody(body);
  document.getElementById("drawer").classList.add("open");
  document.getElementById("detailBackdrop").classList.add("show");
  dialogFocusIn();
}

function setDrawerBody(html) {
  const body = document.getElementById("drawerBody");
  body.innerHTML = html;
  drawerEnhance(body);
}

function drawerEnhance(body) {
  const sub = document.getElementById("drawerSub"), tabs = document.getElementById("drawerTabs"), foot = document.getElementById("drawerFoot");
  if (tabs) { tabs.innerHTML = ""; tabs.hidden = true; }
  if (foot) { foot.innerHTML = ""; foot.hidden = true; }
  const root = body && body.firstElementChild;
  if (!root || !hasClass(root, "drw") || !body.appendChild || !tabs || !foot || !root.querySelector) return;   // לא בדפדפן אמיתי, או תוכן שאינו בונה-מגירה
  const kids = [...root.children];
  const objSub = kids.find((k) => hasClass(k, "obj-sub"));
  if (objSub && sub) { sub.innerHTML = objSub.innerHTML; objSub.remove(); }
  const acts = kids.find((k) => hasClass(k, "acts"));
  const last = kids[kids.length - 1];
  const tail = last && last !== acts && /border-top/.test(last.getAttribute("style") || "") ? last : null;
  const boxes = [acts, tail].filter(Boolean);
  const buttons = boxes.flatMap((box) => [...box.querySelectorAll("button, a.btn")]);
  const isDanger = (b) => hasClass(b, "danger"), isPrimary = (b) => hasClass(b, "primary");
  const ordered = [...buttons.filter(isDanger), ...buttons.filter((b) => !isDanger(b) && !isPrimary(b)), ...buttons.filter(isPrimary)];
  ordered.forEach((b, i) => {
    b.classList.remove("sm");
    if (isDanger(b)) b.classList.add("ghost-dng");
    if (i > 0 && !isDanger(b) && isDanger(ordered[i - 1])) { const sp = document.createElement("span"); sp.className = "n-hint"; foot.appendChild(sp); }
    foot.appendChild(b);
  });
  // ‏לא מאבדים תוכן: מה שנשאר בקופסה אחרי שהכפתורים עברו לשורת הפעולות (הסבר, "בקרוב", תווית WoL) נשאר בגוף; רק קופסה ריקה נמחקת.
  boxes.forEach((box) => { if (!box.children.length && !String(box.textContent || "").trim()) box.remove(); });
  if (!ordered.length || ordered.every(isDanger)) {
    const sp = document.createElement("span"); sp.className = "n-hint"; foot.appendChild(sp);
    const close = document.createElement("button"); close.type = "button"; close.className = "btn primary"; close.textContent = "סגור";
    close.onclick = () => closeDrawer(); foot.appendChild(close);
  }
  foot.hidden = false;
  const blocks = [...root.children].filter((k) => k.firstElementChild && hasClass(k.firstElementChild, "sec"));
  const extra = blocks.slice(1);
  if (!extra.length) return;
  const overview = document.createElement("div");
  overview.className = "n-pane page drw";
  [...root.children].filter((k) => !extra.includes(k)).forEach((k) => overview.appendChild(k));
  const panes = [overview], labels = ["סקירה"], counts = [""];
  extra.forEach((blk) => {
    const heading = blk.firstElementChild;
    labels.push(heading.textContent.trim()); heading.remove();
    counts.push(heading.getAttribute("data-cnt") || "");   // ‏#1300: מונה בלשונית ("מחיצות 3")
    blk.classList.add("n-pane", "page", "drw"); panes.push(blk);   // #3185: הפאנים יצאו מ-.page.drw ואיבדו את עיצוב ציר הזמן, הקבוצות והמפתח-ערך
  });
  body.innerHTML = "";
  panes.forEach((pn, i) => { pn.setAttribute("role", "tabpanel"); pn.id = "dpn" + i; body.appendChild(pn); });
  labels.forEach((label, i) => {
    const t = document.createElement("button");
    t.type = "button"; t.className = "n-tab"; t.setAttribute("role", "tab"); t.id = "dtb" + i; t.textContent = label;
    if (counts[i]) { const n = document.createElement("small"); n.textContent = counts[i]; t.appendChild(n); }
    t.setAttribute("aria-controls", "dpn" + i);
    t.onclick = () => selectDrawerTab(i);
    t.onkeydown = (e) => {
      const d = e.key === "ArrowLeft" ? 1 : e.key === "ArrowRight" ? -1 : 0;   // RTL: חץ שמאלה = הבא
      if (!d) return;
      e.preventDefault();
      const n = (i + d + labels.length) % labels.length;
      selectDrawerTab(n); document.getElementById("dtb" + n).focus();
    };
    tabs.appendChild(t);
  });
  tabs.hidden = false;
  selectDrawerTab(Math.min(drawerTab, labels.length - 1));
}

function selectDrawerTab(i) {
  drawerTab = i;
  document.querySelectorAll("#drawerTabs .n-tab").forEach((t, j) => {
    // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
    t.setAttribute("aria-selected", String(i === j)); t.tabIndex = i === j ? 0 : -1;
    const pane = document.getElementById("dpn" + j);
    if (pane) pane.hidden = i !== j;
  });
}

function closeDrawer() {
  drawerGeneration++;
  const wasOpen = hasClass(document.getElementById("drawer"), "open");
  document.getElementById("drawer").classList.remove("open");
  document.getElementById("detailBackdrop").classList.remove("show");
  if (wasOpen) dialogRestoreFocus();
}

// F06: החלון נפתח/נסגר במצבי CSS (class "show"), לא ב-display. הניקוי של
// sheet-mode וה-form ממתין לסוף ה-fade כדי שהתוכן לא יתחלף בזמן שהוא דוהה,
// ופתיחה חוזרת באמצע מבטלת אותו.
const MODAL_CLOSE_MS = 260;
let modalCleanupTimer = null;

/* ביקורת ממשק 10/10: modal / sheet / מגירה הם דיאלוג. הפוקוס עובר פנימה בפתיחה, Tab נשאר בתוכו,
   ובסגירה חוזר לכפתור שפתח. לפני זה: ב-modal ובמגירה הפוקוס נשאר בעמוד שמאחורי ה-scrim, Tab המשיך
   דרך העמוד, ואחרי סגירה הפוקוס נפל לשורש העץ. */
let dialogOpener = null;
const hasClass = (el, name) => !!(el && el.classList && el.classList.contains && el.classList.contains(name));
const DIALOG_FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';
function dialogRoot() {
  if (hasClass(document.getElementById("modal"), "show")) {
    const form = document.getElementById("sheet");
    return form && !hasClass(form, "hidden") ? form : document.getElementById("modalBox");
  }
  const drawer = document.getElementById("drawer");
  return hasClass(drawer, "open") ? drawer : null;
}
function dialogFocusables(root) {
  return [...root.querySelectorAll(DIALOG_FOCUSABLE)].filter((e) => e.offsetParent !== null);
}
function dialogRemember() {
  const active = document.activeElement;
  if (active && active !== document.body && !dialogRoot()) dialogOpener = active;   // חלון על חלון: נשמר הראשון
}
function dialogFocusIn() {
  if (typeof requestAnimationFrame !== "function") return;
  requestAnimationFrame(() => {
    const root = dialogRoot();
    if (!root || root.contains(document.activeElement)) return;   // sheet() כבר פוקס על השדה הראשון
    const first = root.querySelector(".modal-b input,.modal-b select,.modal-b textarea,#modalOk") || root;
    if (first.focus) first.focus();
  });
}
function dialogRestoreFocus() {
  if (dialogRoot()) return;   // עדיין יש חלון פתוח
  const opener = dialogOpener;
  dialogOpener = null;
  if (opener && opener.isConnected !== false && opener.focus) opener.focus();
}
