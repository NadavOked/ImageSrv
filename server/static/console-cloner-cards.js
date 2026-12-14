"use strict";
const LINUX_STATES = ["generic", "hostonly", "unsupported", "failed", "skipped"];
const hasLinuxDrivers = (o) => !!(o && o.linux && LINUX_STATES.includes(o.linux.state));   // ‏linux פגום נזנח לבדו
function driversOutcomeText(o) {
  if (hasLinuxDrivers(o)) return linuxDriversText(o.linux);
  const boot = bootStorageText(o.boot);
  if (o.state === "staged") return `${driversStagedText(o.packages)}${boot ? " · " + boot : ""}`;
  /* ‏#3418: ‏boot=failed ליד כל state — #1331 הופך את דרייבר האחסון ל-boot-start גם בלי חבילה, וכשל בצעד הזה לא נבלע ברישום בלבד.
     ‏enabled / already / skipped לא מוסיפים דבר (האפור הקיים נשאר). */
  const bad = o.boot && o.boot.state === "failed" ? ` · ${boot}` : "";
  if (o.state === "failed") return `דרייברים לא הונחו — ${o.error || "סיבה לא ידועה"}${bad}`;
  if (o.state === "no_match") return `דרייברים: אין חבילה תואמת לחומרה${bad}`;
  if (o.reason === "no_model") return `דרייברים: לא נבחר דגם למגירה — לא הונחו${bad}`;
  const why = o.reason === "not_windows" ? "האימג' אינו Windows" : o.reason === "bitlocker" ? "הכרך מוצפן ב-BitLocker, לא נגענו בו" : (o.reason || "");   // ‏#1840
  return `דרייברים דולגו${why ? " — " + why : ""}${bad}`;
}

/* ‏#1331: הצבע של שורת הדרייברים — אדום = דרייבר האחסון לא הוגדר (הדיסק עלול לא לעלות),
   כתום = לא הונחו (המחשב יעלה בלעדיהם, #856), אפור = הונחו או אין חבילה. */
function driversTone(o) {
  if (hasLinuxDrivers(o)) return ["generic", "skipped"].includes(o.linux.state) ? "muted" : "warn";   // ‏T8
  if (o.boot && o.boot.state === "failed") return "bad";   // ‏#3418: בכל state, לא רק staged
  return o.state === "failed" ? "warn" : "muted";
}
function driversStagedText(packages) {
  const p = packages || [];
  return `דרייברים הונחו (${p.length === 1 ? "חבילה אחת" : `${p.length} חבילות`}): ${p.join(", ")}`;
}
const BOOT_RISK_HE = "הדיסק עלול לא לעלות (0x7B) — לבדוק לפני שמחזירים לכיתה";
/* ‏#1331: drivers.boot — מה bootstorage.sh עשה לדרייבר האחסון ה-in-box של הדיסק
   שנכתב. ‏enabled = הוגדר לעלייה (ראיה חיובית); ‏failed = הדיסק עלול לא לעלות
   (0x7B) — עד כאן זה היה שורת יומן בלבד, ועכשיו גם ליד המכונה (עיקרון 5);
   ‏already / skipped / חסר = אין מה להגיד. טקסט חשוף — המתקשר מבצע esc. */
function bootStorageText(b) {
  if (!b) return "";
  const svc = b.service ? " " + b.service : "";
  if (b.state === "enabled") return `דרייבר האחסון${svc} הוגדר לעלייה`;
  if (b.state === "failed") return `דרייבר האחסון${svc} לא הוגדר לעלייה — ${b.error || "סיבה לא ידועה"}`;
  return "";
}
function slotHtml(m, s, admin) {
  const cls = slotClass(s), d = s.disk, title = esc(diskTitle(m, s, d));
  if (s.optical) return `<div class="disk empty" data-slot="${s.n ?? ""}" title="${title}"><b>${esc(rowLabel(m, s))}</b><span class="cap">${esc(rowConn(s))}</span></div>`;
  if (!d) return `<div class="disk empty" data-slot="${s.n}" title="${title}"><b>${esc(rowLabel(m, s))}</b><span class="cap">${m.disks == null ? "לא דווח" : "ריק"}</span></div>`;
  const cap = d.size_bytes ? `<span class="cap mono">${ltr(marketedDiskSize(d.size_bytes))}</span>` : `<span class="cap">—</span>`;
  let bar = "";
  if (s.live && d.state) {
    const pct = d.bytes_total > 0 ? 100 * (d.bytes_written || 0) / d.bytes_total : d.state === "done" ? 100 : null;
    bar = UI.barRow(pct, drawerPulled(d) ? "idle" : d.state === "failed" ? "err" : d.state === "done" ? "ok" : cls === "warn" || cls === "yel" ? cls : "");
  }
  const clear = s.fail && admin ? `<button class="btn sm" onclick="clearDiskFailure(${Number(s.fail.id)})">נקה</button>` : "";
  const emph = bayEmphasis(s);   // #2050
  const chip = !emph ? "" : `<span class="bay-chip">${drawerPulled(d) ? "נשלף" : d.state === "failed" ? "נכשל" : emph.endsWith("err") ? "אדום" : emph.endsWith("yel") ? "לא מקור" : emph.endsWith("warn") ? "אזהרה" : "נכתב"}</span>`;
  return `<div class="disk ${cls}${emph}" data-slot="${s.n ?? ""}" title="${title}"><b>${esc(rowLabel(m, s))}</b>${chip}${cap}${bar}${clear}</div>`;
}
/* ‏#2603: חבר סבב ש-`room._mark_lost` סימן `lost` (#450) — השרת ויתר עליו; ‏`state: "lost"` ב-/room (machines[].state)
   ובחברי הסבב. הבייטים האחרונים אינם התקדמות חיה, ולא ידוע אם נכתב משהו (עיקרון 5) — שגיאה, לא "מחובר 63%". */
const LOST_HE = "אבד הקשר בסבב — לא ידוע אם נכתב";
function clonerState(m) {
  const rm = roomMachine(m.mac);
  if (roomRound() && rm && rm.joined) {
    if (rm.state === "failed") return { cls: "err", text: "נכשל בסבב" + (rm.error ? " — " + rm.error : "") };
    if (rm.state === "lost") return { cls: "err", text: LOST_HE };   // #2603
    return { cls: "run", text: "בסבב · " + (rm.state === "waiting" ? "ממתין להתחלה" : Progress.view(rm).label) };
  }
  return machineState(m);
}
/* ‏`room` (גל 4): אותו כרטיס בדף ההפצה — המצב מ-`awake` של /room, WoL כשהמכונה לא מחוברת. */
function clonerCardHtml(m, admin, room = false) {
  const macEnc = encodeId(m.mac), net = netFor(m.mac), st = room ? roomCardState(m) : clonerState(m), { slots, declared } = machineSlots(m);
  const meta = [esc(st.text), `${slots.length} ${slots.length === 1 ? "חריץ" : "חריצים"}${declared || !slots.length ? "" : " (לפי הדיווח)"}`,
    net && net.ip ? `<span class="mono">${esc(net.ip)}</span>` : "", esc(NET ? seenAgo(net && net.last_seen) : "לא נקרא"), nicLinkMeta(m)].filter(Boolean).join(" · ");
  /* #1235: ‏`fresh: null` = הכונן לא דיווח serial (#105) — הסבב סופר לפי serial ואינו יכול
     לדעת אם נכתב. נאמר לפי חריץ, מתחת לגריד (#1033: המלבן עצמו נשאר שתי שורות). ‏`=== null`
     ולא `!fresh`: ‏false = נכתב, ו-undefined = רשומת /machines שאין בה `fresh` כלל. */
  const unid = slots.filter((s) => s.disk && s.disk.fresh === null)
    .map((s) => UI.note("warn", `<b>לא ניתן לזהות את הכונן ב${s.n != null ? `חריץ ${s.n}` : esc(rowConn(s))}</b> — אין לו מספר סידורי, ולכן הסבב אינו יודע אם נכתב.`)).join("");
  const failed = slots.filter((s) => s.disk && slotClass(s) === "err");
  const failedLine = failed.map((s) => `<div class="machine-fail">${esc(rowLabel(m, s))} אדום — נכשל בכתיבה</div>`).join("");
  const roundProgress = st.round ? `<div class="machine-round">${esc(st.round)}</div>` : "";
  const heldNote = st.held ? UI.note("warn", `<b>${esc(HELD_HE)}</b> — ${esc(heldLine(m, (roomMachine(m.mac) || {}).held || m.held))}`) : "";   // #2031
  const body = slots.length ? `${roundProgress}<div class="slots">${slots.map((s) => slotHtml(m, s, admin)).join("")}</div>${failedLine}${unid}${heldNote}`
    : UI.note("", `מספר החריצים לא הוגדר והמכונה ${m.disks == null ? "מעולם לא דיווחה על דיסקים" : "דיווחה: " + zeroDisksText(m)}.${admin ? ` ${UI.link("הגדר חריצים", `openMachineDetail('${macEnc}','disks')`)}` : ""}`);
  const linkNote = nicLinkNote(m);   // ‏#2847: גם בלי חריצים מוגדרים
  const wol = `<button class="btn sm" onclick="wakeMachine('${macEnc}')" title="WoL למכונה הזו בלבד (#984); לכל החדר — בכותרת">WoL</button>`;
  const acts = room
    ? (st.held ? heldButton(m) : st.off && roomOperator() ? wol : "")
    : (admin ? `<button class="btn sm" onclick="openMachineDetail('${macEnc}')">פרטים</button><button class="btn sm" onclick="openMachineDetail('${macEnc}','disks')">חריצים</button>${wol}` : "") + (st.held ? heldButton(m) : "");
  if (!room) return `<div class="mcard${st.cls ? "" : " off"}" data-mac="${esc(m.mac)}"><div class="mcard-h"><span class="st ${st.cls}"><b>${esc(machineName(m) || m.mac)}</b></span><span class="muted">${meta}</span></div>${body}${linkNote}${acts ? `<div class="acts">${acts}</div>` : ""}</div>`;
  const details = meta.split(" · ").slice(1).join(" · ");
  return `<div class="mcard${st.off ? " off" : ""}${failed.length ? " err" : ""}" data-mac="${esc(m.mac)}"><div class="mcard-h"><b>${esc(machineName(m) || m.mac)}</b>${UI.pill(st.cls, st.text)}${details ? `<span class="muted">${details}</span>` : ""}</div>${body}${linkNote}${acts ? `<div class="acts">${acts}</div>` : ""}</div>`;
}
function clonerLegend() {
  return `<div class="legend"><span><i class="sw-ok"></i>SMART תקין / נכתב</span><span><i class="sw-run"></i>כותב</span><span><i class="sw-warn"></i>אזהרה — כותב</span><span><i class="sw-err"></i>אדום — נכשל, מדלג</span><span><i class="sw-empty"></i>חריץ ריק</span></div>`;
}
/* ‏#1485 (נדב 16/10): דף "מחשבי שיכפול" לפי המוקאפ המאושר (docs/design/apple-mockups/console-full.html,
   ‏P.cloners): כרטיס "המחשבים והחריצים" — כרטיס לכל מכונה (שם + מצב, MAC, שורת דיסק לכל חריץ:
   "דיסק N" · פס · מצב), לחיצה פותחת את הפאנל, "חריצים" פותח אותו בלשונית "דיסקים" — ושם
   המיפוי לחיבורים. אחריו "מחשבים שלא דיווחו" עם WoL. סבב נפתח מדף ההפצה; היסטוריית הסבבים שם. */
const MACH_PILL = { ok: "ok", warn: "warn", err: "err", run: "info" };
/* ‏#2848 (מוקאפ disk-colors, נדב 11/11): כרטיס מגירה — רכיב השיכפול המקומי (lcbay, screens_local.c) בקונסולה,
   אותו סדר מימין לשמאל: מספר המגירה · החיבור והסיבה · שבב SMART · גודל ודגם · הפעולה. הצבע מלא (רקע בגוון
   + מסגרת עבה) ומגיע מ-slotClass — הכלל, לא נגזר כאן מחדש. אותן מילים כמו השבב של הגואי (smart_chip). */
const BAY_TONE = { err: "red", yel: "yellow", warn: "orange" };
function bayChip(s) {
  const d = s.disk, r = slotRule(s);
  if (drawerPulled(d)) return ["grey", "נשלף"];   // #3209
  if (d.state === "failed") return ["red", "נכשל בסבב"];
  if (r.color === "red") {
    const tr = r.target_reason;
    if (tr === "smart_fail") return ["red", (s.fail && s.fail.cause === "readonly") || d.smart_reason === "readonly" ? "קריאה בלבד" : "SMART לא תקין"];
    return ["red", tr === "write_slow" ? "איטי בסבב הזה" : "בעיית SATA"];
  }
  if (r.color === "yellow") return ["yellow", r.source_reason_short_he || r.warning_short_he || (r.source_reason === "write_incomplete" ? "כתיבה לא הושלמה" : "נכשל בשיכפול הקודם")];   // #3008: the brain's words -- a cable cause says "חיבור לא תקין", the connection's, not the disk's
  if (r.color === "orange") return ["orange", SMART_HALF_HE];
  return r.color === "green" ? ["green", "SMART תקין"] : ["grey", "SMART לא נבדק"];   // #2897: unchecked is grey, never green (#3666: green = the brain's verdict)
}
/* השורות מתחת לחיבור: למה הצבע, ולאדום — המשפט של הכלל מהשרת (`drawer_list[].rule.target_reason_he`;
   מ-/room וגם מ-/machines (#3666); אין עותק של המשפט כאן). */
function bayLines(s) {
  const d = s.disk, r = slotRule(s), out = [];
  if (drawerPulled(d)) out.push(["", PULLED_HE]);   // #3209
  else if (d.state === "failed") out.push(["bad", "נכשל בסבב" + (d.error ? " — " + drawerDisplayError(d) : "")]);   // #2987
  if (r.color === "red") {
    const tr = r.target_reason;
    const why = tr === "smart_fail" ? (s.fail && s.fail.cause === "readonly" ? failureCauseText(s.fail) : smartText(d))
      : tr === "sata_issue" ? sataText(d) : "איטי בסבב הזה — נמדד מחדש בסבב הבא";
    out.push(["red", why], ["bad", "אדום: " + r.target_reason_he]);
  } else if (r.color === "yellow") out.push(["yel", r.source_reason === "failed_last" && s.fail?.cause === "cable" ? "חיבור לא תקין" : r.source_reason_he || r.warning_he]);
  else if (r.color === "orange") out.push(["warn", smartText(d)]);
  if ((d.crc_delta != null && d.crc_delta > 0) || d.crc_rise > 0) out.push(["warn", CRC_ROSE_HE]);   // a note, not a colour
  return out;
}
/* opts: ‏tone (ברירת מחדל — slotClass), ‏tag ("יעד" ליד החיבור), ‏lines נוספות, ‏act (הפעולה משמאל), ‏led, ‏sel, ‏attrs. */
function bayCardHtml(m, s, opts = {}) {
  const d = s.disk, n = s.n != null ? String(s.n) : "—", conn = s.optical ? "כונן CD/DVD" : rowConn(s);
  const name = s.n != null ? slotName(m, s.n, d) : null;   // #704: a named drawer keeps its name beside the connection
  const head = `<div class="lb-n"><b>${esc(n)}</b><span>מגירה</span></div>`;
  if (!d) return `<div class="lbay t-empty" data-slot="${s.n ?? ""}"${opts.attrs || ""} title="${esc(diskTitle(m, s, null))}">${head}<div class="lb-txt"><div class="lb-t"><b>${esc(name ? `${name} · ${conn}` : conn)}</b></div><div class="lb-l">${s.optical ? `${esc(rowConn(s))} · לא יעד` : m.disks == null ? "לא דווח" : "ריק"}</div>${s.fail?.cause === "cable" ? `<div class="lb-l yel">חיבור לא תקין</div>` : ""}</div></div>`;
  const tone = opts.tone != null ? opts.tone : BAY_TONE[slotClass(s)] || "", [ctone, ctext] = bayChip(s);
  const lines = [...bayLines(s), ...(opts.lines || [])].map(([c, t]) => `<div class="lb-l ${c}">${esc(t)}</div>`).join("");
  const tag = opts.tag ? `<span class="lb-tag">${esc(opts.tag)}</span>` : "";
  const sz = d.size_bytes ? ltr(marketedDiskSize(d.size_bytes)) : "—";
  return `<div class="lbay${tone ? " t-" + tone : ""}${opts.sel ? " sel" : ""}" data-slot="${s.n ?? ""}"${opts.attrs || ""} title="${esc(diskTitle(m, s, d))}">${head}`
    + `<div class="lb-txt"><div class="lb-t"><b>${esc(name ? `${name} · ${conn}` : conn)}</b>${tag}</div>${lines}</div>`
    + `<div class="lb-meta"><span class="lb-chip c-${ctone}"><i></i>${esc(ctext)}</span><div class="lb-sz"><b>${sz}</b><span class="mono">${esc(d.model || "דגם לא ידוע")}</span></div>`
    + `${opts.act || ""}</div>${opts.led ? `<span class="lb-led" aria-hidden="true"><i></i><s></s></span>` : ""}</div>`;
}
/* דף "מחשבי שיכפול" — לקריאה בלבד: התג משמאל אומר מה קורה במגירה בסבב; בלי סבב — רק אדום אומר
   "לא משתתף" (הוא לעולם אינו יעד). */
function bayStatus(s) {
  const d = s.disk;
  if (slotRule(s).color === "red" && !(s.live && d.state)) return "לא משתתף";
  if (!s.live || !d.state) return s.live && d.selected ? "ממתין" : "";
  if (d.state === "cancelled") return "בוטל";
  if (d.state === "writing" && d.cancel) return "מבטל…";
  if (drawerPulled(d)) return "נשלף";   // #3209
  if (d.state === "failed") return "נכשל";
  if (d.state === "done") return "נכתב";
  if (d.state === "verifying") return "מאמת";
  if (d.state === "writing") return `כותב ${d.bytes_total > 0 ? Math.round(100 * (d.bytes_written || 0) / d.bytes_total) : 0}%`;
  return "ממתין";
}
/* ‏console-full.html P.cloners (stPill) + מוקאפ disk-colors (נדב 11/11): שם, תגית, מה שממתין לאדם כפס כתום,
   MAC, וכרטיס מגירה לכל חריץ. "דיסק אדום" במקום מחובר/לא מחובר; בסבב תגית הסבב נשארת לצידה. */
