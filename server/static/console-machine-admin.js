"use strict";
async function submitAddMachine() {
  try {
    if (MCH.amTab === 1) {
      const r = await post("/machines/import", { group_id: $("#am-pgroup").value, text: $("#am-text").value });
      closeModal();
      dhcpNotice(r) || toast(`נשמרו ${r.saved}. נדחו ${(r.rejected || []).length}.`);
    } else {
      const name = $("#am-name").value, mac = $("#am-mac").value, group_id = $("#am-group").value;
      if (!name.trim() || !mac.trim() || !group_id) { toast("נדרשים שם, קבוצה ו-MAC"); return; }
      const r = await post("/machines", { mac, name, group_id });
      closeModal();
      dhcpNotice(r) || toast("המחשב נוסף");
    }
    await loadMachines();
  } catch (e) { toast(e.message); }
}
function openNewMachine() { openAddMachine({}); }   // הסקירה (homeAttention) קוראת לזה
function addGroupSheet() {
  if (!isAdmin() || !classroomsOn()) return;
  sheet({
    title: "כיתה חדשה", sub: "כל כיתה היא קבוצה. השם חופשי — עברית, אנגלית או מספרים.",
    fields: [
      { id: "label", label: "שם הכיתה", placeholder: "למשל: כיתה 303 — סייבר" },
      { id: "id", label: "מזהה קצר באנגלית (לא חובה — נגזר מהשם)", placeholder: "LAB303", dir: "ltr" },
    ],
    submitLabel: "צור כיתה",
    onSubmit: async (v) => { const short = v.id.trim().replace(/^grp_/i, ""); await post("/groups", { id: short ? "grp_" + short : "", label: v.label, role: "classroom" }); await loadMachines(); },
  });
}
function renameGroup(gidEnc) {
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  const g = (GROUPS || []).find((x) => x.id === gid); if (!g || !isAdmin()) return;
  sheet({ title: "שינוי שם הכיתה", fields: [{ id: "label", label: "השם החדש", value: g.label }],
    onSubmit: async (v) => { await put(`/groups/${encodeId(g.id)}`, { label: v.label }); await loadMachines(); } });
}
function deleteGroup(gidEnc) {
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  const g = (GROUPS || []).find((x) => x.id === gid); if (!g || !isAdmin()) return;
  const n = (MACHINES || []).filter((m) => machineGroupId(m) === g.id).length;
  /* ‏#1016: הכיתה אינה נמחקת עם מחשביה — השרת מסרב; לא מציגים חלון שמבטיח אחרת. */
  if (n > 0) { toast(`בכיתה יש ${n} מחשבים — העבירו או הסירו אותם לפני מחיקת הכיתה`, 6000, "err"); return; }
  sheet({ title: "למחוק את הכיתה?", sub: g.label, danger: true, submitLabel: "מחק את הכיתה",
    note: impactList([["b", "הכיתה ריקה ותימחק"]]),
    onSubmit: async () => { await del(`/groups/${encodeId(g.id)}`); MACHINES_CLASS = null; await loadMachines(); } });
}

/* ---------- #954 גל 5: בריאות ושירותים — טבלת בדיקות + גרסה ועדכון ----------
   docs/design/console-redesign/health.md. בדיקות ועדכון בלבד: המתגים (מוניטור,
   DHCP) עברו לדף הפורטים (הכרעת נדב 17/09 06:12). חמישה מצבים,
   חמישה צבעים — "לא נבדק" לעולם לא ירוק (עיקרון 5). */
const HEALTH_STATES = { ok: ["ok", "תקין"], info: ["info", "מידע"], warn: ["warn", "אזהרה"], bad: ["err", "תקלה"], off: ["", "כבוי"], not_applicable: ["", "לא ישים"], unknown: ["unk", "לא נבדק"] };
function healthStatusClass(state) { return (HEALTH_STATES[state] || HEALTH_STATES.unknown)[0]; }
function healthStatusLabel(state) { return HEALTH_STATES[state] ? HEALTH_STATES[state][1] : (state || "—"); }
/* שורות דינמיות למכונה (agent_loop:<mac>, off_vlan:<mac>) מקובצות תחת שורת-קבוצה
   מיד אחרי שורת הסיכום שלהן (interfaces.md §10–11). */
const HEALTH_GROUPS = [["agent_loop:", "לולאות אתחול", "agent_loops"], ["off_vlan:", "מכונות בוילן זר", "off_vlan"],
  ["storage_", "אחסון — מיקומים", "storage_summary"]];   // ‏#1066: שורה לכל מיקום (storage_<id>), בלי שורת סיכום → קבוצה בסוף
/* עמודת "פעולה": לאן הולכים לטפל — הדף שבו יושב מה שנבדק. אין ב-/health שדה
   "איך מתקנים"; ה-detail של השרת כבר נושא את ההוראה ("הריצו את המתקין"). */
/* ‏#3029: "רשת הפצה" שלא הוגדרה — אין לה לשונית, ויעד שאמור היה להגיע אליה פותח את חלון ההגדרה. */
const deployGoto = () => (netDeployUnset() ? ["הגדר רשת הפצה", "netPickDeploy()"] : ["רשת הפצה", "openNetwork(2)"]);
const HEALTH_GOTO = { get deploy_net() { return deployGoto(); }, get dhcp_port() { return deployGoto(); }, tftp_port: ["שירותים", "selectPageById('ports')"], get dnsmasq() { return deployGoto(); },
  server: ["שירותים", "selectPageById('ports')"], chunk_sender: ["שירותים", "selectPageById('ports')"], nics: ["חיבורים פיזיים", "openNetwork(1)"],
  agent_loops: ["מחשבים", "machines"], off_vlan: ["מחשבים", "machines"] };
let healthError = "", HEALTH_AT = "";
let HEALTH_UPDATE = null, UPDATE_STATUS = null, UPDATE_CHECK = null, updateError = "";
function clockNow(now = Date.now()) { return fmtClock(new Date(now).toISOString()); }   // #1933: שעון השרת, לא הדפדפן

function healthRow(c, grouped = false) {
  let act = "";
  if (grouped && String(c.id).startsWith("storage_")) {
    act = UI.acts([["פתח באחסון", "selectPageById('storage')"]]);
  } else if (grouped) {
    const mac = String(c.id).slice(String(c.id).indexOf(":") + 1);
    if (findMachine(mac)) act = UI.acts([["פרטים", `openMachineDetail('${encodeId(mac)}')`]]);
  } else if (c.id === "grub_password" && c.state === "warn" && !SERVER_CTX) {
    // ‏#2454: להציג, לשמור מחוץ לשרת, "שמרתי". שרת משנה — מהקונסולה שלו (הנתיבים אינם בערוץ בין השרתים).
    act = UI.acts([["הצג סיסמה", "grubPasswordSheet()"], ["שמרתי", "grubPasswordSavedSheet()"]]);
  } else if (Array.isArray(c.actions) && c.actions.length && isAdmin() && !SERVER_CTX) {
    // ‏#3064 (K13): "להדליק" רק לשירות מהרשימה הסגורה של השרת (TFTP, HTTP); DHCP ו-dnsmasq אינם מקבלים כפתור
    // הדלקה שמפעילה מחדש את dnsmasq מושבתת כשיש סבב או גל חיים: טקסט עם הסיבה, בלי כפתור
    const on = c.actions.filter((a) => !a.disabled), off = c.actions.filter((a) => a.disabled);
    act = (on.length ? UI.acts(on.map((a) => [a.label_he, `brainServiceStart('${encodeId(a.id)}')`])) : "")
      + off.map((a) => `<span class="muted">${esc(a.label_he)} — ${esc(a.reason_he || "")}</span>`).join(" ");
  } else if (HEALTH_GOTO[c.id]) {
    act = UI.acts([[HEALTH_GOTO[c.id][0] + " ←", HEALTH_GOTO[c.id][1]]]);
  }
  return [`<span class="name${grouped ? " grp-kid" : ""}">${esc(c.label)}</span>`,
    UI.pill(healthStatusClass(c.state), healthStatusLabel(c.state)),
    healthDetailHtml(c), act];
}
/* ‏#3064 (K13): המפעיל לוחץ "להדליק" בשורת "שירותי השרת שהסבב צריך". השרת מדליק רק מהרשימה הסגורה, ורק שירות שנמדד כבוי,
   ומאמת מהסוקט אחרי. התוצאה בשמה: "הודלק" רק כשהסוקט מאזין. */
