/* #2475 (פרוסה 3 של פיצול console.js, בלי שינוי התנהגות): דף היומן — סינון, טעינה, שורות ופירוט. נחתך כמות שהוא מ-console.js, בלי שינוי בשורה אחת.
   נטען **לפני** console.js (index.html), אחרי console-permissions.js: טבלת העמודים שם (`PAGES`) מחזיקה את `logs` ואת `loadJournalData` כערכים בזמן הטעינה. הסמלים כאן עצמם נקראים רק בזמן ריצה. */

/* ---------- #954 גל 6: יומן ----------
   נבנה לפי docs/design/console-redesign/logs.md: יומן אחד (לא "אירועים/Audit"),
   שורת סינון בדף (q · סוג · משתמש · טווח) — לא במודאל — מול
   ‏/journal?q&event&user&from&to&limit; "עוד" מביא את הדף הבא עם before=<id של
   השורה האחרונה> ומוסיף (#1008). ‏X-Journal-Total = הסך; חסר (סינון מכונה/חיפוש)
   = לא ידוע, לא 0. ייצוא = /journal.csv עם אותו סינון. חומרה = severity מהשרת
   (#968; ok/info/warn/err); "יעד" כעמודה מבנית — דורש API, ולכן text מוצג מתחת למשפט. */
const logInit = () => ({ q: "", event: "", user: "", range: "", since: "", until: "", limit: 200,
                         level: "attention",   // #3157: ברירת המחדל "דורש תשומת לב"; "" = הכול
                         rows: null, err: "", truncated: false, events: null, total: null, more: false });
let LOG = logInit();
const LOG_RANGES = [["", "כל הזמן"], ["today", "היום"], ["7d", "7 ימים"], ["30d", "30 יום"], ["custom", "טווח…"]];
/* #3157: ‏level=attention — חומרה warn/err בלבד, מסונן בשרת (journal_he.events_of). */
const LOG_LEVELS = [["attention", "דורש תשומת לב"], ["", "הכול"]];
/* ‏stage 3: עמודת "חומרה" כפיל עם מילה (console-full.html logTable) — לא נקודה צבעונית לבדה. */
const LOG_SEV_SHORT = { ok: "הושלם", info: "מידע", warn: "אזהרה", err: "שגיאה" };
const LOG_SEV_HE = { ok: "הושלם / אושר", info: "מידע", warn: "דורש תשומת לב", err: "כשל / סירוב" };

/* חותמות השרת הן UTC ISO (now_iso) — הטווח מחושב באותו ציר. ‏#1933: "היום" מתחיל בחצות של השרת. */
function logSince(range, now = Date.now()) {
  if (range === "today") return wallToUtc(zoneDay(now));
  const days = range === "7d" ? 7 : range === "30d" ? 30 : 0;
  return days ? new Date(Date.now() - days * 86400000).toISOString().slice(0, 19) : "";
}
function logParams() {
  const p = new URLSearchParams();
  if (LOG.level) p.set("level", LOG.level);
  if (LOG.q) p.set("q", LOG.q);
  if (LOG.event) p.set("event", LOG.event);
  if (LOG.user) p.set("user", LOG.user);
  // ‏#1933: הטווח המוקלד הוא שעון-הקיר של השרת (כמו הזמנים בטבלה) — נשלח לשרת ב-UTC.
  const since = LOG.range === "custom" ? wallToUtc(LOG.since) : logSince(LOG.range);
  if (since) p.set("from", since);
  // "עד" הוא דקה שלמה (datetime-local): בלי :59, "10:00" כמחרוזת פוסל 10:00:15.
  if (LOG.range === "custom" && LOG.until) p.set("to", wallToUtc(LOG.until + ":59"));
  return p;
}
function logQuery(before) {
  const p = logParams();
  p.set("limit", String(LOG.limit));
  if (before != null) p.set("before", String(before));
  return "?" + p.toString();
}
/* ‏#1008: הייצוא — אותו סינון, בלי limit (השרת: עד חלון הסריקה, 20,000). */
function logCsvHref() {
  const qs = logParams().toString();
  return "/api/console/journal.csv" + (qs ? "?" + qs : "");
}
async function loadJournalData(append = false) {
  try {
    if (!LOG.events) LOG.events = await api("/journal/events");
  } catch (e) { LOG.events = null; }   // הסינון לפי סוג לא זמין — הרשימה עצמה עדיין נקראת
  try {
    // fetch ישיר ולא api(): הכותרת X-Journal-Search-Truncated — "לא בדקנו
    // הכל" אינו "אין תוצאות" (עיקרון 5).
    const last = append && LOG.rows && LOG.rows.length ? LOG.rows[LOG.rows.length - 1].id : null;
    const response = await apiFetch(consoleUrl("/journal" + logQuery(last)), { credentials: "same-origin" });
    if (response.status === 401) { showLogin(); return; }
    if (!response.ok) {
      let detail = "שגיאה " + response.status;
      try { detail = (await response.json()).detail || detail; } catch (e) {}
      throw new Error(detail);
    }
    LOG.truncated = response.headers.get("X-Journal-Search-Truncated") === "true";
    const total = response.headers.get("X-Journal-Total");
    LOG.total = total != null && /^\d+$/.test(total) ? Number(total) : null;
    const page = await response.json();
    LOG.more = page.length >= LOG.limit;
    LOG.rows = last != null ? LOG.rows.concat(page) : page;
    JOURNAL = LOG.rows;
    LOG.err = "";
  } catch (e) {
    LOG.rows = null; LOG.err = e.message;
    toast("טעינת היומן נכשלה: " + e.message);
  }
  if (current === "logs") renderCurrent();
}
function logFilter(key, value) {
  LOG[key] = value;
  if (key === "range" && value === "custom" && !LOG.since && !LOG.until) { renderCurrent(); return; }   // קודם התאריכים
  loadJournalData();
}
function logMore() { loadJournalData(true); }
function logEventLabel(ev) { const e = (LOG.events || []).find((x) => x.event === ev); return e ? e.label : ev; }

