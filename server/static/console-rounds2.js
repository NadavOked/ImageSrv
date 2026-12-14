/* ImageSrv -- #5029 (Part of #3898): סבב הפצה כששני סבבים פעילים (3 משכפלים על Windows, 3 על לינוקס; נדב 20/11),
   לפי המוקאפ המאושר (נדב 10/12): docs/design/apple-mockups/console-full.html, rounds2() ו-W.stopRound.

   מה הכרטיסים מראים: מוני-על (סבבים פעילים, משכפלים בסבבים, קצב כולל), "חלוקת הרשת" (פס מפוצל + מקרא), וכרטיס לכל
   סבב: התקדמות, קצב, זמן נותר, בלוקים ששודרו שוב, והמשכפלים שלו עם דיסק-דיסק, ו"עצור סבב N…" לסבב הזה בלבד.

   המקור: `ROOM.rounds[]`. **השרת עדיין לא מחזיר אותו** (S3a #5024 מנוע לכל גל, S3b #5025 הורדת one_active_broadcast;
   `PARALLEL_ROUNDS` כבוי עד הברזל) -- ולכן המסך נבנה מול החוזה הזה והוא מופיע רק כש-`ROOM.rounds` הוא מערך של שניים
   ומעלה; עד אז דף הסבב הקיים לא משתנה. needs:metal.
   סבב: {id, number?, image_name, os_he, progress_pct, throughput_bps, eta_seconds, started_at, resent_blocks,
          machines: [{mac, name, ip, state: "ok"|"err", note?, disks: [{n, pct, state: "ok"|"writing"|"failed"|"skipped"|"done"}]}]}
   עיקרון 5: ערך שלא נמדד הוא "—", לא 0; פס החלוקה מצויר רק כששני הקצבים נמדדו.
   עצירה: POST /room/close {confirm_name, round_id} -- החוזה המוצע לסבב אחד; אין הקלדת מילה (#1270). */

const R2_MBPS = (bps) => (bps == null || !(bps >= 0) ? null : Math.round(bps / 1e6));
const r2Rounds = (room) => (room && Array.isArray(room.rounds) && room.rounds.length >= 2 ? room.rounds : null);
// #5328: מספר סבב שאינו מספר סופי הוא המיקום; הוא נכנס ל-HTML (כותרת, רשימת השפעה), אז אסור שיהיה טקסט חופשי מהשרת.
const r2Num = (v) => (v != null && v !== "" && Number.isFinite(Number(v)) ? Number(v) : null);
const r2Label = (r, i) => `סבב ${r2Num(r.number) != null ? r2Num(r.number) : i + 1}`;
// #5328: אחוז הוא מספר בטווח 0..100 או null ("—"); הוא נכנס ל-style ול-aria-valuenow, אז אף פעם לא מחרוזת מהשרת.
const r2Pct = (v) => { const n = typeof v === "number" || typeof v === "string" ? r2Num(v) : null; return n == null ? null : Math.min(100, Math.max(0, n)); };
const r2Mb = (v) => (v == null ? "—" : `<bdi dir="ltr">${v} MB/s</bdi>`);
const r2Left = (s) => (s == null || !(s >= 0) ? "—" : s < 90 ? "פחות מדקה" : `~${Math.round(s / 60)} דק'`);
const r2Since = (iso) => { const t = Date.parse(iso); return iso && !isNaN(t) ? clockNow(t) : "—"; };   // #1933: the server's clock zone, not the browser's
const r2Bar = (pct, kind = "") => { const p = r2Pct(pct) ?? 0; return `<div class="bar ${kind}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${p}"><i style="--w:${p}%"></i></div>`; };
/* שורת המשנה של כותרת החדר כששני סבבים פעילים; נכנסת כ-HTML ב-objHeader, ולכן כל שדה של השרת מוברח (#5328). */
const r2Sub = (rounds) => rounds.map((x, i) => `${esc(r2Label(x, i))} · ${esc(x.os_he || x.image_name || "—")} · ${(x.machines || []).length} משכפלים`).join("  ·  ");