async function brainServiceStart(idEnc) {
  try {
    const got = await post(`/brain/services/${idEnc}/start`);
    toast(got.ok ? "הודלק" : `לא הודלק: ${got.detail || "הסוקט עדיין לא מאזין"}`, got.ok ? 2600 : 6000, got.ok ? "" : "err");
  } catch (e) { toast("לא הודלק: " + e.message, 6000, "err"); }
  await loadHealth();
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
brainServiceStart = guarded("brainServiceStart", brainServiceStart);
/* ‏#1300 (console-full.html P.health): שורה קצרה. טקסט גולמי באנגלית (נתיב, שגיאת מערכת) לא
   נכנס לשורה — במקומו שורה עברית קצרה לפי המצב, והטקסט המלא מאחורי "פרטים". משפט עברי ארוך
   נחתך בסימן " — " הראשון, והמשכו ב"פרטים". מה שהשרת אמר אינו נמחק — רק מקופל. */
const HEALTH_SHORT = { ok: "תקין", info: "מידע", warn: "דורש בדיקה", bad: "נמצאה תקלה", off: "כבוי", not_applicable: "לא ישים", unknown: "לא נבדק" };
function healthDetailHtml(c) {
  const d = String(c.detail || "");
  if (!d) return "";
  const raw = isRawTechnical(d) || isSystemDiagnostic(d);
  const short = raw ? (HEALTH_SHORT[c.state] || "פרטים") : d.split(" — ")[0];
  if (short === d) return `<span class="wrap">${esc(d)}</span>`;
  const full = raw ? `<code dir="ltr">${esc(d)}</code>` : `<div>${esc(d)}</div>`;
  return `<span class="wrap">${esc(short)}</span><details class="tech"><summary>פרטים</summary>${full}</details>`;
}
/* מה שלא תקין, מחוץ לטבלה המלאה (console-full.html "תקלות פתוחות"): תקלה, אזהרה, ו"לא נבדק" — כל אחד
   בשמו. ריק אמיתי = כל הבדיקות נבדקו ואף אחת לא בתקלה; בדיקה שלא נבדקה אינה "אין תקלות" (עיקרון 5). */
function healthOpenCard(checks) {
  const open = checks.filter((c) => ["bad", "warn", "unknown"].includes(c.state));
  const rank = { bad: 0, warn: 1, unknown: 2 };
  const body = open.length
    ? UI.datagrid({ columns: ["בדיקה", "מצב", "הסיבה", ""], rows: open.slice().sort((a, b) => rank[a.state] - rank[b.state]).map((c) => healthRow(c)) })
    : UI.empty("אין תקלות — כל הבדיקות נבדקו ואף אחת לא נכשלה.");
  return UI.card({ title: "תקלות פתוחות", small: open.length ? `${open.length} דורשות מבט` : "", body, flush: open.length > 0 });
}
function healthKpis(checks) {
  const n = (s) => checks.filter((c) => c.state === s).length;
  return `<div class="c12 kpis">` + [
    UI.kpi({ cls: n("ok") ? "ok" : "", label: "תקינים", value: n("ok") }),
    UI.kpi({ cls: n("warn") ? "warn" : "", label: "באזהרה", value: n("warn") }),
    UI.kpi({ cls: n("bad") ? "err" : "", label: "תקלות", value: n("bad") }),
    // ‏#1300: שלושה KPI כמו המוקאפ. "לא נבדקו" נשאר רק כשיש כאלה — "לא נבדק" אינו תקין (עיקרון 5);
    // כבויים / לא ישימים — בשורות עצמן.
    n("unknown") ? UI.kpi({ cls: "warn", label: "לא נבדקו", value: n("unknown") }) : "",
  ].join("") + `</div>`;
}

function healthRows(checks) {
  const kids = new Map(HEALTH_GROUPS.map(([p]) => [p, []]));
  const prefixOf = (c) => (HEALTH_GROUPS.find(([p]) => String(c.id).startsWith(p)) || [null])[0];
  for (const c of checks) if (prefixOf(c)) kids.get(prefixOf(c)).push(c);
  const rows = [];
  const groupBlock = ([p, label]) => {
    const list = kids.get(p);
    if (!list.length) return;
    rows.push({ html: `<tr class="group"><td colspan="4">${esc(label)} · ${list.length}</td></tr>` });
    list.forEach((c) => rows.push(healthRow(c, true)));
    kids.set(p, []);
  };
  for (const c of checks) {
    if (prefixOf(c)) continue;
    rows.push(healthRow(c));
    const g = HEALTH_GROUPS.find(([, , summary]) => summary === c.id);
    // @ts-ignore -- #4187: a tuple the signature wants, an array that is passed
    if (g) groupBlock(g);
  }
  HEALTH_GROUPS.forEach(groupBlock);   // ילדים בלי שורת סיכום — בסוף, עדיין מקובצים
  return rows;
}

/* ‏#1301: "היום ב-14:05" / "ב-12/10/2026 14:05" — חותמת השרת. */
function updateWhen(ts) {
  if (!ts) return "";
  return isToday(ts) ? `היום ב-${fmtClock(ts)}` : `ב-${fmtDate(ts)} ${fmtClock(ts)}`;
}
function updateStatusHtml(status) {
  if (!status || !status.state || status.state === "idle") return "";
  const v = (t) => `<span class="mono">${esc(t)}</span>`;
  const stages = status.stages || {};
  // ‏#1301 (המוקאפ, "הגדרות" אחרי): שלוש תוצאות בשם — חתימה נדחתה, הוחזר, עודכן ואומת.
  if (status.state === "failed" && status.reason === "signature")
    return UI.note("err", `העדכון ל-${v(status.tag)} נדחה ${esc(updateWhen(stages.verify || status.started_at))}: הגרסה לא חתומה. השרת ממשיך על ${status.from ? v(status.from) : "הגרסה הקודמת"}.`);
  if (status.state === "failed" && status.reason === "rollback")
    return UI.note("err", `העדכון ל-${v(status.tag)} נכשל ${esc(updateWhen(stages[status.stage] || status.started_at))} והשרת חזר ל-${status.from ? v(status.from) : "הגרסה הקודמת"}. הפירוט ביומן הפעולות.`);
  if (status.state === "failed") return UI.status("err", `העדכון ל-${status.tag} נכשל: ${status.error || ""}`);
  // ‏#1334: עודכן ואומת, אבל רכיב לא הותקן (למשל "עדכון ב-VM לא זמין") — לפני ה"עודכן" הירוק.
  if (status.state === "done" && status.verified && status.warning)
    return UI.note("warn", `עודכן ל-${v(status.tag)} ואומת — אבל ${esc(status.warning)}`);
  if (status.state === "done" && status.verified && status.stage === "done")
    return UI.note("ok", `עודכן${status.from ? ` מ-${v(status.from)}` : ""} ל-${v(status.tag)} ${esc(updateWhen(stages.done))}${status.by ? ` על ידי ${esc(status.by)}` : ""} · אומת: השרת ענה עם הגרסה החדשה.`);
  if (status.state === "running" && !status.verified) return UI.status("run", `העדכון ל-${status.tag} הופעל — ממתין לאתחול השרת. הראיה החיובית: גרסת השרת אחרי האתחול תואמת את התג.`);
  if (status.state === "done" && status.verified) return UI.status("ok", `אומת: השרת רץ על ${status.tag}.`);
  return "";
}

/* ‏#1000: "היום HH:MM" / "dd/mm/yyyy HH:MM" מחותמת ISO של השרת. */
function fmtWhenShort(ts) {
  if (!ts) return "";
  return isToday(ts) ? `היום ${fmtClock(ts)}` : `${fmtDate(ts)} ${fmtClock(ts)}`;
}
/* ‏#1000: שורת "בדיקה אחרונה" — מ-/update.last_check (השרת זוכר), לא מהסשן.
   ‏null = מעולם לא נבדק בשרת הזה. "הבדיקה נכשלה" (reason) ≠ "אין חדש". */
/* ‏#1301: הבדיקה נשמרה על הגרסה הקודמת, ומאז עודכנו בדיוק אליה — "יש עדכון" כבר אינו נכון. */
function updateCheckOnLatest(u, c) {
  return !!(c && c.latest && u && u.current && String(u.current).split("-")[0] === c.latest);
}
function updateLastCheckText(u) {
  if (UPDATE_CHECK && UPDATE_CHECK.failed) return `${UPDATE_CHECK.at} — ${UPDATE_CHECK.reason}`;   // הבקשה עצמה נכשלה — לא נשמרה בשרת
  const c = u && u.last_check;
  if (!c) return "מעולם לא נבדק בשרת הזה";
  const onLatest = updateCheckOnLatest(u, c);
  const what = c.available && !onLatest ? `יש עדכון: ${c.current || "?"} → ${c.latest} · חתימה: ${signatureText(c.signature)}`
    : onLatest ? `כבר על הגרסה העדכנית (${u.current})`
    : c.latest ? `כבר על הגרסה העדכנית (${c.current})` : (c.message || (c.reason ? `הבדיקה נכשלה: ${c.reason}` : "לא נמצאה גרסה חדשה יותר"));
  return `${fmtWhenShort(c.at)} — ${what}`;
}

/* ‏#1277: חתימת התג החדש. שלושה מצבים, ו"לא נבדק" אינו "לא חתום" — וגם בדיקה
   שנשמרה לפני שהשדה היה (signature חסר) היא "לא נבדק", לא "חתום". */
const SIGNATURE_TEXT = { signed: "חתום", unsigned: "לא חתום", unchecked: "לא נבדק" };
function signatureText(sig) {
  return SIGNATURE_TEXT[sig && sig.state] || SIGNATURE_TEXT.unchecked;
}

function updateLastCheckHtml(u) {
  const main = esc(updateLastCheckText(u));
  const c = u && u.last_check;
  const detail = c && (c.detail || (c.available && !updateCheckOnLatest(u, c) && c.signature && c.signature.detail));
  return detail
    ? `${main}<small class="muted" style="display:block;margin-top:4px">${esc(detail)}</small>`
    : main;
}

/* ‏#1300/#1301 (סידור 17/10): מתחת לשורות של "עדכונים ותחזוקה" — הודעה על גרסה חדשה (עם החתימה), תוצאת העדכון
   האחרון, וכפתורי החלה/חזרה. רק כשיש מה להציג; "גרסה מותקנת" ו"בדיקה אחרונה" הן שורות. */
function updateActionsHtml() {
  if (updateError || !HEALTH_UPDATE || !HEALTH_UPDATE.enabled) return "";
  const u = HEALTH_UPDATE;
  const st = updateStatusHtml(UPDATE_STATUS);
  const canApply = UPDATE_CHECK && UPDATE_CHECK.available && UPDATE_CHECK.latest;
  // ‏#1273: עדכון שרץ (ועוד לא אומת) — אין החלה/חזרה נוספת; השרת גם מחזיר 409.
  const busy = UPDATE_STATUS && UPDATE_STATUS.state === "running" && !UPDATE_STATUS.verified
    ? ` disabled title="עדכון ל-${esc(UPDATE_STATUS.tag || "")} רץ — ממתינים לאתחול השרת"` : "";
  // ‏#1277: תג שנבדק ואינו חתום — השרת יסרב לו (server-upgrade.sh); "לא נבדק" נשאר לחיץ, והשרת מכריע.
  const unsigned = canApply && UPDATE_CHECK.signature && UPDATE_CHECK.signature.state === "unsigned"
    ? ` disabled title="התג ${esc(UPDATE_CHECK.latest)} אינו חתום במפתח השחרור — השרת יסרב לעדכן אליו"` : "";
  const btns = [
    canApply ? `<button class="btn primary"${unsigned || busy} onclick="confirmUpdateApply(UPDATE_INFO.latest)">החל עדכון ${esc(UPDATE_CHECK.latest)}</button>` : "",
    u.previous ? `<button class="btn danger"${busy} onclick="confirmUpdateRevert(UPDATE_INFO.previous)">חזור ל-${esc(u.previous)}</button>` : "",
  ].join("");
  const sig = canApply ? UPDATE_CHECK.signature : null;
  const found = canApply ? UI.note("info", `קיימת גרסה חדשה: <b class="mono">${esc(UPDATE_CHECK.latest)}</b>${UPDATE_CHECK.at ? ` · נבדק ${esc(fmtWhenShort(UPDATE_CHECK.at))}` : ""} · חתימה: ${esc(signatureText(sig))}`
    + (sig && sig.detail ? `<small class="muted" style="display:block;margin-top:4px">${esc(sig.detail)}</small>` : "")) : "";
  // ‏#2469: גרסה גבוהה יותר שאינה חתומה (או שלא נבדקה) — לא מוצעת, ומוצגת כאזהרה ליד ההצעה החתומה.
  const skipped = canApply && Array.isArray(UPDATE_CHECK.skipped) ? UPDATE_CHECK.skipped : [];
  const warn = skipped.length ? UI.note("warn", `לא מוצעת — גרסה חדשה יותר שלא אומתה כחתומה במפתח השחרור: `
    + skipped.map((s) => `<b class="mono">${esc(s.tag)}</b> (${esc(signatureText(s))})`).join(", ")) : "";
  if (!found && !st && !btns) return "";
  return `<div class="mupd">${found}${warn}${st ? `<div class="mupd-st">${st}</div>` : ""}${btns ? `<div class="macts">${btns}</div>` : ""}</div>`;
}
/* ‏#1301: "מעודכן" — רק כשהעדכון האחרון אומת **וגם** הבדיקה האחרונה לא מצאה גרסה חדשה ממנו. */
function updateUpToDate() {
  const s = UPDATE_STATUS, lc = HEALTH_UPDATE && HEALTH_UPDATE.last_check;
  return !!(s && s.state === "done" && s.verified && s.stage === "done" && lc && lc.latest === s.tag);
}

/* ‏#1128: "הורד גיבוי הגדרות" — tar.gz של ה-DB (עותק עקבי) ושאר תיקיית
   הנתונים, בלי אימג'ים. הארכיון מכיל סודות (סיסמאות מגובבות, סודות MFA,
   מפתח התעודה) — ולכן אזהרה לפני ההורדה, לא אחריה. */
function confirmSettingsBackup() {
  sheet({
    title: "הורדת גיבוי הגדרות",
    sub: "הקובץ מכיל סודות: סיסמאות מגובבות, סודות MFA ומפתח התעודה. לשמור אותו כמו סיסמה — לא בתיקייה משותפת ולא במייל. האימג'ים אינם בפנים (הם בתיקיית האימג'ים ומגובים בנפרד).",
    submitLabel: "הורד",
    onSubmit: async () => {
      if (secondaryReadOnly()) throw new Error(SECONDARY_READ_ONLY);   // ‏#1179: הגיבוי היה של הראשי
      const a = document.createElement("a");
      a.href = "/api/console/update/backup";
      document.body.appendChild(a); a.click(); a.remove();
    },
  });
}

/* ‏#1914: הדיסק-און-קי לשיכפול בלי שרת — ההורדה; מ-#1920 הכפתור בעמוד "דיסק-און-קי" בתשתית (usbstick.js). "לא נקרא" (הבקשה נכשלה) ≠ "לא נבנה בשרת הזה" (עיקרון 5). */
let USB_CLONE = null, usbCloneError = "";
async function loadUsbClone() {
  try { USB_CLONE = await api("/usb-clone"); usbCloneError = ""; } catch (e) { USB_CLONE = null; usbCloneError = e.message; }
}
function usbCloneSheet() {
  const u = USB_CLONE;
  if (!u || !u.available) return;
  sheet({
    title: "הורדת דיסק-און-קי לשיכפול",
    sub: `\u2066${u.file}\u2069 · ${ltrPlain(Math.round(u.size / 1048576) + " MB")}${u.built_at ? " · נבנה " + fmtDate(u.built_at) : ""}. ` +
         `לפני הצריבה ודאו שה-SHA256 של הקובץ שהורד הוא: ${u.sha256}. ` +
         "צורבים ב-Rufus במצב DD (\"DD Image\") — זו הדרך שנבדקה; balenaEtcher נכשל בשטח. הצריבה מוחקת את כל מה שעל הדיסק-און-קי. כל גרסה דורשת הורדה וצריבה מחדש.",
    submitLabel: "הורד",
    onSubmit: async () => {
      const a = document.createElement("a");
      a.href = "/api/console/usb-clone/download";
      document.body.appendChild(a); a.click(); a.remove();
    },
  });
}

async function healthUpdateCheck() {
  try {
    const r = await post("/update/check", {});
    // ‏#1000: התשובה היא המסמך שהשרת שמר (עם `at` שלו) — אותו דבר ש-GET /update יחזיר.
    UPDATE_CHECK = r;
    if (HEALTH_UPDATE) HEALTH_UPDATE.last_check = r;
    UPDATE_INFO.latest = r.latest;
  } catch (e) {
    // הבקשה לשרת נכשלה (404 מתג כבוי / רשת): לא נשמר בשרת, ולכן שעון הדפדפן
    // ובשם — "הבדיקה נכשלה" ≠ "אין חדש" (עיקרון 5)
    UPDATE_CHECK = { at: clockNow(), available: false, latest: null, failed: true, reason: "הבדיקה נכשלה: " + e.message };
    toast(e.message);
  }
  if (current === "settings") renderCurrent();
}

function health() {
  if (!HEALTH && !healthError) return pagePlaceholder();
  const checks = Array.isArray(HEALTH) ? HEALTH : [];
  const n = (s) => checks.filter((c) => c.state === s).length;
  let pill;
  if (!HEALTH) pill = UI.pill("err", "לא נקרא");
  else if (!checks.length) pill = UI.pill("", "אין בדיקות");
  else if (n("bad")) pill = UI.pill("err", "תקלה");
  else if (n("warn")) pill = UI.pill("warn", "אזהרה");
  else if (n("unknown")) pill = UI.pill("warn", "לא נבדק");
  else if (n("off")) pill = UI.pill("", "חלק כבוי");
  else if (n("not_applicable")) pill = UI.pill("", "חלק לא ישים");
  else pill = UI.pill("ok", "הכל תקין");
  // ‏#1300 (console-full.html P.health): משנה קצרה — כמה בדיקות ומתי; הספירה לפי מצב — ב-KPI.
  const sub = HEALTH
    ? [`${checks.length} בדיקות`, HEALTH_AT ? `נבדק ${HEALTH_AT}` : "זמן המדידה לא נמסר"].map(esc).join(" · ")
    : `<span title="/health">בריאות השרת לא נקראה</span>: ${esc(healthError)}`;
  const actions = `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "תשתית" }, { label: "בריאות ושירותים" }],
    icon: "t-health", name: "בריאות ושירותים", sub, pill, actions, compact: true });
  const body = !HEALTH
    ? UI.note("err", `לא הצלחתי לקרוא את הבדיקות: ${esc(healthError)}`)
    : UI.datagrid({ columns: ["בדיקה", "מצב", "פירוט", ""], rows: healthRows(checks), empty: "אין בדיקות — השרת החזיר רשימה ריקה" });
  const checksCard = UI.card({ title: "בדיקות", body, flush: !!HEALTH && checks.length > 0 });
  return `<div class="page aligned">${header}<div class="body">${HEALTH ? healthKpis(checks) : ""}${checksCard}${HEALTH ? healthOpenCard(checks) : ""}</div></div>`;
}

/* ‏#1933: "YYYY-MM-DD HH:MM:SS" / "HH:MM:SS" באזור התצוגה (‏zoneParts); מה שאינו חותמת — כפי שהוא. */
function fmtWhen(ts) {
  const s = String(ts || "");
  if (!s) return "—";
  const ms = tsMs(s);
  if (!Number.isFinite(ms)) return s.slice(0, 19);
  const p = zoneParts(ms);
  return `${p.y}-${p.mo}-${p.d} ${p.h}:${p.mi}:${p.s}${p.utc ? " UTC" : ""}`;
}

function fmtHour(ts) {
  const s = String(ts || "");
  const ms = tsMs(s);
  if (!Number.isFinite(ms)) return s || "—";
  const p = zoneParts(ms);
  return `${p.h}:${p.mi}:${p.s}${p.utc ? " UTC" : ""}`;
}

/* ---------- #954 גל 8: רשת כאובייקט — תרשים · חיבורים פיזיים · רשת הפצה · פורטים ----------
   docs/design/console-redesign/network.md, network-nics.md, network-deploy.md.
   "רשת" בעץ הוא דף (הכרעת נדב על העץ: קליק = הדף, דאבל = פותח/סוגר), והצמתים
   "חיבורים פיזיים / רשת הפצה" פותחים את אותו אובייקט בלשונית. "פורטים" =
   הדף הקיים של גל 5 (pages.ports) — לא נגענו, רק מקושר כלשונית.
   מקורות (docs/architecture/interfaces.md, לא ממציאים שדות): /net/interfaces (net.js:
   loadNet → NICS), /net/config (NETCFG), /net (NET — מי נראה ברשת), /ports
   (bind — "מה מותר על כל וילן" עד מודל וילן, #705), /monitor/machines (משכפלים/בנייה, online), /storage-nodes
   (+ …/machines.connected — שרתי משנה), /net/interfaces/{n}/probe (מי עוד עונה),
   /sessions (מי מחובר לקונסולה, #1039), /net/interfaces/{n}/leases (חכירות dnsmasq של כרטיס ההפצה, #1039).
   כל מקור נכשל בנפרד (NETW.err) ומוצג "לא נקרא" — לא "אין" (עיקרון 5).
   וילן = הכרטיס (1:1, "לפי הגדרה") — מודל וילן אמיתי דורש API (#705).
   כיתות = תיבה סטטית "v2" — לא נבנה מעבר לזה (v1 = בנייה/שיכפול/שרתים).
   ‏#1263: כל כרטיס — אופן הגדרה אחד (רשת הפצה / DHCP מהרשת / כתובת ידנית)
   בחלון "הגדרת כרטיס…" (editNicConfig, netcfg.js); הגדרות רשת ההפצה בחלון
   של לשונית "רשת הפצה" (editDeployNet, net.js). כיבוי DHCP — חלון אישור
   הכרטיס (#53). שינוי כתובת עדיין חמוש בהחזרה של #56. */
const netwInit = () => ({ nics: null, cfg: null, ports: null, mon: null, nodes: null, sessions: null, leases: null, probe: {}, sel: null, at: "", err: {} });
let NETW = netwInit();
// ‏#1088: מקור כתובת ההפצה — /net/deploy: {configured, source, interface, url, hint}. null = לא נקרא.
let NET_DEPLOY = null;

async function loadNetwork() {
  if (!isAdmin()) return;
  const err = {};
  const grab = async (key, fn) => { try { return await fn(); } catch (e) { err[key] = e.message; return null; } };
  const list = async (url) => { const r = await api(url); if (!Array.isArray(r)) throw new Error("תשובה שאינה רשימה"); return r; };
  // ‏#705: השירותים לכל כרטיס (nicsvc.js) — במקביל, נכשל בנפרד ומוצג "לא נקרא" בעמודה שלו
  const services = grab("services", () => (typeof nicsvcLoad === "function" ? nicsvcLoad() : null));
  // ‏#1468: "כרטיס לעדכוני VM" (vmupdate.js) — נכשל בנפרד ומוצג "לא נקרא" בכרטיס שלו
  const vmnet = typeof vmnetLoad === "function" ? vmnetLoad() : null;
  const [nics, cfg, net, ports, mon, nodes, deploy, sessions] = await Promise.all([
    grab("interfaces", async () => { await loadNet(); return Array.isArray(NICS) ? NICS : null; }),
    grab("config", () => api("/net/config")),
    grab("net", () => api("/net")),
    grab("ports", () => api("/ports")),
    grab("monitor", () => api("/monitor/machines")),
    grab("nodes", loadNetworkNodes),
    grab("deploy", () => api("/net/deploy")),
    grab("sessions", () => list("/sessions")),
  ]);
  await services;
  await vmnet;
  NETW = { ...NETW, nics, cfg, ports: Array.isArray(ports) ? ports : null, mon: Array.isArray(mon) ? mon : null,
           nodes, sessions, leases: null, at: clockNow(), err };
  // ‏#1039: חכירות dnsmasq — של כרטיס ההפצה בלבד (הלשונית שמציגה אותן); הכרטיס ידוע רק אחרי /net/interfaces.
  const focus = netDeployNic();
  if (focus) NETW.leases = await grab("leases", () => api(`/net/interfaces/${encodeId(focus.name)}/leases`));
  NET_DEPLOY = deploy && typeof deploy === "object" ? deploy : null;
  if (cfg) NETCFG = cfg;                                   // netcfg.js (editNicConfig, נתיבים, rollback) קורא מכאן
  if (Array.isArray(net)) { NET = net; NET_ERR = ""; } else { NET = null; NET_ERR = err.net || "תשובה שאינה רשימה"; }
  PORTS_NICS = nics; portsNicsError = err.interfaces || "";
  if (!NETW.sel || !(nics || []).some((n) => n.name === NETW.sel)) NETW.sel = (netDeployNic() || (nics || [])[0] || {}).name || null;
  populateSidebarNics();
  if (current === "network") renderCurrent();
}

/* שרתי משנה: /storage-nodes (403/409 = אין שרתי משנה, לא שגיאה — כמו העץ) + מצב חיבור נמדד לכל אחד. */
async function loadNetworkNodes() {
  if (!(ME && ME.capabilities && ME.capabilities.enroll_secondary)) return [];
  let nodes;
  try { nodes = await api("/storage-nodes"); }
  catch (e) { if (e.status === 403 || e.status === 409) return []; throw e; }
  return Promise.all(nodes.map(async (n) => {
    if (n.disabled_at) return { ...n, connected: null, error: "" };
    try { const a = await api(`/storage-nodes/${encodeId(n.id)}/machines`); return { ...n, connected: !!a.connected, error: a.error || "" }; }
    catch (e) { return { ...n, connected: false, error: e.message }; }
  }));
}

/* --- עזרי נתונים (טהורים — נבדקים ב-node) --- */
function netCfgRow(name) { return ((NETCFG && NETCFG.interfaces) || []).find((r) => r.name === name) || null; }
/* ‏#1264: ה-bond שהכרטיס חבר בו (‏/net/config member_of), או null. */
function netBondMember(name) { return (netCfgRow(name) || {}).member_of || null; }
function netLiveChecked() { return !!(NETCFG && NETCFG.live && NETCFG.live.checked); }
function netLiveAddrs(n) { const cfg = netCfgRow(n.name); return ((cfg && netLiveChecked()) ? cfg.live_addresses : n.addresses) || []; }
function ipInt(ip) { const m = String(ip || "").match(/^(\d+)\.(\d+)\.(\d+)\.(\d+)$/); return m ? (((+m[1] << 24) | (+m[2] << 16) | (+m[3] << 8) | +m[4]) >>> 0) : null; }
function cidrParts(cidr) {
  const m = String(cidr || "").match(/^(\d+\.\d+\.\d+\.\d+)\/(\d+)$/);
  if (!m) return null;
  const bits = Math.min(32, +m[2]), mask = bits ? (0xffffffff << (32 - bits)) >>> 0 : 0;
  return { net: (ipInt(m[1]) & mask) >>> 0, mask, bits };
}
function nicHasIp(n, ip) { const x = ipInt(ip); return x !== null && netLiveAddrs(n).some((c) => { const p = cidrParts(c); return !!p && ((x & p.mask) >>> 0) === p.net; }); }
function netNicFor(ip) { return (NETW.nics || []).find((n) => nicHasIp(n, ip)) || null; }
function netDeployNic() {
  const l = (NETW.nics || []).filter((n) => classroomsOn() || !n.proxy);
  return l.find((n) => n.enabled) || l.find((n) => (n.dhcp_live || {}).state === "serving") || null;
}
function netNetworkOf(n) { const c = netLiveAddrs(n)[0]; const p = cidrParts(c); if (!p) return c || ""; return `${[24, 16, 8, 0].map((s) => (p.net >>> s) & 255).join(".")}/${p.bits}`; }
function urlHost(u) { const m = String(u || "").match(/^[a-z]+:\/\/\[?([^\]/:]+)/i); return m ? m[1] : ""; }

/* "מה מותר על כל וילן" — רק מה ש-/ports.bind אומר (#996); בלי bind בכלל = דורש API (#705). null = לא ידוע.
   ‏#1039: ‏bind null = טבלת הסוקטים לא נקראה ≠ [] = נקראה ואף אחד לא מאזין. שורה אחת שלא נקראה = לא ידוע (עיקרון 5). */
function netBindUnread() { return Array.isArray(NETW.ports) && NETW.ports.some((p) => p.bind === null); }
function netAllowedUnknown() { return netBindUnread() ? "מה מותר — טבלת הסוקטים לא נקראה" : "מה מותר — עדיין לא זמין בשרת"; }
function netServicesOn(n, specificOnly) {
  const ports = NETW.ports;
  // ‏bind בשרת: רשימת "כתובת[/bits][:port]" (ריקה = נקראה ואף אחד לא מאזין), null = לא נקרא, או מחרוזת (שרת ישן).
  const bindsOf = (p) => (Array.isArray(p.bind) ? p.bind : p.bind ? [p.bind] : []).map((b) => String(b).replace(/:\d+$/, "").replace(/\/\d+$/, ""));
  if (!Array.isArray(ports) || !ports.some((p) => p.bind !== undefined) || netBindUnread()) return null;
  const ips = netLiveAddrs(n).map((c) => c.split("/")[0]);
  const out = [];
  for (const p of ports) {
    const binds = bindsOf(p);
    if (binds.some((b) => (!specificOnly && (b === "0.0.0.0" || b === "::" || b === "[::]" || b === "*")) || ips.includes(b))) out.push(`${p.name} ${p.port}`);
  }
  return out;
}
/* סוג הוילן "לפי הגדרה" (1:1 עם הכרטיס; מודל וילן = #705): הפצה / proxy / רשת המכללה / שרתים / לא מוגדר.
   מודל האתרים (נדב 18/09): לכל אתר שלושה וילנים — שרתים / הפצה / כיתות. אין וילן "ניהול" נפרד: הקונסולה, הערוץ
   הבין-שרתי (7700) ו-DHCP המשרדים כולם על וילן השרתים; כרטיס שנושא רק 7700 הוא עדיין וילן השרתים. */
function netVlanOf(n) {
  // #2899: bind על 0.0.0.0 תופס כל כרטיס — הוא לא הופך כרטיס "לא מוגדר" לוילן שרתים. רק כרטיס הניהול שנבחר, או כרטיס
  // שהשירות קשור לכתובת שלו במפורש, נחשב לפי שירותים.
  const svc = (isMgmtNic(n.name) ? netServicesOn(n) : netServicesOn(n, true)) || [];
  if (n.enabled) return { kind: "deploy", label: "וילן ההפצה" };
  if (n.proxy) return { kind: "proxy", label: "PXE proxy — DHCP של רשת אחרת" };
  if (n.trunk) return { kind: "trunk", label: "רשת המכללה (trunk)" };
  if (svc.some((s) => /\b443\b/.test(s))) return { kind: "mgmt", label: "שרתים — קונסולה" };
  if (svc.some((s) => /\b7700\b/.test(s))) return { kind: "inter", label: "שרתים — בין-שרתי" };
  return { kind: "none", label: "לא מוגדר" };
}
function netRoleLabel(n) {
  const parts = [];
  if (isMgmtNic(n.name)) parts.push("ניהול");   // #1263: נבחר בהתקנה (NETCFG.management_interface)
  if (netBondMember(n.name)) parts.push(`הפצה · ${netBondMember(n.name)}`);   // #1264: חבר ב-bond של רשת ההפצה
  if (n.enabled) parts.push("הפצה · DHCP");
  if (n.proxy) parts.push("PXE proxy");
  if (n.trunk) parts.push("רשת המכללה");
  const svc = netServicesOn(n);
  if (svc && svc.length) parts.push(svc.join(" · "));
  if (parts.length) return esc(parts.join(" · "));
  if (svc === null && netBindUnread()) return `<span class="muted" title="טבלת החיבורים של השירותים לא נקראה">— לא נקרא</span>`;
  return svc === null ? `<span class="muted" title="מודל וילן / bind: עדיין לא זמין בשרת">— עדיין לא זמין</span>` : `<span class="muted">—</span>`;
}
function netLinkStatus(n) {
  if (!n.present || n.state === "missing") return UI.status("", "לא קיים במערכת");
  // ‏"1000 Mbps" לטיני בתוך משפט עברי — בלי bdi ה-RTL מהפך אותו ל-"Mbps 1000".
  if (n.state === "up") return `<span class="st ok">מחובר${typeof n.speed_mbps === "number" && n.speed_mbps > 0 ? ` · <bdi dir="ltr">${esc(n.speed_mbps)} Mbps</bdi>` : ""}</span>`;
  if (n.state === "down") return UI.status("", "מנותק");
  return UI.status("unk", "לא נקרא");
}
function netConfiguredText(n) {
  if (!NETCFG) return "לא נקרא";
  const cfg = netCfgRow(n.name);
  if (!cfg || cfg.mode === "manual") return "לא מנוהל";
  if (cfg.mode === "dhcp") return "DHCP";
  const bits = typeof maskBits === "function" && cfg.netmask ? `/${maskBits(cfg.netmask)}` : "";
  return `static ${cfg.address || "—"}${bits}${cfg.gateway ? ` · gw ${cfg.gateway}` : ""}`;   // mono LTR — בלי מילה עברית שתהפוך את הסדר
}
function netDhcpCell(n, withRange = true) {
  const live = n.dhcp_live || { state: "unknown" };
  const cls = dhcpLiveClass(live.state);
  const st = UI.status(cls === "ok" ? "ok" : cls === "warn" ? (live.state === "unknown" ? "unk" : "warn") : "", n.dhcp_live_label || "לא ידוע");
  const stored = `שמור: ${n.enabled ? "מופעל" : n.proxy ? "proxy" : "כבוי"}`;
  const range = withRange && n.enabled && n.range_start ? ` · ${n.range_start}–${n.range_end}` : "";
  const div = n.dhcp_diverged ? ` ${UI.pill("warn", "לא תואם למצב הפעיל")}` : "";
  return `${st}<span class="sub">${esc(stored)}${range ? ` · ${ltr(range.slice(3))}` : ""}${div}</span>`;   // הטווח LTR מבודד — אחרת "200–100"
}
function netProbeStatus(name) {
  const p = NETW.probe[name];
  if (!p) return { cls: "", text: "לא נבדק" };
  if (p.running) return { cls: "run", text: "בודק…" };
  if (p.error) return { cls: "unk", text: `הבדיקה נכשלה (${p.at}): ${p.error}` };
  if (!p.checked) return { cls: "unk", text: `הבדיקה לא רצה (${p.at}) — לא ידוע מי עונה` };
  return p.servers.length ? { cls: "err", text: `עונים: ${p.servers.join(", ")} (נבדק ${p.at})` } : { cls: "ok", text: `אף שרת אחר לא עונה (נבדק ${p.at})` };
}
async function netProbe(nameEnc) {
  let name = nameEnc; try { name = decodeURIComponent(nameEnc); } catch (e) {}
  NETW.probe[name] = { running: true };
  if (current === "network") renderCurrent();
  try {
    const r = await api(`/net/interfaces/${encodeId(name)}/probe`);
    NETW.probe[name] = { checked: r.checked === true, servers: Array.isArray(r.servers) ? r.servers : [], at: clockNow() };
  } catch (e) { NETW.probe[name] = { error: e.message, at: clockNow() }; toast("בדיקת DHCP נכשלה: " + e.message); }
  if (current === "network") renderCurrent();
}
function netNic(nameEnc) { let name = nameEnc; try { name = decodeURIComponent(nameEnc); } catch (e) {} return (NETW.nics || []).find((n) => n.name === name) || null; }
function netEditNic(nameEnc) { const n = netNic(nameEnc); if (n) editNicConfig(n.name); else toast("כרטיס לא נמצא"); }
function netEditDeploy(nameEnc) { const n = netNic(nameEnc); if (n) editDeployNet(n.name); else toast("כרטיס לא נמצא"); }
/* ‏#1263: "השבת DHCP…" — בכותרת כרטיס ה-DHCP ובתפריט של כרטיס ההפצה. חלון אישור (#53, #1270). */
function netDhcpOff(nameEnc) {
  const n = netNic(nameEnc); if (!n) return;
  sheet({ title: "להשבית את ה-DHCP?", sub: n.name, danger: true, submitLabel: "השבת DHCP",
    note: impactList([["w", "הכרטיס מפסיק לחלק כתובות ולענות ל-PXE"]]) + offMeansNote(PORT_OFF_MEANS.dhcp),
    onSubmit: async () => { await saveNic(n.name, nicBody(n, { enabled: false, proxy: false })); await loadNetwork(); } });
}
function netDescribe(nameEnc) {
  const n = netNic(nameEnc); if (!n) return;
  sheet({ title: "תיאור הכרטיס", sub: n.name, fields: [{ id: "description", label: "תיאור חופשי", value: n.description, placeholder: "למשל: וילן 700" }],
    onSubmit: async (v) => { await put(`/net/interfaces/${encodeId(n.name)}/description`, { description: v.description }); await loadNetwork(); } });
}
function netForget(nameEnc) {
  const n = netNic(nameEnc); if (!n) return;
  confirmSheet("להסיר את הגדרות הכרטיס?", n.name, "הסר את ההגדרות",
    async () => { await del(`/net/interfaces/${encodeId(n.name)}`); await loadNetwork(); },
    [["b", "ההגדרות והתיאור של הכרטיס יימחקו"], ["w", "אם רץ עליו DHCP — הוא ייכבה"]], true);
}
function netRegister(macEnc) { let mac = macEnc; try { mac = decodeURIComponent(macEnc); } catch (e) {} openAddMachine({ mac }); }

/* --- מודל התרשים (טהור): מסלולים = כרטיס → וילן (לפי הגדרה) → מי מחובר --- */
/* רשימת כתובות בתיבה: עד שתיים ו-"+N" — הרשימה המלאה ב-tip (title). תיבה ברוחב קבוע, והטקסט חייב להישאר בתוכה (18/09).
   כל כתובת מבודדת לבדה (bidi): " · " אינו ASCII, ורצף של שתי כתובות סביבו היה מתהפך בשורה עברית. */
function netAddrList(ips) {
  if (!ips.length) return "ללא כתובת";
  return ips.slice(0, 2).map(bidi).join(" · ") + (ips.length > 2 ? ` · ${bidi(`+${ips.length - 2}`)}` : "");
}
/* שורת "מותר" קצרה: שירותים באותו שם מתקפלים לפורט אחד — "HTTP 7712/443". הרשימה הגולמית (netServicesOn) נשארת בכרטיס הנבחר. */
function netAllowedShort(list) {
  const byName = new Map();
  for (const item of list) {
    const i = item.lastIndexOf(" "), name = i > 0 ? item.slice(0, i) : item, port = i > 0 ? item.slice(i + 1) : "";
    if (!byName.has(name)) byName.set(name, []);
    if (port) byName.get(name).push(port);
  }
  return [...byName].map(([name, ports]) => (ports.length ? `${name} ${ports.join("/")}` : name)).join(" · ");
}
function netDiagramModel() {
  const nics = NETW.nics || [];
  const lanes = nics.map((n) => {
    const led = !n.present ? "off" : n.state === "up" ? "ok" : n.state === "down" ? "off" : "warn";
    return { nic: n, vlan: netVlanOf(n), allowed: netServicesOn(n), led, clients: [], rows: [] };
  });
  const orphans = [];
  const laneOf = (kinds) => kinds.map((k) => lanes.find((l) => l.vlan.kind === k)).find(Boolean) || null;
  const place = (client, ip, fallback) => {
    const nic = ip ? netNicFor(ip) : null;
    const lane = (nic && lanes.find((l) => l.nic === nic)) || (fallback ? fallback() : null);
    if (lane) { lane.clients.push(client); if (client.row) lane.rows.push(client.row); } else orphans.push(client);
  };
  // משכפלים ובנייה — /monitor/machines (online נקבע בשרת); בלי כתובת → וילן ההפצה (שם הם יופיעו כשיעלו)
  const roles = [["cloner", "משכפלים"], ["build", "מחשבי בנייה"]];
  for (const [role, title] of roles) {
    const list = (NETW.mon || []).filter((m) => m.role === role);
    const byLane = new Map();
    for (const m of list) {
      const nic = m.ip ? netNicFor(m.ip) : null;
      const lane = (nic && lanes.find((l) => l.nic === nic)) || laneOf(["deploy"]) || null;
      if (!lane) { orphans.push({ title: `${title} — ${m.name || m.mac}`, sub: m.ip || "ללא כתובת", led: "", dashed: true }); continue; }
      if (!byLane.has(lane)) byLane.set(lane, []);
      byLane.get(lane).push(m);
    }
    for (const [lane, ms] of byLane) {
      const on = ms.filter((m) => m.online).length;
      const ips = ms.map((m) => m.ip).filter(Boolean), tail = ` · ${on} מתוך ${ms.length} מחוברים`;
      ms.forEach((m) => lane.rows.push({ name: m.name || m.mac, ip: m.ip || "", kind: role, ok: !!m.online }));
      lane.clients.push({ kind: role, title: `${title} — ${ms.map((m) => m.name || m.mac).join(", ")}`,
        sub: `${netAddrList(ips)}${tail}`, tip: `${ips.map(bidi).join(" · ") || "ללא כתובת"}${tail}`,
        led: on === ms.length ? "ok" : on ? "warn" : "", dashed: on === 0 });
    }
  }
  // הקונסולה — אנחנו (הדף הזה נטען = ראיה); מי מחובר — /sessions (#1039; last_seen מדויק עד דקה)
  const ses = NETW.sessions;
  const who = ses ? ses.map((x) => `${x.user} (${bidi(x.ip || "—")})`).join(" · ") : "";
  place({ kind: "console", title: `קונסולה — ${ME ? ME.username : ""}`, led: "ok",
    sub: ses === null ? `session פעיל · מי מחובר — לא נקרא${NETW.err.sessions ? `: ${NETW.err.sessions}` : ""}` : `${ses.length} מחוברים: ${who || "—"}`,
    tip: ses === null ? undefined : ses.map((x) => `${x.user} · ${bidi(x.ip || "—")} · נכנס ${ago(x.since)} · נראה ${ago(x.last_seen)}`).join(" · ") || undefined }, null,
    () => laneOf(["mgmt", "trunk", "inter", "none", "proxy", "deploy"]));
  // שרתי משנה — /storage-nodes + connected נמדד. שרת המשנה יושב מאחורי FW משלו (interfaces.md §18, נדב 18/09): הראשי יוזם,
  // ורק 7700 פתוח ביניהם — ולכן הקו מקווקו (מעבר ל-FW, לא לקוח על הוילן), והתיבה נשארת לפי connected.
  for (const n of NETW.nodes || []) {
    const off = !!n.disabled_at;
    const state = off ? "מושבת" : n.connected ? "מחובר" : `לא ענה${n.error ? `: ${n.error}` : ""}`;
    place({ kind: "branch", row: { name: n.label, ip: urlHost(n.base_url), kind: "branch", ok: off ? false : !!n.connected }, title: `${n.label} — שרת משנה`, led: off ? "" : n.connected ? "ok" : "err", dashed: off, viaFw: true,
      sub: `דרך FW · 7700 בלבד · ${bidi(n.base_url || "")} · ${state}`,
      tip: `שרת המשנה מאחורי FW משלו; הראשי יוזם, רק 7700 · ${bidi(n.base_url || "")} · ${state}` },
      urlHost(n.base_url), () => laneOf(["inter", "mgmt", "trunk", "none"]));
  }
  // לא רשומים — /net registered=false, לפי הכתובת שקיבלו
  const unreg = (NET || []).filter((d) => d.registered === false);
  const unregByLane = new Map();
  for (const d of unreg) {
    const nic = d.ip ? netNicFor(d.ip) : null;
    const lane = (nic && lanes.find((l) => l.nic === nic)) || laneOf(["deploy"]);
    if (!lane) { orphans.push({ title: `לא רשום — ${d.mac}`, sub: d.ip || "ללא כתובת", led: "warn" }); continue; }
    if (!unregByLane.has(lane)) unregByLane.set(lane, []);
    unregByLane.get(lane).push(d);
  }
  for (const [lane, ds] of unregByLane) {
    lane.unreg = ds.length;
    ds.forEach((d) => lane.rows.push({ name: d.mac, ip: d.ip || "", kind: "unreg", ok: null }));
    const last = ds[0];
    lane.clients.push({ kind: "unreg", led: "warn",
      title: ds.length === 1 ? `לא רשום — ${bidi(last.mac)}` : `לא רשומים — ${ds.length} (${bidi(ds.slice(0, 2).map((d) => d.mac).join(", "))}…)`,
      sub: `${netAddrList(ds.map((d) => d.ip).filter(Boolean))}${last.boot && last.boot.label ? ` · ${last.boot.label}` : ""} · ${ago(last.last_seen)}`,
      tip: `${ds.map((d) => d.ip).filter(Boolean).map(bidi).join(" · ") || "ללא כתובת"}${last.boot && last.boot.label ? ` · ${last.boot.label}` : ""} · ${ago(last.last_seen)}` });
  }
  // כיתות — v2: תיבה סטטית בלבד. #1081: v1 לא מצייר אותה.
  if (classroomsOn()) {
    const classLane = laneOf(["proxy", "trunk", "none", "mgmt"]);
    if (classLane) classLane.clients.push({ kind: "class", title: "כיתות — v2", sub: "מחשבי כיתה אינם במהדורה זו", led: "", dashed: true });
  }
  return { lanes, orphans };
}

/* --- תרשים הרשת (שלב 1, המוקאפ המאושר): השרת למעלה, וילן לכל כרטיס מוגדר. בכל וילן הכרטיס וה-IP של השרת,
   ואדום כשהכרטיס מנותק. לחיצה פותחת מגירה (סקירה + מחשבים). הנתונים כולם מה-API הקיים — המודל netDiagramModel;
   וילני כיתות (proxy) לא מוצגים ב-v1 (v1.2). כרטיס ללא תפקיד ("לא מוגדר") נשאר בלשונית "חיבורים פיזיים". --- */
/* רצף ASCII (כתובת, MAC, מהירות) בתוך משפט עברי מתהפך ב-RTL ("Mb/s 1000") — מבודדים אותו ב-LRI…PDI (כמו ltr() ב-HTML). */
function bidi(text) { const t = String(text); return /^[\x20-\x7e]+$/.test(t) ? `⁦${t}⁩` : t; }
const clipText = (s, n) => (String(s).length > n ? String(s).slice(0, n - 1) + "…" : String(s));
function netMapLanes(model) {
  return model.lanes.filter((l) => l.vlan.kind !== "none" && (classroomsOn() || l.vlan.kind !== "proxy"));
}
function netLaneIp(n) { const c = netLiveAddrs(n)[0]; return c ? String(c).split("/")[0] : ""; }
function netLaneServices(lane) {
  if (lane.allowed === null) return netBindUnread() ? "טבלת הסוקטים לא נקראה" : "מה מותר: עדיין לא זמין";
  return lane.allowed.length ? netAllowedShort(lane.allowed) : "אף שירות לא מאזין";
}
/* מחשבים שכתובתם מחוץ לרשת של כל כרטיס — אזהרה מתחת לתרשים (היתה ב-main; נעלמה בשכתוב של שלב 1). */
function netOrphansNote(model) {
  const o = model.orphans || [];
  return o.length ? UI.note("warn", `${o.length} מחוברים עם כתובת מחוץ לרשתות הכרטיסים: ${esc(o.map((x) => x.title).join(" · "))}`) : "";
}
function netMapBody(model) {
  return (netMapLanes(model).length ? netMapSvg(model)
    : UI.note("warn", "אין כרטיס שמוגדר כוילן (הפצה, ניהול או בין-שרתי) — ראו את הלשונית \"חיבורים פיזיים\".") + netMapSvg(model)) + netOrphansNote(model);
}
function netMapSvg(model) {
  const lanes = netMapLanes(model), n = lanes.length;
  const srv = ME && ME.server_name ? ME.server_name : "שרת אימג'ים";
  const BW = n <= 2 ? 300 : n <= 3 ? 250 : 200, GAP = 16, TW = n * BW + Math.max(0, n - 1) * GAP, W = Math.max(760, TW + 40), x0 = (W - TW) / 2;
  const SW = 300, sx = (W - SW) / 2, T = (x, y, cls, text) => `<text class="${cls}" x="${x}" y="${y}" text-anchor="middle">${esc(text)}</text>`;
  let wires = "", ports = "", boxes = "";
  lanes.forEach((lane, i) => {
    const bad = lane.led === "off", warn = lane.led === "warn", cx = x0 + i * (BW + GAP) + BW / 2;
    const px = n === 1 ? W / 2 : sx + 30 + i * ((SW - 60) / (n - 1)), ly = 118 + Math.min(i, n - 1 - i, 2) * 14;
    const cls = bad ? " bad" : warn ? " warn" : "";
    wires += `<path class="nm-wire${cls}" d="M${px} 94V${ly}H${cx}V170"/>`;
    ports += `<rect class="nm-port${cls}" x="${px - 7}" y="87" width="14" height="14" rx="3"/>`;
    const nic = lane.nic, ip = netLaneIp(nic), enc = encodeId(nic.name);
    const nicLine = bad ? `${nic.name} · מנותק` : warn ? `${nic.name} · קישור לא נקרא` : `${nic.name} · ${ip || "ללא כתובת"}`;
    const chip = bad ? "מנותק" : netLaneServices(lane);
    boxes += `<g class="nm-vl" role="button" tabindex="0" aria-label="פרטי ${esc(lane.vlan.label)}" onclick="netLaneOpen('${enc}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();netLaneOpen('${enc}')}">`
      + `<title>${esc(`${lane.vlan.label} — ${nicLine} — ${chip}`)}</title>`
      + `<rect class="nm-box${cls}" x="${cx - BW / 2}" y="170" width="${BW}" height="130" rx="9"/>`
      + T(cx, 198, "nm-t" + cls, clipText(lane.vlan.label, Math.floor(BW / 8)))
      + T(cx, 216, "nm-m", bidi(clipText(netNetworkOf(nic) || "—", Math.floor(BW / 6.5))))
      + T(cx, 250, "nm-i" + cls, bidi(clipText(nicLine, Math.floor(BW / 8))))
      + `<rect class="nm-chip${cls}" x="${cx - (BW - 40) / 2}" y="266" width="${BW - 40}" height="20" rx="10"/>`
      + T(cx, 280, "nm-c" + cls, clipText(chip, Math.floor((BW - 50) / 6.5))) + `</g>`;
  });
  // #2899: וילן = רשת (subnet) ייחודית, לא כרטיס — שני כרטיסים על אותה רשת הם וילן אחד.
  const nets = new Set(lanes.map((l, i) => netNetworkOf(l.nic) || `#${i}`)).size;
  const sub = n ? `מחובר ל-${nets} ${nets === 1 ? "וילן" : "וילנים"}` : "אין כרטיס מוגדר";
  // ‏gotcha (CLAUDE.md): SVG עם viewBox בלבד קורס ל-0 תחת max-height — width/height מפורשים.
  return `<svg class="netmap-svg" xmlns="http://www.w3.org/2000/svg" width="${W}" height="340" viewBox="0 0 ${W} 340" role="img" aria-label="תרשים הרשת: השרת ו-${nets} ${nets === 1 ? "וילן" : "וילנים"}">`
    + `<rect class="nm-srv" x="${sx}" y="14" width="${SW}" height="80" rx="9"/>${T(W / 2, 46, "nm-st", clipText(srv, Math.floor(SW / 9)))}${T(W / 2, 68, "nm-m", `${ME && ME.version ? ME.version + " · " : ""}${sub}`)}`
    + `${wires}${ports}${boxes}${T(W / 2, 326, "nm-m", "לחיצה על וילן פותחת פרטים ורשימת מחשבים")}</svg>`;
}
/* מגירת הוילן: כרטיס · כתובת · שירותים (סקירה) ורשימת המחשבים — מ-lane.rows של המודל. */
function netLaneOpen(nameEnc) {
  let name = nameEnc; try { name = decodeURIComponent(nameEnc); } catch (e) {}
  const lane = netDiagramModel().lanes.find((l) => l.nic.name === name);
  if (!lane) { toast("כרטיס לא נמצא"); return; }
  openDrawer(lane.vlan.label, netLaneDrawerHtml(lane));
}
function netLaneDrawerHtml(lane) {
  const n = lane.nic, cfg = netCfgRow(n.name), up = lane.led === "ok", bad = lane.led === "off";
  const kindOf = { cloner: "משכפל", build: "בנייה", unreg: "לא רשום", branch: "שרת משנה" };
  const note = bad ? UI.note("err", `הכרטיס ${esc(n.name)} מנותק. מחשבים בוילן לא יראו את השרת עד שהקישור יחזור.`) : lane.led === "warn" ? UI.note("warn", "מצב הקישור לא נקרא — לא ידוע אם הכרטיס מחובר.") : "";
  const card = UI.kv([["שם", `<span class="mono">${esc(n.name)}</span>`], ["MAC", `<span class="mono">${esc(n.mac || "—")}</span>`],
    ["מהירות", typeof n.speed_mbps === "number" && n.speed_mbps > 0 ? ltr(`${n.speed_mbps} Mbps`) : "—"], ["קישור", netLinkStatus(n)]]);
  const addr = UI.kv([["כתובת / רשת", `<span class="mono">${esc(netLiveAddrs(n).join(" · ") || "—")}</span> · <span class="mono">${esc(netNetworkOf(n) || "—")}</span>`],
    ["שער", `<span class="mono">${esc((cfg && cfg.gateway) || "—")}</span>`], ["DNS", `<span class="mono">${esc(((cfg && cfg.dns) || []).join(", ") || "—")}</span>`]]);
  const svc = UI.kv([["מאזינים", lane.allowed === null ? esc(netAllowedUnknown()) : esc(lane.allowed.join(" · ") || "אף שירות לא מאזין")], ["DHCP", netDhcpCell(n)]]);
  const rows = lane.rows || [];
  const machines = rows.length ? UI.datagrid({ columns: ["מחשב", "IP", "סוג", "מצב"], rows: rows.map((r) => [esc(r.name), `<span class="mono">${esc(r.ip || "—")}</span>`, esc(kindOf[r.kind] || r.kind),
    r.ok === null ? UI.status("warn", "לא רשום") : r.ok ? UI.status("ok", "מחובר") : UI.status("", "לא מחובר")]) })
    : `<div class="muted">${up ? "אין מחשבים בוילן הזה כרגע." : "אין מחשבים זמינים כשהכרטיס מנותק."}</div>`;
  return `<div class="page drw"><div class="obj-sub">${esc(lane.vlan.label)} · <span class="mono">${esc(netNetworkOf(n) || "—")}</span></div>${note}`
    + `<div><div class="sec">כרטיס</div>${card}<div class="sec" style="margin-top:16px">כתובת</div>${addr}<div class="sec" style="margin-top:16px">שירותים</div>${svc}</div>`
    + `<div><div class="sec">מחשבים (${rows.length})</div>${machines}</div>`
    + `<div class="acts" style="display:flex;gap:8px"><button class="btn" onclick="closeDrawer()">סגור</button><button class="btn primary" onclick="closeDrawer();openNetwork(1)">לכרטיסי הרשת</button></div></div>`;
}

function netUnreadNotes() {
  const e = NETW.err, out = [];
  const T = UI.noteTech;
  // ‏#1088: אחרי התקנה נקייה — מה שהמנהל צריך לעשות, לפני כל אזהרה אחרת.
  if (NET_DEPLOY && NET_DEPLOY.configured === false) out.push(UI.note("warn", `<b>רשת ההפצה לא הוגדרה.</b> אי אפשר להפיץ אימג'ים עד שבוחרים כרטיס שיחלק כתובות למחשבי השיכפול והבנייה.<br><br><button class="btn primary sm" onclick="netPickDeploy()">הגדר רשת הפצה…</button>`));
  else if (e.deploy) out.push(T("warn", "רשת ההפצה לא נקראה", `/net/deploy: ${e.deploy}`, " — לא ידוע אם רשת ההפצה הוגדרה"));
  if (e.config) out.push(T("warn", "הגדרות הרשת לא נקראו", `/net/config: ${e.config}`, ' — "מוגדר" ו"פער" אינם ידועים'));
  else if (NETCFG && NETCFG.live && !NETCFG.live.checked) out.push(T("warn", "המצב בפועל לא נקרא", NETCFG.live.reason || "", " — אף כתובת אינה מאומתת"));
  if (NETCFG && NETCFG.sourced === false) out.push(UI.note("err", `‏${ltr("/etc/network/interfaces")} אינו טוען את interfaces.d — כל מה שנכתב שם לא ייקרא באתחול`));
  if (e.net) out.push(T("warn", "הרשת לא נקראה", `/net: ${e.net}`, ' — "מי נראה ברשת" ו"לא רשומים" אינם ידועים'));
  if (e.ports) out.push(T("warn", "מצב השירותים לא נקרא", e.ports, ' — "מה מותר על כל וילן" אינו ידוע'));
  if (e.sessions) out.push(T("warn", "המחוברים לקונסולה לא נקראו", `/sessions: ${e.sessions}`, " — מי מחובר לקונסולה אינו ידוע"));
  if (e.leases) out.push(T("warn", "חכירות dnsmasq לא נקראו", e.leases, " — מכונה שקיבלה כתובת ולא דיברה עם השרת אינה נראית"));
  if (e.monitor) out.push(T("warn", "המשכפלים והבנייה לא נקראו", `/monitor/machines: ${e.monitor}`, " — משכפלים ובנייה אינם בתרשים"));
  if (e.nodes) out.push(T("warn", "שרתי המשנה לא נקראו", `/storage-nodes: ${e.nodes}`, " — שרתי משנה אינם בתרשים"));
  const rb = NETCFG && NETCFG.rollback && typeof rollbackBanner === "function" ? rollbackBanner(NETCFG.rollback) : "";
  return (rb ? `<div class="c12">${rb}</div>` : "") + out.map((h) => `<div class="c12">${h}</div>`).join("");
}
const NET_TABS = ["תרשים", "חיבורים פיזיים", "רשת הפצה"];   // ‏#3887: "שירותים" הוא דף משלו בעץ, תחת "רשת"
/* ‏#3029 (מוקאפ m3029-v2): "רשת הפצה" היא לשונית אחרונה, ומופיעה רק אחרי שהוגדרה. הראיה היא /net/deploy עם
   configured=false; לא נקרא (null) אינו "לא הוגדרה" — הלשונית נשארת (עיקרון 5). לא מסתירים אותה בתצוגה הבסיסית. */
function netDeployUnset() { return !!NET_DEPLOY && NET_DEPLOY.configured === false; }
function netTabs() { return netDeployUnset() ? NET_TABS.slice(0, 2) : NET_TABS; }
function syncNetDeployNode() {
  const off = netDeployUnset();
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  document.querySelectorAll('#netTA .inventory-node[data-net-tab="2"]').forEach((el) => { el.hidden = off; });
  if (off && current === "network" && currentTab === 2) activateTab(1);
}
async function loadNetDeploy() {
  try { const d = await api("/net/deploy"); if (d && typeof d === "object") NET_DEPLOY = d; } catch (e) { /* לא נקרא: הלשונית נשארת */ }
  syncNetDeployNode();
  if (current === "home") renderCurrent();
}
function netTabClick(i) { return `openNetwork(${i})`; }
/* ‏#1300 (console-full.html P.network): כותרת אחת לארבע הלשוניות — "רשת", פיל DHCP, ומשנה = הרשתות
   (ניהול · הפצה) כפי שנמדדו. הפעולות של כל לשונית יושבות בכרטיסים שלה; בכותרת רק רענון.
   דף הפורטים קורא את הכרטיסים ל-PORTS_NICS — אותה כותרת משם. לא נקרא = "לא נקרא", לא ריק. */
function netCommonHead() {
  const nics = NETW.nics !== null ? NETW.nics : (typeof PORTS_NICS !== "undefined" ? PORTS_NICS : null);
  if (nics === null) return { sub: `<span title="/net/interfaces">כרטיסי הרשת לא נקראו</span>: ${esc(NETW.err.interfaces || (typeof portsNicsError !== "undefined" ? portsNicsError : "") || "")}`, pill: UI.pill("err", "לא נקרא") };
  const mgmt = nics.find((n) => isMgmtNic(n.name));
  const deploy = NETW.nics !== null ? netDeployNic() : nics.find((n) => n.enabled) || null;
  const sub = esc([mgmt ? `ניהול ${netNetworkOf(mgmt) || mgmt.name}` : "ניהול: לא הוגדר", deploy ? `הפצה ${netNetworkOf(deploy) || deploy.name}` : "הפצה: לא הוגדרה"].join(" · "));
  const dcls = deploy ? dhcpLiveClass(deploy.dhcp_live && deploy.dhcp_live.state) : "";
  const pill = !deploy ? UI.pill("", "DHCP כבוי")
    : deploy.dhcp_diverged ? UI.pill("warn", "DHCP לא תואם למצב הפעיל")
    : dcls === "ok" ? UI.pill("ok", "DHCP פעיל") : UI.pill(dcls === "warn" ? "warn" : "", `DHCP: ${deploy.dhcp_live_label || "לא נקרא"}`);
  return { sub, pill };
}
function netHeader(tab) {
  const crumbs = [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "תשתית" }, { label: "רשת" }];
  const { sub, pill } = netCommonHead();
  return UI.objHeader({ crumbs, icon: "t-network", name: "רשת", sub, pill, actions: `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`, tabs: netTabs(), tab, tabClick: netTabClick, compact: true });
}