function clonerMachHtml(m, admin) {
  const macEnc = encodeId(m.mac), st = clonerState(m), { slots } = machineSlots(m);
  const reds = slots.filter((s) => s.disk && slotClass(s) === "err").length, red = reds > 0;   // #2987: "2 דיסקים אדומים"
  const unid = slots.filter((s) => s.disk && s.disk.fresh === null)
    .map((s) => `<div class="mach-note">לא ניתן לזהות את הכונן ב${s.n != null ? `חריץ ${s.n}` : esc(rowConn(s))} — אין לו מספר סידורי</div>`).join("");
  const rows = slots.length ? slots.map((s) => { const t = s.disk ? bayStatus(s) : ""; return bayCardHtml(m, s, { act: t ? `<span class="lb-st">${esc(t)}</span>` : "", lines: s.disk && s.n == null ? [["warn", "לא ממופה"]] : [] }); }).join("")
    : `<div class="mach-note">${m.disks == null ? "מעולם לא דיווח על דיסקים" : esc(zeroDisksText(m))}</div>`;
  const open = admin ? ` role="button" tabindex="0" onclick="openMachineDetail('${macEnc}')" onkeydown="if(event.key==='Enter'||event.key===' '){event.preventDefault();openMachineDetail('${macEnc}')}"` : "";
  const banner = st.cls === "warn" ? `<div class="lb-ban">${esc(st.text)}</div>` : "";   // the mockup's orange strip: waiting for a person
  const held = st.held ? `<div class="mach-note">${esc(heldLine(m, m.held))}</div>` : "";   // #2031
  const acts = admin || st.held ? `<div class="acts">${admin ? `<button class="btn sm" type="button" onclick="event.stopPropagation();openMachineDetail('${macEnc}','disks')">חריצים</button>` : ""}${st.held ? heldButton(m) : ""}</div>` : "";
  const pill = banner || (red && st.cls !== "run") ? "" : UI.pill(MACH_PILL[st.cls] || "", st.text);
  return `<div class="mach lbm${!st.cls ? " off" : ""}" data-mac="${esc(m.mac)}"${open}><div class="mt"><span>${esc(machineName(m) || m.mac)}</span>${pill}${red ? UI.pill("err", reds > 1 ? `${reds} דיסקים אדומים` : "דיסק אדום") : ""}</div>${banner}<div class="ms mono">${esc(m.mac)}</div><div class="lbays">${rows}</div>${unid}${nicLinkNote(m)}${held}${acts}</div>`;
}
/* המקרא — אותו מקרא בחלון "התחל סבב" ובדף "מחשבי שיכפול" (מוקאפ disk-colors). */
function diskColorLegend() {
  return `<div class="lb-legend"><b>מקרא — צבע מלא: רקע בגוון + מסגרת עבה</b><ul>`
    + `<li><i class="lb-sw green"></i>ירוק — SMART תקין: כרטיס רגיל, בלי צביעה. מקור ויעד</li><li><i class="lb-sw orange"></i>כתום — SMART חצי תקין: מקור (חלון הודעה) ויעד</li>`
    + `<li><i class="lb-sw yellow"></i>צהוב — נכשל בשיכפול הקודם / כתיבה לא הושלמה / חיבור לא תקין: יעד בלבד</li><li><i class="lb-sw red"></i>אדום — SMART לא תקין · איטי בסבב הזה · קישור SATA איטי: מקור בלבד</li>`
    + `<li><i class="lb-sw grey"></i>אפור — SMART לא נבדק: לא ירוק</li></ul>`
    + `<p>CRC היסטורי הוא הערה ולא צבע. "איטי" נמדד מחדש בכל סבב. הצבע לא לבד: בכל כרטיס כתובים המילים והסיבה.</p></div>`;
}
function clonerGridCard(g, kids) {
  const admin = isAdmin();
  const body = kids.length ? `<div class="rgrid lbgrid">${sortMachinesBySuffix(kids).map((m) => clonerMachHtml(m, admin)).join("")}</div>${diskColorLegend()}`
    : UI.empty("אין מחשבי שיכפול רשומים — הוסיפו את הראשון (MAC + שם).", admin ? `<button class="btn primary" onclick="openAddMachine({group:'${encodeId(g.id)}'})">+ מחשב שיכפול</button>` : "");
  return UI.card({ title: "המחשבים והחריצים", small: kids.length ? "הכרטיסים לקריאה בלבד — הבחירה נעשית במחשב או בחלון התחל סבב" + (admin ? " · לחיצה על כרטיס פותחת פרטים" : "") : "", cls: "c12", body });
}
/* מחשב "לא דיווח": אין hello מעל 10 דקות (‏/net.last_seen), או שלא נראה מעולם. ‏/net לא נקרא = לא נבדק. */
function silentMachines(kids) {
  if (!NET) return null;
  // #2896: מחשב שהמוניטור רואה מחובר (אותו מקור כמו "N מחוברים" בכותרת) דיווח — גם אם last_seen ב-/net ישן
  // (מחשב שעומד בגואי "מחכה ללחיצה" לא מחדש hello). מוניטור שלא נקרא = לא נבדק, ואז נשאר רק /net.
  return kids.filter((m) => {
    if (MONITOR_ROWS && (monitorRow(m.mac) || {}).online) return false;
    const n = netFor(m.mac); return !n || !n.last_seen || Date.now() - new Date(n.last_seen).getTime() > 10 * 60000;
  });
}
function silentCard(kids) {
  const admin = isAdmin(), silent = silentMachines(kids);
  const body = silent == null ? UI.note("warn", "רשימת הרשת לא נקראה — אי אפשר לדעת מי לא דיווח")
    : !silent.length ? UI.empty("מחשב שלא דיווח מעל 10 דקות יופיע כאן עם אפשרות להעיר אותו (WoL).", "", "כל המחשבים הרשומים דיווחו")
    : UI.datagrid({ columns: ["מחשב", "נראה לאחרונה", ""], rows: sortMachinesBySuffix(silent).map((m) => { const n = netFor(m.mac); return [
      `<b>${esc(machineName(m) || m.mac)}</b>`, esc(seenAgo(n && n.last_seen)),
      admin ? `<button class="btn sm" onclick="wakeMachine('${encodeId(m.mac)}')">WoL</button>` : ""]; }) });
  return UI.card({ title: "מחשבים שלא דיווחו", cls: "c12", flush: !!(silent && silent.length), body });
}
function clonerStats(kids) {
  const all = kids.map((m) => machineSlots(m).slots);
  const count = (fn) => all.reduce((n, slots) => n + slots.filter(fn).length, 0);
  return {
    slots: count((s) => s.n != null), filled: count((s) => s.disk), redInSlot: count((s) => s.fail),
    on: MONITOR_ROWS ? kids.filter((m) => (monitorRow(m.mac) || {}).online).length : null,
  };
}
function clonersView(g, kids) {
  const gidEnc = encodeId(g.id), admin = isAdmin(), r = roomRound(), st = clonerStats(kids), fails = groupFailures(kids);
  // ‏המוקאפ: "4 מחשבים · 2 מחוברים · 1 דיסק אדום". אדום = חריץ אדום (SMART תקול / קריאה בלבד); כשל כתיבה
  // קודם הוא כתום (#1580) ונאמר בנפרד — רק כשיש כזה, כדי שלא ייבלע ב"אדום".
  const red = kids.reduce((n, m) => n + machineSlots(m).slots.filter((s) => s.disk && slotClass(s) === "err").length, 0);
  const sub = [`${kids.length} ${kids.length === 1 ? "מחשב" : "מחשבים"}`, st.on == null ? "מחוברים: לא נקרא" : `${st.on} מחוברים`,
    red ? `${red} ${red === 1 ? "דיסק אדום" : "דיסקים אדומים"}` : "",
    DISK_FAILURES ? (fails.length ? (fails.length === 1 ? "דיסק אחד נכשל בשיכפול הקודם" : `${fails.length} נכשלו בשיכפול הקודם`) : "") : "כשלים קודמים: לא נקרא"].filter(Boolean).join(" · ");   // #1580
  const pill = r ? UI.pill(ROOM.stream_stalled ? "warn" : "info", `סבב פעיל — גל ${r.wave_number || 1}, ${r.written_drives || 0}/${r.target_drives || 0}${ROOM.stream_stalled ? " · הזרם עצר" : ""}`)
    : ROOM == null ? UI.pill("", "החדר לא נקרא") : "";
  const actions = admin ? `<button class="btn" onclick="openAddMachine({group:'${gidEnc}'})">+ מחשב שיכפול</button><button class="btn danger" onclick="poweroffRoom('${gidEnc}')">כבה את כל המשכפלים…</button>` : "";
  return { sub, pill, actions, body: clonerGridCard(g, kids) + silentCard(kids) };
}
/* ‏#980 §1: כיבוי כל המשכפלים — **דרך הסוכן**: השרת רושם בקשה, היא נוסעת ב-hello הבא של כל
   משכפל, והסוכן דורך WoL (arm_wol, #587) ורק אז נכבה. לא poweroff -f מהשרת. התשובה היא כמה
   בקשות נרשמו, לא כמה נכבו — "מחוברים" יורד כשהם באמת נכבים. */
function poweroffRoom(gidEnc) {
  let gid = gidEnc; try { gid = decodeURIComponent(gidEnc); } catch (e) {}
  const g = (GROUPS || []).find((x) => x.id === gid);
  if (!g || !isAdmin()) return;
  sheet({ title: "לכבות את כל מחשבי השיכפול?", sub: g.label,
    note: impactList([["w", "כל משכפל שממתין ייכבה כשידווח שוב לשרת (עד כ-15 שניות); מחשב שלא יענה תוך 2 דקות לא ייכבה"],
      ["ok", "הכיבוי עובר דרך הסוכן ורק אחרי שדרך WoL — כך אפשר להעיר אותו שוב"], ["w", "בזמן סבב פעיל השרת מסרב"]]),
    danger: true, submitLabel: "כבה את כל המשכפלים",
    onSubmit: async () => { const r = await post("/room/poweroff", { confirm_name: g.label }); toast(`בקשת כיבוי נשלחה ל-${r.requested} מחשבים — "מחוברים" יירד כשהם נכבים`, 6000); } });
}
/* ‏#3123 (מוקאפ ב' פריט 5): "השאר דלוקים…" — מסמנים לפי שם מי נשאר דלוק, והשאר מתבקשים להיכבות דרך הסוכן
   (`POST /room/keep-on`, שקיים מ-#3123). משכפל באמצע סבב לא ייכבה — השרת מדלג עליו ורושם ביומן. בלי הקלדת מילה:
   החלון מציג את הרשימה, והאישור הוא הכפתור האדום. רשימה ריקה אינה "כבה את כולם" (זה הכפתור השני). */
function keepOnRoom() {
  if (!isAdmin() || ROOM == null) return;
  const kids = roomMachines(), r = roomRound();
  if (!kids.length) { toast("אין מחשבי שיכפול רשומים בחדר", 6000); return; }
  const left = r && r.remaining_drives > 0 ? `נשארו ${r.remaining_drives} דיסקים לשכפל. ` : "", id = (m) => "keep-" + m.mac.replace(/[^0-9a-z]/gi, "");
  sheet({ title: "אילו משכפלים להשאיר דלוקים?", sub: `${left}המשכפלים שלא סומנו יכבו.`, danger: true,
    note: impactList([["ok", "משכפל שסומן נשאר דלוק ומחכה לסבב הבא"],
      ["w", "משכפל שלא סומן מקבל בקשת כיבוי, ייכבה כשידווח שוב לשרת (עד כ-15 שניות)"],
      ["w", "משכפל שנמצא באמצע סבב לא ייכבה"]]),
    fields: kids.map((m) => ({ type: "checkbox", id: id(m), label: machineName(m) || m.mac, value: false })),
    submitLabel: "כבה את השאר", cancelLabel: "ביטול",
    onSubmit: async (values) => {
      const keep = kids.filter((m) => values[id(m)]).map((m) => m.mac);
      if (!keep.length) throw new Error("סמנו לפחות משכפל אחד להישאר דלוק — כיבוי כל המשכפלים הוא הכפתור השני");
      const res = await post("/room/keep-on", { keep });
      toast(`${res.kept.length} נשארים דלוקים · בקשת כיבוי נשלחה ל-${res.requested}${res.busy.length ? ` · ${res.busy.length} באמצע סבב — לא ייכבו` : ""}`, 6000);
      await loadDeploy();
    } });
}
/* חלון "התחל סבב" משותף לדף ההפצה ולמסך החדר; כל ההתנהגות נשארת בתוכו. */
function openRoomRound() {
  if (!roomOperator() || ROOM == null || roomRound()) return;
  const kids = roomMachines();
  openModalContent("התחל סבב", roomNewWindow(kids), "פתח סבב", () => openRoomRoundSubmit(), false,
    "בחרו אימג׳, יעד ומגירות · מחשבים כבויים יידלקו ב-WoL", "wide");
  roomFooterSync(kids);
  roomLinkWarnLoad();   // ‏#3665
}
/* רענון חי: /room כל 2 שניות כשאובייקט המשכפלים פתוח (כמו /overview בדף ההפצה); רינדור רק על שינוי. */
async function refreshGroupLive() {
  const g = (GROUPS || []).find((x) => x.id === MACHINES_CLASS), room = current === "deploy";
  if (!room && (!g || g.role !== "cloner" || current !== "machines")) return;
  // ‏גל 4: בחדר גם /machines — השאלה למפעיל (prompt, #906) משתנה בין דגימות.
  const [view, machines] = await Promise.all([api("/room"), room ? api("/machines").catch(() => null) : null, room ? loadNetSenses() : null]);   // #4546: גם חושי הרשת
  ROOM = view && Array.isArray(view.machines) ? view : null;
  if (Array.isArray(machines)) MACHINES = machines;
  const key = room ? JSON.stringify([ROOM, netSensesKey(), (MACHINES || []).map((m) => [m.mac, m.prompt])]) : JSON.stringify(ROOM);
  if (key === ROOM_KEY) return;
  ROOM_KEY = key;
  renderCurrent();
}
/* קליטות שהשתנו (‏/tasks נדגם כל 2 שניות) — מרנדר את אובייקט הבנייה הפתוח. */
function groupTasksChanged(all) {
  const key = JSON.stringify(all.map((t) => [t.id, t.state, t.bytes_written, t.error, t.updated_at, t.verify_bytes]));
  if (key === MCH.tasksKey) return false;
  MCH.tasksKey = key;
  return current === "machines" && !!MACHINES_CLASS;
}

/* ---------- מחשבי בנייה (builders.md): קליטה בתהליך, כרטיסי מחשבים, קליטות אחרונות ---------- */
function groupTasks(kids) { const macs = new Set(kids.map((m) => m.mac)); return (CAPTURE_TASKS || []).filter((t) => macs.has(t.mac)); }
function activeTasks(kids) { return groupTasks(kids).filter((t) => t.state === "pending" || t.state === "running"); }
/* "דיסק N" לפי הדיווח האחרון של המכונה; כשהמכונה לא דיווחה — שם ההתקן שנבחר בקליטה, כמו שהוא. */
function taskDisk(t) {
  const m = findMachine(t.mac);
  const d = m && Array.isArray(m.disks) ? m.disks.find((x) => x.dev === t.disk) : null;
  return d ? esc(diskLabel(m, d)) : t.disk ? `<span class="mono">${esc(t.disk)}</span>` : "—";
}
function taskWho(t) { const m = findMachine(t.mac); return m ? machineName(m) || m.mac : t.machine || t.mac || ""; }
function fmtDuration(from, to) {
  const s = (new Date(to).getTime() - new Date(from).getTime()) / 1000;
  if (!from || !to || !Number.isFinite(s) || s < 0) return "—";
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + ":" + String(sec).padStart(2, "0");
}
function taskWhen(t) { return isToday(t.created_at) ? `היום ${fmtClock(t.created_at)}` : `${fmtDate(t.created_at)} ${fmtClock(t.created_at)}`; }
function taskStatus(t) {
  if (t.state === "pending") return UI.status("run", "ממתין ל-PXE");
  if (t.state === "running") return UI.status("run", "נקלט · " + Progress.view(t).label);
  if (t.state === "verifying") return UI.status("run", VERIFYING_LABEL + " · " + Progress.view(t).label);
  if (t.state === "done") return t.error ? UI.status("warn", "הושלם — אזהרה") : UI.status("ok", "הושלם");
  if (t.state === "failed") return UI.status("err", "נכשל");
  if (t.state === "cancelled") return UI.status("", "בוטל");
  return UI.status("warn", t.state || "—");
}
function taskWarning(t) {
  if (t.state === "done" && t.error) return UI.status("warn", t.error);
  if (t.state === "failed") return t.error ? esc(t.error) : `<span class="muted">בלי הודעה</span>`;
  return `<span class="muted">—</span>`;
}
function cancelCaptureVerified(id) {
  let tid = id; try { tid = decodeURIComponent(id); } catch (e) {}
  const t = (CAPTURE_TASKS || []).find((x) => x.id === tid);
  if (!t || !isAdmin()) return;
  sheet({ title: "לבטל את הקליטה?", sub: t.name, danger: true, submitLabel: "בטל קליטה",
    note: impactList([["b", "הקבצים שהתקבלו יימחקו"], ["w", "מחשב הבנייה שיעלה ב-PXE לא יקבל את הקליטה"]]),
    onSubmit: async () => { await post(`/tasks/${encodeId(t.id)}/cancel`); await loadCaptures(); if (current === "machines") renderCurrent(); } });
}
/* #980 §4: the stage the agent reported (/tasks.stage, server keeps the last known one). pending = PXE,
   before the agent took the task; a running task without a known stage is an old agent -- never guessed
   from bytes (principle 5a). The time is in the current stage only: stage_started_at -> the last report. */
const CAPTURE_STAGES = [["ntfs_check", "בדיקת NTFS"], ["shrink", "כיווץ"], ["stream", "זרם + sha256"], ["restore_size", "החזרת הגודל"], ["verify", "אימות"]];
function captureStagesHtml(t) {
  if (t.state === "pending") return `<span class="muted">PXE — ממתין שהמחשב יעלה</span>`;
  const at = CAPTURE_STAGES.findIndex(([k]) => k === t.stage);
  if (at < 0) return `<span class="muted">השלב לא דווח (סוכן ישן)</span>`;
  return CAPTURE_STAGES.map(([, label], i) => i < at ? esc(label)
    : i === at ? `<b>${esc(label)}</b>${t.stage_started_at ? ` <span class="cap">(${esc(fmtDuration(t.stage_started_at, t.updated_at))})</span>` : ""}`
    : `<span class="muted">${esc(label)}</span>`).join(" → ");
}
/* #980 §6: "before capture" -- used from the last finished capture (/machines.last_capture), NTFS from the
   machine probe (probe.ntfs). Never captured, image gone, unmeasured and unchecked are four different texts. */
function beforeCaptureHtml(m) {
  const lc = m.last_capture;
  const used = lc == null ? `<span class="muted">לא נקלט מהמחשב הזה</span>`
    : !lc.in_library ? `<span class="muted">בשימוש — האימג׳ של הקליטה האחרונה כבר לא בספרייה</span>`
    : lc.used_bytes == null ? `<span class="muted">בשימוש לא נמדד בקליטה האחרונה</span>`
    : `בשימוש ${ltr(fmtBytes(lc.used_bytes))} <span class="cap">(מהקליטה האחרונה, ${esc(fmtDate(lc.at))})</span>`;
  const ntfs = probeCell(m.probe && m.probe.ntfs, (list) => {
    if (!Array.isArray(list) || !list.length) return `<span class="muted">אין מחיצת NTFS</span>`;
    if (list.some((p) => p && p.state === "hibernated")) return UI.status("warn", "NTFS נעול ב-Fast Startup — כיבוי רגיל לא משחרר; powercfg /h off כמנהל");
    if (list.some((p) => p && p.state === "dirty")) return UI.status("warn", "NTFS dirty — chkdsk ב-Windows");
    const bad = list.find((p) => !p || p.state !== "clean");
    return bad ? UI.status("warn", `NTFS: לא הצלחנו לבדוק ${(bad && bad.node) || ""}`.trim()) : UI.status("ok", "NTFS נקי");
  }, "NTFS לא נבדק");
  return `${used} · ${ntfs}`;
}
/* ‏#1485 (נדב 16/10): דף "מחשבי בנייה" לפי המוקאפ (‏P.build): כרטיס לכל מחשב — כתובת, MAC,
   דיסקים (לפי המיפוי, כונן CD/DVD בשמו — לא "ריק" ולא חריץ דיסק), קליטה אחרונה (או הקליטה שרצה
   עכשיו, עם שלביה), ושלושה כפתורים: קליטה · פתח פרטים · שינוי שם. "לפני קליטה" (#980 §6) נשאר
   כשורה נוספת — הרחבה למוקאפ. קליטה ממחשב כבוי מותרת: המשימה ממתינה ל-PXE (זו הזרימה). */
