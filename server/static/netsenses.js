/* ImageSrv -- #4546 (המשך #3879; מוקאפ 10 מחבילת ב' של 01/12, אושר): טבלת חושי הרשת N4/N6/N8 לכל משכפל, בתוך כרטיס
   "מצב הרשת" בחדר המשכפלים. הנתונים מ-GET /network-senses (server/brain/l2view.py): הפסק האחרון של כל חוש והסיבה בעברית,
   כפי ש-l2sense כתב. הקונסולה לא מחשבת ולא שופטת: היא מציגה מילה, צבע וסיבה. ‏null (לא נקרא) אינו "אין משכפלים" (עיקרון 5).
   שונה מהמוקאפ בכוונה: "המצב נרשם לפני N" ולא "הודלקה לפני N" -- השרת יודע מתי המצב נרשם, לא מתי המכונה הודלקה.
   משתמש ב-UI/api/esc/sinceSeconds מ-console.js ו-net.js. */
"use strict";

let NETSENSES = null;   // null = לא נקרא (≠ "אין משכפלים": {machines: []})

async function loadNetSenses() {
  try { const v = await api("/network-senses"); NETSENSES = v && Array.isArray(v.machines) ? v : null; }
  catch (e) { NETSENSES = null; }
}

/* עמודות המוקאפ: חיישן, מה נבדק, מצב, סיבה. הצבע בא מהשרת (tone): info כחול, ok ירוק, warn כתום, muted אפור. */
const NETSENSE_PILL = { info: "info", ok: "ok", warn: "warn", muted: "" };
function netSensesTable(m) {
  const rows = m.senses.map((s) => [`<b dir="ltr">${esc(s.id)}</b>`, esc(s.what), UI.pill(NETSENSE_PILL[s.tone] || "", s.state_he),
    s.same_as_n4 ? `<span class="muted">${esc(s.why)}</span>` : esc(s.why)]);
  return UI.datagrid({ columns: ["חיישן", "מה נבדק", "מצב", "סיבה"], rows, cls: "netsense" });
}
function netSensesHtml(v = NETSENSES) {
  if (v == null) return `<p class="wait">חושי הרשת לא נקראו מהשרת.</p>`;
  if (!v.machines.length) return "";
  return v.machines.map((m) => {
    const when = m.since_s == null ? "" : `, המצב נרשם ${sinceSeconds(m.since_s)}`;
    return `<div class="netsense-m"><h4>${esc(m.name)}${when}</h4>${netSensesTable(m)}</div>`;
  }).join("");
}
/* חתימה לרינדור-מחדש רק על שינוי: "נרשם לפני N" מתקדם כל שנייה, ולכן נספר ב"קפיצות" של חצי דקה, לא ברזולוציה של הדגימה. */
function netSensesKey() {
  if (NETSENSES == null) return null;
  return NETSENSES.machines.map((m) => [m.mac, m.name, m.since_s == null ? null : Math.floor(m.since_s / 30), m.senses.map((s) => [s.id, s.state, s.why])]);
}