/* --- לשונית 0: התרשים --- */
function networkDiagramTab() {
  const nics = NETW.nics;
  // ‏apple-pending-4 · 4: מצב ה-DHCP — בפיל של כותרת הרשת (netCommonHead). ‏"+ כרטיס" — בכרטיס "כרטיסי רשת".
  const header = netHeader(0);
  let body;
  if (nics === null) body = `<div class="c12">${UI.note("err", `לא הצלחתי לקרוא את כרטיסי הרשת: ${esc(NETW.err.interfaces || "")} — אין מה לצייר`)}</div>`;
  else if (!nics.length) body = `<div class="c12">${UI.empty("לא נמצאו כרטיסי רשת — השרת לא רואה אף כרטיס ב-\u2066/sys/class/net\u2069, ואין הגדרה שמורה", `<button class="btn" onclick="refreshPage()">רענן</button>`)}</div>`;
  else {
    const model = netDiagramModel();
    // מקור כל נתון (ההערה שהייתה מתחת לתרשים) — ב-title של שורת המשנה של הכרטיס
    const src = `מה שמוצג נמדד: הכתובות והפער מהגדרות הרשת, מצב ה-DHCP מהכרטיס עצמו, והמחשבים המחוברים מהמוניטור. "מה מותר" נקרא מהשירותים שמאזינים על הכרטיס. מדיניות לכל וילן עדיין לא נמדדת.${classroomsOn() ? " כיתות — v2." : ""}`;
    body = netUnreadNotes()
      + `<div class="c12 card"><div class="card-h"><span>מפת הרשת <small title="${esc(src)}">לחיצה על וילן פותחת פרטים</small></span></div><div class="card-b netdiag">${netMapBody(model)}</div></div>`;
  }
  return `<div class="page aligned">${header}<div class="body">${body}</div></div>`;
}

