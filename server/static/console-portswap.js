/* ImageSrv -- #5041: החלפת פורט הקונסולה במסך "שירותים". נבנה לפי המוקאפ המאושר (נדב 10/12):
   docs/design/apple-mockups/console-full.html, W.changePort / W.changePortWait / W.changePortAck.

   * מסך 1 (הזנה): שדה פורט, בדיקה חיה מול POST /ports/console-port/check (#2445). הסיבה היא מה שהשרת אומר, כמות שהיא.
     "לא הצלחנו לבדוק" הוא סירוב ולא אישור (עיקרון 5): הכפתור נשאר מנוטרל.
   * יש סבב פעיל (round_active): הכפתור "שנה" מופיע, והחלון מראה את הסיבה. אין ניטרול בלי הסבר.
   * מסך 2 (בכתובת הישנה) ומסך 3 (בכתובת החדשה): ספירה לאחור של window_s. אין הקלדת מילה לאישור (נדב 10/10, #1270).
   * ההחלפה עצמה (פתיחת המאזין השני, אישור, החזרה) עדיין אינה קיימת בשרת: ה-endpoints למטה הם החוזה שהמסך מצפה לו, ו-404
     מוצג כמו שהוא ("ההחלפה עדיין לא קיימת בשרת"), לא כהצלחה. needs:metal. */

const CP_BASE = "/ports/console-port";
const CP_ACK_QUERY = "?cp_ack=1";   // שאילתה ולא #hash: הקונסולה אינה משחזרת דבר מה-hash (tree_row_click.test.cjs)
let CP_TIMER = null;

/* האייקונים של מסגרת החלונות (WIN_ICONS) ושל UI; "info" כמו במוקאפ: עיגול עם i. */
const cpIcon = (k) => k === "ok" ? WIN_ICONS.ok : k === "info" ? winIcon('<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5h.01"/>') : uiIcon("warn");

/* הערה בצורת המוקאפ (n-note): kind "" = אזהרה, info, ok. */
const cpNote = (kind, html) => `<div class="n-note ${kind}">${cpIcon(kind || "warn")}<span>${html}</span></div>`;

const cpStop = () => { if (CP_TIMER) { clearInterval(CP_TIMER); CP_TIMER = null; } };

/* הפורט חייב להיות מספר שלם 1..65535 לפני שפונים לשרת; הסירוב על קלט כזה הוא של הלקוח, והשרת עדיין בודק הכול. */
const cpValidPort = (v) => /^\d{1,5}$/.test(v) && +v >= 1 && +v <= 65535;

/* תשובת הבדיקה → [מחלקה, אייקון, טקסט]. ok + סבב פעיל = אזהרה: השרת לא יחליף בזמן סבב. */
function cpVerdict(r, roundActive) {
  if (!r || typeof r.ok !== "boolean") return { cls: "warn", icon: "warn", text: "לא הצלחנו לבדוק את הפורט, ולכן לא נחליף אליו. אפשר לנסות שוב.", can: false };
  if (r.ok && roundActive) return { cls: "warn", icon: "warn", text: `${r.reason.replace(/\.$/, ",")} אבל השרת לא יחליף בזמן סבב.`, can: false };
  if (r.ok) return { cls: "ok", icon: "ok", text: r.reason, can: true };
  return { cls: "bad", icon: "warn", text: r.reason, can: false };
}
const cpResultHtml = (v) => `${cpIcon(v.icon)}<span>${esc(v.text)}</span>`;

const cpCountdownHtml = (secs, total) => `<div class="cd${secs <= 10 ? " low" : ""}" id="cp-cd"><div class="cd-row"><span class="cd-n" id="cp-cd-n">${secs}</span><span>שניות לאישור</span></div>` +
  `<div class="cd-track" aria-hidden="true"><i id="cp-cd-bar" style="transform:scaleX(${total ? secs / total : 0})"></i></div></div>`;

