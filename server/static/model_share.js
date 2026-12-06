/* ‏#2057 (נדב 01/12; מוקאפ פריט 22 במוקאפי 01/12, אושר): הכרטיס "שיתוף דגמי חומרה" בהגדרות, מתחת ל"עדכונים ותחזוקה".
   מתג (כבוי כברירת מחדל), אזהרה שהדוח ציבורי, מה שהיה נשלח עכשיו, ושני כפתורים. **השרת אינו שולח דבר**: "פתח דיון" פותח
   את GitHub בלשונית חדשה והמנהל שולח בעצמו; "הורד קובץ" תמיד פעיל, לשרת בלי אינטרנט. התצוגה נראית גם כשהמתג כבוי,
   כדי לראות לפני שמדליקים. "לא נקרא" נשאר גלוי (עיקרון 5): MODEL_SHARING ריק עם שגיאה אינו "אין דגמים". מנהל בלבד. */
let MODEL_SHARING = null, modelSharingError = "";

async function loadModelSharing() {
  try { MODEL_SHARING = await api("/model-sharing"); modelSharingError = ""; }
  catch (e) { MODEL_SHARING = null; modelSharingError = e.message; }
}
function modelShareOmittedHe(o) {
  const n = (o && o.disks || 0) + (o && o.computers || 0);
  if (!n) return "";
  return n === 1 ? "דגם אחד לא נכלל, כי נראה כמו שם של מחשב ולא כמו דגם."
    : `${n} דגמים לא נכללו, כי הם נראים כמו שם של מחשב ולא כמו דגם.`;
}
function modelShareTableHtml(disks) {
  if (!disks.length) return `<p class="ms-empty muted">עוד לא נמדד אף דיסק בשרת הזה, ולכן אין דגמי דיסק בדוח.</p>`;
  const rows = disks.map((d) => `<tr><td><bdi dir="ltr">${esc(d.model)}</bdi></td><td>${esc(d.median_mbps)}</td><td>${esc(d.samples)}</td></tr>`).join("");
  return `<table class="dg ms-tbl"><thead><tr><th>דגם דיסק</th><th>חציון MB/s</th><th>מספר מדידות</th></tr></thead><tbody>${rows}</tbody></table>`;
}
function modelShareActionsHtml(m) {
  const on = !!m.enabled && m.github && m.github.url;
  const open = on
    ? `<a class="btn primary sm" href="${esc(m.github.url)}" target="_blank" rel="noopener noreferrer">פתח דיון</a>`
    : `<button class="btn primary sm" type="button" disabled>פתח דיון</button>`;
  const hint = !m.enabled ? `<span class="muted">כדי לפתוח דיון, הדליקו את השיתוף.</span>`
    : m.github && m.github.with_text === false ? `<span class="muted">הדוח ארוך מדי לכתובת: הדיון ייפתח ריק. הורידו את הקובץ והדביקו אותו בדיון.</span>` : "";
  return `<div class="ms-acts">${open}<button class="btn sm" type="button" onclick="modelShareDownload()">הורד קובץ</button>${hint}</div>`;
}
/* כל מה שמתחת לשורת המתג. */
function modelShareHtml() {
  if (!MODEL_SHARING) return UI.note("err", `לא הצלחתי לקרוא את הדוח: ${esc(modelSharingError || "לא נטען")}`);
  const m = MODEL_SHARING, rep = m.report, computers = rep.computers.length ? rep.computers.map((c) => esc(c)).join(" · ") : `<span class="muted">אין</span>`;
  const omitted = modelShareOmittedHe(rep.omitted);
  return UI.note("warn", `<b>הדוח ציבורי.</b> כל מי שנכנס לריפו הציבורי רואה אותו. יש בו רק דגם וקצב, בלי כתובת MAC, שם מחשב, כתובת IP או מספר סידורי.`)
    + `<p class="ms-h"><b>מה היה נשלח עכשיו</b> <span class="muted">(כך תראה את הדוח לפני שמדליקים)</span></p>`
    + modelShareTableHtml(rep.disks)
    + `<p class="ms-computers"><b>דגמי מחשבים:</b> <bdi dir="ltr">${computers}</bdi></p>`
    + (omitted ? `<p class="ms-omitted">${esc(omitted)}</p>` : "")
    + modelShareActionsHtml(m);
}
function modelShareDownload() {
  const a = document.createElement("a");
  a.href = "/api/console/model-sharing/export"; a.download = "imagesrv-hardware-report.json";
  document.body.appendChild(a); a.click(); a.remove();
}