/* --- לשונית 1: חיבורים פיזיים --- */
/* ‏#1300 (console-full.html P.network "physical", אחד-לאחד): כרטיס "כרטיסי רשת" אחד — כרטיס · תיאור · MAC ·
   קישור · כתובת · תפקיד (פיל) · ⋯. בלי כרטיס "נבחר" ובלי כרטיס נתיבים בדף: הנתיבים הסטטיים של כרטיס —
   בפריט "נתיבים סטטיים…" בתפריט שלו (מגירה). הכתובת בפועל בלבד; ההגדרה בקובץ ב-title, ופער (לא תואם) — פיל אדום. */
function netRolePill(n) {
  const why = stripTags(netRoleLabel(n));   // השירותים (bind של /ports) — ב-title
  const t = (cls, text) => `<span title="${esc(why)}">${UI.pill(cls, text)}</span>`;
  if (isMgmtNic(n.name)) return t("info", "ניהול");
  if (n.enabled || netBondMember(n.name)) {
    const host = n.enabled ? n : (NETW.nics || []).find((x) => x.enabled) || n;
    const cls = dhcpLiveClass(host.dhcp_live && host.dhcp_live.state);
    return cls === "ok" ? t("ok", "הפצה · פעיל") : t(cls === "warn" ? "warn" : "", `הפצה · ${host.dhcp_live_label || "לא נקרא"}`);
  }
  if (n.proxy) return t("", "PXE proxy");
  if (n.trunk) return t("warn", "רשת המכללה");
  return t("", "לא מוגדר");
}
function netLinkText(n) {
  if (!n.present || n.state === "missing") return `<span class="muted">לא קיים במערכת</span>`;
  if (n.state === "up") return netSpeedText(n) === "—" ? "מחובר" : `<bdi dir="ltr">${esc(netSpeedText(n))}</bdi>`;
  if (n.state === "down") return "ללא קישור";
  return `<span class="muted">לא נקרא</span>`;
}
function netAddrText(n) {
  const cfg = netCfgRow(n.name);
  if (NETCFG && !netLiveChecked()) return `<span class="muted" title="${esc(`מוגדר: ${netConfiguredText(n)}`)}">לא נקרא</span>`;
  const live = netLiveAddrs(n).map((a) => String(a).split("/")[0]);
  const gap = cfg && (cfg.mismatches || []).length ? ` <span title="${esc(cfg.mismatches.join(" · "))}">${UI.pill("err", "לא תואם להגדרה")}</span>` : "";
  return `<span title="${esc(`מוגדר: ${netConfiguredText(n)}`)}">${esc(live.join(" · ") || "—")}</span>${gap}`;
}
function netNicRow(n) {
  const enc = encodeId(n.name);   // ‏#1300: בלי שורה "נבחרת" צבועה — במוקאפ אין
  // ‏⋯ אחד לשורה (MENUS.nic): הגדרת כרטיס · תיאור · נתיבים סטטיים · כיבוי DHCP (כרטיס ההפצה) · שכחה (כרטיס שאינו במערכת)
  const acts = UI.rowMenu(n.name, [["הגדר כרטיס…", `netEditNic('${enc}')`], ["תיאור…", `netDescribe('${enc}')`], ["נתיבים סטטיים…", `netRoutesDrawer('${enc}')`],
    ...(n.enabled ? [["השבת DHCP…", `netDhcpOff('${enc}')`, "danger"]] : []),
    ...(n.present ? [] : [["שכחה…", `netForget('${enc}')`, "danger"]])]);
  // ‏#3887: השירותים של הכרטיס — בכרטיס "שירותים לפי כרטיס" מתחת לטבלה (nicsvcPortsCard); כאן רק החיבור
  return { attrs: `data-nic="${esc(n.name)}"`,
    cells: [typeof nicsvcNameCell === "function" ? nicsvcNameCell(n) : `<b>${esc(n.name)}</b>`, n.description ? esc(n.description) : "—", `<span class="mono">${esc(n.mac || "—")}</span>`, netLinkText(n), netAddrText(n), netRolePill(n), acts] };
}
/* נתיבים סטטיים של כרטיס — מגירה מהתפריט שלו. ראיה חיובית מטבלת הניתוב (נקודה ירוקה), מחיקה דרך ה-sheet של netcfg.js. */
function netRoutesHtml(name) {
  if (!NETCFG) return UI.noteTech("warn", "הגדרות הרשת לא נקראו", `/net/config${NETW.err.config ? ": " + NETW.err.config : ""}`);
  const live = new Set((NETCFG.live && NETCFG.live.routes) || []), checked = netLiveChecked();
  const nic = (NETCFG.interfaces || []).find((x) => x.name === name);
  const rows = ((nic && nic.routes) || []).map((r, i) => {
    const seen = live.has(`${r.destination}/${maskBits(r.netmask)} via ${r.gateway}`);
    return [`${UI.status(!checked ? "unk" : seen ? "ok" : "err", "")}<span class="mono">${esc(r.destination)}/${maskBits(r.netmask)}</span>`, `<span class="mono">${esc(r.gateway)}</span>`,
      `<div class="acts on"><button class="btn sm danger" onclick="routeDeleteSheet('${encodeId(name)}',${i})">מחק</button></div>`];
  });
  return UI.datagrid({ columns: ["יעד", "דרך", ""], rows, cls: "stable", empty: "אין נתיבים סטטיים — נתיב שנוסף כאן נשאר גם אחרי אתחול" })
    + `<div class="cap" style="margin-top:8px">${checked ? "נקודה ירוקה = בטבלת הניתוב" : "המצב בפועל לא נקרא"}</div>`;
}
function netRoutesDrawer(nameEnc) {
  let name = nameEnc; try { name = decodeURIComponent(nameEnc); } catch (e) {}
  openDrawer(`נתיבים סטטיים — ${name}`, `<div class="page drw"><div>${netRoutesHtml(name)}</div><div class="acts"><button class="btn primary" onclick="closeDrawer();addRoute()">+ נתיב</button></div></div>`);
}
function networkNicsTab() {
  const nics = NETW.nics;
  const header = netHeader(1);
  let body;
  if (nics === null) body = `<div class="c12">${UI.note("err", `לא הצלחתי לקרוא את כרטיסי הרשת: ${esc(NETW.err.interfaces || "")}`)}</div>`;
  else {
    const table = UI.datagrid({ columns: ["כרטיס", "תיאור", "MAC", "קישור", "כתובת", "תפקיד", { html: `<span class="sr">פעולות</span>` }], rows: nics.map(netNicRow), cls: "kebab-col", opt: [2],
      empty: "לא נמצאו כרטיסי רשת — השרת לא רואה אף כרטיס, ואין הגדרה שמורה" });
    body = netUnreadNotes() + UI.card({ title: "כרטיסי רשת", acts: `<button class="btn primary sm" onclick="addNic()">${uiIcon("plus")} כרטיס</button>`, body: table, flush: nics.length > 0 })
      + (isAdmin() && typeof nicsvcPortsCard === "function" ? nicsvcPortsCard() : "")   // ‏#3887: "שירותים לפי כרטיס" חזרו לכאן
      + (typeof vmnetCardHtml === "function" ? vmnetCardHtml() : "");
  }
  return `<div class="page aligned">${header}<div class="body">${body}</div></div>`;
}