function builderDrivesHtml(m) {
  const rows = driveRows(m, m.disks);
  if (m.disks == null && !rows.some((r) => r.optical)) return `<span class="muted">לא דיווח</span>`;
  const shown = rows.filter((r) => r.disk || r.optical);
  if (!shown.length) return `<span class="muted">${esc(m.disks && !m.disks.length ? zeroDisksText(m) : "אין כוננים בחריצים")}</span>`;
  return `<ul class="drv-list">${shown.map((r) => {
    if (r.optical) return `<li><b>כונן CD/DVD</b> <span class="muted">· ${esc(rowConn(r))}${r.optical.model ? ` · <bdi>${esc(r.optical.model)}</bdi>` : ""}</span></li>`;
    const d = r.disk;
    return `<li${r.n == null ? ' class="warn"' : ""}><b>${esc(rowLabel(m, r))}</b> · ${ltr(marketedDiskSize(d.size_bytes))} · <bdi>${esc(diskBrand(d.model))}</bdi>${r.n != null ? ` <span class="muted">· ${esc(rowConn(r))}</span>` : ""}</li>`;
  }).join("")}</ul>`;
}
function builderCaptureHtml(m, admin) {
  const task = activeTasks([m])[0] || null;
  if (task) {
    const v = Progress.view(task), waiting = task.state === "pending";
    return `<div>${esc(task.name || "")} · ${waiting ? "ממתין ל-PXE" : `${esc(v.label)} עכשיו`}</div>${waiting ? "" : Progress.bar(task)}<div class="cap">${captureStagesHtml(task)}</div>`
      + (admin ? `<div>${UI.link("בטל קליטה…", `cancelCaptureVerified('${encodeId(task.id)}')`)}</div>` : "");
  }
  if (!CAPTURE_TASKS_READ) return `<span class="muted">לא נקרא</span>`;
  const last = groupTasks([m]).filter((t) => t.state === "done").sort((a, b) => String(b.updated_at).localeCompare(String(a.updated_at)))[0];
  return last ? `${esc(last.name || "")} · ${esc(fmtDate(last.updated_at))}` : "—";
}
function builderCardHtml(m, admin) {
  const macEnc = encodeId(m.mac), net = netFor(m.mac), st = machineState(m), task = activeTasks([m])[0] || null;
  const kv = `<dl class="kvd">`
    + `<dt>כתובת</dt><dd>${net && net.ip ? `<span class="mono">${esc(net.ip)}</span>` : "—"}</dd>`
    + `<dt>MAC</dt><dd><span class="mono">${esc(m.mac)}</span></dd>`
    + `<dt>דיסקים</dt><dd>${builderDrivesHtml(m)}</dd>`
    + `<dt>קליטה אחרונה</dt><dd>${builderCaptureHtml(m, admin)}</dd>`
    + `<dt>לפני קליטה</dt><dd>${beforeCaptureHtml(m)}</dd>`
    + `<dt>קישור</dt><dd>${nicLinkStatus(m)}</dd></dl>`;   // ‏#2847: בסוף -- סדר השורות הראשון מקובע במוקאפ
  const acts = admin ? `<div class="acts">${task ? `<button class="btn primary" onclick="openCaptureDetail('${encodeId(task.id)}')">פירוט קליטה</button>` : `<button class="btn primary" onclick="openCapture('${macEnc}').catch(e => toast(e.message))">קליטה</button>`}<button class="btn" onclick="openMachineDetail('${macEnc}')">פתח פרטים</button><button class="btn" onclick="renameMachine('${macEnc}')">שנה שם</button></div>` : "";
  const help = st.cls ? "" : `<p class="card-help">המחשב לא מחובר עכשיו — קליטה תמתין שיעלה ב-PXE.${admin ? ` אפשר להעיר אותו ${UI.link("דרך WoL", `wakeMachine('${macEnc}')`)}.` : ""}</p>`;
  return `<div class="card bcard" data-mac="${esc(m.mac)}"><div class="card-h"><span>${esc(machineName(m) || m.mac)} ${UI.pill(MACH_PILL[st.cls] || "", st.text)}${task ? " " + UI.pill(task.state === "pending" ? "warn" : "info", task.state === "pending" ? "קליטה ממתינה" : "קליטה רצה") : ""}</span></div><div class="card-b">${kv}${acts}${help}</div></div>`;
}
function buildersCard(g, kids) {
  const admin = isAdmin();
  if (!kids.length) return UI.card({ title: "מחשבי בנייה", cls: "c12", body: UI.empty("אין מחשב בנייה רשום — הוסיפו אותו (MAC + שם) כדי לקלוט ממנו אימג'.", admin ? `<button class="btn primary" onclick="openAddMachine({group:'${encodeId(g.id)}'})">+ מחשב בנייה</button>` : "") });
  return `<div class="c12 grid2">${sortMachinesBySuffix(kids).map((m) => builderCardHtml(m, admin)).join("")}</div>`;
}
function capturesTableCard(kids, cls) {
  const rows = groupTasks(kids).map((t) => ({ attrs: `data-task="${esc(t.id)}"`, cells: [
    UI.name(t.name || "", t.image_id || ""),
    // ‏#968: ‏"" = שורש הספרייה; שדה חסר (שרת ישן) = "—", לא "שורש".
    t.folder == null ? `<span class="muted">—</span>` : t.folder ? esc(t.folder) : `<span class="muted">שורש הספרייה</span>`,
    `${esc(taskWho(t))} · ${taskDisk(t)}`, taskStatus(t),
    t.state === "pending" ? `<span class="muted">—</span>` : ltr(fmtBytes(t.bytes_written)),
    t.state === "pending" ? `<span class="muted">—</span>` : esc(fmtDuration(t.created_at, t.updated_at)),
    taskWarning(t), esc(taskWhen(t))] }));
  const body = !CAPTURE_TASKS_READ ? UI.note("warn", "רשימת הקליטות לא נקראה")
    : UI.datagrid({ columns: ["אימג'", "תיקייה", "מחשב · דיסק", "מצב", "נקראו", "משך", "אזהרה / שגיאה", "מתי"], rows, empty: "אין קליטות עדיין — \"+ קליטת אימג'…\" פותחת את הראשונה" });
  return UI.card({ title: "קליטות אחרונות", small: "20 הקליטות האחרונות", cls, flush: true, body });
}
function buildersView(g, kids) {
  const gidEnc = encodeId(g.id), admin = isAdmin();
  const on = MONITOR_ROWS ? kids.filter((m) => (monitorRow(m.mac) || {}).online).length : null;
  const sub = [`${kids.length} ${kids.length === 1 ? "מחשב" : "מחשבים"}`, on == null ? "מחוברים: לא נקרא" : on === 1 ? "מחשב אחד מחובר" : `${on} מחוברים`].join(" · ");
  const active = activeTasks(kids), pending = active.filter((t) => t.state === "pending").length;
  const pill = !active.length ? "" : active.length > 1 ? UI.pill("info", `${active.length} קליטות בתהליך`) : UI.pill(pending ? "warn" : "info", pending ? "קליטה ממתינה" : "קליטה רצה");
  // ‏#984: WoL לקבוצת הבנייה — נקודת הכניסה היחידה ל-wakeGroup אחרי שהטבלה הפכה לשטוחה (#1770; נדב 25/10: "צריך תיקון במוקאפ").
  const actions = admin ? `<button class="btn" onclick="openAddMachine({group:'${gidEnc}'})">+ מחשב בנייה</button><button class="btn" onclick="wakeGroup('${gidEnc}')">הער את כולם</button>` : "";
  return { sub, pill, actions, body: buildersCard(g, kids) + capturesTableCard(kids, "c12") };
}

/* ---------- לשונית "נראו ברשת" — מה שלא נרשם מ-/net; "הוסף" הוא הפעולה לשורה. bootCell — שלב האתחול, במגירת המחשב ---------- */
function bootCell(b) {
  if (!b) return `<span class="muted">—</span>`;
  const since = b.seconds == null ? "זמן לא נקרא" : sinceSeconds(b.seconds);
  return UI.status(b.stalled ? "warn" : "ok", `${b.label} (${b.index}/${b.total}) · ${since}`)
    + (b.stalled ? `<span class="sub">נעצר לפני: ${esc(b.next_label)}</span>` : "");
}
function seenDevicesCard() {
  const title = "נראו ברשת, לא רשומים";
  if (!NET) return UI.card({ title, body: UI.note("warn", `רשימת ההתקנים לא נקראה${NET_ERR ? ": " + esc(NET_ERR) : ""}`) });
  // ‏המוקאפ (P.machines "seen"): רק מה שלא נרשם — MAC · IP · נראה לאחרונה · "הוסף" שממלא את ה-MAC בטופס.
  const rows = NET.filter((d) => !d.registered).map((d) => ({ attrs: `data-mac="${esc(d.mac)}"`, cells: [
    `<span class="mono">${esc(d.mac)}</span>`, d.ip ? ltr(d.ip) : `<span class="muted">—</span>`, esc(ago(d.last_seen)),
    isAdmin() ? `<button class="btn sm primary" onclick="openAddMachine({mac:'${encodeId(d.mac)}'})">הוסף</button>` : ""] }));
  const note = `<div class="seen-note">${UI.note("info", "מחשבים שביקשו PXE ועדיין לא נרשמו. הוספה מעתיקה את כתובת ה-MAC לטופס.")}</div>`;
  return UI.card({ title, flush: true,
    body: note + UI.datagrid({ columns: ["כתובת MAC", "IP", "נראה לאחרונה", "פעולה"], rows, empty: "אין מחשבים שנראו ברשת ולא נרשמו." }) });
}

/* ---------- לשונית "דיסקים אדומים" — #874 (אדום) ו-#926 (כתום, כווץ) ---------- */
/* #874: דיסקים אדומים — זיכרון כשלי הכתיבה בשרת, במקום הסימון על הדיסק
   (#845). הסיווג הוא של השרת (ata_cause.py); "נקה" = הדיסק הוחלף / הכבל
   תוקן, והרשומה מפסיקה לצבוע. אדום לפי סידורי **וגם** לפי מכונה+חריץ. */
