/* #2475 (פרוסה 4 של פיצול console.js, בלי שינוי התנהגות): WoL למחשב בודד ולקבוצת הבנייה — נחתך כמות שהוא מ-console.js, בלי שינוי בשורה אחת.
   נטען מיד אחרי console.js (index.html), כמו console-tls.js: כל הסמלים נקראים רק בזמן ריצה (onclick), ושורות ה-`guarded` בסוף כל פונקציה רצות אחרי console-core.js. */

/* ---------- #984: WoL למחשב בודד ולקבוצת הבנייה (#954 גל 6) ----------
   POST /machines/{mac}/wake · POST /groups/{gid}/wake → {sent, failed, reasons},
   כמו /room/wake (החדר נשאר wakeRoom). ‏build/cloner בלבד — תחנות כיתה = v2
   (השרת מחזיר 403). **"נשלח" ≠ "התעוררה":** חבילת WoL היא UDP בלי ACK (#528),
   ולכן הטקסט אומר נשלח. שרת ישן (אין את המסלול) = 404 "Not Found". */
function wolResultText(r, who) {
  const reasons = (r.reasons || []).length ? " — " + r.reasons.join("; ") : "";
  return `WoL נשלח ל-${who} (${r.sent})${r.failed ? `, ${r.failed} נכשלו` : ""}${reasons}`;
}
function wolErrorText(e) {
  if (e.status === 404 && /not found/i.test(e.message)) return "WoL למחשב יחיד דורש שרת חדש יותר (#984) — השרת הזה מכיר רק את WoL לחדר";
  return "WoL נכשל: " + e.message;
}
async function wakeMachine(macEnc) {
  const m = findMachine(macEnc);
  if (!m) { toast("מכונה לא נמצאה"); return; }
  if (!["build", "cloner"].includes(machineRole(m))) { toast("WoL לתחנות כיתה — v2"); return; }
  try {
    const r = await post(`/machines/${encodeId(m.mac)}/wake`);
    toast(wolResultText(r, machineName(m) || m.mac), 6000);
  } catch (e) { toast(wolErrorText(e), 6000); }
}
Object.assign(globalThis, { wakeMachine: guarded("wakeMachine", wakeMachine) });   // ‏#2840: לחיצה כפולה = בקשה אחת (לא `x = guarded(x)`: tsc אוסר השמה לשם פונקציה, TS2630, והקובץ החדש לא נכנס לבסיס)
async function wakeGroup(gidEnc) {
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  try {
    const r = await post(`/groups/${encodeId(gid)}/wake`);
    toast(wolResultText(r, groupLabel(gid)), 6000);
  } catch (e) { toast(wolErrorText(e), 6000); }
}
Object.assign(globalThis, { wakeGroup: guarded("wakeGroup", wakeGroup) });   // ‏#2840: לחיצה כפולה = בקשה אחת