/* --- לשונית 2: רשת הפצה (console-full.html P.network "dist", אחד-לאחד): "רשת ההפצה" (dl.kv) לצד "כרטיסים ברשת
   ההפצה", ומתחת "חכירות פעילות". "מי עוד עונה" (#53) — שורת kv עם "בדוק", באותה תבנית של "שם השרת · שינוי שם". --- */
/* "בעוד 9 ש'" / "בעוד 12 דק'" / תאריך — עד מתי החכירה; ‏null = אין תפוגה. */
function netUntil(iso) {
  const t = Date.parse(iso || "");
  if (!Number.isFinite(t)) return "—";
  const s = Math.round((t - Date.now()) / 1000);
  if (s <= 0) return "פגה";
  if (s < 3600) return `בעוד ${Math.max(1, Math.round(s / 60))} דק'`;
  if (s < 86400) return `בעוד ${Math.round(s / 3600)} ש'`;
  return fmtDate(new Date(t).toISOString());
}
function netLeaseName(l) {
  const m = findMachine(l.mac);
  if (m) return esc(machineName(m) || l.mac);
  return `${UI.pill("warn", "לא רשום")}${l.hostname ? ` ${esc(l.hostname)}` : ""} ${ghostBtn("רשום", `netRegister('${encodeId(l.mac)}')`)}`;
}
function netLeasesCard(focus) {
  const l = NETW.leases;
  let body;
  if (!l) body = UI.note("warn", `חכירות dnsmasq לא נקראו${NETW.err.leases ? `: ${esc(NETW.err.leases)}` : ""}`);
  else if (!l.checked) body = UI.noteTech("warn", "חכירות dnsmasq לא נקראו", l.reason || "");
  else body = UI.datagrid({ columns: ["כתובת", "MAC", "שם", "פוקעת"], opt: [3], cls: "stable",
    rows: l.leases.map((x) => ({ attrs: `data-mac="${esc(x.mac)}"`, cells: [`<bdi dir="ltr">${esc(x.ip)}</bdi>`, `<span class="mono">${esc(x.mac)}</span>`, netLeaseName(x), esc(netUntil(x.expires))] })),
    empty: `אין חכירות על ${focus.name} — כשמחשב יעלה ב-PXE הוא יופיע כאן` });
  return UI.card({ title: "חכירות פעילות", cls: "c12", body, flush: !!(l && l.checked && l.leases.length) });
}
/* ‏#1264: "כרטיסים ברשת ההפצה" — כל כרטיס, תפקידו, הקישור ומצבו. ב-bond המצב הוא
   מה ש-‏/proc/net/bonding אומר (‏NETCFG.deploy_bond); לא נקרא = "לא נבדק", לעולם לא
   "פעיל" (עיקרון 5). כרטיס יחיד — הקישור החי שלו (‏/net/interfaces). */
const BOND_MEMBER_HE = { active: ["ok", "פעיל"], down: ["err", "מנותק"], missing: ["err", "לא חבר ב-bond"], unchecked: ["warn", "לא נבדק"] };
const BOND_STATE_HE = { ok: ["ok", "פעיל — שני הכרטיסים"], degraded: ["warn", "פעיל על כרטיס אחד"], down: ["err", "שני הכרטיסים מנותקים"],
  missing: ["err", "לא תואם להגדרה"], unchecked: ["warn", "לא נבדק"] };
function netSpeedText(n) {
  const s = n && n.speed_mbps;
  return typeof s === "number" && s > 0 ? (s >= 1000 ? `${s / 1000} Gb` : `${s} Mb`) : "—";
}
/* ‏#1274: הכרטיסים הוחלפו על המכונה אבל ההשלמה (חומת אש/אתחול/רישום) נכשלה — ‏/net/deploy
   עדיין על השם הקודם: כרטיס 1 של ה-bond (בהוספה), או bond0 כשהרשת כבר על כרטיס אחד (בהסרה).
   מחזיר את ‏second לשליחה חוזרת ל-‏/second ("" = בלי כרטיס שני), או null = אין מה להשלים.
   ‏/net/deploy שלא נקרא = null: בלי ראיה אין כפתור (עיקרון 5). */
function netDeployPendingSecond(focus, bond) {
  const d = typeof NET_DEPLOY !== "undefined" ? NET_DEPLOY : null;
  if (!d || d.source !== "console") return null;
  if (bond) return bond.members[1] && bond.members.some((m) => m.name === d.interface) ? bond.members[1].name : null;
  return d.interface === "bond0" ? "" : null;
}
function netDeployCardsCard(focus) {
  const bond = NETCFG && NETCFG.deploy_bond && NETCFG.deploy_bond.name === focus.name ? NETCFG.deploy_bond : null;
  const pending = netDeployPendingSecond(focus, bond);
  const nicOf = (name) => (NETW.nics || []).find((n) => n.name === name) || null;
  const cells = (name, role, n, [cls, label]) => [`<b dir="ltr">${esc(name)}</b>`, `כרטיס ${role}`, `<span dir="ltr">${esc(netSpeedText(n))}</span>`, UI.pill(cls, label)];
  let rows, note, acts = "";
  if (bond) {
    rows = bond.members.map((m) => cells(m.name, m.role, nicOf(m.name), BOND_MEMBER_HE[m.state] || BOND_MEMBER_HE.unchecked));
    const [cls, label] = BOND_STATE_HE[bond.state] || BOND_STATE_HE.unchecked;
    acts = UI.pill(cls, label);
    note = bond.checked
      ? UI.note("info", `שני הכרטיסים עובדים יחד על הכתובת <span class="mono">${esc(focus.server_ip || "")}</span> (${esc(bond.name)}, ‏balance-alb) — תעבורה למחשבים שונים מתחלקת ביניהם, אבל סבב שיכפול יוצא בכרטיס אחד בכל רגע. אם כרטיס מתנתק השני ממשיך: סבב שרץ נעצר לשניות ספורות ומסתיים כרגיל. לא נדרשת הגדרה בסוויץ'.`)
      : UI.note("warn", `מצב ${esc(bond.name)} לא נקרא (${esc(bond.reason || "")}) — לא ידוע אם שני הכרטיסים פעילים`);
  } else {
    const st = focus.state === "up" ? ["ok", "פעיל"] : focus.state === "down" ? ["err", "מנותק"] : ["warn", "לא נקרא"];
    // @ts-ignore -- #4187: a tuple the signature wants, an array that is passed
    rows = [cells(focus.name, 1, focus, st)];
    note = UI.note("info", "כרטיס אחד. אפשר להוסיף כרטיס שני ב\"עריכה…\" — שני הכרטיסים יעבדו יחד על אותה כתובת, ואם אחד ייפול השני ימשיך.");
  }
  if (pending !== null) {
    acts += `<button class="btn primary sm" onclick="completeDeploySecond('${encodeId(focus.name)}','${encodeId(pending)}')">השלם הגדרה</button>`;
    note = UI.note("warn", `ההגדרה לא הושלמה: הכרטיסים הוחלפו על המכונה, אבל השלמת רשת ההפצה (חומת אש, אתחול השרת) נכשלה — השרת עדיין רשום על ${esc(NET_DEPLOY.interface)}. "השלם הגדרה" מנסה שוב בלי לגעת בכרטיסים.`) + note;
  }
  return UI.card({ title: "כרטיסים ברשת ההפצה", cls: "c6", acts, flush: true,
    body: UI.datagrid({ columns: ["כרטיס", "תפקיד", "קישור", "מצב"], rows, cls: "stable" }) + note });
}
/* ‏"12h" של dnsmasq → "12 שעות" (כמו המוקאפ); ערך אחר — כמו שהוא. */
function netLeaseText(v) {
  const m = /^(\d+)([smhd])$/.exec(String(v || "").trim());
  if (!m) return v || "—";
  const n = Number(m[1]), u = { s: ["שנייה", "שניות"], m: ["דקה", "דקות"], h: ["שעה", "שעות"], d: ["יום", "ימים"] }[m[2]];
  return n === 1 ? u[0] : `${n} ${u[1]}`;
}
/* ‏#1263: כרטיס הניהול אינו יכול להיות רשת ההפצה. */
function deployCandidates() { return (NETW.nics || []).filter((n) => n.present && !n.trunk && !isMgmtNic(n.name)); }
/* ‏#1556: ברירת המחדל אינה גם הכרטיס שהקונסולה מחוברת דרכו (בשרת חיפה כרטיס
   הניהול לא היה ידוע, והראשון — eth0 של הקונסולה — נבחר). כששניהם לא ידועים
   אין ברירת מחדל: מי שלא יודע דרך מה הוא מחובר חייב להניח שזה כל כרטיס. */
function deployDefaultNic(candidates) {
  const via = NETCFG && NETCFG.console_interface;
  if (!via && !(NETCFG && NETCFG.management_interface)) return null;
  return candidates.find((n) => n.name !== via) || null;
}
async function netPickDeploy() {
  // ‏#3029: נקרא גם מסקירה/בריאות, לפני שדף הרשת נטען — הכרטיסים והכרטיס של הקונסולה נקראים כאן.
  if (NETW.nics === null) { try { await loadNetwork(); } catch (e) { toast("קריאת כרטיסי הרשת נכשלה: " + e.message); return; } }
  if (NETW.nics === null || !deployCandidates().length) { toast("אין כרטיס שאפשר להגדיר כרשת הפצה — כרטיסי הרשת לא נקראו או שאין כרטיס פנוי"); return; }
  const via = NETCFG && NETCFG.console_interface;
  sheet({ title: "הגדר כרשת הפצה", sub: "על איזה כרטיס ירוץ ה-DHCP למחשבי השיכפול והבנייה", submitLabel: "המשך",
    fields: [{ id: "nic", label: "כרטיס", type: "select", value: "",
      options: [{ value: "", label: "— בחרו כרטיס —" },
        ...deployCandidates().map((n) => ({ value: n.name, label: n.name + (n.name === via ? " — הקונסולה מחוברת דרכו" : "") }))] }],
    onSubmit: async (v) => {
      if (!v.nic) throw new Error("בחרו כרטיס");
      return () => editDeployNet(v.nic);
    } });
}
/* ‏#3002 (נדב 12/11): שורה קבועה בראש "רשת הפצה" — ערוץ המחשבים, השידור וה-PXE סומכים על בידוד
   הרשת, והשרת אינו יכול לבדוק את המתג. מוצגת תמיד, גם כשהכרטיסים לא נקראו ולפני שהוגדרה רשת. */
const NET_ISOLATION_NOTE = '<div class="c12">' + UI.note("warn",
  "<b>רשת ההפצה חייבת להיות מבודדת — זה חלק מהאבטחה.</b> המחשבים, השידור והאתחול מהרשת סומכים על כך"
  + " שרק המחשבים שלכם מחוברים אליה. במתג: וילן נפרד בלי ניתוב, הגבלת החיבור למחשב אחד בכל פורט"
  + " ו-הגבלת חלוקת כתובות DHCP לפורט של השרת. בלעדיהם, מחשב זר שמחובר לרשת יכול להתחזות"
  + " למחשב רשום, להעלות מחשב שיכפול מהאתחול שלו או להפיל סבב. השרת מתריע על DHCP זר, אבל אינו"
  + " חוסם אותו. ההגדרות: מדריך מנהל ה-IT, פרק 4.") + "</div>";