/* ‏#2901: משפט באנגלית בלי אות עברית אחת ("no DHCP lease for this mac (hello)", "missing field: name") אינו "מה קרה" למפעיל —
   גם באירוע שאינו שגיאת שרת. שם בודד ("LAB303-03", "ubuntu-24") אינו משפט ונשאר בשורה. */
function journalDiagnostic(row) {
  const text = String(row.text == null ? "" : row.text);
  const englishSentence = !/[֐-׿]/.test(text) && (text.match(/(?:^|\s)[A-Za-z]{2,}[,.:;)]?(?=\s|$)/g) || []).length >= 3;
  return isSystemDiagnostic(row.text) || englishSentence
    || (["server_warning", "server_error"].includes(row.event) && isRawTechnical(row.text));
}

function logRowHtml(r, i) {
  const cls = journalCls(r);
  const t = isToday(r.ts) ? fmtHour(r.ts) : `${fmtDate(r.ts)} ${fmtHour(r.ts)}`;
  const detail = journalDiagnostic(r) ? `${isSystemDiagnostic(r.text) || /^server_/.test(r.event || "") ? "שגיאת מערכת" : "פירוט טכני"} · הפירוט בפרטי האירוע` : r.text;
  return { attrs: `onclick="openLogDetail(${i})" tabindex="0"`, cells: [
    `<span class="name">${esc(r.label || r.event || "")}</span>${detail ? `<span class="sub">${esc(detail)}</span>` : ""}`,
    esc(r.user || "המערכת"),
    `<span class="mono">${esc(t)}</span>`,
    `<span title="${esc(LOG_SEV_HE[cls] || "")}">${UI.pill(cls, LOG_SEV_SHORT[cls] || cls)}</span>`,
    `<div class="acts"><button class="btn sm" onclick="event.stopPropagation();openLogDetail(${i})">פרטים</button></div>`] };
}
function logBarHtml(rows) {
  const users = new Set((USERS || []).map((u) => u.username));
  for (const r of rows) if (r.user) users.add(r.user);
  if (LOG.user) users.add(LOG.user);
  const opt = (v, label, cur) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(label)}</option>`;
  const events = LOG.events
    ? `<select aria-label="סוג אירוע" onchange="logFilter('event', this.value)">${opt("", "כל סוגי האירועים", LOG.event)}${LOG.events.map((e) => opt(e.event, e.label, LOG.event)).join("")}</select>`
    : `<span class="cap" title="סוגי האירועים לא נקראו · /journal/events">סוג: לא נקרא</span>`;
  const custom = LOG.range === "custom"
    ? `<input type="datetime-local" aria-label="מתאריך" value="${esc(LOG.since)}" onchange="logFilter('since', this.value)"><input type="datetime-local" aria-label="עד תאריך" value="${esc(LOG.until)}" onchange="logFilter('until', this.value)">`
    : "";
  const level = `<select aria-label="חומרה" onchange="logFilter('level', this.value)">${LOG_LEVELS.map(([v, l]) => opt(v, l, LOG.level)).join("")}</select>`;
  return `<div class="dg-bar"><input type="search" value="${esc(LOG.q)}" placeholder="חיפוש בטקסט (מחשב, כיתה, אימג')…" aria-label="חיפוש ביומן" onchange="logFilter('q', this.value.trim())" style="width:240px">${level}${events}<select aria-label="משתמש" onchange="logFilter('user', this.value)">${opt("", "כל המשתמשים", LOG.user)}${[...users].sort().map((u) => opt(u, u, LOG.user)).join("")}</select><select aria-label="טווח זמן" onchange="logFilter('range', this.value)">${LOG_RANGES.map(([v, l]) => opt(v, l, LOG.range)).join("")}</select>${custom}<span class="sp"></span><span class="n">${rows.length} אירועים</span></div>`;
}

function logs() {
  if (!LOG.rows && !LOG.err) return pagePlaceholder();
  const rows = LOG.rows || [];
  const filters = [LOG.level ? LOG_LEVELS.find(([v]) => v === LOG.level)[1] : "", LOG.q ? `"${LOG.q}"` : "", LOG.event ? logEventLabel(LOG.event) : "", LOG.user,
    LOG.range ? (LOG.range === "custom" ? `${LOG.since || "…"} – ${LOG.until || "…"}` : LOG_RANGES.find(([v]) => v === LOG.range)[1]) : ""].filter(Boolean);
  const sub = LOG.rows
    ? [LOG.total != null ? `${rows.length} מתוך ${LOG.total} אירועים` : `${rows.length} אירועים מוצגים (הסך לא נמסר)`, filters.length ? "מסונן: " + filters.join(" · ") : "בלי סינון — האחרונים"].map(esc).join(" · ")
    : `<span title="/journal">היומן לא נקרא</span>: ${esc(LOG.err)}`;
  const pill = !LOG.rows ? UI.pill("err", "לא נקרא") : LOG.truncated ? UI.pill("warn", "חיפוש חלקי") : "";
  const header = UI.objHeader({ crumbs: [{ label: "שרת אימג'ים", onclick: "selectPageById('home')" }, { label: "ניהול" }, { label: "יומן" }],
    icon: "t-log", name: "יומן", sub, pill,
    actions: `<button class="btn" onclick="refreshPage()">${uiIcon("refresh")} רענן</button><a class="btn" href="${esc(logCsvHref())}" download>ייצוא CSV</a>` });
  let body;
  if (!LOG.rows) body = UI.note("err", `לא הצלחתי לקרוא את היומן: ${esc(LOG.err)}`);
  else {
    const truncated = LOG.truncated ? UI.note("warn", "החיפוש כיסה רק את השורות האחרונות ביומן — צמצמו עם טווח תאריכים או סוג אירוע.") : "";
    const table = UI.datagrid({ cls: "acts-on", columns: ["מה קרה", "מי", "זמן", "חומרה", ""], rows: rows.map(logRowHtml),
      // #3157: רק "דורש תשומת לב" ושום דבר לא נמצא = אין מה לטפל בו, לא "היומן ריק"
      empty: LOG.level && filters.length === 1 ? "אין אירועים שדורשים תשומת לב — \"הכול\" מציג את כל היומן"
        : filters.length ? "אין אירועים שתואמים לסינון" : "היומן ריק — עדיין לא נרשם אירוע" });
    const more = LOG.more
      ? `<button class="btn sm" onclick="logMore()">עוד ${LOG.limit}</button>`
      : `<span class="cap">זה הכול לסינון הזה</span>`;
    body = `<div class="c12 card"><div class="card-h"><span>אירועים</span></div>${logBarHtml(rows)}${truncated ? `<div style="padding:12px 12px 0">${truncated}</div>` : ""}<div class="card-b flush">${table}</div><div class="dg-bar foot"><span class="n">מוצגים ${rows.length}</span><span class="sp"></span>${more}</div></div>`;
  }
  const cap = `<div class="c12 cap">לחיצה על שורה פותחת את הפרטים הטכניים (event, המזהים). החומרה היא כפי שהשרת קבע (severity ב-/journal). הייצוא הוא אותו סינון, עד 20,000 שורות. עמודת "יעד" מבנית — עדיין לא זמין בשרת.</div>`;
  return `<div class="page">${header}<div class="body">${body}${cap}</div></div>`;
}
function openLogDetail(i) {
  const row = (LOG.rows || [])[i];
  if (!row) { toast("אירוע לא נמצא"); return; }
  const cls = journalCls(row);
  const who = row.user || "המערכת";
  openDrawer("פרטי אירוע", `<div class="page drw">${UI.kv([
    ["זמן", `<span class="mono">${esc(fmtDate(row.ts))} ${esc(fmtHour(row.ts))}</span>`],
    ["חומרה", UI.status(cls, LOG_SEV_HE[cls] || cls)],
    ["מה קרה", esc(row.label || "")],
    ["פירוט", journalDiagnostic(row) ? (isSystemDiagnostic(row.text) || /^server_/.test(row.event || "") ? "שגיאת מערכת" : "") + technicalDetails(row.text) : esc(row.text || "") || `<span class="muted">—</span>`],
    ["מזהה אירוע", `<span class="mono">${esc(row.event || "")}</span>`],
    ["מי", esc(who)]])}</div>`, {
      sub: `${row.label || "אירוע"} · ${fmtDate(row.ts)} · ${fmtHour(row.ts)}`,
      meta: UI.pill("", who) + (cls === "err" ? UI.pill("err", "שגיאה") : UI.pill(cls, LOG_SEV_HE[cls] || cls)),
    });
}