const FAILURE_CAUSE_HE = { readonly: "הדיסק במצב קריאה בלבד", cable: "כבל/חריץ", disk: "הדיסק", removed: "המגירה נשלפה", network: "הרשת נפלה", write_error: "שגיאת כתיבה לדיסק", unclassified: "לא סווג" };   // write_error: #1841
/* ‏`only` (גל 3א): רק הכשלים של המכונות האלה (לפי MAC או סידורי) — לאובייקט המשכפלים. */
/* ‏המוקאפ (P.machines "red"): מחשב · דיסק · סיבה · SMART · ⋯. שורות הקרנל (הראיה) — במגירת המחשב. */
function diskFailuresCard() {
  const reds = redDiskRows();
  if (reds == null) return UI.card({ title: "דיסקים אדומים", body: UI.note("warn", "רשימת הכשלים לא נטענה") });
  const rows = reds.map(({ m, f, d }) => {
    const macEnc = encodeId(m ? m.mac : f.mac);
    const where = f ? (m ? failureLabel(m, f) : f.port != null ? `SATA ${f.port - 1}` : "דיסק ?") : diskLabel(m, d);
    const size = d && d.size_bytes ? ` · ${ltr(marketedDiskSize(d.size_bytes))}` : "";
    const setText = (f && f.set_text) || (d && d.set_text) || "";   // #1857: איזה דיסק להחליף -- הסט והמדבקה
    const why = f ? [failureCauseText(f), f.error].filter(Boolean).join(" · ") : smartF1Text(d.smart_reason);
    const smart = !d ? `<span class="muted">לא נבדק</span>` : d.smart === "fail" ? UI.pill("err", "נכשל") : d.smart === "ok" ? UI.pill("ok", "תקין")
      : d.smart === "warn" ? UI.pill("warn", "חצי תקין") : `<span class="muted">לא נבדק</span>`;   // #2848
    const items = [["פרטים", `openMachineDetail('${macEnc}')`]];
    if (f && isAdmin()) items.push(["נקה אחרי החלפה", `clearDiskFailure(${Number(f.id)})`]);
    return { attrs: `class="clk" onclick="mchRowClick(event,'${macEnc}')"`, cells: [`<b>${esc(m ? machineName(m) : f.mac)}</b>`, `${esc(where)}${size}${setText ? ` · <b>${esc(setText)}</b>` : ""}`, esc(why), smart, UI.rowMenu(m ? machineName(m) : f.mac, items)] };
  });
  return UI.card({ title: "דיסקים אדומים", flush: true,
    body: UI.datagrid({ columns: ["מחשב", "דיסק", "סיבה", "SMART", { html: `<span class="sr">פעולות</span>` }], rows, cls: "kebab-col", empty: "אין דיסקים אדומים" }) });
}
async function clearDiskFailure(id) {
  try {
    await post(`/disk-failures/${id}/clear`);
    toast("הרשומה נוקתה");
    await loadMachines();
  } catch (e) {
    toast("הניקוי נכשל: " + e.message);
  }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
clearDiskFailure = guarded("clearDiskFailure", clearDiskFailure);   // ‏#2840: לחיצה כפולה = בקשה אחת
/* #926: דיסקים מכווצים — מחיצת המקור כווצה לקליטה (#87) ולא הוחזרה לגודלה
   (אובדן חשמל / אתחול לפני סוף הקליטה). הרשומה נפתחת בשרת **לפני** הכיווץ
   ונסגרת אחרי ההחזרה; מה שנשאר פתוח הוא דיסק שעדיין מכווץ. כתום, לא אדום:
   ווינדוס עולה ממנו. ההחזרה נעשית ליד המחשב (מחשב הבנייה מציע באתחול);
   "נקה" = המפעיל הרחיב בעצמו / הדיסק הוחלף. */
function shrinkRecordsCard() {
  const rows = (SHRINK_RECORDS || []).map((r) => {
    const m = findMachine(r.mac);
    const where = (m ? machineName(m) : r.mac) + (r.port != null ? ` · ${portLabel(m, r.port)} · SATA ${r.port - 1}` : "");
    const gb = (sectors) => sectors != null ? (sectors * 512 / 1e9).toFixed(1) + " GB" : "—";
    // ‏#929: רשומה אחת לדיסק עם `partitions`; רשומה מלפני — המחיצה שבשדות העליונים.
    const text = (r.partitions || [r]).map((p) => `מחיצה ${p.idx} כווצה לקליטה ולא הוחזרה לגודלה המקורי (${gb(p.size_sectors)})`).join("; ");
    // הסיבה מהסוכן (shrink-note): "הטבלה הוחזרה, מערכת הקבצים לא נמתחה" — למה עדיין פתוח.
    const note = r.note ? `<span class="sub">${esc(r.note)}</span>` : "";
    return [UI.name(r.serial || "—", r.model || ""), esc(where), esc(fmtWhen(r.opened_at)), `<span class="disk-smart">${esc(text)}</span>${note}`, esc(r.image_name || ""),
      isAdmin() ? UI.acts([["נקה", `clearShrinkRecord(${Number(r.id)})`]]) : ""];
  });
  const body = SHRINK_RECORDS == null ? UI.note("warn", "רשימת הדיסקים המכווצים לא נטענה")
    : UI.datagrid({ columns: ["מספר סידורי", "מכונה · דיסק · חריץ", "מתי", "מצב", "אימג'", ""], rows, empty: "אין דיסקים מכווצים" });
  return UI.card({ title: "דיסקים מכווצים — מחיצת המקור לא הוחזרה לגודלה", small: 'מחשב הבנייה מציע להחזיר באתחול; "נקה" אחרי הרחבה ידנית או החלפת דיסק', flush: true, body });
}
async function clearShrinkRecord(id) {
  try {
    await post(`/shrink-records/${id}/clear`);
    toast("הרשומה נוקתה");
    await loadMachines();
  } catch (e) {
    toast("הניקוי נכשל: " + e.message);
  }
}
// @ts-ignore -- #4187: assigning a wrapper over the function declaration; a rewrite would change the served code
clearShrinkRecord = guarded("clearShrinkRecord", clearShrinkRecord);   // ‏#2840: לחיצה כפולה = בקשה אחת

/* ---------- מגירת מחשב (machine-drawer.md) ---------- */
function diskBoxesHtml(m) {
  if (m.disks == null) return UI.note("", "המכונה מעולם לא דיווחה על כוננים.");
  if (!m.disks.length) return UI.note("warn", `המכונה דיווחה — ואין בה אף כונן: ${zeroDisksText(m)}.`);
  const fails = machineDiskFailures(m, true);
  const boxes = m.disks.map((d, i) => {
    const n = d.port != null ? Number(d.port) : i + 1;   // תחנת כיתה: בלי מיפוי (#1485 — משכפל/בנייה בלבד)
    const red = fails.find((f) => (f.mac === m.mac && f.port != null ? (f.cause !== "cable" || d.port != null) && Number(f.port) === n : f.serial && f.serial === d.serial));
    const inc = d.write_mark === "incomplete";   // #1798: orange, below SMART's red
    const rc = slotRule({ disk: d }).color;
    const cls = ["err", "yel", "warn"][["red", "yellow", "orange"].indexOf(rc)] || (rc === "green" ? "ok" : "");   // #2848: the one rule -- the brain's verdict (#3666)
    const smart = smartText(d);   // #1859: one wording ("SMART SMART אזהרה" was the old warn), with why
    const mark = inc ? ` · ${WRITE_MARK_HE}` : d.write_mark === "unchecked" ? " · לא נבדק אם הכתיבה האחרונה הושלמה" : "";
    const setTag = d.set_text ? UI.pill("info", d.set_text) : "";   // #1857 (מוקאפ 04): הסט והמדבקה ליד הדיסק; בלי סט -- כמו היום
    return `<div class="disk ${cls}"><b>${esc(slotLabel(m, n, d))}</b>${setTag}<span>SATA ${n - 1}</span><span>${ltr(marketedDiskSize(d.size_bytes))}</span><span class="cap">${esc(d.model || "—")}${d.serial ? ` · <span class="mono">${esc(d.serial)}</span>` : ""}</span><span class="cap">${red && d.smart !== "fail" ? (red.cause === "cable" ? esc(cableDrawerText(slotLabel(m, n, d))) : `נכשל בשיכפול הקודם — ${esc(failureCauseText(red))}`) : esc(smart)}${esc(mark)}</span></div>`;
  }).join("");
  return `<div class="disks">${boxes}</div>`;
}
function diskBrand(model) {
  const word = String(model || "").trim().split(/\s+/)[0];
  return word ? word.charAt(0).toUpperCase() + word.slice(1).toLowerCase() : "—";
}
function marketedDiskSize(bytes) {
  /* Physical-drive labels need the fuller commodity ladder than image fit and
     tolerate firmware reporting slightly above the round advertised capacity. */
  const n = Number(bytes);
  // @ts-ignore -- #4187: the DOM type tsc infers is wider than what this code knows is there
  if (!Number.isFinite(n) || n <= 0) return fitsDisk(bytes).replace(" ", "");
  const sizes = [[120e9, "120GB"], [128e9, "128GB"], [240e9, "240GB"],
    [250e9, "250GB"], [256e9, "256GB"], [480e9, "480GB"], [500e9, "500GB"],
    [512e9, "512GB"], [1e12, "1TB"], [2e12, "2TB"], [4e12, "4TB"]];
  /* #2873: a rung names the drive only when the drive is really near it (firmware may report up to 1%
     above, and a drive is sold a few percent under its label). A 40 GiB disk is not a "120GB" drive:
     below the band the real size is said, never the next rung up. */
  // @ts-ignore -- #4187: arithmetic on a value tsc types as non-number
  const match = sizes.find(([size]) => n <= size * 1.01 && n >= size * 0.95);
  if (match) return match[1];
  return n >= 1e12 ? `${(n / 1e12).toFixed(1)}TB` : `${(n / 1e9).toFixed(1)}GB`;
}
/* ‏#1049 שלב ב': "בריאות המכונה" — מה שהסוכן מדד ב-hello (probe). כל שדה
   בשלושה מצבים (עיקרון 5): נמדד · null = "לא נבדק" (אפור, לא "תקין") ·
   {error} = "לא הצלחנו לבדוק: …" (כתום). השערים (probe_verdicts) מהשרת
   מוצגים מעל הקבוצה ואינם עוצרים סבב — עצירה היא הכרעה נפרדת. */
function probeCell(value, render, unchecked = "לא נבדק") {
  if (value == null) return `<span class="muted">${esc(unchecked)}</span>`;
  if (typeof value === "object" && !Array.isArray(value) && value.error != null) return UI.status("warn", `לא הצלחנו לבדוק: ${value.error}`);
  return render(value);
}
/* #1048: מתג/פורט (LLDP) וכבל (ethtool) — שלושת המצבים, בלי לקפל unheard לתקין. */
function netprobeLldpHtml(np) {
  if (np == null) return `<span class="muted">לא נבדק</span>`;
  if (np.pending) return `<span class="muted">ממתין</span>`;
  const v = np.lldp;
  if (v == null) return `<span class="muted">לא נבדק</span>`;
  if (v.error != null) return UI.status("warn", "לא הצלחנו להאזין");
  if (v.unheard) return `<span class="muted">לא נקלט (35ש')</span>`;
  const sw = v.switch || "", port = v.port || "";
  if (!sw && !port) return `<span class="muted">לא נבדק</span>`;
  const tip = [v.port_desc, v.chassis].filter(Boolean).join(" · ");
  return `<span class="mono" dir="ltr"${tip ? ` title="${esc(tip)}"` : ""}>${esc(sw)}${sw && port ? " · " : ""}${esc(port)}</span>`;
}
function netprobeCableHtml(np) {
  if (np == null) return `<span class="muted">לא נבדק</span>`;
  if (np.pending) return `<span class="muted">ממתין</span>`;
  const v = np.cable;
  if (v == null) return `<span class="muted">לא נבדק</span>`;
  if (v.error != null) return UI.status("warn", `לא הצלחנו לבדוק: ${v.error}`);
  if (v.skipped) return `<span class="muted">לא נבדק — יש קישור</span>`;
  if (v.status === "ok") return UI.status("ok", "תקין");
  if (v.status === "open" || v.status === "short") {
    const he = v.status === "open" ? "פתוח" : "קצר";
    const bad = (Array.isArray(v.pairs) ? v.pairs : []).find((p) => p && String(p.code || "").toLowerCase() === v.status);
    const pair = (bad && bad.pair) || "?", n = bad && bad.length_m != null ? bad.length_m : null;
    return UI.status("err", n != null ? `זוג ${pair} ${he} ב-${n} מ'` : `זוג ${pair} ${he}`);
  }
  return `<span class="muted">לא נבדק</span>`;
}
function probeSkewText(seconds) {
  const s = Math.abs(Number(seconds) || 0);
  const d = Math.floor(s / 86400), h = Math.floor(s / 3600);   // #1503: יחיד במקום "1 ימים" / "1 שעות"
  return s >= 86400 ? (d === 1 ? "יום" : `${d} ימים`) : s >= 3600 ? (h === 1 ? "שעה" : `${h} שעות`) : s >= 60 ? `${Math.floor(s / 60)} דק'` : s === 1 ? "שנייה" : `${s} שנ'`;
}
/* ‏#2234 (מוקאפ 02, נדב 01/12): "מצב רשת" בכרטיס המכונה — שבע בדיקות בסדר שבו הקשר נשבר, ושורה אחת שאומרת איפה. הכול ממה שהסוכן
   כבר דיווח ב-hello (‏probe.nic, ‏probe.netprobe: cable/lldp/report) — דגימה בת עד 15 דקות (‏NETPROBE_TTL), לא בזמן אמת. כל בדיקה
   בשלושה מצבים (עיקרון 5): נמדד · null = "לא נבדק" (אפור, לא "תקין") · {error} = "לא הצלחנו לבדוק" (כתום). UDP לא נבדק מעולם
   מהמכונה: אין צד שרת שענה, ולכן הוא תמיד "לא נבדק" ("נבדק רק בזמן סבב"). */
const NETSTATE_NAMES = ["קישור", "כבל וסוויץ'", "כתובת", "שער", "DNS", "שרת, TCP", "שרת, UDP"];
function netStateRows(p) {
  const np = p && p.netprobe && !p.netprobe.pending ? p.netprobe : null, rep = np ? np.report : null;
  const unk = (detail) => ({ st: "unk", label: "לא נבדק", detail });
  const bad = (v) => v && typeof v === "object" && !Array.isArray(v) && v.error != null ? { st: "warn", label: "לא נבדק", detail: `לא הצלחנו לבדוק: ${v.error}` } : null;
  const nics = p && Array.isArray(p.nic) ? p.nic.filter((n) => n && n.speed_mbps != null) : [];
  const nic = nics[0];
  const rows = [];
  // 1. קישור: מהירות ומונה CRC של הכרטיס שיש לו קישור
  const speed = nic ? (nic.speed_mbps >= 1000 && nic.speed_mbps % 1000 === 0 ? `${nic.speed_mbps / 1000}Gb/s` : `${nic.speed_mbps}Mb/s`) : "";
  const crc = nic && nic.stats && typeof nic.stats === "object" ? nic.stats.rx_crc_errors : null;
  rows.push(!nic ? unk(p && p.nic == null ? "הסוכן לא דיווח" : "אין כרטיס עם קישור")
    : crc == null ? { st: "ok", label: "תקין", detail: `${speed} · שגיאות CRC לא נמדדו` }
    : { st: crc > 0 ? "warn" : "ok", label: crc > 0 ? "שגיאות CRC" : "תקין", detail: `${speed} · ${crc} שגיאות CRC` });
  // 2. כבל וסוויץ': בדיקת כבל, ואם נשמע LLDP — איזה מתג ופורט
  const cable = np ? np.cable : null, lldp = np ? np.lldp : null;
  const heard = lldp && !lldp.error && !lldp.unheard && (lldp.switch || lldp.port);
  const lldpText = heard ? `LLDP: ${lldp.switch || ""}${lldp.switch && lldp.port ? ", פורט " : ""}${lldp.port || ""}` : "";
  const cableBad = cable && (cable.status === "open" || cable.status === "short");
  rows.push(cableBad ? { st: "err", label: cable.status === "open" ? "פתוח" : "קצר", detail: lldpText }
    : cable && cable.status === "ok" || heard ? { st: "ok", label: "תקין", detail: lldpText }
    : bad(cable) || unk(np ? "אין בדיקת כבל (יש קישור) ואף מתג לא נשמע" : "הסוכן לא דיווח"));
  // 3. כתובת: DHCP שענה, וכפילות IP
  const dhcp = rep ? rep.dhcp : null, dup = nic ? nic.ip_conflict : null;
  const dupText = dup && typeof dup === "object" && dup.duplicate != null ? (dup.duplicate ? "כפילות IP" : "אין כפילות") : "";
  rows.push(dhcp && dhcp.server_id ? { st: dup && dup.duplicate ? "err" : "ok", label: dup && dup.duplicate ? "כפילות IP" : "תקין", detail: ["DHCP", dhcp.server_id, dup && dup.duplicate ? "" : dupText].filter(Boolean).join(" · ") }
    : bad(dhcp) || unk(rep ? "אין תשובת DHCP שנרשמה (כתובת קבועה?)" : "הסוכן לא דיווח"));
  // 4. שער
  const gw = rep ? rep.gateway : null;
  rows.push(!gw ? (bad(gw) || unk("הסוכן לא דיווח")) : bad(gw)
    || (gw.addr == null ? unk("אין נתיב ברירת מחדל")
      : gw.reachable === true ? { st: "ok", label: "עונה", detail: gw.addr }
      : gw.reachable === false ? { st: "err", label: "לא עונה", detail: `${gw.addr} · ping לא נענה (ייתכן שמסונן)` }
      : unk(`${gw.addr} · אין ping בסוכן`)));
  // 5. DNS
  const dns = rep ? rep.dns : null;
  rows.push(!dns ? (bad(dns) || unk("הסוכן לא דיווח")) : bad(dns)
    || (dns.resolves === true ? { st: "ok", label: "עונה", detail: (dns.servers || []).join(", ") }
      : dns.resolves === false ? { st: "err", label: "לא עונה", detail: `${(dns.servers || []).join(", ")} · אין תשובה` }
      : unk("השרת ניתן בכתובת IP, אין מה לפתור")));
  // 6. TCP לשרת
  const tcp = rep ? rep.tcp : null;
  const ports = Array.isArray(tcp) ? tcp.map((t) => t && t.port).filter((x) => x != null) : [];
  const closed = Array.isArray(tcp) ? tcp.filter((t) => t && t.ok !== true).map((t) => t.port) : [];
  rows.push(!Array.isArray(tcp) || !tcp.length ? (bad(tcp) || unk(rep ? "כתובת השרת אינה ניתנת לבדיקה" : "הסוכן לא דיווח"))
    : closed.length ? { st: "err", label: "לא עונה", detail: `פורטים ${closed.join(", ")}` }
    : { st: "ok", label: "פתוח", detail: `פורטים ${ports.join(", ")}` });
  // 7. UDP: לא נבדק מעולם מהמכונה
  rows.push(unk("נבדק רק בזמן סבב"));
  return rows.map((r, i) => ({ name: NETSTATE_NAMES[i], ...r }));
}
/* השורה שאומרת איפה הקשר נשבר: השלב הראשון (לפי הסדר) שנמדד ונכשל; מה שלפניו ואחריו ותקין נאמר בשמו. לא נמצא שלב שבור — לא "הכול תקין"
   אלא מה שנבדק, ומה לא. */
function netStateVerdict(rows) {
  const broken = rows.find((r) => r.st === "err");
  const okNames = rows.filter((r) => r.st === "ok").map((r) => r.name);
  if (broken) return UI.note("err", `הקשר נשבר בשלב <b>${esc(broken.name)}</b>.${okNames.length ? ` תקינים: ${esc(okNames.join(", "))}.` : ""}`);
  const warn = rows.filter((r) => r.st === "warn");
  const notChecked = rows.filter((r) => r.st === "unk").map((r) => r.name);
  const tail = notChecked.length ? ` לא נבדקו: ${esc(notChecked.join(", "))}.` : "";
  if (warn.length) return UI.note("warn", `לא נמצא שלב שבור, אבל ${esc(warn.map((r) => r.name).join(", "))} דורש תשומת לב.${tail}`);
  return UI.note(okNames.length ? "ok" : "", okNames.length ? `כל מה שנבדק תקין.${tail}` : `אף שלב לא נבדק.${tail}`);
}
function machineNetStateHtml(m) {
  const p = m.probe;
  if (p == null) return UI.note("", "המכונה מעולם לא דיווחה בדיקת מכונה (סוכן ישן).");
  if (p.netprobe && p.netprobe.pending) return UI.note("", "הבדיקה הראשונה של הרשת עוד רצה. התוצאה תופיע בדיווח הבא.");
  const rows = netStateRows(p), cls = { ok: "ok", err: "err", warn: "warn", unk: "unk" };
  return netStateVerdict(rows) + UI.datagrid({ columns: ["בדיקה", "תוצאה", "פירוט"],
    rows: rows.map((r) => [esc(r.name), UI.pill(cls[r.st], r.label), `<bdi dir="auto">${esc(r.detail || "")}</bdi>`]) });
}

function machineVerdictsHtml(m) {
  return (Array.isArray(m.probe_verdicts) ? m.probe_verdicts : []).map((v) => UI.note(v.level === "err" ? "err" : "warn", esc(v.text_he || v.key || ""))).join("");
}
function machineHealthHtml(m) {
  const p = m.probe;
  if (p == null) return UI.note("", "המכונה מעולם לא דיווחה בדיקת מכונה (סוכן ישן).");
  const nvme = Array.isArray(p.disks) ? p.disks.filter((d) => d && d.nvme_smart !== null && d.nvme_smart !== undefined) : [];
  const rows = [
    ["חשמל", probeCell(p.power, (v) => v.on_battery ? UI.status("err", `על סוללה${v.supply ? ` (${v.supply})` : ""}`) : UI.status("ok", `חשמל${v.supply ? ` (${v.supply})` : ""}`))],
    ["שעון", probeCell(p.rtc, (v) => v.skew_seconds == null ? `<span class="muted">לא נבדק</span>`
      : Math.abs(v.skew_seconds) > 300 ? UI.status("warn", `סוטה ב-${probeSkewText(v.skew_seconds)} — סוללת BIOS חשודה`) : UI.status("ok", `סטייה ${probeSkewText(v.skew_seconds)}`))],
    ["מעבד", probeCell(p.cpu, (v) => `${esc(v.model || "—")}${v.cores != null ? ` · ${esc(v.cores)} ליבות` : ""}${v.microcode ? ` · מיקרוקוד <span class="mono">${esc(v.microcode)}</span>` : ""}`)],
    ["זיכרון", probeCell(p.memory, (v) => [
      v.total_bytes != null ? ltr(fmtBytes(v.total_bytes)) : `<span class="muted">סה"כ לא נבדק</span>`,
      probeCell(v.dimms, (d) => Array.isArray(d) ? `${d.length} DIMMs` : `<span class="muted">DIMMs לא נבדקו</span>`, "DIMMs לא נבדקו"),
      probeCell(v.ecc, (e) => e.ue_count > 0 ? UI.status("err", `ECC: ${e.ue_count} לא-מתוקנות`) : e.ce_count > 0 ? UI.status("warn", `ECC: ${e.ce_count} מתוקנות`) : UI.status("ok", "ECC תקין"), "ECC לא נבדק"),
    ].join(" · "))],
    ["טמפ' מקס'", probeCell(p.thermal, (v) => {
      const temps = (Array.isArray(v) ? v : []).map((z) => z && Number(z.temp_c)).filter((t) => Number.isFinite(t));
      if (!temps.length) return `<span class="muted">אין אזור תרמי</span>`;
      const max = Math.max(...temps);
      return UI.status(max >= 90 ? "err" : max >= 80 ? "warn" : "ok", `${max}°C`);
    })],
    ["רשת", probeCell(p.nic, (v) => {
      if (!Array.isArray(v) || !v.length) return `<span class="muted">אין כרטיס עם קישור</span>`;
      return v.map((n) => {
        const link = `<span class="mono">${esc(n.name || "?")}</span> ${n.speed_mbps != null ? `${esc(n.speed_mbps)}Mb/s` : "—"}${n.duplex ? ` ${esc(n.duplex)}` : ""}`;
        const cnt = probeCell(n.stats, (x) => (x.rx_crc_errors > 0 ? UI.status("warn", `CRC ${x.rx_crc_errors}`) : `CRC ${esc(x.rx_crc_errors ?? "—")}`) + ` · dropped ${esc(x.rx_dropped ?? "—")}`, "מונים לא נבדקו");
        const dup = probeCell(n.ip_conflict, (x) => x.duplicate ? UI.status("err", "כפילות IP") : `IP ללא כפילות`, "כפילות IP לא נבדקה");
        return `${link} · ${cnt} · ${dup}`;
      }).join("<br>");
    })],
    ["מתג ופורט", netprobeLldpHtml(p.netprobe)],
    ["כבל", netprobeCableHtml(p.netprobe)],
    ["NVMe", p.disks == null ? `<span class="muted">לא נבדק</span>` : !nvme.length ? `<span class="muted">לא נבדק (אין NVMe, או nvme לא ארוז)</span>`
      : nvme.map((d) => `<span class="mono">${esc(d.name || "?")}</span>: ` + probeCell(d.nvme_smart, (x) => {
        const bad = (x.critical_warning != null && x.critical_warning !== 0) || x.media_errors > 0;
        const text = `${x.percentage_used != null ? `${x.percentage_used}% בלאי` : "בלאי לא דווח"} · ${x.media_errors != null ? `${x.media_errors} שגיאות מדיה` : "שגיאות מדיה לא דווחו"}${x.critical_warning ? ` · critical_warning=${x.critical_warning}` : ""}`;
        return UI.status(bad ? "err" : x.percentage_used >= 90 ? "warn" : "ok", text);
      })).join("<br>")],
    ["קריסה קודמת", probeCell(p.pstore, (v) => v.crashed
      ? UI.status("warn", "קרס לפני האתחול הזה") + (Array.isArray(v.files) && v.files.length ? ` <span class="mono">${esc(v.files.join(", "))}</span>` : "") + (v.excerpt ? ` <details class="inline"><summary>קטע</summary><pre class="ata-log">${esc(v.excerpt)}</pre></details>` : "")
      : `<span class="muted">לא</span>`)],
    ["מפתח OEM", probeCell(p.oem_key, (v) => `<span class="mono" dir="ltr">${esc(v)}</span>`)],
    ["PCI בלי דרייבר", probeCell(p.pci_without_driver, (v) => !Array.isArray(v) || !v.length ? `<span class="muted">אין</span>`
      : `${UI.status("warn", `${v.length} ${v.length === 1 ? "התקן" : "התקנים"}`)} <span class="mono" title="${esc(v.join(" "))}">${esc(v.slice(0, 3).join(" · "))}${v.length > 3 ? " …" : ""}</span>${isAdmin() ? ` · ${UI.link("לדף הדרייברים", "selectPageById('drivers')")}` : ""}`)],
    ["הצפנה", probeCell(p.encryption, (v) => !Array.isArray(v) || !v.length ? `<span class="muted">אין</span>`
      : v.map((e) => `${esc(e.type === "crypto_LUKS" ? "LUKS" : e.type || "?")} <span class="mono">${esc(e.node || "")}</span>`).join(" · "))],
  ];
  return UI.kv(rows);
}
/* #977 §7: firmware/secure_boot as the agent measured them (#500). null = not reported, never "off". */
/* ‏#1300 (הכרעת נדב 12/10): מגירת מחשב כמו console-full.html W.machDrawer — תגיות בראש, שלוש
   לשוניות (סקירה · דיסקים · היסטוריה), כפתור ראשי ושורת כפתורים אחת — אבל עם כל הפרטים שהיו:
   הסקירה מקובצת ל"מצב עכשיו", "זיהוי ורשת", "מערכת וחומרה" ו"בריאות המכונה" במקום רשימה אחת
   ארוכה. פעולות לפי ההקשר: WoL ואתחול מרחוק ליד המצב, "העבר"/"עריכה" ליד הקבוצה וה-MAC. */
/* ‏#1300 (הכרעת נדב 12/10): "פתח במוניטור" במגירה פותח את המציג עצמו — אותו monitor.html שדף המוניטור
   פותח ("פתח בחלון נפרד", ‏monitorMachine) — ולא מנווט לדף. כשאין למה להתחבר — כפתור מנוטרל עם הסיבה,
   באותם מצבים שכרטיס הצפייה בדף המוניטור אומר: מתג כבוי / המחשב לא מחובר / לא נקרא (עיקרון 5). */
let MON_SETTINGS = null;   // ‏GET /monitor/settings למגירה, כשדף המוניטור עוד לא נטען; ‏null = לא נקרא
function machineMonitorBlock(m) {
  const st = MONITOR && MONITOR.settings ? MONITOR.settings : MON_SETTINGS;
  if (!st) return "מצב המוניטור לא נקרא עדיין";
  if (st.enabled !== true) return "המוניטור כבוי — מדליקים אותו בדף המוניטור";
  if (MONITOR_ROWS === null) return "מצב החיבור לא נקרא";
  const row = monitorRow(m.mac);
  if (!row || !row.online) return "המחשב לא מחובר — אין למה להתחבר";
  return "";
}
function machineDrawerHtml(m) {
  const macEnc = encodeId(m.mac), role = machineRole(m), g = machineGroup(m), net = netFor(m.mac), st = machineState(m), admin = isAdmin();
  const station = ["build", "cloner"].includes(role);
  const disks = Array.isArray(m.disks) ? m.disks.length : null;
  const redN = machineDiskFailures(m).length;
  const chipCls = { ok: "", warn: "w", err: "d" };
  const chips = `<span class="n-meta"><span class="n-chip ${chipCls[st.cls] ?? "n"}">${esc(st.text)}</span>`
    + (disks != null ? `<span class="n-chip n">${esc(disks === 1 ? "דיסק אחד" : `${disks} דיסקים`)}</span>` : "")
    + (redN ? `<span class="n-chip w">${esc(redN === 1 ? "דיסק נכשל בשיכפול הקודם" : `${redN} נכשלו בשיכפול הקודם`)}</span>` : "") + `</span>`;   // #1580: orange
  const sub = [esc(ROLE_HE[role] || role), net && net.ip ? `<span class="mono">${esc(net.ip)}</span>` : "", `<span class="mono">${esc(m.mac)}</span>`].filter(Boolean).join(" · ");
  const red = machineDiskFailures(m, true).map((f) => {
    const n = failureSlot(m, f), log = f.ata_log || [];
    const cable = f.cause === "cable";
    const line = cable ? `<b>${esc(failureLabel(m, f))} · חיבור לא תקין</b> — ${esc(fmtWhen(f.at))}, סיבה: ${esc(failureCauseText(f))}${f.error ? ` (${esc(f.error)})` : ""}.`
      : `<b>${n != null ? esc(slotLabel(m, n, null)) : "דיסק ?"} אדום</b> — <span class="mono">${esc(f.serial || "—")}</span> נכשל בכתיבה ${esc(fmtWhen(f.at))}, סיבה: ${esc(failureCauseText(f))}${f.error ? ` (${esc(f.error)})` : ""}. התחנה תסמן אותו באדום לפני כל סבב.`;
    return UI.note(cable ? "warn" : "err", `${line}${admin ? ` ${UI.link(cable ? "נקה" : "נקה אחרי החלפה", `clearDiskFailure(${Number(f.id)})`)}` : ""}${log.length ? ` <details class="inline"><summary>${log.length} שורות קרנל</summary><pre class="ata-log">${esc(log.join("\n"))}</pre></details>` : ""}`);
  }).join("");
  // #2232 (מוקאף 01/12): בדיקת זיכרון באתחול הבא. הכפתור פותח חלון אישור רגיל (כחול: הבדיקה אינה פוגעת בנתונים); אחרי התזמון הכרטיס כתום, עם "בטל".
  const memtestOn = m.memtest_pending === true;
  const memtestBtn = memtestOn ? "" : `<button class="btn sm" onclick="memtestSheet('${macEnc}')">בדיקת זיכרון באתחול הבא…</button>`;   // scheduled: the orange note below carries the cancel; the button is not greyed out (README §8)
  const memtestNote = admin && station && memtestOn
    ? UI.note("warn", `<b>באתחול הבא · פעם אחת</b><br><b>בדיקת זיכרון (memtest)</b><br>המחשב יעלה לבדיקת הזיכרון פעם אחת. הבדיקה רצה עד שמאתחלים אותו, ואחריו הוא חוזר לסדר האתחול הרגיל. אורכת בערך 20 דקות לכל ${ltr("8GB")}.<br><button class="btn sm" onclick="cancelMemtest('${macEnc}')">בטל את הבדיקה</button>`)
    : "";
  // פעולות על המכונה עצמה — ליד המצב שלה. לתחנת כיתה: הסבר, לא כפתור מנוטרל.
  const power = (m.held ? UI.note("warn", `<b>${esc(HELD_HE)}</b> — ${esc(heldLine(m, m.held))} ${heldButton(m)}`) : "")   // #2031
    + (station
    ? (admin ? `<div class="grp-acts"><button class="btn sm" onclick="wakeMachine('${macEnc}')">WoL</button><button class="btn sm" onclick="rebootMachine('${macEnc}')">אתחל מרחוק</button>${memtestBtn}</div><div class="cap">בדיקת זיכרון: המחשב יעלה פעם אחת לבדיקה, ואחריה יחזור לסדר האתחול הרגיל.</div>` : "")
    : `<div class="cap" title="v2">WoL ואתחול מרחוק — לתחנות כיתה ב-v2</div>`);
  const now = UI.kv([
    ["מה המכונה עושה", UI.status(st.cls, st.text)],
    ["שלב אתחול אחרון", net && net.boot ? bootCell(net.boot) : `<span class="muted">${NET ? "לא נרשם פירור" : "לא נקרא"}</span>`],
    ["נראה לאחרונה", esc(NET ? seenAgo(net && net.last_seen) : "לא נקרא")],
  ]);
  const ident = UI.kv([
    ["קבוצה", (g ? esc(g.label) : `<span class="muted">ללא קבוצה</span>`) + (admin ? ` ${UI.link("העבר", `moveMachineSheet('${macEnc}')`)}` : "")],
    ["MAC", `<span class="mono">${esc(m.mac)}</span>` + (admin ? ` ${UI.link("ערוך", `editMachineMac('${macEnc}')`)}` : "")],
    ["IP אחרון", net && net.ip ? `<span class="mono">${esc(net.ip)}</span>` : `<span class="muted">—</span>`],
    ["כרטיס רשת", esc(nicSpeedText(m.nic_speed)) + (admin ? ` ${UI.link("שנה", `editNicSpeed('${macEnc}')`)}` : "")],
    ["קישור נמדד", nicLinkStatus(m)],
    ["אפיק הכרטיס", nicBusStatus(m)],
  ].concat(m.note ? [["הערה", esc(m.note)]] : []));
  const inv = m.inventory, dmi = (inv && inv.dmi) || {};
  let drivers = `<span class="muted">דף הדרייברים לא נטען</span>`;
  if (typeof DRIVERS !== "undefined" && Array.isArray(DRIVERS)) {
    const pk = DRIVERS.filter((p) => (p.matches || []).includes(m.mac));
    drivers = pk.length ? `${pk.length} ${pk.length === 1 ? "חבילה" : "חבילות"} — ${esc(pk.map((p) => p.name).join(", "))}` : `<span class="muted">אין חבילה מתאימה</span>`;
  }
  const sys = [
    ["סוכן", m.agent_version == null ? `<span class="muted">לא דווח</span>` : m.agent_version === "unknown" ? `<span class="muted">לא ידוע — סוכן ישן</span>` : `<span class="mono">${esc(m.agent_version)}</span>`],
  ];
  const hw = UI.kv(inv == null ? sys.concat([["חומרה", `<span class="muted">המכונה מעולם לא דיווחה על חומרה (סוכן ישן).</span>`]]) : sys.concat([
    ["דגם", esc([dmiReal(dmi.sys_vendor), dmiReal(dmi.product_name)].filter(Boolean).join(" ") || "—") + (dmiReal(dmi.product_version) ? ` · ${esc(dmi.product_version)}` : "")],
    ["לוח", esc(dmiReal(dmi.board_name) || "—")],
    ["TPM", inv.tpm == null ? "לא נבדק" : inv.tpm.present ? `יש${inv.tpm.version ? " · " + esc(inv.tpm.version) : ""}` : "אין"],
    ["PCI רשת/אחסון", (inv.pci || []).map((p) => `<span class="mono">${esc(p)}</span>`).join(" · ") || "—"],
    ["דרייברים מתאימים", drivers],
  ]));
  const grp = (title, body) => `<div class="mgrp"><div class="grp">${title}</div>${body}</div>`;
  const fw = FIRMWARE[m.mac];   // ‏#2080
  const h = MCH.history[m.mac];
  /* #3185: היסטוריית המחשב = אירועי היומן + החלטות המוח עליו (עם התוצאה), החדש ראשון. הידע המסוכם נשאר ב"סקירה". */
  const memEvents = typeof memMachine === "function" && memMachine(m.mac) ? memDecisionEvents(memMachine(m.mac).decisions) : [];
  const journalEvents = Array.isArray(h) ? h.slice(0, 20).map((r) => ({ at: r.ts, t: isToday(r.ts) ? fmtClock(r.ts) : fmtDate(r.ts), cls: journalCls(r), text: esc(r.label || r.event || "") + (r.text ? " — " + esc(r.text) : ""), who: r.user || "" })) : [];
  const events = typeof memHistoryEvents === "function" ? memHistoryEvents(journalEvents, memMachine(m.mac)) : journalEvents;
  const history = events.length
    ? UI.timeline(events) + (memEvents.length ? `<div class="cap">אירועים בלבד, 20 אחרונים. הידע המסוכם נמצא ב"סקירה", בקבוצה "נתונים שנאספו". ${UI.link("כל האירועים ביומן", "closeDrawer();selectPageById('logs')")}</div>` : "")
    : h && h.error ? UI.note("warn", "היומן לא נקרא: " + esc(h.error))
    : `<div class="muted">${Array.isArray(h) ? "אין אירועים ביומן למחשב הזה (20 האחרונים)." : "טוען את היומן…"}</div>`;
  // פס הפעולות (drawerEnhance): "הסרה מהרישום…" אדום ומופרד · "שינוי שם" · "פתח במוניטור" ראשי (בנייה/שיכפול) —
  // פותח את המציג של המכונה (monitorMachine), או מנוטרל עם הסיבה.
  const block = admin && station ? machineMonitorBlock(m) : "";
  const monBtn = !(admin && station) ? "" : block
    ? `<button class="btn primary" disabled title="${esc(block)}">פתח במוניטור</button>`
    : `<button class="btn primary" onclick="monitorMachine('${macEnc}')">פתח במוניטור</button>`;
  const actions = `<div class="acts">${admin ? `<button class="btn" onclick="renameMachine('${macEnc}')">שנה שם</button>` : ""}${monBtn}</div>`;
  const foot = admin ? `<div style="border-top:1px solid var(--hair);padding-top:12px;display:flex;gap:8px"><button class="btn sm danger" onclick="removeMachine('${macEnc}')">הסר מהרישום…</button></div>` : "";
  const offer = typeof learningOfferHtml === "function" ? learningOfferHtml(m) : "";   // #2028
  return `<div class="page drw"><div class="obj-sub">${sub}${chips}</div>${actions}${offer}${red}${machineCaptureWarningHtml(m.mac)}${machineRestoreWarningHtml(m.mac)}${bootCardHtml(m)}`
    + memtestNote
    + `<div><div class="sec">מצב עכשיו</div>${now}${power}${block ? `<div class="cap mon-why">מוניטור: ${esc(block)}</div>` : ""}</div>`
    + grp("זיהוי ורשת", ident)
    + (station ? grp(`מצב רשת${m.probe_seen_at ? ` <small>(נדגם ${esc(ago(m.probe_seen_at))})</small>` : ""}`, machineNetStateHtml(m)) : "")   // ‏#2234
    + (bootEntriesVisible(BOOT_ENTRIES[m.mac]) ? grp(bootEntriesTitle(BOOT_ENTRIES[m.mac]), bootEntriesSectionHtml(m, BOOT_ENTRIES[m.mac])) : "")   // ‏#2231: מוקאפ 17, מעל "קושחה וחיבורים"
    + (station || (fw && fw.current) ? grp(firmwareTitle(fw), firmwareSectionHtml(m, fw, guiDownRow(h))) : "")   // ‏#2080: מעל "חומרה", במקום שורת "קושחה"
    + grp(`מערכת וחומרה${m.inventory_seen_at ? ` <small>(${esc(ago(m.inventory_seen_at))})</small>` : ""}`, hw)
    + grp(`בריאות המכונה${m.probe_seen_at ? ` <small>(נדגם ${esc(ago(m.probe_seen_at))})</small>` : ""}`, machineVerdictsHtml(m) + machineHealthHtml(m))
    + grp(typeof memMachineTitle === "function" ? memMachineTitle(memMachine(m.mac)) : "נתונים שנאספו", machineDataHtml(m))   // #1882-#1889; #3185: סיכום, והגולמי מקופל
    + `<div><div class="sec" data-cnt="${station ? drawerSlots(m).length : disks ?? ""}">דיסקים</div>${station ? diskMapHtml(m, admin) : diskBoxesHtml(m)}</div>`
    + (Array.isArray(m.disks) && m.disks.length ? `<div><div class="sec">SMART</div>${m.disks.map((d, i) => `<div class="mgrp"><div class="grp">${esc(slotLabel(m, d.port != null ? Number(d.port) : i + 1, d))}</div>${smartAttrsHtml(m.mac, d)}</div>`).join("")}</div>` : "")   // #1859
    + `<div><div class="sec" data-cnt="${events.length ? Math.min(events.length, 40) : ""}">היסטוריה</div>${history}</div>${foot}</div>`;
}
/* ‏#2080 (מוקאפ 06, נדב 24/10): תמונת הקושחה של המכונה -- "קושחה וחיבורים". מה השתנה מאז ההדלקה הקודמת מוצג
   כתום "היה → עכשיו"; שינוי הוא אזהרה, לא חסימה. שדה שלא דווח = "לא דווח", לא שינוי (עיקרון 5). */
const FIRMWARE = {};
function loadFirmware(mac, rerender) {
  if (!isAdmin() || FIRMWARE[mac]) return;
  FIRMWARE[mac] = { loading: true };
  api("/machines/" + encodeId(mac) + "/firmware").then((v) => { FIRMWARE[mac] = v; }, (e) => { FIRMWARE[mac] = { error: e.message }; }).then(rerender);
}
function firmwareTitle(fw) {
  if (!fw || !fw.current) return "קושחה וחיבורים";
  const when = [fw.current.at ? `עכשיו: ${fmtWhenShort(fw.current.at)}` : "", fw.ref_at ? `${fw.ref_kind === "baseline" ? "נשמר" : "קודם"}: ${fmtWhenShort(fw.ref_at)}` : ""].filter(Boolean).join(" · ");
  return `קושחה וחיבורים${when ? ` <small>${esc(when)}</small>` : ""}`;
}
function fwValueHe(field, v) {
  if (field === "sata_mode") return { ahci: "AHCI", ide: "IDE", raid: "RAID" }[v] || String(v);
  if (field === "boot") return { uefi: "UEFI", bios: "BIOS" }[v] || String(v);
  if (field === "secure_boot") return v ? "דלוק" : "כבוי";
  return String(v);
}
/* ‏#1289 (מוקאפ 11, 01/12): שורת "הגואי" בכרטיס המכונה, מאירוע היומן `gui_failed` האחרון של המכונה (הסוכן דיווח שהגואי לא עלה).
   "מה עלה במקומו" נלקח מנוסח האירוע בלבד (נקרא מהדיסק המקומי / הכתיבה נמשכת); נוסח שאינו מוכר = בלי החלק הזה, לא ניחוש.
   אין אירוע = אין שורה: היעדר דיווח אינו "הגואי עלה" (עיקרון 5). */
function guiDownRow(h) {
  const r = Array.isArray(h) ? h.find((x) => x && x.event === "gui_failed") : null;
  if (!r) return null;
  const t = String(r.text || "");
  const then = t.includes("הכתיבה נמשכת בלי מסך") ? "הכתיבה נמשכת בלי מסך" : t.includes("האתחול הבא כוון לדיסק המקומי") ? "המחשב עלה מהדיסק המקומי" : "";
  return ["הגואי", `<span class="gui-down"><span class="gdot" aria-hidden="true">●</span> <b>לא עלה</b> · ${esc(fmtWhenShort(r.ts))}${then ? ` · ${esc(then)}` : ""}</span>`
    + `<div class="cap">הגואי נסגר ארבע פעמים ברצף ולא הופעל מחדש. אין תפריט טקסט על מסך המחשב.</div>`];
}
function firmwareSectionHtml(m, fw, guiRow) {
  if (!fw || fw.loading) return `<div class="muted">טוען…</div>`;
  if (fw.error) return UI.note("warn", `תמונת הקושחה לא נקראה: ${esc(fw.error)}`);
  const cur = fw.current;
  if (!cur) return `<div class="muted">המכונה עוד לא דיווחה על הקושחה (סוכן ישן, או שעוד לא התחברה).</div>${guiRow ? UI.kv([guiRow]) : ""}`;
  const changes = fw.changes || [];
  const chg = (field) => changes.find((c) => c.kind === "field" && c.field === field);
  const val = (field, text) => {
    const c = chg(field);
    return c ? `<span class="fw-chg">${esc(fwValueHe(field, c.now))} <span class="muted">(היה ${esc(fwValueHe(field, c.was))})</span></span>` : text;
  };
  const notRep = `<span class="muted">לא דווח</span>`;
  const boot = cur.boot == null ? notRep : `${val("boot", esc(fwValueHe("boot", cur.boot)))}${cur.secure_boot == null ? "" : ` · Secure Boot ${val("secure_boot", cur.secure_boot ? "דלוק" : "כבוי")}`}`;
  const kv = UI.kv([
    ["דגם", cur.model ? esc(cur.model) : notRep],
    ["BIOS", cur.bios_version ? val("bios_version", esc(cur.bios_version)) : notRep],
    ["אתחול", boot],
    ["בקר הדיסקים", cur.sata_mode == null ? notRep : val("sata_mode", esc(fwValueHe("sata_mode", cur.sata_mode)))],
  ].concat(guiRow ? [guiRow] : []));   // #1289
  const alert = changes.length ? `<div class="alert warn fw-alert"><b>הקושחה השתנתה מאז ${fw.ref_kind === "baseline" ? "התמונה שנשמרה" : "ההדלקה הקודמת"}</b><ul>${changes.map((c) => `<li>${esc(c.text)}</li>`).join("")}</ul></div>` : "";
  const rows = (fw.slots || []).map((r) => {
    const d = r.disk, was = r.was;
    const disk = d ? `${esc(d.model || "דיסק")}${d.size_bytes ? ` · <bdi dir="ltr">${esc(fmtBytes(d.size_bytes))}</bdi>` : ""}<span class="sub mono" dir="ltr">${esc(d.serial || "—")}${r.note ? ` · ${esc(r.note)}` : ""}</span>`
      : `<b>ריק</b><span class="sub">${was ? `היה: ${esc(was.model || "דיסק")} · ${esc(was.serial || "")}` : ""}</span>`;
    return { attrs: r.changed ? 'class="fw-row-chg"' : "", cells: [esc(r.connection), disk, d && d.link_gbps ? `<bdi dir="ltr">${esc(d.link_gbps)} Gb/s</bdi>` : "—"] };
  });
  const table = rows.length ? UI.datagrid({ columns: ["חיבור", "דיסק", "קישור"], rows }) : `<div class="muted">אין רשימת חיבורים בדיווח האחרון של המכונה.</div>`;
  const macEnc = encodeId(m.mac);
  const acts = isAdmin() ? `<div class="fw-acts">${changes.length ? `<button class="btn primary" onclick="firmwareAccept('${macEnc}')">זו ההגדרה הנכונה — שמור</button>` : ""}${cur.model ? `<button class="btn" onclick="firmwareCompare('${macEnc}')">השווה לדגם${fw.peers && fw.peers.length ? ` (${fw.peers.length + 1} מכונות)` : ""}</button>` : ""}</div>` : "";
  const gap = fw.gap_below_populated && changes.length ? `<p class="cap">חיבור SATA ריק בזמן שחיבור גבוה ממנו מאוכלס: ה-BIOS של HP עלול לעצור על זה ב-F1 (שגיאה 1796). ראו Issue 1858.</p>` : "";
  return alert + kv + table + acts + gap;
}
function firmwareAccept(macEnc) {
  const mac = decodeURIComponent(macEnc);
  confirmSheet("לשמור את התמונה הנוכחית כהגדרה הנכונה?", "מכאן משווים אליה: שינוי נוסף בקושחה יוצג כאזהרה חדשה.", "שמור", async () => {
    await post("/machines/" + macEnc + "/firmware/accept");
    delete FIRMWARE[mac];
    toast("נשמר — נרשם ביומן");
    await loadMachines();
  }, null, false);
}
function firmwareCompare(macEnc) {
  const mac = decodeURIComponent(macEnc), fw = FIRMWARE[mac];
  if (!fw || !fw.current) return;
  const m = (MACHINES || []).find((x) => x.mac === mac);
  const row = (name, c, differs) => `<tr><td>${esc(name)}</td>${["boot", "sata_mode", "bios_version"].map((f) => `<td${differs.includes(f) ? ' class="fw-chg"' : ""}>${c[f] == null ? '<span class="muted">לא דווח</span>' : esc(fwValueHe(f, c[f]))}</td>`).join("")}</tr>`;
  const table = `<table class="dg"><thead><tr><th>מכונה</th><th>אתחול</th><th>בקר</th><th>BIOS</th></tr></thead><tbody>${row(m ? machineName(m) : mac, fw.current, [])}${(fw.peers || []).map((p) => row(p.name, p, p.differs)).join("")}</tbody></table>`;
  sheet({ title: `השוואה לדגם ${fw.current.model}`, sub: fw.peers && fw.peers.length ? "מה שונה בין המכונה הזו לשאר מכונות הדגם מסומן בכתום." : "אין עוד מכונה מהדגם הזה שדיווחה על קושחה.",
    fields: [], note: table, submitLabel: "סגור", onSubmit: async () => {} });
}
/* ‏#1882–#1889: מה שהשרת אסף על המכונה (‏GET /machines/{mac}/data). מפתח חסר/null = "לא נקרא", לא "אין". */
const MACHINE_DATA = {};
function loadMachineData(mac, rerender) {
  if (MACHINE_DATA[mac]) return;
  MACHINE_DATA[mac] = { loading: true };
  api("/machines/" + encodeId(mac) + "/data").then((v) => { MACHINE_DATA[mac] = v; }, (e) => { MACHINE_DATA[mac] = { error: e.message }; }).then(rerender);
}
const AGENT_LOG_REASON_HE = { failed: "כשל", round_end: "סוף סבב" };
/* ‏#1882: הלוג של המכונה מסוף כל סבב — מתי, למה, והכשלים המוכרים שזוהו בו (מידע בלבד). */
function agentLogsHtml(logs) {
  if (!Array.isArray(logs)) return `<span class="muted">לא נקרא</span>`;
  if (!logs.length) return `<span class="muted">לא התקבל לוג מהמכונה</span>`;
  return logs.slice(0, 5).map((l) => `<span class="mono">${esc(fmtWhen(l.at))}</span> · ${esc(AGENT_LOG_REASON_HE[l.reason] || l.reason)} · ${esc(String(l.lines))} שורות${l.truncated ? " (הזנב)" : ""} ${UI.link("הצג", `showAgentLog(${Number(l.id)})`)}`
    + (Array.isArray(l.signatures) ? l.signatures.map((g) => `<br>${UI.status("warn", esc(g.he))}`).join("") : "")).join("<br>");
}
function machineDataHtml(m) {
  const d = MACHINE_DATA[m.mac];
  if (!d || d.loading) return `<div class="muted">טוען…</div>`;
  if (d.error) return UI.note("warn", "הנתונים לא נקראו: " + esc(d.error));
  /* #3185: מה שמגובה בזיכרון המוח (כרטיס הרשת, זריקות בגלים) מוצג כסיכום, וחמש השורות הגולמיות מתקפלות מאחוריו.
     לא נקרא / עוד נטען = הגולמי כמו קודם, ובשגיאה שורה שאומרת זאת. */
  const mem = typeof memMachine === "function" ? memMachine(m.mac) : null, memErr = typeof memMachineError === "function" ? memMachineError(m.mac) : "";
  const rows = [["לוג המכונה", agentLogsHtml(d.agent_logs)], ["מעבד בגל", cpuWavesHtml(d.cpu)], ["DHCP/PXE מאז ההערה", pxeHtml(d.pxe)],
    ["היסטוריית IP", ipHistoryHtml(d.ip_history)], ["כרטיס רשת לאורך זמן", mem ? memNicCell(mem, nicHistoryHtml(d.nic_history)) : nicHistoryHtml(d.nic_history)],
    ["זמני עלייה (initramfs)", bootMarksHtml(d.boot_marks)], ["זריקות בגלים", mem ? memDropsCell(mem, waveDropsHtml(d.wave_drops)) : waveDropsHtml(d.wave_drops)]];
  if (mem) rows.push(...memMachineRows(mem));
  else if (memErr) rows.push(["זיכרון המוח", `<span class="muted">לא נקרא: ${esc(memErr)}</span>`]);
  return UI.kv(rows);
}
/* ‏#1885: מעבד, throttle וטמפ' בגלים האחרונים. ‏null בשדה = לא נמדד ("—"), לא 0. */
function cpuWavesHtml(rows) {
  if (!Array.isArray(rows)) return `<span class="muted">לא נקרא</span>`;
  if (!rows.length) return `<span class="muted">לא דווח באף גל</span>`;
  const n = (v, u = "") => v == null ? "—" : `${v}${u}`;
  return rows.slice(0, 3).map((c) => `<span class="mono">${esc(fmtWhen(c.at))}</span> · עומס ${esc(n(c.busy_pct, "%"))} · iowait ${esc(n(c.iowait_pct, "%"))} · מקס' ${esc(n(c.temp_max_c, "°C"))} · `
    + (c.throttled ? UI.status("warn", `throttle +${c.throttle_delta} — בדקו אוורור`) : c.throttle_delta == null ? `<span class="muted">throttle לא נקרא</span>` : "בלי throttle")).join("<br>");
}
/* ‏#1887: מה ש-dnsmasq ראה מאז ההערה האחרונה — "לא שלח DHCP" / "קיבל DHCP ולא טען" / "טען ולא הגיע". */
const PXE_KIND_HE = { discover: "DISCOVER", offer: "OFFER", request: "REQUEST", ack: "ACK", tftp: "TFTP", tftp_error: "שגיאת TFTP" };
function pxeHtml(p) {
  if (!p) return `<span class="muted">לא נקרא</span>`;
  const head = p.state === "hello" ? UI.status("ok", p.he) : p.state === "unchecked" ? `<span class="muted">${esc(p.he)}</span>` : UI.status("warn", p.he);
  const ev = (p.events || []).slice(-6).map((e) => `<span class="mono">${esc(fmtClock(e.at))}</span> ${esc(PXE_KIND_HE[e.kind] || e.kind)}${e.detail ? " " + esc(e.detail) : ""}`).join(" · ");
  return head + (ev ? `<br><span class="cap">${ev}</span>` : "");
}
/* ‏#1888: היסטוריית רשת — IP שהשתנה בכתום; מונה שלא נקרא "—", לא 0. */
function ipHistoryHtml(rows) {
  if (!Array.isArray(rows)) return `<span class="muted">לא נקרא</span>`;
  if (!rows.length) return `<span class="muted">לא נרשם</span>`;
  return rows.slice(0, 5).map((r) => `<span class="mono">${esc(fmtWhen(r.at))}</span> ` + (r.previous ? UI.status("warn", `${r.previous} ← ${r.ip}`) : `<span class="mono">${esc(r.ip)}</span>`)).join("<br>");
}
function nicHistoryHtml(rows) {
  if (!Array.isArray(rows)) return `<span class="muted">לא נקרא</span>`;
  if (!rows.length) return `<span class="muted">לא נדגם</span>`;
  const n = (v) => v == null ? "—" : String(v);
  return rows.slice(0, 5).map((r) => `<span class="mono">${esc(fmtWhen(r.at))}</span> <span class="mono">${esc(r.iface)}</span> ${esc(n(r.speed_mbps))}Mb/s · CRC ${esc(n(r.rx_crc_errors))} · dropped ${esc(n(r.rx_dropped))}`).join("<br>");
}
/* ‏#2830: `up=` של ה-initramfs — שניות מהעלאת הקרנל; "רשת" = ה-DHCP ענה. מפתח חסר = הנקודה לא הושגה ("—"), לא 0. */
const BOOT_MARK_HE = { init: "init", modules: "מודולים", nic: "כרטיס", link: "קישור", dhcp: "DHCP", gui: "גואי" };
function bootMarksHtml(rows) {
  if (!Array.isArray(rows)) return `<span class="muted">לא נקרא</span>`;
  if (!rows.length) return `<span class="muted">לא נשמר אתחול</span>`;
  const sec = (v) => `<bdi dir="ltr">${esc(Number(v).toFixed(1))}</bdi>ש'`;
  return rows.slice(0, 5).map((r) => {
    const parts = Object.keys(BOOT_MARK_HE).filter((k) => r.marks && r.marks[k] != null)
      .map((k) => `${esc(BOOT_MARK_HE[k])} ${sec(r.marks[k])}${r.took && r.took[k] != null && k !== "init" ? ` (+${esc(Number(r.took[k]).toFixed(1))})` : ""}`);
    return `<span class="mono">${esc(fmtWhen(r.at))}</span> · ${r.net_s == null ? `<span class="muted">רשת לא נמדדה</span>` : `רשת עלתה אחרי ${sec(r.net_s)}`}<br><span class="sub">${parts.join(" · ")}</span>`;
  }).join("<br>");
}
function waveDropsHtml(rows) {
  if (!Array.isArray(rows)) return `<span class="muted">לא נקרא</span>`;
  if (!rows.length) return `<span class="muted">לא היה בגל</span>`;
  /* ‏#3168: ערך שלא נמדד הוא "לא נמדד", לא 0 (עיקרון 5). בגל חתיכות: נטישות המקלט, תור הקלט של המעבד והכרטיס, ליד מונה הקרנל */
  const n = (v) => v == null ? "לא נמדד" : String(v);
  return rows.slice(0, 5).map((r) => `<span class="mono">${esc(fmtWhen(r.at))}</span> rcvbuf ${esc(n(r.rcvbuf))} · inerrors ${esc(n(r.inerrors))}`
    + ` · חתיכות נטושות ${esc(n(r.abandoned))} · תור המעבד ${esc(n(r.softnet))} · הכרטיס ${esc(n(r.nic))}`).join("<br>");
}
async function showAgentLog(id) {
  try {
    const v = await api("/agent-logs/" + Number(id));
    openModalContent(`לוג המכונה · ${fmtWhen(v.at)}`, v.text == null ? UI.note("warn", "הרשומה פגומה ולא נקראה") : `<pre class="ata-log" dir="ltr">${esc(v.text)}</pre>`, "סגור");
  } catch (e) { toast(e.message); }
}
function openMachineDetail(mac, tab = "") {
  if (!isAdmin()) return;
  try { mac = decodeURIComponent(mac); } catch (e) {}
  const m = findMachine(mac);
  if (!m) { toast("מחשב לא נמצא"); return; }
  openDrawer(machineName(m) || m.mac, machineDrawerHtml(m));
  if (!BOOT_PREVIEW || Date.now() - BOOT_PREVIEW_AT > BOOT_PREVIEW_EVERY_MS) loadBootPreview();   // ‏#2550: הכרטיס טרי בפתיחה, גם מדף שאינו "מחשבים"
  if (tab === "disks") {   // ‏#1485: "חריצים" — ישר ללשונית "דיסקים"
    // @ts-ignore -- #4187: NodeList iteration; lib has no dom.iterable
    const t = [...document.querySelectorAll("#drawerTabs .n-tab")].findIndex((b) => /^דיסקים/.test(b.textContent || ""));
    if (t >= 0) selectDrawerTab(t);
  }
  const gen = drawerGeneration;
  // ‏#1300: מצב מתג המוניטור — לכפתור "פתח במוניטור" (דף המוניטור, אם נטען, כבר נשא אותו)
  if (!(MONITOR && MONITOR.settings) && !MON_SETTINGS && ["build", "cloner"].includes(machineRole(m)))
    api("/monitor/settings").then((v) => { MON_SETTINGS = v; if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); }, () => {});
  if (["build", "cloner"].includes(machineRole(m)) || Array.isArray(m.disks)) loadSmartAttrs(m.mac, () => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });   // #1859
  delete MACHINE_DATA[m.mac];   // #1882-#1889: נטען מחדש בכל פתיחה — הנתונים מתעדכנים בכל סבב
  if (typeof memLoad === "function") memLoad(memMachinePath(m.mac), () => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });   // #3185: הזיכרון ארוך-הטווח
  loadMachineData(m.mac, () => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });
  loadFirmware(m.mac, () => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });   // ‏#2080
  delete BOOT_ENTRIES[m.mac]; loadBootEntries(m.mac, () => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });   // ‏#2231: נקרא מחדש בכל פתיחה
  if (MCH.history[m.mac]) return;
  api("/journal?machine=" + encodeURIComponent(m.mac) + "&limit=20")   // #2944: לפי MAC — היעד המבני, לא תת-מחרוזת של שם
    .then((rows) => { MCH.history[m.mac] = rows; })
    .catch((e) => { MCH.history[m.mac] = { error: e.message }; })
    .then(() => { if (gen === drawerGeneration) setDrawerBody(machineDrawerHtml(m)); });
}
function groupOptions(selected) {
  return machineGroupsInOrder().map((g) => ({ value: g.id, label: g.label, selected: g.id === selected }));
}
/* ‏#1997 (נדב, 22/10): שם מחשב או שרת הוא ה-hostname. הכלל נאכף בשרת (hostname_rule); כאן ההסבר בלבד. */
const MACHINE_NAME_RULE = "שם מחשב — באנגלית, עד 15 תווים: אותיות, ספרות ומקף, לא בהתחלה ולא בסוף";
/* ‏#3123 (נדב 14/11): במשכפל ובבנייה המפעיל נותן מספר בלבד, והשרת משלים את השם לפי התפקיד. */
const MACHINE_NUMBER_PREFIX = { cloner: "משכפל", build: "בנייה" };
function machineNumberHelp(role) { return `מספר שלם 1–99 · השם ייקבע לבד: ${MACHINE_NUMBER_PREFIX[role]}-N · מספר שכבר תפוס יידחה`; }
function renameMachine(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const role = machineRole(m), classroom = role === "classroom", numbered = role === "build" || role === "cloner";
  /* ‏#3123: במשכפל ובבנייה המפעיל נותן מספר והשרת קובע את השם; שם ישן (לפני #3123) נשאר כמו שהוא ואפשר להחליפו במספר. */
  sheet({ title: "שינוי שם", sub: m.mac, fields: [{ id: "name", label: classroom ? "סיומת (01–99 או INS)" : numbered ? "מספר" : "שם מחשב",
    value: numbered && m.number != null ? String(m.number) : m.suffix || machineName(m), dir: "ltr",
    help: classroom ? "" : numbered ? machineNumberHelp(role) + (m.number == null ? ` · היום: ${m.suffix}` : "") : MACHINE_NAME_RULE }],
    onSubmit: async (v) => { await put("/machines/" + encodeId(m.mac), { name: v.name }); MCH.history = {}; await loadMachines(); openMachineDetail(m.mac); } });
}
/* #977 §4: reboot is a request that rides the machine's next hello (power_action), like the room
   power-off (#980). The agent reboots only while it waits; a busy machine is refused by the server.
   The answer is "requested", not "rebooted" -- "connected" changes when it really comes back. */