function networkDeployTab() {
  const nics = NETW.nics, focus = netDeployNic();
  const candidates = deployCandidates(), candidate = deployDefaultNic(candidates);
  const header = netHeader(2);
  let body;
  if (nics === null) body = `<div class="c12">${UI.note("err", `לא הצלחתי לקרוא את כרטיסי הרשת: ${esc(NETW.err.interfaces || "")}`)}</div>`;
  else if (!focus) {
    const act = candidate ? `<button class="btn primary" onclick="netEditDeploy('${encodeId(candidate.name)}')">הגדר כרשת הפצה</button>`
      : candidates.length ? `<button class="btn primary" onclick="netPickDeploy()">הגדר כרשת הפצה</button>` : "";
    body = netUnreadNotes() + UI.card({ title: "רשת ההפצה", cls: "c12",
      body: UI.empty("אין כרטיס מוגדר כרשת הפצה — \"הגדר כרשת הפצה\" על אחד הכרטיסים. DHCP הוא ההגדרה המסוכנת ביותר במערכת (#53): השרת בודק לפני ההדלקה מי כבר עונה.", act) });
  } else {
    const enc = encodeId(focus.name), live = focus.dhcp_live || {}, pr = netProbeStatus(focus.name);
    const dhcp = !live.checked ? UI.pill("unk", focus.enabled ? "מופעל — המצב הפעיל לא נקרא" : "לא נקרא")
      : focus.dhcp_diverged ? UI.pill("warn", `${focus.enabled ? "מופעל" : "כבוי"} — לא תואם למצב הפעיל`)
      : live.state === "serving" ? UI.pill("ok", "פעיל — מחלק כתובות") : UI.pill(dhcpLiveClass(live.state) === "warn" ? "warn" : "", focus.dhcp_live_label || "—");
    const net = focus.server_ip && focus.netmask ? `${networkOf(focus.server_ip, focus.netmask) || "—"} / ${focus.netmask}` : "—";
    const kv = settingsKv([
      ["כתובת רשת", `<span class="mono">${esc(net)}</span>`],
      ["כתובת השרת", `<span class="mono">${esc(focus.server_ip || "—")}</span> <small class="muted">(אוטומטית, הראשונה ברשת)</small>`],
      ["DHCP", `<span title="${esc(String(netDhcpCell(focus)).replace(/<[^>]*>/g, " "))}">${dhcp}</span>`],
      ["טווח", `<span class="mono">${esc(focus.range_start && focus.range_end ? `${focus.range_start} – ${focus.range_end}` : "—")}</span>`],
      ["חכירה", esc(netLeaseText(focus.lease))],
      ["מי עוד עונה", `${UI.status(pr.cls, pr.text)} ${ghostBtn("בדוק", `netProbe('${enc}')`)}`],
    ]);
    body = netUnreadNotes()
      + UI.card({ title: "רשת ההפצה", cls: "c6", body: kv,
        acts: `<button class="btn sm" onclick="netEditDeploy('${enc}')">ערוך…</button><button class="btn sm danger" onclick="netDhcpOff('${enc}')">השבת DHCP…</button>` })
      + netDeployCardsCard(focus)
      + netLeasesCard(focus);
  }
  return `<div class="page aligned">${header}<div class="body">${NET_ISOLATION_NOTE}${body}</div></div>`;
}

function networkPage(tab = 0) {
  if (NETW.nics === null && !Object.keys(NETW.err).length) return pagePlaceholder();
  if (tab === 1) return networkNicsTab();
  if (tab === 2 && !netDeployUnset()) return networkDeployTab();
  if (tab === 2) return networkNicsTab();
  return networkDiagramTab();
}

/* ניווט: מהעץ (הצומת "רשת" = הדף; הילדים = לשונית; כרטיס בעץ = לשונית 1 עם הכרטיס נבחר), ומדף הפורטים. */
function openNetwork(tab = 0, nicEnc = null, el = null) {
  if (nicEnc) { let name = nicEnc; try { name = decodeURIComponent(nicEnc); } catch (e) {} NETW.sel = name; }
  if (!pageAllowed("network")) return;
  let t = Number(tab) || 0;
  if (t === 2 && netDeployUnset()) t = 1;   // ‏#3029: אין לשונית — ההודעה והכפתור בראש "חיבורים פיזיים"
  if (current !== "network") selectPage(el || document.querySelector('.inventory-node[data-page="network"]'), "network");
  else if (el) markTreeSelection(el, "network");
  if (t !== currentTab) activateTab(t); else renderCurrent();
  closeSidebar();   // ‏#1300: גם כשכבר בדף הרשת — בחירת לשונית/כרטיס מהעץ נכנסת אליו
}
function populateSidebarNics() {
  syncNetDeployNode();
  const treeId = sideId("nicTree");
  const tree = document.getElementById(treeId);
  if (!tree) return;
  const nics = NETW.nics || [];
  const parent = document.getElementById(sideId("nicNode")) || tree.previousElementSibling;
  const arrow = document.getElementById(sideId("nicTreeArrow")) || (parent && parent.querySelector(".tree-arrow, .tree-arrow-sp"));
  if (!nics.length) {
    tree.innerHTML = ""; tree.setAttribute("hidden", "");
    if (arrow) { arrow.className = "tree-arrow-sp"; arrow.textContent = ""; arrow.onclick = null; }
    return;
  }
  if (arrow) {
    const open = !tree.hasAttribute("hidden");
    arrow.className = "tree-arrow"; arrow.dataset.open = String(open); arrow.textContent = open ? "▾" : "▸";
    arrow.onclick = (event) => { event.stopPropagation(); toggleInventoryGroup(parent, treeId); };
  }
  tree.innerHTML = nics.map((n) => {
    const on = (current === "network" && currentTab === 1 && NETW.sel === n.name) ? " active" : "";
    return `<div class="inventory-node${on}" role="treeitem" tabindex="0" onclick="${sideClick(`openNetwork(1,'${encodeId(n.name)}',this)`)}"><span class="tree-arrow-sp"></span><span>${uiIcon("network")}</span><span dir="ltr">${esc(n.name)}</span></div>`;
  }).join("");
}
/* net.js (אחרי שמירת DHCP) ו-netcfg.js (אחרי כתובת/נתיב/אישור החזרה) קוראים לזה. */
function refreshNetPages() {
  populateSidebarNics();
  if (current !== "network") return;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (refreshNetPages._busy) return;
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  refreshNetPages._busy = true;
  try { loadNetwork().catch((e) => toast("רענון הרשת נכשל: " + e.message)); }
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  finally { refreshNetPages._busy = false; }
}
/* אחרי כל ציור של דף הרשת: הספירה לאחור של ההחזרה (netcfg.js) — היא חיה ב-DOM. */
function wireNetPage() {
  if (current !== "network") return;
  if (typeof startCountdown === "function") startCountdown();
}

/* ---------- #3887: מה שנשאר מדף "פורטים" ----------
   הדף עצמו הוא "שירותים" (console-services.js, ‏pages.ports). כאן רק מה שדפים אחרים קוראים:
   הכרטיסים ל-PORTS_NICS (כותרת הרשת), "מה קורה אם מכבים" של DHCP ומוניטור, וגוף ה-PUT של כרטיס. */
let PORTS_NICS = null, portsNicsError = "";
let PORTS_AT = "";
const PORT_OFF_MEANS = {
  dhcp: "אף מכונה בוילן ההפצה לא מקבלת כתובת — אין PXE, אין סבב",
  monitor: "תופס באתחול הבא של כל תחנה — מכונה שעולה לא מפעילה שירות צפייה",
};
const offMeansNote = (text) => `<div class="sheet-note danger">מה קורה אם מכבים: ${esc(text)}</div>`;

function nicBody(n, over) {
  return { enabled: n.enabled, proxy: n.proxy, trunk: n.trunk, range_start: n.range_start, range_end: n.range_end,
    netmask: n.netmask, gateway: n.gateway, dns: n.dns, lease: n.lease, server_ip: n.server_ip, confirm: n.name, ...over };
}
const portIdOf = (idEnc) => { try { return decodeURIComponent(idEnc); } catch (e) { return idEnc; } };

/* ---------- #954 גל 6: מוניטור — הרשימה ----------
   נבנה לפי docs/design/console-redesign/monitor.md: טבלה אחת (בלי לשוניות),
   מתג "מוניטור לתחנות" (#827) בכותרת, "מחובר" כפי שהשרת קבע (‏/monitor/machines,
   חלון 90ש'), "נראה" מ-/net (loadMachines), "מה על המסך" מ-prompt.
   זה המקום היחיד לכפתור המוניטור (נדב 17/09); monitor.html/.js — לא נגענו. */
/* ‏console-full.html P.monitor: רשימה + מציג בכרטיס בתוך הדף. המציג הוא monitor.html ב-iframe (אותו לקוח RFB, בלי שכתוב);
   "פתח בחלון נפרד" נשאר קישור שרת משנה. בלי מכונה נבחרת / מתג כבוי / מכונה לא מחוברת — הסבר, לא iframe ריק. */
let MON_SEL = "";
let MON_OUT = false;   // ‏#1851: הצפייה במכונה הנבחרת הועברה לחלון נפרד — רינדור לא מחזיר את ה-iframe
function monitorSelect(macEnc) {
  try { MON_SEL = decodeURIComponent(macEnc); } catch (e) { MON_SEL = macEnc; }
  MON_OUT = false;
  renderCurrent();
}
/* ‏#1851: רינדור של דף המוניטור ("רענון", עדכון הרשימה, בחירה חוזרת של אותה מכונה) אינו בונה מחדש את
   ה-iframe של הצופה כשאותה מכונה עדיין מוצגת. iframe שיוצא מה-DOM נטען מחדש: WebSocket חדש, לחיצת-יד
   RFB, ומרוץ 4409 מול החיבור הישן. לכן ה-iframe נשאר במקומו, וכל השאר מוחלף סביבו: בכל רמה ממנו ועד
   ‎#content‎ האחים הישנים מוחלפים בחדשים. מכונה אחרת, מכונה שאינה מחוברת או מבנה אחר — false, ו-renderCurrent
   בונה את הכול (ה-iframe הישן יוצא ומשחרר את המנעול). */
function monitorKeepViewer(html) {
  const content = document.getElementById("content");
  const old = content && content.querySelector("iframe.mon-frame");
  if (!old) return false;
  const tmp = document.createElement("div");
  tmp.innerHTML = html;
  const fresh = tmp.querySelector("iframe.mon-frame");
  if (!fresh || fresh.getAttribute("src") !== old.getAttribute("src")) return false;
  const chain = [];
  // @ts-ignore -- #4187: ParentNode used as Element
  for (let o = old, n = fresh; o !== content || n !== tmp; o = o.parentNode, n = n.parentNode) {
    if (!o || !n || o === content || n === tmp) return false;   // עומק שונה — לא מנחשים
    chain.push([o, n]);
  }
  for (const [o, n] of chain) {
    const op = o.parentNode;
    for (const c of Array.from(op.childNodes)) if (c !== o) op.removeChild(c);
    let after = false;
    for (const c of Array.from(n.parentNode.childNodes)) {
      if (c === n) after = true;
      else if (after) op.appendChild(c);
      else op.insertBefore(c, o);
    }
  }
  return true;
}
/* ‏#1851: רשימת "מחשבים מחוברים" מתעדכנת לבד (startStatusWatch, כל MONITOR_POLL_MS; חלון ה"מחובר" בשרת
   הוא 90 ש'), בלי לגעת בצופה (monitorKeepViewer). כשל בדגימה נשמר בשם ומוצג — הרשימה שבזיכרון אינה
   "עדכנית" (עיקרון 5) — ואינו מוחק את הדף ואת הצופה כמו כשל של loadMonitor. */
const MONITOR_POLL_MS = 10000;
let monitorPollBusy = false, monitorPollError = "", monitorPolledAt = 0;
async function pollMonitorList() {
  if (monitorPollBusy || !MONITOR || Date.now() - monitorPolledAt < MONITOR_POLL_MS) return;
  monitorPollBusy = true;
  monitorPolledAt = Date.now();
  try {
    const [machines, remote] = await Promise.all([api("/monitor/machines"), loadMonitorRemote()]);
    if (MONITOR) { MONITOR.machines = machines; MONITOR.remote = remote; }
    monitorPollError = "";
  } catch (e) {
    monitorPollError = e.message;
  } finally {
    monitorPollBusy = false;
  }
  if (current === "monitor") renderCurrent();
}
function monitorViewerHtml(list, enabled) {
  const m = list.find((x) => monitorKey(x) === MON_SEL);
  // ‏#1300 (console-full.html P.monitor): מצב ריק עם סמל, כותרת ושורת הסבר — לא iframe ריק.
  // ‏#3032 (הכרעת נדב 12/11, מוקאפ 17): שתי צורות בלבד -- כותרת ומשפט בשורה אפורה, ועם פעולה (WoL) אייקון, משפט וכפתור (UI.empty)
  const say = (t, action = "") => UI.empty(t[1], action, t[0]);
  let body;
  if (!enabled) body = say(["המוניטור כבוי", "הדלק את המתג בכותרת כדי לצפות במסך של תחנה. הדלקה חושפת 7710 על וילן ההפצה ותופסת באתחול הבא של כל מכונה."]);
  else if (!m) body = say(["בחר מחשב לצפייה", "המסך של התחנה יוצג כאן. אפשר לשלוח מקשים בלבד כשהתחנה מחוברת לסוכן."]);
  else if (!m.online) {
    // ‏#2645/#2971 (נדב 07/11, 12/11): הודעה אחת וברורה, בלי ניסיונות חוזרים, כפתור הדלקה, וחזרה אוטומטית — הרשימה נדגמת
    // כל כמה שניות, וכשהמחשב עולה ה-iframe נפתח לבד. אין iframe, ולכן אין "ניסיון חוזר בעוד N שנ'".
    const wake = isAdmin() ? `<button class="btn primary" type="button" onclick="wakeMachine('${encodeId(m.mac)}')">הדלק (WoL)</button>` : "";
    body = say([`${m.name || m.mac} כבוי או לא מחובר`, "התחנה לא נראתה ב-90 השניות האחרונות. המוניטור יתחבר לבד כשהיא תעלה."], wake);
  }
  else if (MON_OUT) body = say(["המסך פתוח בחלון נפרד", "לחיצה על המחשב ברשימה מחזירה את הצפייה לכאן."]);   // ‏#1851
  else {
    // ‏#1179/#1008: מכונה של שרת משנה — המציג עובר דרך שרת המשנה (#1129, ‏monitor.js ‏node=).
    const node = m.node || SERVER_CTX;
    const q = `monitor.html?mac=${encodeId(m.mac)}&name=${encodeId(m.name || m.mac)}${node ? `&node=${encodeId(node)}` : ""}`;
    body = `<div class="mon-bar"><strong>${esc(m.name || m.mac)}</strong><span class="mono">${esc(m.ip || "")}</span><span class="sp"></span>`
      + `<a class="btn sm" href="${q}" target="imagesrv-monitor-${esc(m.mac)}" rel="noopener" onclick="monitorPopOut()">פתח בחלון נפרד</a></div>`
      + `<iframe class="mon-frame" title="מסך ${esc(m.name || m.mac)}" src="${q}"></iframe>`;
  }
  return UI.card({ title: "צפייה במסך", small: m ? m.name || m.mac : "", cls: "c6", flush: !!m && m.online && enabled, body });
}
/* ‏#1852 (הכרעת נדב): "פתח בחלון נפרד" **מעביר** את הצפייה — ה-iframe יוצא מהדף לפני שהחלון
   מתחבר (השרת גם מעביר בעצמו: אותו מנהל במקום אחר = 4410 לישן, בלי ניסיון חוזר). */
function monitorPopOut() {
  const frame = document.querySelector("iframe.mon-frame");   // מציג אחד בדף
  if (!frame) return;
  MON_OUT = true;   // ‏#1851: עדכון הרשימה (כל 10 ש') לא יחזיר את ה-iframe ויחטוף את הצפייה מהחלון
  const note = document.createElement("div");
  note.className = "empty";
  note.textContent = "המסך פתוח בחלון נפרד";
  frame.replaceWith(note);
}
/* ‏#1300 (console-full.html P.monitor): מחשב מחובר = כפתור אחד — שם ו-IP; לחיצה = צפייה. "מה על המסך"
   (prompt) — שורה קטנה בתוך הכפתור. */
function monitorRowHtml(m) {
  const macEnc = encodeId(monitorKey(m)), on = monitorKey(m) === MON_SEL;
  const screen = m.prompt ? `<span class="sub">${UI.status("warn", waitingText(m))}</span>` : "";
  return `<button type="button" class="btn mon-pick${on ? " on" : ""}" data-mac="${esc(m.mac)}"${m.node ? ` data-node="${esc(m.node)}"` : ""} onclick="monitorSelect('${macEnc}')" aria-pressed="${on}">`
    + `<span class="mn"><b>${esc(m.name || m.mac)}</b>${m.server ? ` <span class="muted" data-server>· ${esc(m.server)}</span>` : ""}${screen}</span>`
    + `<span class="mono">${esc(m.ip || "")}</span></button>`;
}
/* מכונה שאינה מחוברת — לא במוקאפ, אבל לא נעלמת: שורה שקטה עם מתי נראתה ו-WoL (#984). */
function monitorOffRowHtml(m) {
  const macEnc = encodeId(monitorKey(m)), net = m.node ? null : netFor(m.mac);
  let seen;
  if (m.node) seen = "לא מחובר";   // "נראה" של שרת המשנה אינו נקרא כאן
  else if (NET == null) seen = "לא מחובר · נראה: לא נקרא";
  else if (net && net.last_seen) seen = `לא מחובר · נראה ${ago(net.last_seen)}`;
  else seen = "מעולם לא נראה";
  // WoL של מכונת שרת משנה אינו עובר ב-relay — רק מקומית.
  const wol = m.node ? "" : `<button class="btn sm" onclick="wakeMachine('${macEnc}')">WoL</button>`;
  return `<div class="mon-off" data-mac="${esc(m.mac)}"${m.node ? ` data-node="${esc(m.node)}"` : ""}><span class="mn">${esc(m.name || m.mac)}${m.server ? ` <span data-server>· ${esc(m.server)}</span>` : ""}</span>${UI.status("", seen)}${wol}</div>`;
}
/* שרת משנה שלא נקרא — שורה משלו ברשימה, לא היעלמות של המכונות שלו (עיקרון 5). */
function monitorUnreadRow(r) {
  return `<div class="mon-off" data-node="${esc(r.node || "")}" data-unread><span class="mn">${esc(r.label)} <span class="muted">· שרת משנה</span></span>${UI.status("unk", "לא נקרא")}<span class="sub">${esc(r.error || "בלי סיבה בתשובה")}</span></div>`;
}
function monitorPage() {
  if (!MONITOR && !monitorError) return pagePlaceholder();
  const list = MONITOR ? monitorList() : [];
  const enabled = MONITOR && MONITOR.settings ? MONITOR.settings.enabled === true : null;
  const online = list.filter((m) => m.online), offline = list.filter((m) => !m.online);
  const sub = MONITOR
    ? ["צפייה בתחנות מרחוק", `${online.length} מתוך ${list.length} מחוברות`].map(esc).join(" · ")
    : `<span title="/monitor">המוניטור לא נקרא</span>: ${esc(monitorError)}`;
  // ‏#1300: המתג לבד (בלי פיל מצב בכותרת ובלי הערה למעלה) — המשמעות ב-title שלו ובכרטיס הצפייה.
  const sw = !MONITOR ? "" : `<span class="swrow" title="כבוי כברירת מחדל — הדלקה חושפת 7710 על וילן ההפצה ותופסת באתחול הבא של כל מכונה"><button type="button" class="sw${enabled ? " on" : ""}" role="switch" aria-checked="${enabled ? "true" : "false"}" aria-label="מוניטור לתחנות" onclick="monitorToggle(${enabled ? "false" : "true"})"></button><span class="cap">מוניטור לתחנות</span></span>`;
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "תשתית" }, { label: "מוניטור" }],
    icon: "t-monitor", name: "מוניטור", sub, pill: MONITOR ? "" : UI.pill("err", "לא נקרא"), actions: sw + `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button>`, compact: true });
  let body;
  if (!MONITOR) body = UI.note("err", `לא הצלחתי לקרוא את רשימת המוניטור: ${esc(monitorError)}`);
  else {
    const unread = (MONITOR.remote || []).filter((r) => !r.connected);
    const picks = online.length ? `<div class="mon-list">${online.map(monitorRowHtml).join("")}</div>`
      : `<div class="muted">${list.length ? "אף מחשב לא מחובר עכשיו." : "אין מחשבי בנייה או שיכפול רשומים — הוסיפו אותם בדף המחשבים"}</div>`;
    const rest = offline.length || unread.length
      ? `<div class="mon-rest"><div class="grp">לא מחוברים · ${offline.length}</div>${offline.map(monitorOffRowHtml).join("")}${unread.map(monitorUnreadRow).join("")}</div>` : "";
    // ‏#1851: דגימה אוטומטית שנכשלה — בשם, לא רשימה ישנה שנראית עדכנית (עיקרון 5)
    const stale = monitorPollError ? UI.note("warn", `הרשימה לא עודכנה: ${esc(monitorPollError)}`) : "";
    body = UI.card({ title: "מחשבים מחוברים", small: "נראו ב-90 השניות האחרונות", cls: "c6", body: stale + picks + rest }) + monitorViewerHtml(list, enabled);
  }
  return `<div class="page aligned">${header}<div class="body">${body}</div></div>`;
}

