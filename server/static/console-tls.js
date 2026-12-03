/* #2475 (פרוסה 1 של פיצול console.js, בלי שינוי התנהגות): תעודת TLS ושם השרת — נחתך כמות שהוא מ-console.js, בלי שינוי בשורה אחת.
   נטען מיד אחרי console.js (index.html); כל הסמלים כאן נקראים רק בזמן ריצה, אחרי שכל הקבצים נטענו. */

/* ---------- #153: תעודת TLS ושם השרת ----------
   שתיהן מסתיימות באתחול השרת (התעודה נטענת רק בעליית uvicorn; שם המארח — ‏hostnamectl) — ולכן חלון
   אישור עם ההשלכות וכפתור אדום, בלי הקלדת מילה (#1270). "לא נקרא" ≠ "אין" (עיקרון 5). */
let TLS_STATUS = null, tlsError = "";
async function loadHostCfg() {
  try { TLS_STATUS = await api("/tls"); tlsError = ""; } catch (e) { TLS_STATUS = null; tlsError = e.message; }
  try { TZ_STATUS = await api("/timezone"); tzError = ""; } catch (e) { TZ_STATUS = null; tzError = e.message; }   // #1447
  try { NTP_STATUS = await api("/timesync"); ntpError = ""; } catch (e) { NTP_STATUS = null; ntpError = e.message; }
  try { UPS_STATUS = await api("/ups"); upsError = ""; } catch (e) { UPS_STATUS = null; upsError = e.message; }   // #1973
}
function tlsModeHe(tls) { return tls && tls.mode === "ca-signed" ? "תעודה חתומה" : "תעודה עצמית"; }
function tlsExpiryHtml(iso) {
  const days = Math.floor((Date.parse(iso) - Date.now()) / 86400000);
  const when = `<span dir="ltr">${esc(fmtDate(iso))}</span>`;
  if (!(days >= 0)) return `${when} ${UI.pill("err", "פג תוקף")}`;
  return days < 30 ? `${when} ${UI.pill("warn", `עוד ${days} ימים`)}` : when;
}
/* "פרטים…" של שורת התעודה: חמש השורות הטכניות והאזהרות — רמה אחת פנימה (§16 Simplicity), ו"העלאת תעודה…". */
function tlsDetailsSheet() {
  if (!TLS_STATUS || !TLS_STATUS.enabled) return;
  const c = TLS_STATUS.on_disk, fp = esc(c.fingerprint_sha256);
  const pairs = [["סוג", c.self_signed ? "תעודה עצמית" : `חתומה בידי ${esc(c.issuer || "—")}`],
    ["הונפקה ל", `<span class="mono" dir="ltr">${esc(c.subject || "—")}</span>`],
    ["שמות (SAN)", c.sans.length ? `<span class="mono" dir="ltr">${c.sans.map(esc).join(", ")}</span>` : "—"],
    ["בתוקף עד", tlsExpiryHtml(c.not_after)],
    ["SHA-256", `<span class="mono" dir="ltr" title="${fp}">${esc(c.fingerprint_sha256.slice(0, 23))}…</span>`]];
  const notes = (TLS_STATUS.pending_restart ? UI.note("warn", "התעודה על הדיסק שונה מזו שבשימוש — היא תיכנס לשימוש באתחול השרת") : "")
    + (TLS_STATUS.covers_hostname ? "" : UI.note("warn", `שם השרת <span class="mono" dir="ltr">${esc(TLS_STATUS.hostname)}</span> אינו בתעודה — דפדפן שפונה בשם הזה יזהיר`));
  sheet({ title: "תעודת TLS", sub: "הקונסולה מוצגת בתעודה הזו", note: settingsKv(pairs) + notes,
    submitLabel: "העלאת תעודה…", cancelLabel: "סגירה", onSubmit: async () => tlsUploadSheet,
    // ‏"הנפקת תעודה חדשה" — רק לתעודה עצמית, ליד "העלאת תעודה…" (נדב 17/10)
    extra: c.self_signed ? { label: "הנפקת תעודה חדשה…", onClick: tlsReissueSheet } : null });
}
function tlsReissueSheet() {
  confirmSheet("הנפקת תעודה חדשה", "תעודה עצמית חדשה לקונסולה, במקום הנוכחית",
    "הנפקה והפעלה מחדש", async () => {
      const r = await post("/tls/reissue", {});
      toast(`תעודה חדשה הונפקה (בתוקף עד ${fmtDate(r.certificate.not_after)}) — השרת מופעל מחדש`, 6000);
      await loadHostCfg();
      if (current === "settings") renderCurrent();
    },
    [["w", "הדפדפן יבקש לאשר את התעודה מחדש, פעם אחת"],
     ["w", "התעודה החדשה נכנסת לתוקף בהפעלה מחדש של השרת — הקונסולה תתנתק לכמה שניות"],
     ["w", "התעודה הקודמת נשמרת ליד הנוכחית (‎console.crt.prev‎)"]], true);
}
function tlsUploadSheet() {
  sheet({
    title: "העלאת תעודת TLS", sub: "תעודה ומפתח פרטי בפורמט PEM; המפתח לא מוצפן",
    fields: [{ id: "cert", label: "תעודה (‎.crt / .pem‎, כולל שרשרת)", type: "file", dir: "ltr" },
             { id: "key", label: "מפתח פרטי (‎.key‎)", type: "file", dir: "ltr" }],
    note: impactList([["w", "נבדק לפני ההחלה: PEM, התאמה בין התעודה למפתח, ותוקף"],
      ["w", "השרת יופעל מחדש והקונסולה תתנתק לכמה שניות"],
      ["w", "הזוג הקודם נשמר ליד הנוכחי (‎console.crt.prev‎)"]]),
    danger: true, submitLabel: "העלאה והפעלה מחדש",
    onSubmit: async () => {
      const cert = $("#sf-cert").files[0], key = $("#sf-key").files[0];
      if (!cert || !key) throw new Error("יש לבחור את שני הקבצים");
      const r = await post("/tls", { cert_pem: await cert.text(), key_pem: await key.text() });
      toast(`התעודה הוחלפה (בתוקף עד ${fmtDate(r.certificate.not_after)}) — השרת מופעל מחדש`, 6000);
      await loadHostCfg();
      if (current === "settings") renderCurrent();
    },
  });
}
/* ‏שינוי שם השרת — המקום היחיד (נדב 17/10): השם הוא שם המארח, ולכן ‏POST /hostname (‏hostnamectl, קריאה חוזרת,
   הפעלה מחדש). ‏primary — מהצומת העליון בעץ (לחיצה כפולה), תמיד על הראשי. */
