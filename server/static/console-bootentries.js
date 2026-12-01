/* ‏#2231 (מוקאפ 17, נדב 01/12): "רשומות אתחול" בכרטיס המכונה -- טבלת ה-Boot#### שהמכונה דיווחה, המתות באדום,
   והכפתור "מחיקת רשומות מתות…" שפותח חלון אישור אדום (בלי הקלדת מילה).
   ‏GET /machines/{mac}/boot-entries · POST /machines/{mac}/boot-entries/clean (admin).
   מתה = ראיה חיובית של הסוכן (ה-PARTUUID שלה אינו על אף דיסק שנקרא). ‏`dead: null` = לא נבדק, ואינו "תקינה" ואינו "מתה"
   (עיקרון 5). 200 מהשרת = הבקשה נרשמה; מה שנמחק בפועל הוא מה שהסוכן דיווח בחזרה (`last`). */
const BOOT_ENTRIES = {};
const BOOT_ENTRIES_POLL_MS = 5000;
const BOOT_ENTRIES_POLL_MAX = 24;   // שתי דקות: מעבר לזה הבקשה פגה בשרת (300 ש'), והכרטיס אומר זאת

function loadBootEntries(mac, rerender) {
  if (!isAdmin() || BOOT_ENTRIES[mac]) return;
  BOOT_ENTRIES[mac] = { loading: true };
  reloadBootEntries(mac, rerender);
}
function reloadBootEntries(mac, rerender) {
  return api("/machines/" + encodeId(mac) + "/boot-entries")
    .then((v) => { BOOT_ENTRIES[mac] = v; }, (e) => { BOOT_ENTRIES[mac] = { error: e.message }; })
    .then(rerender);
}
/* אחרי בקשה: שואלים כל כמה שניות עד שהתוצאה חזרה (hello הבא של המכונה), כל עוד הכרטיס הזה פתוח. */
function pollBootEntries(mac, rerender, left = BOOT_ENTRIES_POLL_MAX) {
  setTimeout(() => {
    reloadBootEntries(mac, rerender).then(() => {
      const be = BOOT_ENTRIES[mac];
      if (left > 1 && be && be.pending) pollBootEntries(mac, rerender, left - 1);
    });
  }, BOOT_ENTRIES_POLL_MS);
}