/* ---------- #954 גל 6: הגדרות ----------
   סידור מחדש (נדב 17/10, המוקאפ C:\ImageCtl-Lab\evening-1015\settings-redesign, apple-design §16): חמש קבוצות
   לפי נושא — כללי · שיכפול והפצה · אבטחה · עדכונים ותחזוקה. כל הגדרה שורה אחת של `dl.mkv`: התווית בתחילת
   השורה, השליטה (ערך + "שינוי…", מתג או כפתור) בסופה, באותו טור בכל השורות. ההסבר — הערת קבוצה גלויה מתחת
   לכרטיס, לא רק title בריחוף. **כל שינוי נשמר מיד** (ערך מחלון קטן, מתג בלחיצה) ונרשם ביומן; מתג שכיבויו
   מסוכן פותח קודם חלון אישור עם כפתור אדום, בלי הקלדת מילה (#1270). אין "שמירה"/"ביטול" בכותרת.
   שם השרת = שם המארח (שם אחד, ‏POST /hostname); "מראה" עבר ל"החשבון שלי". */
let SETTINGS = null, settingsError = "";
const SETTING_GROUPS = [
  { card: "general", title: "כללי", foot: "השם מופיע בעץ, בכותרת, במסכי התחנות וברשת. שינוי השם מפעיל את השרת מחדש." },
  { card: "deploy", title: "שיכפול והפצה", foot: "סבב מתחיל לבד כשעבר הזמן הזה בלי מצטרף חדש. קצב אוטומטי כבוי = תמיד התקרה הקבועה; השינוי חל מהגל הבא. יעד שיישאר עם פחות מקום יוצג כ\"לא נכנס\"." },
  // ‏#2059 (מוקאפ 05, נדב 24/10): הכיבוי האוטומטי של הגואי הקטן -- הגדרה אחת לכל סוגי המכונות.
  // #3064 (שלב 2, נדב 14/11): המוח של השרת -- וטו על פעולות הרסניות. הספים עם ברירת מחדל, כמו הגדרות הרשת.
  { card: "brain", title: "המוח של השרת", small: "ניסיוני", foot: "המוח בודק, לפני שהשרת מכשיל גל או מוחק יומן כתיבה, אם המשכפל עוד חי. במצב \"צל\" הוא רושם ביומן בלבד ושום דבר לא נחסם. אין אחוז קבוע: הספים הם זמן שתיקה, וההחזקה תמיד נגמרת בתקרה." },
  { card: "guipower", title: "כיבוי אוטומטי בגואי", small: "משכפל · מחשב בנייה · שחזור", foot: "" },
  { card: "security", title: "אבטחה", foot: "מי שעומד ליד מחשב ומשחזר אליו אימג' מהשרת, כשאין סבב פתוח, מתבקש להיכנס עם משתמש וסיסמה של הקונסולה; בסבב פתוח לא מתבקשת כניסה. השרת מקבל פנייה ממחשב רק אם כתובת ה-IP שלו היא זו שהשרת נתן ל-MAC שלו — כך מחשב אחד לא יכול להתחזות לאחר. כיבוי של כל אחד מהמתגים נרשם ביומן." },
  { card: "update", title: "עדכונים ותחזוקה", foot: "החיבור היוצא לריפו הציבורי נפתח רק בזמן בדיקה או עדכון. ההפעלה מחדש נדחית כשיש עבודה פעילה. קובץ הגיבוי מכיל סודות — לשמור אותו כמו סיסמה." },
  // ‏#2057 (נדב 01/12, מוקאפ פריט 22): כרטיס משלו מתחת ל"עדכונים ותחזוקה"; התוכן שמתחת למתג ב-model_share.js.
  { card: "modelshare", title: "שיתוף דגמי חומרה", small: "כבוי כברירת מחדל", foot: "" },
];
/* שורה: key = מפתח /settings, או שורה מיוחדת (type: name/tls/version/lastcheck/reboot/backup) שהערך שלה בא ממקור אחר.
   ‏more — ההסבר המלא (title). ‏confirmOff — מתג שכיבויו מסוכן: חלון אישור לפני השמירה. */