function hostnameSheet(primary = false) {
  if (!isAdmin()) return;
  if (SERVER_CTX) { toast(primary ? "כדי לשנות את שם השרת הראשי — חזרו קודם לשרת הראשי" : "שם של שרת משנה משנים מהקונסולה שלו"); return; }
  const name = (SETTINGS && SETTINGS.server_name) || (ME && ME.server_name) || "";
  sheet({
    title: "שינוי שם השרת", sub: name,
    fields: [{ id: "hostname", label: "שם חדש", value: name, dir: "ltr", help: MACHINE_NAME_RULE }],
    note: impactList([["w", "השם מתחלף בעץ, בכותרת ובמסכי התחנות"],
      ["w", "שם השרת ברשת ישתנה גם הוא. השרת יופעל מחדש והקונסולה תתנתק לכמה שניות"],
      ["w", "אם השם החדש אינו בתעודת ה-TLS, הדפדפן יזהיר בגישה בשם"]]),
    danger: true, submitLabel: "שינוי שם והפעלה מחדש",
    onSubmit: async (v) => {
      const r = await post("/hostname", { hostname: v.hostname });
      toast(`שם השרת שונה ל-${r.hostname} — השרת מופעל מחדש`, 6000);
      if (ME) ME.server_name = r.hostname;
      if (PRIMARY_ME) PRIMARY_ME.server_name = r.hostname;
      applyServerName();
      if (current === "settings") await loadSettingsData();
    },
  });
}