function rebootMachine(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const name = machineName(m) || m.mac;
  if (m.local_copy) return localCopyPowerSheet(name, "אתחול", async () => {   /* #1367 (Nadav 14/10) */
    await post("/machines/" + encodeId(m.mac) + "/reboot", { confirm_name: m.suffix, confirm_local_copy: true });
    toast(`בקשת אתחול נשלחה ל-${name}`, 6000); });
  sheet({ title: `לאתחל את ${name}?`, sub: m.mac, danger: true, submitLabel: "אתחל",
    note: impactList([["w", "המחשב יאותחל כשידווח שוב לשרת (עד כ-15 שניות), רק אם הוא ממתין; מחשב שלא יענה תוך 2 דקות לא יאותחל"],
      ["w", "מחשב עם קליטה פתוחה, או משכפל בזמן סבב חדר — השרת מסרב"], ["ok", "האתחול עובר דרך הסוכן, לא ניתוק חשמל"]]),
    onSubmit: async () => { await post("/machines/" + encodeId(m.mac) + "/reboot", { confirm_name: m.suffix }); toast(`בקשת אתחול נשלחה ל-${name} — "מחובר" יתעדכן כשהוא יעלה מחדש`, 6000); } });
}
/* #2232 (נדב 01/12): בדיקת זיכרון (memtest86+) באתחול הבא, פעם אחת. חלון אישור רגיל (לא אדום: אין פגיעה בנתונים), בלי אישור בהקלדה. */
function memtestSheet(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const name = machineName(m) || m.mac;
  sheet({ title: "להריץ בדיקת זיכרון באתחול הבא?", sub: name, submitLabel: "תזמן בדיקה",
    note: impactList([["w", "באתחול הבא, פעם אחת, המחשב יעלה לבדיקת זיכרון במקום ל-ImageSrv"],
      ["w", `הבדיקה אורכת בערך 20 דקות לכל ${ltr("8GB")}, והמחשב לא יהיה זמין לסבב בזמן הזה`],
      ["ok", "אין שינוי בדיסקים. התוצאה מוצגת על מסך המחשב עצמו"]]),
    onSubmit: async () => { await post("/machines/" + encodeId(m.mac) + "/memtest", {}); toast(`בדיקת זיכרון תרוץ באתחול הבא של ${name}`, 6000); await loadMachines(); openMachineDetail(m.mac); } });
}
async function cancelMemtest(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  try {
    const r = await del("/machines/" + encodeId(m.mac) + "/memtest");
    toast(r && r.cancelled ? "בדיקת הזיכרון בוטלה" : "אין בקשה פתוחה — היא כבר נאספה או פגה", 6000);
  } catch (e) { toast(e.message || "הביטול נכשל", 6000); }
  await loadMachines(); openMachineDetail(m.mac);
}
/* #977 §5: a replaced network card. The row moves; the history stays on the old MAC (it belongs to the old card). */
function editMachineMac(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  sheet({ title: "עריכת MAC", sub: machineName(m) || m.mac,
    fields: [{ id: "mac", label: "כתובת MAC", value: m.mac, dir: "ltr", help: "כרטיס רשת שהוחלף. ההיסטוריה (דיסקים, חומרה, יומן) נשארת על הכתובת הקודמת; המחשב יזוהה בכתובת החדשה מהאתחול הבא." }],
    onSubmit: async (v) => {
      const r = await put("/machines/" + encodeId(m.mac), { mac: v.mac });
      dhcpNotice(r); MCH.sel.delete(m.mac); MCH.history = {};
      await loadMachines(); openMachineDetail(r.mac);
    } });
}
function moveMachineSheet(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  sheet({ title: "העבר לקבוצה", sub: machineName(m) || m.mac, fields: [{ id: "group_id", type: "select", label: "קבוצה", options: groupOptions(machineGroupId(m)), value: machineGroupId(m) }],
    onSubmit: async (v) => { await put("/machines/" + encodeId(m.mac), { group_id: v.group_id }); await loadMachines(); openMachineDetail(m.mac); } });
}
/* ‏#1485 (נדב 16/10): לשונית "דיסקים" בפאנל המכונה (המוקאפ: דיסק | גודל | SMART) + עמודת "חיבור".
   ‏#2001 (נדב 22/10): העריכה עברה לחלון אחד, "מיפוי חיבורים" (openSlotMap) — הלשונית מציגה, והכפתור
   שמתחתיה פותח את החלון. */