function cpEntryHtml(st, host) {
  const act = st.round_active;
  const warn = act ? cpNote("", "יש סבב פעיל, ולכן השרת לא מחליף עכשיו את פורט הקונסולה: המחשבים באמצע כתיבה. אפשר להחליף אחרי שהסבב יסתיים או ייעצר.") : "";
  return warn + `<h3 class="n-sec-h">היום</h3><dl class="n-dl"><dt>פורט הקונסולה</dt><dd><bdi class="n-mono">${esc(st.port)}</bdi></dd><dt>כתובת</dt><dd><bdi class="n-mono" dir="ltr">https://${esc(host)}</bdi></dd><dt>חלון אישור</dt><dd>${esc(st.window_s)} שניות</dd></dl>` +
    `<h3 class="n-sec-h">החלפה</h3><div class="n-f"><label for="cp-in">פורט חדש</label><input class="n-in n-mono" id="cp-in" type="text" inputmode="numeric" maxlength="5" dir="ltr" placeholder="למשל 18443" autocomplete="off">` +
    `<div class="n-help">מספר בין 1 ל-65535. השרת בודק בזמן ההקלדה.</div></div><div class="cp-res" id="cp-res" aria-live="polite"></div>` +
    cpNote("info", `אחרי "החלף" השרת מאזין בשני הפורטים. אם לא תאשרו מהכתובת החדשה תוך ${esc(st.window_s)} שניות, הקונסולה חוזרת לפורט ${esc(st.port)} לבד. השינוי נרשם ביומן.`);
}

async function cpLoad() { return api(CP_BASE); }
const cpCheck = (port) => post(`${CP_BASE}/check`, { port: +port });

/* ספירה לאחור: טיימר אחד, נעצר כשהחלון נסגר או כשהזמן נגמר. */
function cpRun(secs, total, onZero) {
  cpStop();
  let left = secs;
  const paint = () => {
    const n = $("#cp-cd-n"), bar = $("#cp-cd-bar"), box = $("#cp-cd");
    if (!n) { cpStop(); return false; }
    n.textContent = left; bar.style.transform = `scaleX(${Math.max(left, 0) / total})`; box.classList.toggle("low", left <= 10);
    return true;
  };
  CP_TIMER = setInterval(() => { left -= 1; if (!paint()) return; if (left <= 0) { cpStop(); onZero(); } }, 1000);
}

const cpErr = (e) => e && e.status === 404 ? "ההחלפה עצמה עדיין לא קיימת בשרת (#2445), ולכן לא בוצע שינוי." : (e && e.message) || "שגיאה";

function cpExpired(from, to) {
  const box = $("#sheet .n-b");
  if (box) box.innerHTML = cpNote("", `לא אושר בזמן. הקונסולה חוזרת לפורט ${esc(from)}, ופורט ${esc(to)} נסגר.`) +
    `<p class="n-help">נרשם ביומן: ניסיון להחליף את פורט הקונסולה מ-${esc(from)} ל-${esc(to)} לא אושר ובוטל. אפשר לנסות שוב.</p>`;
  const submit = $("#sf-submit"), cancel = $("#sf-cancel");
  if (submit) submit.style.display = "none";
  if (cancel) { cancel.style.display = ""; cancel.textContent = "סגור"; }
}

/* מסך 2, בכתובת הישנה: השרת מאזין בשני הפורטים וממתין לאישור מהחדש. */
function cpWait(from, to, host, windowS) {
  const url = `https://${host}:${to}/${CP_ACK_QUERY}`;
  const body = cpNote("info", `השרת מאזין עכשיו בפורט ${esc(from)} וגם בפורט ${esc(to)}. פתחו את הכתובת החדשה ואשרו שם. עד האישור שום דבר לא נסגר.`) +
    `<div class="addr"><span class="mono" dir="ltr">${esc(`https://${host}:${to}`)}</span><a class="btn sm" href="${esc(url)}" target="_blank" rel="noopener">פתח</a></div>` + cpCountdownHtml(windowS, windowS) +
    `<ol class="stp"><li class="done">${cpIcon("ok")}<span>השרת פתח את פורט ${esc(to)} לצד ${esc(from)}</span></li><li class="now">${cpIcon("info")}<span>אשרו מהכתובת החדשה</span></li><li>${cpIcon("info")}<span>רק אז השרת סוגר את פורט ${esc(from)}</span></li></ol>`;
  sheet({ title: "אשרו מהכתובת החדשה", sub: `הקונסולה עוברת מפורט ${from} לפורט ${to}`, size: "mid", fields: [{ type: "html", html: body }],
    submitLabel: `חזור לפורט ${from}`, onSubmit: async () => { cpStop(); await post(`${CP_BASE}/revert`, {}); toast(`הקונסולה נשארה בפורט ${from}`); } });
  const cancel = $("#sf-cancel"); if (cancel) cancel.style.display = "none";
  cpRun(windowS, windowS, () => cpExpired(from, to));
}

