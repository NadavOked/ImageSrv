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