/* תג SMART כמו במוקאפ (‏pill → ‏.n-chip: ירוק / w כתום / d אדום / n אפור — "לא נבדק" אינו ירוק). */
function smartPill(d, fail) {
  const chip = (cls, text) => `<span class="n-chip${cls ? " " + cls : ""}">${esc(text)}</span>`;
  if (d.smart === "fail") return chip("d", d.smart_reason === "readonly" ? "קריאה בלבד" : "SMART תקול");     // #1580: red, never written; #1742
  if (d.write_mark === "incomplete") return chip("y", WRITE_MARK_HE);   // #1798: not a source; a target -- #2848: yellow
  if (fail && fail.cause === "cable") return chip("y", "חיבור לא תקין");   // #3008: the connection's mark
  if ((fail && fail.cause !== "readonly") || d.smart === "failed_last") return chip("y", "נכשל בשיכפול הקודם");   // #2848: yellow
  if (fail) return chip("d", "קריאה בלבד");   // #1742: a read-only record is red
  if (d.smart === "ok") return "";   // #1375 (נדב 07/11): תג רק כשיש בעיה — "תקין" קבוע הוא רעש; ראיה חיובית (smart==="ok") = שקט
  if (d.smart === "warn") return chip("w", SMART_HALF_HE);   // #2848
  return chip("n", "לא נבדק");
}
/* ‏#2233 (מוקאפ 12, 01/12): תג "בשימוש" (כתום) לדיסק מעוגן / swap / עם holders, ו"שימוש לא נבדק" (אפור) כשמקור לא נקרא (in_use: null).
   false = נקרא ואינו בשימוש: בלי תג, כמו SMART תקין. השדה חסר = סוכן שלא בדק: בלי תג. אף פעם לא "פנוי". */