const SETTING_ROWS = [
  { key: "server_name", card: "general", label: "שם השרת", type: "name", more: "שם אחד: בעץ, בכותרת, במסכי התחנות וברשת" },
  // ‏#1447 (נדב 17/10): לא ב-/settings — ‏GET/POST /timezone (‏timedatectl וההגדרה יחד); ‏timezoneRow.
  { key: "timezone", card: "general", label: "אזור זמן", type: "timezone", action: "שנה…", more: "השעה המקומית במסך השרת, במסכי התחנות ובהפעלה מחדש האוטומטית. השרת שומר זמנים ב-UTC — רק התצוגה מקומית" },
  { key: "ntp_source", card: "general", label: "מקור השעה", type: "ntpsource" },
  { key: "ntp_status", card: "general", label: "מצב השעון", type: "ntpstatus" },
  // #4985 (m3676 סצנה 3): ברירות הדיסק-און-קי כשאין שרת -- ארבעה ערכים, חלון אחד; הגבולות של השרת (usbstick/defaults.py).
  { key: "usb_defaults", card: "deploy", label: "ברירות הדיסק-און-קי", type: "usbdefaults", more: "הערכים שהדיסק-און-קי משתמש בהם כשאין שרת. נכתבים לדיסק-און-קי בעדכון הבא" },
  { key: "session_wait_seconds", card: "deploy", label: "המתנה מהמצטרף האחרון", type: "number", min: 30, more: "סבב מתחיל לבד כשעברו כך וכך שניות בלי מצטרף חדש" },
  // ‏#2056 (מוקאפ 05): כמה זמן הסבב מחכה למשכפל שהפסיק לדווח. מותר רק להגדיל (3–30 דקות); הערך עובר לסוכן ב-hello.
  { key: "lost_wait_seconds", card: "deploy", type: "agenttime", label: "המתנה למחשב שהתנתק באמצע שיכפול",
    sub: "אם הוא לא חוזר בזמן הזה, הוא מסומן \"אבד\" והדיסקים שלו לא שלמים. השאר ממשיכים.",
    unit: "min", min: 180, max: 1800, def: 180, noun: "משכפלים", fieldLabel: "דקות",
    sheetSub: "כמה זמן הסבב מחכה למשכפל שהפסיק לדווח (כבל שזז, סוויץ׳ שמתאתחל), לפני שהוא מסומן \"אבד\".",
    sheetNote: "הערך עובר לכל משכפל בהתחברות הבאה שלו ובתחילת כל סבב. משכפל שלא אישר את הערך עובד עם 3 דקות, ומוצג כאן כ\"לא הוחל\"." },
  // ‏#3658 (נדב 18/11: "גם דיסק וגם רשת אחרי 2 דקות מוותר", "משהו שאני יכול לשנות בהגדרות"): כמה זמן מגירה שמחכה לדיסק, או לרשת, ממתינה לפני שהיא מוותרת. ‏30–900, ברירת מחדל 120; הערך עובר לסוכן ב-hello.
  { key: "drawer_disk_wait_seconds", card: "deploy", type: "agenttime", label: "המתנה של מגירה לדיסק",
    sub: "דיסק שהפסיק לקבל כתיבה: אחרי הזמן הזה המגירה נכשלת, והשאר ממשיכות.",
    unit: "sec", min: 30, max: 900, def: 120, noun: "מכונות", fieldLabel: "שניות",
    sheetSub: "כמה זמן מגירה שהכתיבה אליה עומדת (דיסק שנשלף, כבל, כונן תקוע) ממתינה לפני שהיא מוותרת.",
    sheetNote: "הערך עובר לכל מכונה בהתחברות הבאה שלה ובתחילת כל סבב. מכונה שלא אישרה את הערך עובדת עם 120 שניות, ומוצגת כאן כ\"לא הוחל\"." },
  { key: "drawer_net_wait_seconds", card: "deploy", type: "agenttime", label: "המתנה של מגירה לרשת",
    sub: "הזרם לא מגיע (כבל שנותק, שידור שנעצר): אחרי הזמן הזה המגירה נכשלת, והדיסק לא נמחק.",
    unit: "sec", min: 30, max: 900, def: 120, noun: "מכונות", fieldLabel: "שניות",
    sheetSub: "כמה זמן מגירה שהזרם אליה נעצר ממתינה לפני שהיא מוותרת.",
    sheetNote: "הערך עובר לכל מכונה בהתחברות הבאה שלה ובתחילת כל סבב. מכונה שלא אישרה את הערך עובדת עם 120 שניות, ומוצגת כאן כ\"לא הוחל\"." },
  // ‏#2528 (נדב 12/11): כמה דקות שאלה על משכפל שכבה או אותחל באמצע סבב מחכה לתשובה. השרת מאמת 5–240 (interrupt.py).
  { key: "interrupt_ask_minutes", card: "deploy", label: "המתנה להכרעה על משכפל שכבה באמצע סבב", type: "number", min: 5, max: 240, unit: "דקות",
    more: "משכפל שכבה או אותחל באמצע סבב וחזר: הסבב עוצר ושואל אם לכתוב מחדש את הדיסקים שלא הושלמו. בלי תשובה בזמן הזה הסבב נסגר, ושום דבר לא נכתב. ברירת המחדל 35" },
  // ‏#1303 (נדב 12/10): הקצב הנלמד של המולטיקאסט (‏drive_rates); ‏"false" בלבד מכבה — חסר = אוטומטי.
  { key: "learned_rate_enabled", card: "deploy", label: "קצב שידור אוטומטי לפי הכוננים בחדר", more: "כבוי = תמיד התקרה הקבועה (IMAGESRV_MAX_BITRATE). השינוי חל מהגל הבא", type: "switch", defaultOn: true },
  // ‏#2028 (נדב 23/10, מוקאפ 2028): למידה מ-2 השיכפולים הבאים, כבוי כברירת מחדל. ‏sub — המצב עכשיו (learning.js).
  { key: "learning_enabled", card: "deploy", label: "למידה אוטומטית של הרשת והמחשבים", type: "switch",
    get sub() { return typeof learningRowSub === "function" ? learningRowSub() : ""; } },
  // ‏#1354 (נדב 13/10): יעד שיישארו בו פחות מזה במחיצת המערכת — "לא נכנס". הסוכן מקבל ב-hello.
  { key: "min_free_gb", card: "deploy", label: "מקום פנוי מינימלי אחרי שחזור", type: "number", min: 0, max: 500, unit: "GB", more: "יעד שיישאר עם פחות מזה יוצג כ'לא נכנס'" },
  // ‏#1802 (נדב 04/11): מחשב לא רשום ברשת ההפצה נשאר על המסך (F2 = הפעלה מחדש). ‏UEFI בלבד — ב-BIOS לעולם אין עלייה אוטומטית (משכפלים, #345). ‏0 (ברירת המחדל) = כבוי; השרת מאמת 0–600; הסוכן מקבל ב-hello.
  { key: "unregistered_autoboot_seconds", card: "deploy", label: "מחשב לא רשום: עלייה אוטומטית מהדיסק", type: "number", min: 0, max: 600, unit: "שניות", prefix: "אחרי", zeroText: "כבויה",
    rangeText: "הערך חייב להיות בין 0 ל-600 שניות" },
  // ‏#1864 (נדב 20/10): כבוי (ברירת המחדל) = מדגם של ~5% מהבלוקים; דלוק = כולם. השרת מאמת true/false.
  { key: "readback_full", card: "deploy", label: "אימות מלא אחרי הכתיבה", type: "switch",
    more: "אימות מלא מוסיף כ-5 דק' לסבב של 4 מגירות. כבוי (ברירת המחדל): נבדק במדגם — כ-5% מהבלוקים בשימוש, מפוזרים על כל המחיצה (התחלה, אמצע, סוף ואקראי)" },
  // ‏#1972 (נדב 22/10): השרת שולח שאילתות IGMP ברשת ההפצה — סוויץ' עם IGMP snooping בלי querier מציף או חוסם. חסר = דלוק.
  { key: "igmp_querier", card: "deploy", label: "שאילתות IGMP ברשת ההפצה", type: "switch", defaultOn: true, confirmOff: true,
    more: "השרת שולח שאילתת IGMP כל 125 שניות בכרטיס ההפצה, כדי שהמתג ידע מי ביקש לקבל את השידור. כשהתקן אחר עם כתובת נמוכה יותר שולח שאילתות ברשת, השרת מפסיק לשאול. המצב במסך הבריאות." },
  { key: "class_deploy_enabled", card: "deploy", label: "הפצה לכיתה ממסך התחנה", more: "כבוי במהדורת השיכפול — הכרטיס יורד מהתפריט והשרת מסרב לסבב כיתה", type: "switch" },
  // ‏#3268 (נדב 14/11): כבוי (ברירת המחדל) — דיסק מכני נתמך כמקור בלבד, וכיעד מסומן "איטי" (אדום) כבר בבדיקה בהכנסה. דלוק — הוא נמדד מול ציפייה של דיסק מכני.
  { key: "hdd_support", card: "deploy", label: "תמיכה ב-HDD", type: "switch", defaultOn: false,
    more: "כבוי (ברירת המחדל): דיסק מכני (HDD) נתמך כמקור בלבד, וכיעד הוא מסומן \"איטי\" באדום כבר כשמכניסים אותו. דלוק: דיסק מכני נמדד מול ציפייה של דיסק מכני, ולא מסומן איטי רק כי הוא מכני." },
  // ‏#86 (נדב 04/11, 12/11): דלוק — כשהקושחה לא מכירה את התעודה שהאימג' חתום בה, הסוכן מחיל את עדכון ה-db החתום של מיקרוסופט שמגיע עם האימג'. צריך מוקאפ: מיקום השורה והנוסח.
  { key: "secure_boot_db_update", card: "deploy", label: "הכשרת המחשב לאימג' בשחזור (עדכון UEFI db)", type: "switch", defaultOn: true,
    more: "דלוק (ברירת המחדל): מחשב שה-Secure Boot שלו לא מכיר את התעודה שהאימג' חתום בה (למשל Windows UEFI CA 2023) מקבל בזמן השחזור את עדכון ה-db החתום של מיקרוסופט — רק אם הוא צורף לאימג', והחתימה שלו אומתה מול המפתח שבמחשב. התוצאה נבדקת בקריאה חוזרת ונרשמת ביומן. כבוי: לא נכתב דבר, והשחזור נעצר כמו היום עם \"המחשב לא יאמין לאימג'\"." },
  { key: "cloner_beep", card: "deploy", label: "צלילי המשכפל ומחשב הבנייה", type: "switch", defaultOn: true,
    more: "דלוק (ברירת המחדל): מנגינה לכל מצב, ברמקול הפנימי של המחשב — במשכפל ובמחשב הבנייה. הצלחה: ארבעה צלילים עולים. כשל (בסוף, באמצע, או שהמקור נכשל): גבוה-נמוך מתחלף, כשתי שניות. ניתוק רשת: שלושה צלילים יורדים. הרשת חזרה: שניים עולים. מגירה שנשלפה: ארבע דפיקות קצרות. כבוי: שקט — המסך מראה הכול כרגיל." },
  // ‏#3039 (נדב 01/12): דלוק (ברירת המחדל). כבוי = השרת לא משווה היסטוריית SMART בין סבבים, ולכן אין "עלה מאז הסבב הקודם" ואין שאלה כתומה מהשוואה.
  // שער ה-SMART שבסוכן (דיסק אדום) ו-F1 אינם מושפעים. אותו מתג כמו בחלון "צעדים ראשונים".
  { key: "smart_check_enabled", card: "deploy", label: "בדיקת SMART לכל דיסק", type: "switch", defaultOn: true,
    more: "דלוק (ברירת המחדל): לפני כל סבב השרת משווה את מאפייני ה-SMART של כל דיסק לסבב הקודם שלו, וצובע את המגירה לפי מה שעלה. כבוי: אין השוואה בין סבבים. דיסק שנכשל ב-SMART עדיין נעצר באדום, והקריאה עצמה נשמרת." },
  // ‏#2059 (מוקאפ 05): כיבוי כשאין פעילות (אזהרה 30ש' לפני), וספירה לכיבוי בסוף משימה. בלי "לא לכבות לבד" -- ממתין להכרעת נדב.
  { key: "gui_idle_poweroff_seconds", card: "guipower", type: "agenttime", label: "כיבוי כשאין פעילות",
    sub: "אזהרה על המסך 30 שניות לפני. כל מקש או תזוזת עכבר מאפסים.",
    unit: "min", min: 60, max: 3600, def: 300, prefix: "אחרי", noun: "מכונות", fieldLabel: "דקות",
    sheetSub: "מחשב שעומד במסך בלי משימה ובלי שנוגעים בו נכבה אחרי הזמן הזה." },
  { key: "gui_end_poweroff_seconds", card: "guipower", type: "agenttime", label: "ספירה לכיבוי בסוף משימה",
    sub: "אפשר לעצור את הספירה מהמסך. אז המחשב נשאר דלוק עד שלוחצים על כבה.",
    unit: "sec", min: 10, max: 300, def: 20, noun: "מכונות", fieldLabel: "שניות",
    sheetSub: "אחרי שמשימה מסתיימת בהצלחה, המסך סופר לאחור ומכבה. דיסק בעייתי עוצר את הספירה תמיד." },
  // #3064: המתג, והגבול העליון של תקציב הרשת. ספים טכניים של המוח אינם הגדרות (נדב 14/11 בערב): הערך בקוד, והמוח שולט בו.
  { key: "brain_veto_mode", card: "brain", label: "וטו על פעולות הרסניות", type: "brainmode",
    sub: "כבוי, צל (רושם בלבד, ברירת המחדל) או פעיל (חוסם)" },
  // #3064 (שלב 3): הגבול העליון של תקציב הרשת. 0 = נמדד מהכרטיס. הטווח התאום: `budget.CEILING_RANGE` בשרת.
  { key: "brain_net_ceiling_mbps", card: "brain", label: "תקרת רשת ההפצה", type: "number", min: 0, max: 100000, unit: "Mbps", zeroText: "נמדד מהכרטיס",
    rangeText: "תקרת רשת ההפצה: 0 (נמדד מהכרטיס) או 10–100000",
    more: "הגבול העליון לתעבורה של רשת ההפצה: השידור קודם, וההורדות מקבלות רק את מה שנשאר ממנו. המוח מודד ומתאים לבד בתוך הגבול, ואין אחוז קבוע. 0 = נמדד מהכרטיס (90% ממהירות הקישור, ואם היא לא נקראת, 900)" },
  // #3064 (K12): המוח רושם בצל, לפני כל סבב וגל, אם השרת מחזיק עוד גל לפי המעבד שלו. כבוי: רושם בלבד. דלוק: מסרב לפתוח.
  { key: "brain_cpu_gate", card: "brain", label: "שער מעבד לפני פתיחת גל", type: "switch",
    more: "כבוי (ברירת המחדל): המוח רק רושם ביומן שלו אם הגל היה נפתח או ממתין לפי כוח העיבוד של השרת. דלוק: כשההכרעה היא 'להמתין' הסבב לא נפתח, וההודעה אומרת למה. לעולם אינו עוצר סבב שכבר רץ, ולעולם לא כשלא נמדד" },
  { key: "brain_scheduled_cast", card: "brain", type: "switch", label: "המתנה למשכפלים לפני שידור",
    more: "כבוי כברירת מחדל. במצב אכיפה, גל שמוכן לשידור ממתין למספר המשכפלים שקבע המוח או לתום הזמן מפתיחת הגל. אפשר להתחיל ידנית." },
  { key: "problem_disk_rule", card: "guipower", type: "lockedrule", label: "מחשב עם דיסק בעייתי",
    sub: "נשאר דלוק עד שמישהו לוחץ \"כבה\" (#2024)" },
  // נדב 18/10: מתג + "אחרי N דקות" (1–1440). ‏console_idle_seconds נשאר בשניות בשרת, 0 = כבוי.
  { key: "console_idle_seconds", card: "security", label: "ניתוק אוטומטי בחוסר פעילות", type: "idleswitch",
    more: "קונסולה פתוחה בלי מגע (עכבר/מקלדת) — מתנתקת אחרי הזמן שנקבע; תקף מיד לסשן הזה. כבוי — אין ניתוק בחוסר פעילות" },
  { key: "console_idle_seconds", card: "security", label: "אחרי", type: "idleminutes" },
  // נדב 18/10: "תכלס לא צריך לזה MFA. אם בנוי, אפשר להפעיל או לא" — כבוי כברירת מחדל.
  { key: "mfa_required_for_admins", card: "security", label: "חיוב אימות דו-שלבי למנהלים", type: "switch",
    more: "דלוק: כל מנהל (חוץ מהמקומי שנוצר בהתקנה) חייב לרשום MFA בכניסה הבאה. כבוי (ברירת המחדל): אין חיוב — מי שהפעיל MFA ממשיך להתבקש לקוד, ואפשר להפעיל או לבטל מ\"החשבון שלי\"." },
  // ‏#3066 (נדב 01/12): משתמש הפצה נכנס לקונסולה מהטלפון בסיסמה בלבד, בלי MFA, ורק לנתיב מצב שלט. כבוי כברירת מחדל.
  { key: "remote_mode_enabled", card: "security", label: "מצב שלט: משתמש הפצה נכנס מהטלפון", type: "switch",
    more: "דלוק: משתמש הפצה נכנס מהטלפון בשם משתמש וסיסמה בלבד, בלי אימות דו-שלבי, ורואה רק את מצב השלט (אימג'ים וסבבים). כבוי (ברירת המחדל): משתמש הפצה אינו נכנס לקונסולה. הכיבוי מנתק אותו מיד, והשינוי נרשם ביומן עם שם המשנה." },
  { key: "recovery_require_login", card: "security", label: "שחזור מהשרת בלי סבב דורש כניסה", type: "switch", confirmOff: true,
    more: "מי שעומד ליד מחשב ומשחזר אליו אימג' מהשרת, כשאין סבב פתוח, מתבקש להיכנס עם משתמש וסיסמה של הקונסולה. בסבב פתוח לא מתבקשת כניסה. מומלץ דלוק." },
  { key: "identity_check", card: "security", label: "אימות מחשבים לפי כתובת ה-DHCP", type: "switch", defaultOn: true, confirmOff: true,
    more: "השרת מקבל פנייה ממחשב רק אם כתובת ה-IP שלו היא זו שהשרת נתן ל-MAC שלו. כך מחשב אחד לא יכול להתחזות לאחר. לכבות רק כשה-DHCP ברשת ההפצה אינו השרת הזה. הכיבוי נרשם ביומן." },
  // ‏#2450 (נדב 04/11): הסיסמה שנועלת את ה-GRUB של השרת (e, c וערך השחזור) ושל התחנות (#2437). ‏POST /grub-password,
  // מנהל בלבד, וכל צפייה ביומן. לא בערוץ בין השרתים — לכל שרת סיסמה משלו.
  { key: "grub_password", card: "security", label: "סיסמת GRUB", type: "grubpw",
    more: "משתמש imagesrv. נדרשת לערך השחזור של השרת ולעריכת ערך (e) או שורת הפקודה (c) בתפריט ה-GRUB של השרת ושל התחנות. כל צפייה נרשמת ביומן" },
  // ‏#1973 (נדב 22/10): ‏GET/POST /ups — אין UPS / USB / רשת (שרת NUT). המצב החי מאותו מנטר שמכבה את השרת.
  { key: "ups", card: "general", label: "UPS (אל-פסק)", type: "ups",
    more: "בנפילת חשמל השרת רושם ביומן; בסוללה נמוכה הוא עוצר בגלוי את מה שרץ ונכבה מסודר" },
  { key: "tls", card: "security", label: "תעודת TLS", type: "tls" },
  { key: "version", card: "update", label: "גרסה מותקנת", type: "version" },
  // ‏#3039 (נדב 01/12): מתג כללי להתראות במייל. דלוק (ברירת המחדל) — אירוע נכנס לתור לפי הכללים ולחשבון השליחה (לשונית "התראות במייל"). כבוי — אירועים חדשים לא נכנסים לתור.
  { key: "email_alerts_enabled", card: "update", label: "התראות במייל", type: "switch", defaultOn: true,
    more: "דלוק (ברירת המחדל): אירועים נשלחים לפי הכללים והחשבון בלשונית \"התראות במייל\". בלי חשבון שליחה אין מה לשלוח. כבוי: אירועים חדשים לא נכנסים לתור; מה שכבר בתור ממשיך להישלח." },
  { key: "update_enabled", card: "update", label: "עדכון גרסה מהקונסולה", more: "כבוי כברירת מחדל; החיבור היוצא לריפו הציבורי נפתח רק בזמן בדיקה/עדכון", type: "switch" },
  { key: "last_check", card: "update", label: "בדיקה אחרונה", type: "lastcheck" },
  { key: "auto_reboot", card: "update", label: "הפעלה מחדש אוטומטית", type: "reboot", more: "כבוי / כל יום / פעם בשבוע; בזמן עבודה ההפעלה נדחית" },
  // ‏#1895/#1956 (נדב 06/11): המסד מגובה ביום בשעה שנבחרה ובכל שינוי אימג', אל כונן השרת או תיקייה מעוגנת.
  // ‏SMB/NFS הם לאחסון האימג'ים. השרת כותב וקורא בחזרה קובץ בדיקה לפני שהוא שומר (‏POST /backup-target).
  // ‏#2865 (מוקאפ 2865-backup-off, נדב 11/11): המתג. ‏POST /backup-policy {enabled}; כבוי — פס כתום בבית ובהגדרות.
  { key: "backup_enabled", card: "update", label: "גיבוי אוטומטי", type: "backupswitch",
    sub: "כשהוא כבוי אין גיבוי יומי ואין גיבוי בשינוי אימג׳. הגיבויים הקיימים נשארים." },
  { key: "backup_target", card: "update", label: "יעד גיבוי המסד", type: "backuptarget",
    more: "כונן השרת, או תיקייה מעוגנת על כונן אחר. גיבוי שעבר עליו יותר מיום מסומן 'ישן' בבריאות" },
  { key: "backup_policy", card: "update", label: "מדיניות גיבוי המסד", type: "backuppolicy",
    more: "פעם ביום בשעה שנבחרה, ובנוסף מיד בכל העלאה ובכל מחיקה של אימג'. אם רץ סבב, הגיבוי מחכה לסיומו. כשהמקום השמור מתמלא נמחק הגיבוי הישן ביותר, ואימג'ים לא נמחקים" },
  { key: "backup", card: "update", label: "גיבוי הגדרות", type: "backup", more: "קובץ עם הגדרות השרת, לשחזור אחרי התקנה מחדש" },
  // ‏#2057 (נדב 01/12): כבוי כברירת מחדל. השרת אינו שולח דבר — המנהל פותח דיון בריפו הציבורי או מוריד קובץ (model_share.js).
  { key: "share_models", card: "modelshare", label: "שיתוף דגמי חומרה בין התקנות", type: "switch",
    sub: "השרת עצמו לא שולח דבר. אתה פותח דיון בריפו הציבורי, או מוריד קובץ ושולח בעצמך." },
];
function settingRow(key) { return SETTING_ROWS.find((r) => r.key === key); }
/* הערך כפי שהשרת החזיר, מנורמל: מתג → boolean (#855: חסר = דלוק), השאר מחרוזת. */
function settingCurrent(key) {
  const r = settingRow(key), v = SETTINGS ? SETTINGS[key] : undefined;
  if (r && r.type === "switch") return r.defaultOn ? v !== "false" : v === "true";
  return v == null ? "" : String(v);
}
/* שניות → מה שאדם קורא: ‏600 → "10 דקות". */
function settingSecondsText(v) {
  const n = Number(v);
  if (v === "" || !Number.isFinite(n)) return "לא נקבע";
  return n % 60 === 0 && n >= 60 ? `${n / 60} ${n === 60 ? "דקה" : "דקות"}` : `${n} שניות`;
}
function ghostBtn(label, fn) { return `<button class="btn sm flat" type="button" onclick="${fn}">${esc(label)}</button>`; }
/* ‏dl.kv של המוקאפ: [dt, dd(html)] */
function settingsKv(rows) { return `<dl class="mkv">${rows.map(([dt, dd, attrs, sub]) => `<dt${sub ? ` class="hint"` : ""}${attrs || ""}>${esc(dt)}${sub ? `<small class="sub">${esc(sub)}</small>` : ""}</dt><dd${attrs || ""}>${dd}</dd>`).join("")}</dl>`; }
/* ‏#1676: "לא נקרא" נשאר גלוי (עיקרון 5), אבל שגיאת מערכת גולמית (נתיב, Errno) — מאחורי "פרטים טכניים",
   כמו UI.noteTech; משפט עברי מהשרת נשאר בשורה. */
function settingUnreadHtml(err) {
  const raw = err == null ? "" : String(err);
  if (raw && isRawTechnical(raw)) return `<span class="muted">לא נקרא</span><details class="tech"><summary>פרטים טכניים</summary><code dir="ltr">${esc(raw)}</code></details>`;
  return `<span class="muted">לא נקרא${raw ? ": " + esc(raw) : ""}</span>`;
}
/* ‏#1675: יחידה עברית אינה עטופה ב-ltr ("שגיאות 0"); ‏0 עם zeroText = כבוי. */
function settingNumberText(r, v) {
  if (v === "") return `<span class="muted">לא נקבע</span>`;
  if (r.zeroText && Number(v) === 0) return `<span class="muted">${esc(r.zeroText)}</span>`;
  const text = r.unit ? `${v} ${r.unit}` : settingSecondsText(v);
  return `<bdi>${esc(r.prefix ? `${r.prefix} ${text}` : text)}</bdi>`;
}
const REBOOT_DAYS = ["יום שני", "יום שלישי", "יום רביעי", "יום חמישי", "יום שישי", "שבת", "יום ראשון"];
/* שורה אחת: "כבוי" / "כל יום ב-03:00" / "כל יום שני ב-03:00". */
function autoRebootText() {
  const mode = settingCurrent("auto_reboot"), at = settingCurrent("auto_reboot_time");
  if (mode === "off" || mode === "") return "כבוי";
  if (mode === "daily") return `כל יום ב-${at}`;
  if (mode === "weekly") return `כל ${REBOOT_DAYS[Number(settingCurrent("auto_reboot_weekday"))] || "שבוע"} ב-${at}`;
  return mode;
}
function settingSwitchHtml(r) {
  const off = secondaryReadOnlyRow(r) ? " disabled" : "";
  return `<label class="msw solo" id="srow-${r.key}"><input type="checkbox" role="switch" aria-label="${esc(r.label)}"${settingCurrent(r.key) ? " checked" : ""}${off} onchange="settingsSwitch('${r.key}', this)"><span class="track"></span></label>`;
}
/* שינוי שם בהקשר של שרת משנה: ‏/hostname אינו בערוץ בין השרתים (מפעיל את שרת המשנה מחדש) — משנים מהקונסולה שלו. */
function secondaryReadOnlyRow(r) { return r.type === "name" && !!SERVER_CTX; }
function tlsRowHtml() {
  if (!TLS_STATUS) return settingUnreadHtml(tlsError || "לא נטען");
  if (!TLS_STATUS.enabled) return `<span class="muted">בלי TLS (גישה מהמחשב המקומי בלבד)</span>`;
  const c = TLS_STATUS.on_disk;
  const warn = (TLS_STATUS.pending_restart ? ` ${UI.pill("warn", "ממתינה לאתחול")}` : "")
    + (TLS_STATUS.covers_hostname ? "" : ` ${UI.pill("warn", "השם אינו בתעודה")}`);
  return `<span class="sv">${esc(c.self_signed ? "תעודה עצמית" : "תעודה חתומה")} <span class="muted">· בתוקף עד</span> ${tlsExpiryHtml(c.not_after)}</span>${warn} ${ghostBtn("פרטים…", "tlsDetailsSheet()")}`;
}
/* נדב 18/10: ניתוק בחוסר פעילות — בדקות בממשק, בשניות בשרת (0 = כבוי). */
const IDLE_MAX_MINUTES = 1440, IDLE_DEFAULT_SECONDS = 600;
function idleSecondsNow() {
  const n = Number(SETTINGS && SETTINGS.console_idle_seconds);
  return Number.isFinite(n) ? n : IDLE_DEFAULT_SECONDS;
}
function idleMinutesText(seconds) {
  const m = Math.max(1, Math.round(seconds / 60));
  return m === 1 ? "דקה אחת" : `${m} דקות`;
}
async function idleSave(seconds) {
  await post("/settings", { console_idle_seconds: String(seconds) });
  if (ME) { ME.idle_seconds = seconds; startIdleWatch(); }   // תקף מיד, בלי כניסה מחדש
  toast(seconds ? `ניתוק אוטומטי: אחרי ${idleMinutesText(seconds)} — נרשם ביומן` : "ניתוק אוטומטי כבוי — נרשם ביומן");
  await loadSettingsData();
}
function idleSwitch(input) {
  if (!isAdmin()) return;
  const want = !!(input && input.checked);
  input.disabled = true;
  idleSave(want ? IDLE_DEFAULT_SECONDS : 0).catch((e) => { input.checked = !want; input.disabled = false; toast(e.message); });
}
function idleMinutesSheet() {
  if (!isAdmin()) return;
  sheet({ title: "ניתוק אוטומטי בחוסר פעילות", sub: "אחרי כמה דקות בלי מגע הקונסולה מתנתקת.",
    fields: [{ id: "v", label: `דקות (1–${IDLE_MAX_MINUTES})`, value: String(Math.max(1, Math.round(idleSecondsNow() / 60))), dir: "ltr" }],
    onSubmit: async (v) => {
      const value = String(v.v == null ? "" : v.v).trim(), n = Number(value);
      if (value === "" || !Number.isInteger(n) || n < 1 || n > IDLE_MAX_MINUTES)
        throw new Error(`מספר שלם של דקות, 1–${IDLE_MAX_MINUTES}`);
      await idleSave(n * 60);
    } });
}