/* מסך 3, בכתובת החדשה: הלחיצה כאן היא האישור. */
async function cpAck() {
  let st;
  try { st = await post(`${CP_BASE}/pending`, {}); } catch (e) { toast(cpErr(e)); return; }
  const host = location.hostname, left = Math.max(0, +st.seconds_left || 0), total = +st.window_s || 60, to = location.port || "443";
  const body = cpNote("ok", `אתם רואים את המסך הזה בכתובת <bdi dir="ltr">${esc(host)}:${esc(to)}</bdi>, כלומר הכתובת החדשה מגיעה אליכם.`) + cpCountdownHtml(left, total) +
    `<p class="n-help">אם לא תאשרו, הקונסולה חוזרת לפורט ${esc(st.old)} לבד. אחרי האישור השרת סוגר את פורט ${esc(st.old)}, והשינוי נרשם ביומן (פורט הקונסולה שונה מ-${esc(st.old)} ל-${esc(to)}).</p>`;
  sheet({ title: "אשרו את הפורט החדש", sub: `${host}:${to}`, size: "narrow", fields: [{ type: "html", html: body }], submitLabel: `אשר את פורט ${to}`, cancelLabel: `חזור לפורט ${st.old}`,
    onSubmit: async () => { cpStop(); await post(`${CP_BASE}/confirm`, {}); toast(`פורט הקונסולה הוא עכשיו ${to}`); } });
  cpRun(left, total, () => cpExpired(st.old, to));
}

/* מסך 1: הזנה + בדיקה חיה. */
async function cpOpen() {
  let st;
  try { st = await cpLoad(); } catch (e) { toast(`לא הצלחתי לקרוא את פורט הקונסולה: ${e.message}`); return; }
  const host = location.hostname;
  let t = null, seq = 0, ok = false;
  sheet({ title: "החלפת פורט הקונסולה", sub: `היום ${st.port} · ${host}`, size: "mid", fields: [{ type: "html", html: cpEntryHtml(st, host) }],
    submitLabel: "החלף פורט", hint: st.round_active ? "יש סבב פעיל: אי אפשר להחליף עכשיו" : "הקלידו פורט כדי לבדוק",
    onSubmit: async () => {
      const port = +$("#cp-in").value.trim();
      if (!ok) return;
      try { await post(`${CP_BASE}/swap`, { port }); } catch (e) { toast(cpErr(e)); return; }
      cpWait(st.port, port, host, st.window_s);
    } });
  const input = $("#cp-in"), res = $("#cp-res"), submit = $("#sf-submit"), hint = $("#sf-hint"), h0 = hint.textContent;
  const show = (cls, html) => { res.className = `cp-res ${cls}`; res.innerHTML = html; };
  const settle = (can, label) => { ok = can; submit.disabled = !can; submit.textContent = label; };
  submit.disabled = true;
  const run = () => {
    clearTimeout(t); const mine = ++seq; settle(false, "החלף פורט");
    const v = input.value.trim();
    if (!v) { show("", "הקלידו פורט כדי לבדוק."); hint.textContent = h0; return; }
    if (!cpValidPort(v)) { show("bad", cpResultHtml({ icon: "warn", text: "הפורט חייב להיות מספר בין 1 ל-65535." })); hint.textContent = "לא ניתן להחליף לפורט הזה"; return; }
    show("", "בודק מול השרת…"); hint.textContent = h0;
    t = setTimeout(async () => {
      let v2;
      try { v2 = cpVerdict(await cpCheck(v), st.round_active); } catch (e) { v2 = cpVerdict(null, st.round_active); }
      if (mine !== seq) return;   // תשובה של קלט ישן לא מדליקה כפתור של קלט חדש
      show(v2.cls, cpResultHtml(v2));
      settle(v2.can, v2.can ? `החלף לפורט ${v}` : "החלף פורט");
      hint.textContent = v2.can ? "" : (st.round_active ? h0 : "לא ניתן להחליף לפורט הזה");
    }, 350);
  };
  input.addEventListener("input", run); run();
}
Object.assign(globalThis, { cpOpen: guarded("cpOpen", cpOpen) });   // לא `cpOpen = guarded(...)`: tsc אוסר השמה לשם פונקציה (TS2630)

/* הכתובת החדשה נפתחת עם ?cp_ack=1: אחרי טעינה, מסך האישור. */
if (typeof location !== "undefined" && location.search === CP_ACK_QUERY && typeof window !== "undefined")
  window.addEventListener("load", () => setTimeout(cpAck, 500));