function diskUseChip(d) {
  if (!d || d.in_use === true) return d ? `<span class="n-chip w">בשימוש</span>` : "";
  return d.in_use === null ? `<span class="n-chip n">שימוש לא נבדק</span>` : "";
}
function diskUseNotes(m, rows) {
  const notes = rows.filter((r) => r.disk && (r.disk.in_use === true || r.disk.in_use === null)).map((r) => {
    const d = r.disk, label = esc(rowLabel(m, r));
    return d.in_use === true
      ? `<p><b>${label} בשימוש:</b> ${d.in_use_why ? `${esc(d.in_use_why).replace(/(\/[\w./-]+)/g, '<bdi dir="ltr">$1</bdi>')}. ` : ""}מחיקה, כתיבה וכלים הרסניים לא יתחילו עד שיפסיק להיות בשימוש.</p>`
      : `<p><b>${label}:</b> לא הצלחנו לקרוא אם הוא בשימוש, ולכן הוא נחשב לא בטוח. לא כתוב "פנוי".</p>`;
  });
  return notes.length ? `<div class="use-notes">${notes.join("")}</div>` : "";
}
/* ‏#1375 (נדב 17/10): בלשונית "דיסקים" חיבור נקרא במספר המגירה — "דיסק 1", לא "SATA 0" — כמו "דיסק 1/2/3"
   בשאר המוצר (המוסכמה: מגירה k = SATA k-1). NVMe נשאר בכתובתו. כונן מחוץ למיפוי וכונן CD/DVD נשארים
   "SATA n" (‏rowConn) — לעולם לא מספר מגירה מנוחש (#1485). ‏connText (‏"SATA n") נשאר ב-title. */
function tabConnText(key) { const s = /^sata:(\d+)$/.exec(key || ""); return s ? `דיסק ${Number(s[1])}` : connText(key); }
function diskMapHtml(m, admin) {
  const rows = driveRows(m, m.disks), fails = machineDiskFailures(m, true);
  const body = rows.map((r) => {
    const d = r.disk, fail = r.optical ? null : rowFailure(m, r, fails);
    const conn = `<span class="mono"${r.n != null && r.key && /^sata:/.test(r.key) ? ` title="${esc(connText(r.key))}"` : ""}>${esc(r.n != null && r.key ? tabConnText(r.key) : rowConn(r))}</span>`;
    const size = r.optical ? `<span class="muted">${esc(r.optical.model || "כונן אופטי")}</span>`
      : d ? `<span class="mono">${ltr(marketedDiskSize(d.size_bytes))}</span> <span class="cap">${esc(diskBrand(d.model))}</span>`
      : `<span class="muted">${m.disks == null ? "לא דווח" : "ריק"}</span>`;
    const wear = !r.optical && d && d.smart === "warn" && d.smart_reason === "ssd_worn" ? smartWearHe(d.smart_wear_pct) : "";   // #2948: the sentence under the pill
    const smart = (r.optical ? `<span class="muted">—</span>` : d || fail?.cause === "cable" ? smartPill(d || {}, fail) + diskUseChip(d) : "")   // #2233
      + (wear ? `<span class="wear">${esc(wear)}</span>` : "");
    const acts = admin && fail ? UI.link("נקה", `clearDiskFailure(${Number(fail.id)})`) : "";
    const cls = r.optical ? "opt" : r.n == null ? "unmapped" : !d ? "vacant" : "";
    return `<tr class="${cls}" data-slot="${r.n ?? ""}"><td><b>${esc(rowLabel(m, r))}</b></td><td>${conn}</td><td>${size}</td><td>${smart}</td><td class="acts-cell">${acts}</td></tr>`;
  }).join("");
  const table = rows.length ? `<table class="n-tbl disk-map"><thead><tr><th>דיסק</th><th>חיבור</th><th>גודל</th><th>SMART</th><th><span class="sr">פעולות</span></th></tr></thead><tbody>${body}</tbody></table>`
    : UI.note("", m.disks == null ? "המכונה מעולם לא דיווחה על כוננים." : `המכונה דיווחה — ואין בה אף כונן: ${zeroDisksText(m)}.`);
  const slots = (typeof memSlotsHtml === "function" ? memSlotsHtml(m) : "");   // #3185: "מה היה בחריצים"
  const table2 = table + diskUseNotes(m, rows);   // #2233
  if (!admin) return table2 + slots;
  const src = SLOT_MAP_SOURCE_HE[m.slot_map_source] || "";
  return table2 + slots + `<div class="map-tools"><button class="btn sm" type="button" onclick="openSlotMap('${encodeId(m.mac)}')">מיפוי חיבורים…</button>${src ? `<span class="map-src">${esc(src)}</span>` : ""}</div>`
    + `<p class="map-help">איזה חיבור במחשב פעיל (מקור או יעד בסבב), ואיזה שם הוא מקבל בכל המסכים. כונן CD/DVD אינו חריץ דיסק ולעולם אינו מקור קליטה או יעד.</p>`;
}
const SLOT_MAP_SOURCE_HE = { machine: "מיפוי של המחשב הזה", model: "מיפוי של כל מחשבי הדגם", default: "ברירת המחדל — אין מיפוי שמור" };

/* ---------- ‏#2001: חלון "מיפוי חיבורים" (המוקאפ המאושר, נדב 22/10) ----------
   שורה לכל חיבור שהמחשב מציג (SATA לפי הפורט, NVMe, ריקים, CD/DVD); לכל שורה: מה מחובר עכשיו, שם, פעיל.
   ההכרעות: (1) השם מחליף את "דיסק N"; שורה פעילה בלי שם = "דיסק N" לפי הסדר, והסדר הוא סדר החיבורים.
   (2) "חל על": המחשב הזה / כל מחשבי הדגם (‏DMI product), ברירת מחדל — כל מחשבי הדגם. (3) בלי מיפוי
   שמור: חיבור שיש בו דיסק פעיל, ריק כבוי; מה שסומן פעיל נשאר פעיל גם ריק. (4) הוספה ידנית — סוג ומספר,
   בלי PCI (‏NVMe n → ‏nvme#n, והשרת משלים את הכתובת כשנראה בו כונן). שמירה אחת: PUT /machines/{mac}/slot-map. */