function bootEntryLabel(e) {
  return `Boot${e.num}${e.label ? ` (${e.label})` : ""}`;
}
function bootEntryState(e, order) {
  if (e.dead === true) return `${UI.status("err", "מתה")} <span class="muted">הדיסק לא נמצא</span>`;
  if (e.dead === null) return `<span class="muted">לא נבדקה</span>`;
  const first = order && order[0] === e.num && e.kind === "network";
  return `${UI.status("ok", "תקינה")}${first ? ` <span class="muted">ראשונה בסדר</span>` : ""}`;
}
function bootEntriesLastHtml(last) {
  if (!last) return "";
  const names = (list) => list.map((n) => "Boot" + n).join(", ");
  if (last.state === "cleaned") return UI.note("ok", `נמחקו ${last.deleted.length} רשומות: ${esc(names(last.deleted))}. הטבלה נקראה מחדש מהקושחה.`);
  if (last.state === "partial") return UI.note("warn", `נמחקו ${esc(names(last.deleted))}. ${esc(names(last.revived))} כבר אינה מתה (הדיסק חזר), ולכן נשארה.`);
  if (last.state === "none") return UI.note("ok", `לא נמחק דבר: ${esc(names(last.revived))} כבר אינה מתה.`);
  return UI.note("err", `המחיקה לא בוצעה${last.reason ? `: ${esc(last.reason)}` : ""}. לא נמחק דבר.`);
}
function bootEntriesTitle(be) {
  if (!be || !be.reported) return "רשומות אתחול";
  const when = be.changed_at ? `הטבלה השתנתה: ${ago(new Date(be.changed_at * 1000).toISOString())}` : "";
  return `רשומות אתחול${when ? ` <small>${esc(when)}</small>` : ""}`;
}
/* ריק = אין מה להציג (סוכן ישן, תחנת כיתה, או מכונת BIOS בלי efivars) -- בלי כותרת ריקה. */
function bootEntriesVisible(be) {
  return !!be && !be.loading && !be.error && be.reported && be.supported !== false
    && !(be.state === "skipped");
}
function bootEntriesSectionHtml(m, be) {
  if (be && be.error) return UI.note("warn", `רשומות האתחול לא נקראו: ${esc(be.error)}`);
  if (!be || be.loading) return `<div class="muted">טוען…</div>`;
  if (be.state === "unchecked") return `<div class="muted">הטבלה לא נקראה במחשב: ${esc(be.reason || "")}. אין מה להציג, ואין מה למחוק.</div>`;
  const dead = be.entries.filter((e) => e.dead === true);
  const alert = dead.length
    ? UI.note("warn", `${dead.length === 1 ? "רשומה אחת מצביעה" : `${dead.length} רשומות מצביעות`} לדיסק שכבר לא קיים במחשב. ${dead.length === 1 ? "היא גורמת" : "הן גורמות"} לעיכוב באתחול ולהודעה "אין התקן אתחול".`)
    : "";
  const rows = be.entries.map((e) => ({
    attrs: "",
    cells: [`<span class="mono" dir="ltr">Boot${esc(e.num)}</span>`, esc(e.label || "—"), bootEntryState(e, be.order)],
  }));
  const table = UI.datagrid({ columns: ["רשומה", "שם", "מצב"], rows, empty: "אין רשומות אתחול בקושחה." });
  const unsure = be.entries.some((e) => e.dead === null)
    ? `<div class="cap">${esc(be.reason ? `חלק מהרשומות לא נבדקו: ${be.reason}` : "חלק מהרשומות לא נבדקו")}. רשומה שלא נבדקה אינה נמחקת.</div>` : "";
  const macEnc = encodeId(m.mac);
  let acts = "";
  if (isAdmin() && dead.length) {
    const hold = be.pending ? "בקשה ממתינה למחשב" : be.busy;
    acts = `<div class="be-acts"><button class="btn danger" onclick="bootEntriesClean('${macEnc}')"${hold ? ` disabled title="${esc(hold)}"` : ""}>מחיקת רשומות מתות…</button>`
      + `<div class="cap">${hold ? `${esc(hold)}. ` : ""}נמחקות רק רשומות שנמצאו מתות בראיה: ה-PARTUUID שלהן אינו קיים באף דיסק שנקרא. סדר האתחול לא משתנה.</div></div>`;
  }
  const pending = be.pending ? UI.note("info", "הבקשה נשלחה למחשב. הוא מבצע אותה בעדכון הבא שלו, עד דקה, והתוצאה תופיע כאן.") : "";
  return alert + table + unsure + pending + (be.pending ? "" : bootEntriesLastHtml(be.last)) + acts;
}
function bootEntriesClean(macEnc) {
  const mac = decodeURIComponent(macEnc), be = BOOT_ENTRIES[mac];
  if (!be || !Array.isArray(be.entries)) return;
  const dead = be.entries.filter((e) => e.dead === true);
  if (!dead.length) return;
  const m = (MACHINES || []).find((x) => x.mac === mac);
  const n = dead.length;
  const names = dead.map((e) => `<b dir="ltr">${esc(bootEntryLabel(e))}</b>`).join(n === 2 ? " ו-" : ", ");
  const gen = drawerGeneration;   // הכרטיס שנפתח עכשיו; נסגר או הוחלף = לא מציירים עליו
  const rerender = () => { const cur = (MACHINES || []).find((x) => x.mac === mac); if (cur && gen === drawerGeneration) setDrawerBody(machineDrawerHtml(cur)); };
  sheet({
    title: n === 1 ? "למחוק רשומת אתחול מתה?" : `למחוק ${n} רשומות אתחול מתות?`,
    sub: m ? machineName(m) : mac,
    submitLabel: n === 1 ? "מחק רשומה" : `מחק ${n} רשומות`,
    danger: true,
    note: `<ul class="be-list"><li>נמחקות: ${names}.</li><li>סדר האתחול לא משתנה: PXE נשאר ראשון.</li>`
      + `<li>אין שינוי בדיסקים. אפשר ליצור את הרשומות מחדש בהתקנה או בשחזור.</li></ul>`,
    onSubmit: async () => {
      await post("/machines/" + macEnc + "/boot-entries/clean", { nums: dead.map((e) => e.num) });
      toast("הבקשה נשלחה למחשב — נרשם ביומן");
      await reloadBootEntries(mac, rerender);
      pollBootEntries(mac, rerender);
    },
  });
}