/* דיסק אחד: אחוז; נכשל = אדום מלא; דולג (אדום שלא נכתב) = "דולג"; לא דווח = "—" */
function r2Disk(d) {
  const bad = d.state === "failed" || d.state === "skipped";
  const kind = d.state === "failed" ? "err" : d.state === "skipped" ? "err" : d.state === "done" || r2Pct(d.pct) === 100 ? "ok" : "";
  const text = d.state === "failed" ? "נכשל" : d.state === "skipped" ? "דולג" : r2Pct(d.pct) == null ? "—" : `${r2Pct(d.pct)}%`;
  return `<div class="dsk${bad ? " bad" : ""}"><span>דיסק ${esc(d.n)}</span>${r2Bar(bad ? 100 : d.pct, kind)}<b>${esc(text)}</b></div>`;
}
function r2Machine(m) {
  const red = m.state === "err", disks = Array.isArray(m.disks) ? m.disks : [];
  const bad = disks.filter((d) => d.state === "failed");
  const sub = red ? (m.note || (bad.length ? `דיסק ${bad[0].n} אדום — נכשל בכתיבה; השאר ממשיכים` : "דורש בדיקה")) : (m.ip ? `<bdi dir="ltr">${esc(m.ip)}</bdi>` : "כתובת לא ידועה");
  return `<div class="mach${red ? " err" : ""}" data-mac="${esc(m.mac || "")}"><div class="mt"><span>${esc(m.name || m.mac)}</span>${red ? UI.pill("err", bad.length > 1 ? `${bad.length} דיסקים אדומים` : "דיסק אדום") : UI.pill("ok", "מחובר")}</div>`
    + `<div class="ms">${red ? esc(sub) : sub}</div><div class="dsks">${disks.map(r2Disk).join("")}</div></div>`;
}
function r2Card(r, i, canStop) {
  const label = r2Label(r, i), n = (r.machines || []).length;
  const stats = `<div class="rnd-stats"><div><b>${r2Pct(r.progress_pct) == null ? "—" : `${r2Pct(r.progress_pct)}%`}</b>התקדמות${r2Bar(r.progress_pct)}</div><div><b>${r2Mb(R2_MBPS(r.throughput_bps))}</b>קצב</div><div><b>${r2Left(r.eta_seconds)}</b>נותר</div><div><b>${r.resent_blocks == null ? "—" : esc(r.resent_blocks)}</b>בלוקים שודרו שוב</div></div>`;
  const acts = canStop ? `<button class="btn sm danger" type="button" onclick="r2Stop(${i})" data-testid="r2-stop-${i}">עצור ${esc(label)}…</button>` : "";
  return UI.card({ title: `${label} · ${r.image_name || "—"}`, small: `${r.os_he || ""}${r.os_he ? " · " : ""}${n} משכפלים · התחיל ${r2Since(r.started_at)}`, acts, cls: "c12",
    body: `${stats}<div class="rgrid">${(r.machines || []).map(r2Machine).join("")}</div>` });
}
function r2Split(rounds) {
  const rates = rounds.map((r) => R2_MBPS(r.throughput_bps));
  if (rates.some((v) => v == null)) return UI.note("info", "קצב הסבבים עוד לא נמדד, ולכן אין חלוקה להציג. הוא יופיע אחרי המעבר הראשון של כל סבב.");
  const aria = rounds.map((r, i) => `${r2Label(r, i)}: ${rates[i]} MB/s`).join(", ");
  const cols = ["var(--clr-action)", "var(--clr-muted)"];
  return `<div class="split" role="img" aria-label="${esc(aria)}">${rates.map((v, i) => `<i style="flex:${v || 0.001};background:${cols[i % 2]}"></i>`).join("")}</div>`
    + `<div class="legend-r">${rounds.map((r, i) => `<span><i style="background:${cols[i % 2]}"></i>${esc(r2Label(r, i))} · ${r2Mb(rates[i])}</span>`).join("")}</div>`;
}
/* דף הסבבים: כשהשרת מחזיר שני סבבים ומעלה. */
function rounds2Html(rounds, totalCloners) {
  const canStop = typeof roomOperator === "function" && roomOperator();
  const inRounds = rounds.reduce((a, r) => a + (r.machines || []).length, 0);
  const rates = rounds.map((r) => R2_MBPS(r.throughput_bps)), total = rates.some((v) => v == null) ? null : rates.reduce((a, v) => a + v, 0);
  const kpis = `<div class="c12 kpis">${UI.kpi({ cls: "info", label: "סבבים פעילים", value: String(rounds.length) })}`
    + UI.kpi({ label: "משכפלים בסבבים", value: totalCloners ? `${inRounds} / ${totalCloners}` : String(inRounds) })
    + UI.kpi({ cls: "info", label: "קצב כולל", value: total == null ? "—" : total, unit: total == null ? "" : "MB/s", sub: total == null ? "<b>לא נמדד</b>" : "" }) + `</div>`;
  const split = UI.card({ title: "חלוקת הרשת", small: "המוח מחלק את הרשת בין הסבבים, והשרת לא חונק אותה", cls: "c12", body: r2Split(rounds) });
  return kpis + split + rounds.map((r, i) => r2Card(r, i, canStop)).join("");
}
/* עצירת סבב אחד: חלון ה-danger הרגיל (sheet + impactList), בלי הקלדת מילה. הסבב השני לא נעצר. */
function r2Stop(i) {
  const rounds = r2Rounds(typeof ROOM !== "undefined" ? ROOM : null), r = rounds && rounds[i];
  if (!r) { toast("הסבב לא נמצא — רעננו את המסך"); return; }
  const label = r2Label(r, i), other = rounds.filter((_, k) => k !== i).map((x, k) => r2Label(x, rounds.indexOf(x))), n = (r.machines || []).length;
  sheet({ title: `לעצור את ${label}?`, sub: `${r.image_name || "—"} · ${n} משכפלים`, danger: true, submitLabel: `עצור ${label}`,
    note: impactList([["b", `${n} מחשבים באמצע כתיבה, הדיסקים שלהם יישארו חלקיים`], ["ok", `${other.join(", ")} ממשיך כרגיל והמשכפלים שלו לא נעצרים`],
      ["w", "אפשר להתחיל סבב חדש עם המשכפלים של הסבב הזה מיד"], ["ok", "לא נמחק שום דבר מהספרייה"]]),
    onSubmit: async () => { await post("/room/close", { confirm_name: r.image_name, round_id: r.id }); toast(`${label} נעצר`); await loadDeploy(); } });
}