let SMAP = null;
function smapOrder(k) {
  const s = /^sata:(\d+)$/.exec(k), o = /^nvme#(\d+)$/.exec(k);
  return s ? [0, Number(s[1]), ""] : /^nvme:/.test(k) ? [1, 0, k] : /^scsi:/.test(k) ? [3, 0, k] : [2, o ? Number(o[1]) : 0, ""];   // #3561: כמו drawer_slots.order -- SAS/SCSI אחרון
}
function smapCmp(a, b) { const x = smapOrder(a), y = smapOrder(b); return x[0] - y[0] || x[1] - y[1] || (x[2] < y[2] ? -1 : x[2] > y[2] ? 1 : 0); }
/* "SATA 0" / "NVMe 1" — NVMe לפי מקומו בין כתובות ה-PCI שהמחשב מציג, כמו שהשרת משלים nvme#n. */
function smapConnName(k, nvmes) {
  const s = /^sata:(\d+)$/.exec(k), o = /^nvme#(\d+)$/.exec(k);
  if (s) return `SATA ${Number(s[1]) - 1}`;
  if (o) return `NVMe ${o[1]}`;
  if (/^scsi:/.test(k)) return connText(k);   // #3561
  return `NVMe ${nvmes.indexOf(k) + 1}`;
}
function smapModelCount(m) {
  return (MACHINES || []).filter((x) => x.slot_model && x.slot_model === m.slot_model).length;
}
/* מה מוצג כשנפתח: מה שחל על המחשב עכשיו — המיפוי שלו, של הדגם, או ברירת המחדל (הכרעה 3). */
function smapSource(m) {
  if (m.slot_map_source === "machine") return { slots: drawerSlots(m), names: m.slot_names || {} };
  if (m.model_slot_map) return { slots: m.model_slot_map.slots, names: { ...m.model_slot_map.names, ...(m.slot_names || {}) } };
  return { slots: (m.disks || []).map(connKey).filter(Boolean), names: m.slot_names || {}, proposal: true };
}
function smapBuild(m) {
  const src = smapSource(m), disks = Array.isArray(m.disks) ? m.disks : [], optical = Array.isArray(m.optical) ? m.optical : [];
  const ports = [...disks.map((d) => d.port), ...optical.map((o) => o.port), ...src.slots.map((k) => (/^sata:(\d+)$/.exec(k) || [])[1])]
    .map(Number).filter((n) => Number.isInteger(n) && n > 0);
  const keys = Array.from({ length: ports.length ? Math.max(...ports) : 0 }, (_, i) => `sata:${i + 1}`);
  const add = (k) => { if (k && !keys.includes(k)) keys.push(k); };
  disks.forEach((d) => add(connKey(d)));
  src.slots.forEach(add);
  keys.sort(smapCmp);
  const rows = keys.map((key) => {
    const disk = disks.find((d) => connKey(d) === key) || null;
    const opt = disk ? null : optical.find((o) => o && o.port != null && `sata:${Number(o.port)}` === key) || null;
    const legacy = disk && disk.serial ? src.names[`serial:${disk.serial}`] : null;   // #704: שם ישן של NVMe לפי סידורי
    return { key, disk, optical: opt, on: !opt && src.slots.includes(key), name: src.names[key] || legacy || "", manual: /^nvme#/.test(key) };
  });
  return { rows, proposal: !!src.proposal };
}
/* ‏#2028 (מוקאפ 2028, חלק 4): המלצת החיווט — מידע בלבד. לא נוגעת ב-SMAP.rows: מיפוי משתנה רק כשמנהל שומר.
   עד שהתשובה מגיעה ‏wiring הוא null; תשובה שנכשלה נשארת גלויה ("לא נקרא"), לא "הכול תקין" (עיקרון 5). */
function smapLoadWiring(m) {
  const mac = m.mac;
  api(`/machines/${encodeId(mac)}/wiring`).then((w) => w, (e) => ({ error: e.message })).then((w) => {
    if (SMAP && SMAP.mac === mac) { SMAP.wiring = w; smapAddWireRows(w); smapDraw(); }
  });
}
/* חיבור שהדגם מכיר והמחשב הזה לא מציג (ריק, מעל הפורט הגבוה): שורה כבויה, כדי שאפשר יהיה לראות את
   ההמלצה עליו. היא נכנסת גם לבסיס: היא אינה שינוי של מנהל, ושמירה שולחת רק שורות פעילות. */
function smapAddWireRows(w) {
  const base = JSON.parse(SMAP.base);
  Object.keys(w.ports || {}).map((p) => `sata:${p}`).filter((key) => !SMAP.rows.some((r) => r.key === key)).forEach((key) => {
    SMAP.rows.push({ key, disk: null, optical: null, on: false, name: "", manual: false, wire: true });
    base.push([key, false, ""]);
  });
  SMAP.rows.sort((x, y) => smapCmp(x.key, y.key));
  SMAP.base = JSON.stringify(base);
}
function smapWire(r) {
  const s = /^sata:(\d+)$/.exec(r.key), ports = SMAP.wiring && SMAP.wiring.ports;
  return s && ports ? ports[s[1]] || null : null;
}
function smapWireCells(r) {
  const na = `<span class="na">${SMAP.wiring && SMAP.wiring.error ? "לא נקרא" : "לא נמדד"}</span>`;
  if (!SMAP.wiring) return `<td class="wire"><span class="na">…</span></td><td class="wire"><span class="na">…</span></td><td class="wire"></td>`;
  const w = smapWire(r);
  if (!w) return `<td class="wire">${na}</td><td class="wire">${na}</td><td class="wire"></td>`;
  const gbps = (v) => `<bdi dir="ltr">${esc(v)} Gb/s</bdi>`;
  const link = w.link_gbps != null ? `<span class="mono">${gbps(w.link_gbps)}</span>`   // #3600: a speed is information -- no "slower than the model's"
    : w.model_link_gbps != null ? `${na}<span class="sub">בדגם: ${gbps(w.model_link_gbps)}</span>` : na;
  const crc = w.crc != null ? `<span class="mono">${esc(w.crc)}</span>${w.crc_waves ? `<span class="sub">עלה ב-${w.crc_waves === 1 ? "סבב אחד" : `${esc(w.crc_waves)} סבבים`}</span>` : ""}` : na;
  const chip = w.advice === "avoid" ? `<span class="n-chip w">חשוד: לא לחבר</span>`
    : w.advice === "use" ? `<span class="n-chip">${w.instead_of != null ? `מומלץ: במקום ${esc(smapConnName(`sata:${w.instead_of}`, []))}` : "מומלץ"}</span>`
    // #3600 (Nadav 17/11): "better, if it is free" -- a free port the model shows faster; information, not a suspicion
    : w.better_port != null ? `<span class="n-chip">עדיף ${esc(smapConnName(`sata:${w.better_port}`, []))} (${gbps(w.better_gbps)}) אם הוא פנוי</span>` : "";
  return `<td class="wire">${link}</td><td class="wire">${crc}</td><td class="wire">${chip}</td>`;
}
function smapRecoHtml() {
  const w = SMAP.wiring;
  if (!w) return "";
  if (w.error) return `<div class="smap-note warn"><b>נתוני החיווט לא נקראו:</b> ${esc(w.error)}. זה לא אומר שהחיבורים תקינים.</div>`;
  const moves = (w.move_notes_he || []).map((t) => `<div class="smap-note warn"><b>${esc(t)}</b> אחרי ההעברה העמודה "מחובר עכשיו" תתעדכן בחיבור הבא של המחשב. את המיפוי משנים כאן ושומרים.</div>`).join("")
    + (w.upgrade_notes_he || []).map((t) => `<div class="smap-note">${esc(t)}</div>`).join("");   // #3600: a note, not a warning
  if (w.text_he) return `<div class="smap-reco"><span aria-hidden="true">✓</span><span><b>${esc(w.head_he)}</b> ${esc(w.text_he)}</span></div>${moves}`;
  return `<div class="smap-note">אין מספיק נתונים לדגם: ${esc(w.machines)} מחשבים, ${esc(w.waves)} שיכפולים. המלצה מ-${esc(w.required_machines)} מחשבים ו-${esc(w.required_waves)} שיכפולים.</div>${moves}`;
}
function openSlotMap(macEnc) {
  let mac = macEnc; try { mac = decodeURIComponent(macEnc); } catch (e) {}
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const built = smapBuild(m);
  SMAP = { mac: m.mac, scope: m.slot_model && m.slot_map_source !== "machine" ? "model" : "machine",
    rows: built.rows, base: JSON.stringify(built.rows.map((r) => [r.key, r.on, r.name])), proposal: built.proposal,
    add: null, err: null, note: "", wiring: null };
  smapLoadWiring(m);
  const when = m.disks_reported_at ? ` · דיווח אחרון ${seenAgo(m.disks_reported_at)}` : "";
  openModalContent("מיפוי חיבורים", `<div class="smap" id="smap"></div>`, "שמור", () => smapSave(), false,
    /* כל חלק מבודד (FSI…PDI): שם דגם ו-MAC לטיניים לא הופכים את סדר השורה */
    [machineName(m) || m.mac, m.slot_model, m.mac].filter(Boolean).map((x) => `⁨${x}⁩`).join(" · ") + when, "wide");
  const reset = document.createElement("button");
  reset.type = "button"; reset.className = "btn ghost"; reset.id = "smap-reset"; reset.textContent = "החזר לברירת המחדל";
  reset.onclick = () => smapReset();
  const cancel = document.getElementById("modalCancel");
  if (cancel && cancel.parentNode && cancel.parentNode.insertBefore) cancel.parentNode.insertBefore(reset, cancel);
  smapDraw();
}
function smapMachine() { return SMAP ? findMachine(SMAP.mac) : null; }
/* "דיסק N" (placeholder) של כל שורה פעילה — לפי הסדר; ‏null לשורה כבויה. */
/* נדב 22/10: בלי מיפוי שמור (ההצעה, לפני שינוי) — המוסכמה של השרת: SATA 0 = דיסק 1, SATA 1 = דיסק 2…
   (‏sata:k = ‏ataK = "SATA k-1" = דיסק k), ו-NVMe אחרי ה-SATA הגבוה בטבלה. מיפוי שנשמר או נערך — לפי הסדר (הכרעה 1). */
function smapNumbers() {
  if (SMAP.proposal && !smapDirty()) {
    const top = Math.max(0, ...SMAP.rows.filter((r) => !r.wire).map((r) => Number((/^sata:(\d+)$/.exec(r.key) || [])[1] || 0)));
    let nv = 0;
    return SMAP.rows.map((r) => { const k = /^sata:(\d+)$/.exec(r.key); if (!k) nv += 1; return r.on ? (k ? Number(k[1]) : top + nv) : null; });
  }
  let n = 0; return SMAP.rows.map((r) => r.on ? ++n : null);
}
function smapLabels() { const nums = smapNumbers(); return SMAP.rows.map((r, i) => r.on ? (r.name.trim() || `דיסק ${nums[i]}`) : null); }
function smapDirty() {
  const base = new Map(JSON.parse(SMAP.base).map(([k, on, name]) => [k, [on, name]]));
  return SMAP.rows.filter((r) => { const b = base.get(r.key); return !b || b[0] !== r.on || (r.on && b[1] !== r.name.trim()); }).length;
}
/* שורה ששמה (או ה"דיסק N" שלה) כבר תפוס — ‏{שורה: השורה הראשונה עם אותו שם}. */
function smapDupes() {
  const labels = smapLabels(), seen = new Map(), out = new Map();
  labels.forEach((l, i) => { if (l == null) return; const k = l.toLocaleLowerCase(); if (seen.has(k)) out.set(i, seen.get(k)); else seen.set(k, i); });
  return out;
}
function smapSavedHere(m) { return SMAP.scope === "machine" ? m.slot_map_source === "machine" : !!m.model_slot_map; }
function smapFoot() {
  const m = smapMachine(); if (!m || !SMAP) return;
  const active = SMAP.rows.filter((r) => r.on).length, dirty = smapDirty();
  const hint = document.getElementById("modalHint");
  if (hint) hint.innerHTML = `<span class="smap-n">${active} פעילים${SMAP.proposal && !dirty ? " · ברירת המחדל" : ""}</span>${dirty ? `<span class="smap-dirty"> · ${dirty === 1 ? "שינוי אחד לא נשמר" : `${dirty} שינויים לא נשמרו`}</span>` : ""}`;
  const reset = document.getElementById("smap-reset");
  if (reset) reset.hidden = !smapSavedHere(m);   // אין מה להחזיר — לא כפתור מנוטרל (README §8)
}
function smapDraw() {
  const m = smapMachine(), el = document.getElementById("smap"); if (!m || !el || !SMAP) return;
  const nvmes = SMAP.rows.map((r) => r.key).filter((k) => /^nvme:/.test(k));
  const nums = smapNumbers(), dupes = SMAP.err === "dup" ? smapDupes() : new Map(), conn = (i) => smapConnName(SMAP.rows[i].key, nvmes);
  const count = smapModelCount(m);
  const scope = `<div class="smap-scope"><span id="smap-scope-l">חל על</span><div class="n-seg" role="group" aria-labelledby="smap-scope-l">`
    + `<button type="button" aria-pressed="${SMAP.scope === "machine"}" onclick="smapScope('machine')">המחשב הזה</button>`
    + (m.slot_model ? `<button type="button" aria-pressed="${SMAP.scope === "model"}" onclick="smapScope('model')">כל ה-<bdi>${esc(m.slot_model)}</bdi> (${count === 1 ? "מחשב אחד" : `${count} מחשבים`})</button>` : "")
    + `</div>${m.slot_model ? "" : `<span class="smap-why">המחשב לא דיווח דגם — אפשר לשמור רק לו</span>`}</div>`;
  const note = SMAP.note ? `<div class="smap-note err" role="alert">${SMAP.note}</div>`
    : SMAP.proposal && !smapDirty() ? `<div class="smap-note"><b>אין מיפוי שמור</b> — זו ברירת המחדל: SATA 0 = דיסק 1, SATA 1 = דיסק 2, וכן הלאה; כל חיבור שיש בו דיסק פעיל. שינוי ושמירה יוצרים מיפוי, ובו שורה בלי שם היא "דיסק N" לפי הסדר.</div>` : "";
  const rows = SMAP.rows.map((r, i) => {
    const pci = /^nvme:/.test(r.key) ? `<span class="pci mono">${esc(r.key.slice(5).replace(/^0000:/, ""))}</span>` : "";
    const head = `<td class="conn"><b>${esc(conn(i))}</b>${pci}</td>`;
    if (r.optical) return `<tr class="off">${head}<td class="now"><span class="model">כונן CD/DVD · <bdi>${esc(r.optical.model || "")}</bdi></span></td><td class="wire"></td><td class="wire"></td><td class="wire"></td><td class="name"><span class="na">לא דיסק — לא יעד ולא מקור</span></td><td><span class="n-sw smap-sw na-sw" aria-hidden="true"><span class="track"></span></span></td></tr>`;   // לא מתג: אין מה להדליק
    const d = r.disk;
    const now = d ? `<span class="model">${esc(d.model || "—")}</span> · <span class="sz">${ltr(marketedDiskSize(d.size_bytes))}</span>`
      : `<span class="vac">${m.disks == null ? "לא דווח" : "ריק"}</span>${r.manual ? `<span class="tag">נוסף ידנית · לא נמצא במחשב</span>` : ""}`;
    const bad = dupes.has(i);
    const name = !r.on ? `<span class="na">לא בשימוש</span>`
      : `<input class="n-in smap-in${bad ? " bad" : ""}" type="text" maxlength="24" value="${esc(r.name)}" placeholder="דיסק ${nums[i]}" aria-label="השם של ${esc(conn(i))}"${bad ? ` aria-invalid="true" aria-describedby="smap-e${i}"` : ""} oninput="smapName(${i},this.value)">`
        + (bad ? `<div class="ferr" id="smap-e${i}">השם כבר בשימוש ב-${esc(conn(dupes.get(i)))}</div>` : "");
    const wire = smapWire(r), advice = wire && wire.advice ? ` ${wire.advice}` : "";   // #2028
    return `<tr class="${r.on ? "" : "off"}${r.manual ? " new" : ""}${advice}" data-key="${esc(r.key)}">${head}<td class="now">${now}</td>${smapWireCells(r)}<td class="name">${name}</td><td><label class="n-sw smap-sw"><input type="checkbox" role="switch"${r.on ? " checked" : ""} aria-label="${esc(conn(i))} פעיל" onchange="smapToggle(${i})"><span class="track"></span></label></td></tr>`;
  }).join("");
  const addRow = SMAP.add ? "" : `<tr class="addrow"><td colspan="7"><button type="button" class="link" onclick="smapAddOpen()">+ הוסף חיבור</button><span class="na">לחיבור שהמחשב לא מציג</span></td></tr>`;
  el.innerHTML = scope + note + smapRecoHtml()
    + `<table class="smap-t"><thead><tr><th>חיבור</th><th>מחובר עכשיו</th><th>קישור</th><th>CRC</th><th>המלצה</th><th>שם</th><th>פעיל</th></tr></thead><tbody>${rows}${addRow}</tbody></table>`
    + (SMAP.add ? smapAddHtml() : "")
    + `<p class="smap-help">פעיל = דיסק שמופיע בסבב, כמקור או כיעד. השם הוא מה שרואים בכל המסכים — "דיסק 1", "מגירה עליונה". בלי שם: "דיסק N" לפי הסדר כאן.</p>`;
  smapFoot();
}
function smapAddHtml() {
  const a = SMAP.add;
  return `<div class="smap-add"><div><span class="lbl" id="smap-at">סוג</span><div class="n-seg" role="group" aria-labelledby="smap-at">${["SATA", "NVMe"].map((t) => `<button type="button" aria-pressed="${a.type === t}" onclick="smapAddType('${t}')">${t}</button>`).join("")}</div></div>`
    + `<div><label class="lbl" for="smap-anum">מספר</label><input class="n-in" id="smap-anum" type="number" min="${a.type === "SATA" ? 0 : 1}" max="${a.type === "SATA" ? 31 : 8}" value="${esc(a.num)}" oninput="SMAP.add.num=this.value"></div>`
    + `<div><label class="lbl" for="smap-aname">שם</label><input class="n-in" id="smap-aname" type="text" maxlength="24" value="${esc(a.name)}" placeholder="אפשר להשאיר ריק" oninput="SMAP.add.name=this.value" onkeydown="if(event.key==='Enter'){event.preventDefault();smapAddCommit();}"></div>`
    + `<div class="acts"><button class="btn primary" type="button" onclick="smapAddCommit()">הוסף</button><button class="btn" type="button" onclick="smapAddCancel()">ביטול</button></div>`
    + `<p class="help">לחיבור שהמחשב לא מציג עכשיו — למשל חריץ M.2 ריק, או מגירה שהבקר שלה כבוי. ${a.type === "NVMe" ? "כתובת ה-PCI נשלמת לבד כשיופיע בו דיסק. " : ""}השורה תסומן "לא נמצא במחשב" עד שיופיע בו דיסק.</p>${a.err ? `<p class="ferr" role="alert">${esc(a.err)}</p>` : ""}</div>`;
}
function smapScope(s) { if (!SMAP) return; SMAP.scope = s; SMAP.note = ""; smapDraw(); }
function smapToggle(i) { const r = SMAP && SMAP.rows[i]; if (!r || r.optical) return; r.on = !r.on; SMAP.err = null; SMAP.note = ""; smapDraw(); }
/* הקלדה אינה מציירת מחדש (הפוקוס נשאר בשדה) — רק הפס התחתון. */
function smapName(i, v) { const r = SMAP && SMAP.rows[i]; if (!r) return; r.name = v; smapFoot(); }
function smapAddOpen() { SMAP.add = { type: "SATA", num: "", name: "", err: "" }; smapDraw(); }
function smapAddType(t) { SMAP.add.type = t; SMAP.add.err = ""; smapDraw(); }
function smapAddCancel() { SMAP.add = null; smapDraw(); }
function smapAddCommit() {
  const a = SMAP.add, n = Number(a.num), sata = a.type === "SATA";
  if (String(a.num).trim() === "" || !Number.isInteger(n) || n < (sata ? 0 : 1) || n > (sata ? 31 : 8)) { a.err = sata ? "מספר SATA בין 0 ל-31" : "מספר NVMe בין 1 ל-8"; smapDraw(); return; }
  const nvmes = SMAP.rows.map((r) => r.key).filter((k) => /^nvme:/.test(k));
  const key = sata ? `sata:${n + 1}` : nvmes[n - 1] || `nvme#${n}`;
  const at = SMAP.rows.findIndex((r) => r.key === key);
  if (at >= 0) {   // החיבור כבר בטבלה — מדליקים אותו ולא מוסיפים שורה שנייה
    if (SMAP.rows[at].optical) { a.err = `${a.type} ${n} הוא כונן CD/DVD`; smapDraw(); return; }
    SMAP.rows[at].on = true; if (a.name.trim()) SMAP.rows[at].name = a.name.trim();
  } else {
    SMAP.rows.push({ key, disk: null, optical: null, on: true, name: a.name.trim(), manual: true });
    SMAP.rows.sort((x, y) => smapCmp(x.key, y.key));
  }
  SMAP.add = null; smapDraw();
}
/* מחשבים מהדגם שיש להם מיפוי משלהם — שמירה לדגם תחליף אותו (נדב 22/10: שואלים קודם). */
function smapOwnMaps(m) {
  return (MACHINES || []).filter((x) => x.slot_model && x.slot_model === m.slot_model && x.slot_map_source === "machine");
}
async function smapSave(confirmed = false) {
  const m = smapMachine(); if (!m || !SMAP) return;
  const live = SMAP.rows.filter((r) => r.on);
  if (!live.length) { SMAP.note = "<b>לא נשמר:</b> אין אף חיבור פעיל — צריך לפחות אחד."; smapDraw(); return; }
  const dupes = smapDupes();
  if (dupes.size) {
    const first = smapLabels()[[...dupes.keys()][0]];
    SMAP.err = "dup"; SMAP.note = `<b>לא נשמר:</b> שתי שורות עם אותו שם ("${esc(first)}"). כל שם צריך להיות שונה — אחרת לא יודעים לאיזה דיסק התכוונת בסבב.`;
    smapDraw(); return;
  }
  const own = SMAP.scope === "model" && !confirmed ? smapOwnMaps(m) : [];
  if (own.length) { smapAskReplace(m, own); return; }
  try { await smapPut(m, confirmed); }
  catch (e) {
    if (e.code === "machine_maps" && !confirmed) { smapAskReplace(m, [], e.message); return; }   // נתונים ישנים בדפדפן — השרת שאל
    SMAP.err = null; SMAP.note = `<b>לא נשמר:</b> ${esc(e.message)}`; smapDraw();
  }
}
async function smapPut(m, confirmed) {
  const live = SMAP.rows.filter((r) => r.on), names = {};
  live.forEach((r) => { if (r.name.trim()) names[r.key] = r.name.trim(); });
  const res = await put(`/machines/${encodeId(m.mac)}/slot-map`, { scope: SMAP.scope, slots: live.map((r) => r.key), names, ...(confirmed ? { replace_machine_maps: true } : {}) });
  const n = res && Array.isArray(res.machines) ? res.machines.length : 1;
  SMAP = null; closeModal(); await loadMachines();
  const fresh = findMachine(m.mac); if (fresh) setDrawerBody(machineDrawerHtml(fresh));
  toast(n > 1 ? `המיפוי נשמר — חל על ${n} מחשבים` : "המיפוי נשמר");
}
/* האישור — באותו עיצוב sheet. "חזרה למיפוי" פותח שוב את החלון עם העריכה כמו שהייתה. */
function smapAskReplace(m, own, msg = "") {
  const saved = SMAP;
  const head = msg || `ל-${own.length === 1 ? "מחשב אחד" : `${own.length} מחשבים`} מהדגם יש מיפוי משלהם — הוא יוחלף`;
  sheet({ title: "להחליף את המיפוי של מחשבים מהדגם?", sub: m.slot_model || "", danger: true, submitLabel: "החלף ושמור",
    note: impactList([["w", esc(head) + (own.length ? `: ${own.map((x) => esc(machineName(x) || x.mac)).join(", ")}` : "")],
      ["ok", "כל מחשבי הדגם יקבלו את המיפוי שבחלון"]]),
    extra: { label: "חזור למיפוי", onClick: () => smapRestore(saved) },
    onSubmit: async () => { SMAP = saved; try { await smapPut(m, true); } catch (e) { SMAP = null; throw e; } } });
}
function smapRestore(saved) { openSlotMap(encodeId(saved.mac)); SMAP = saved; smapDraw(); }
async function smapReset() {
  const m = smapMachine(); if (!m || !SMAP) return;
  try {
    await put(`/machines/${encodeId(m.mac)}/slot-map`, { scope: SMAP.scope, slots: null });
    SMAP = null; closeModal(); await loadMachines();
    const fresh = findMachine(m.mac); if (fresh) setDrawerBody(machineDrawerHtml(fresh));
    toast("המיפוי חזר לברירת המחדל");
  } catch (e) { SMAP.note = `<b>לא הוחזר:</b> ${esc(e.message)}`; smapDraw(); }
}
function removeMachine(mac) {
  const m = findMachine(mac); if (!m || !isAdmin()) return;
  const name = machineName(m) || m.mac;
  sheet({ title: "להסיר מהרישום?", sub: `${name} (${m.mac})`, danger: true, submitLabel: "הסר מהרישום",
    note: impactList([["w", "המחשב יוסר מהטבלה"], ["w", "באתחול הבא הוא ידווח כלא רשום"]]),
    onSubmit: async () => { dhcpNotice(await del("/machines/" + encodeId(m.mac))); closeDrawer(); MCH.sel.delete(m.mac); await loadMachines(); } });
}
function bulkMoveMachines() {
  const macs = [...MCH.sel]; if (!macs.length || !isAdmin()) return;
  sheet({ title: "העבר לקבוצה", sub: `${macs.length} מחשבים`, fields: [{ id: "group_id", type: "select", label: "קבוצה", options: groupOptions(""), value: "" }],
    onSubmit: async (v) => { for (const mac of macs) await put("/machines/" + encodeId(mac), { group_id: v.group_id }); MCH.sel.clear(); await loadMachines(); } });
}
/* פעולה הרסנית מאחורי חלון אישור עם הרשימה (#1270). */
function bulkRemoveMachines() {
  const macs = [...MCH.sel]; if (!macs.length || !isAdmin()) return;
  const names = macs.map((mac) => { const m = findMachine(mac); return m ? machineName(m) || mac : mac; });
  sheet({ title: `להסיר ${macs.length} מחשבים מהרישום?`, sub: names.join(" · "), danger: true, submitLabel: `הסר ${macs.length} מחשבים`,
    note: impactList([["w", "כל מחשב יוסר מהטבלה"], ["w", "באתחול הבא כל אחד מהם ידווח כלא רשום"]])
      + `<div class="sheet-note"><ul>${macs.map((mac, i) => `<li>${esc(names[i])} (${esc(mac)})</li>`).join("")}</ul></div>`,
    onSubmit: async () => {
      for (const mac of macs) dhcpNotice(await del("/machines/" + encodeId(mac)));
      MCH.sel.clear(); await loadMachines();
    } });
}

/* ---------- + מחשב: מודאל עם שתי לשוניות — אחד / הדבקה עם תצוגה מקדימה (dry_run) ---------- */
/* קבוצה קבועה = שדה נסתר (אותו id, כדי ש-submit לא ישתנה); אחרת בחירה. */
function amGroupField(id, group, fixed, half = false) {
  if (fixed) return `<input type="hidden" id="${id}" value="${esc(fixed.id)}">`;
  return `<div class="field${half ? "" : " full"}"><label for="${id}">קבוצה</label><select id="${id}">${groupOptionsHtml(group)}</select>${half ? `<p class="form-note">קובעת את תפריט האתחול</p>` : ""}</div>`;
}
function groupOptionsHtml(selected) {
  return machineGroupsInOrder().map((g) => `<option value="${esc(g.id)}"${g.id === selected ? " selected" : ""}>${esc(g.label)}</option>`).join("");
}
function openAddMachine({ group = "", role = "", mac = "", tab = 0 } = {}) {
  if (!isAdmin()) return;
  try { group = decodeURIComponent(group); } catch (e) {}
  try { mac = decodeURIComponent(mac); } catch (e) {}
  MCH.amTab = tab;
  /* הכרעת נדב: מדף "מחשבי בנייה"/"מחשבי שיכפול" הקבוצה קבועה מהדף — בלי בחירה, והכותרת אומרת איזה מחשב. */
  const fixed = machineGroupsInOrder().find((g) => (group ? g.id === group : g.role === role) && (g.role === "build" || g.role === "cloner")) || null;
  const title = fixed && fixed.role === "build" ? "+ מחשב בנייה" : fixed && fixed.role === "cloner" ? "+ מחשב שיכפול" : "+ מחשב";
  const tabBtn = (i, label) => `<button type="button" class="tab${tab === i ? " on" : ""}" role="tab" aria-selected="${tab === i}" onclick="amTab(${i})">${label}</button>`;
  const body = `<div class="page drw am"><div class="tabs" role="tablist">${tabBtn(0, "מחשב אחד")}${tabBtn(1, "הדבקה — הרבה בבת אחת")}</div>
<div id="am-one" class="form"${tab === 1 ? " hidden" : ""}><div class="field full"><label for="am-mac">כתובת MAC</label><input id="am-mac" dir="ltr" value="${esc(mac)}" placeholder="b4:2e:99:07:1a:c4" autocomplete="off"><p class="form-note">מופיעה על מדבקת המחשב ובמסך ה-PXE</p></div><div class="field${fixed ? " full" : ""}"><label for="am-name">${fixed ? "מספר" : "שם / סיומת"}</label><input id="am-name" autocomplete="off" dir="ltr" oninput="amNameHint()" placeholder="${fixed ? "1" : classroomsOn() ? "01–99 או INS לכיתה; מספר לבנייה/שיכפול; או שם מחשב באנגלית" : "מספר לבנייה/שיכפול; או שם מחשב באנגלית"}"><p class="form-note" id="am-name-note">${fixed ? machineNumberHelp(fixed.role) : MACHINE_NAME_RULE}</p></div>${amGroupField("am-group", group, fixed, true)}</div>
<div id="am-paste" class="form"${tab === 0 ? " hidden" : ""}>${amGroupField("am-pgroup", group, fixed)}<div class="field full"><label for="am-text">שורה לכל מחשב: MAC ואז ${fixed ? "מספר" : "סיומת/שם/מספר"}</label><textarea id="am-text" rows="7" dir="ltr" placeholder="b4:2e:99:07:1a:c4 01&#10;B4-2E-99-07-1A-C5 02"></textarea></div><div class="field full"><button type="button" class="btn sm" onclick="previewMachineImport()">תצוגה מקדימה</button></div><div id="am-preview" class="stack"></div></div></div>`;
  openModalContent(title, body, "הוסף", submitAddMachine, false, fixed ? `יירשם בקבוצת ${fixed.label}` : "רישום מחשב ברשת ההפצה", "narrow");
  const picker = $("#am-group");
  if (picker && !fixed) { picker.onchange = amNameHint; amNameHint(); }   // ‏#3123: ההסבר מתחת לשדה לפי תפקיד הקבוצה
}
/* ‏#3123: מתחת לשדה השם — מה השרת יקבע מהמספר שהוקלד, לפי תפקיד הקבוצה שנבחרה. */
function amNameHint() {
  const input = $("#am-name"), note = $("#am-name-note"), label = document.querySelector('label[for="am-name"]'), sel = $("#am-group");
  if (!input || !note) return;
  const g = sel ? (GROUPS || []).find((x) => x.id === sel.value) : null;
  const prefix = g ? MACHINE_NUMBER_PREFIX[g.role] : null, n = input.value.trim();
  if (!prefix) { if (label) label.textContent = "שם / סיומת"; note.textContent = g && g.role === "classroom" ? "סיומת: 01–99 או INS" : MACHINE_NAME_RULE; return; }
  if (label) label.textContent = "מספר";
  note.textContent = /^\d{1,2}$/.test(n) && +n >= 1 ? `יירשם בשם: ${prefix}-${+n}` : machineNumberHelp(g.role);
}
function amTab(i) {
  MCH.amTab = i;
  const one = document.getElementById("am-one"), paste = document.getElementById("am-paste");
  if (one) one.hidden = i !== 0;
  if (paste) paste.hidden = i !== 1;
  document.querySelectorAll("#modalBody .tab").forEach((b, j) => { b.classList.toggle("on", j === i); b.setAttribute("aria-selected", String(j === i)); });
}
/* ‏#3123: בתצוגה המקדימה של ההדבקה — cloner-3 מוצג כמו שיירשם למפעיל: משכפל-3. */
function importedName(suffix) {
  const m = /^(cloner|build)-(\d+)$/.exec(suffix || "");
  return m ? `${MACHINE_NUMBER_PREFIX[m[1]]}-${m[2]}` : suffix;
}
function importPreviewHtml(lines) {
  if (!lines.length) return UI.note("", "אין שורות לייבוא");
  return lines.map((l) => l.error ? UI.status("err", `${l.raw} ← ${l.error}`) : UI.status("ok", `${l.mac} ${importedName(l.suffix)}`)).join("");
}
async function previewMachineImport() {
  const body = { group_id: $("#am-pgroup").value, text: $("#am-text").value, dry_run: true };
  try { const r = await post("/machines/import", body); $("#am-preview").innerHTML = importPreviewHtml(r.preview || []); }
  catch (e) { $("#am-preview").innerHTML = UI.note("err", esc(e.message)); }
}
