/* ‏#3039 (נדב 01/12, מוקאפ 4 מחבילת 01/12): חלון "צעדים ראשונים" אחרי התקנה ו"מה חדש בגרסה" אחרי עדכון.
   חלון אחד מהמודאל הרגיל (sheet). כל מתג הוא **אותה הגדרה** שבהגדרות — החלון לא שומר שום ערך משלו, וכותב
   דרך הנתיב הקיים של אותה הגדרה (POST /settings, POST /backup-policy, PUT /monitor/settings), כך שהשינוי
   נרשם ביומן עם שם המשתמש. "דלג" משאיר הכול כמו שהוא. פעם אחת לכל מנהל ולכל גרסה (השרת זוכר, GET /welcome);
   פותחים שוב מתפריט העזרה. שרת משנה: לא מוצג (ההגדרות שייכות לראשי). */

const WELCOME = { open: false };
const WELCOME_HINT = "אפשר לפתוח שוב מתפריט העזרה";

function welcomeAllowed() { return typeof isAdmin === "function" && isAdmin() && !SERVER_CTX; }

/* כתיבה של מתג אחד דרך הנתיב הקיים. מחזיר הודעת שגיאה או "". לא זורק: הכישלון של מתג אחד אינו עוצר את השאר. */
async function welcomeWrite(how, want) {
  try {
    if (how.startsWith("settings:")) await post("/settings", { [how.slice(9)]: want ? "true" : "false" });
    else if (how === "backup") await post("/backup-policy", { enabled: want });
    else return `נתיב לא מוכר: ${how}`;
    return "";
  } catch (error) { return error.message; }
}

/* מראה החלון לפי המוקאפ: שורת המתג מודגשת, ההסבר מתחתיה. מחלקה על ה-sheet הפתוח בלבד: sheet() מאפס את className בכל פתיחה. */
function welcomeStyle() {
  const form = typeof document !== "undefined" ? document.getElementById("sheet") : null;
  if (form) form.classList.add("welcome-win");
}

function welcomeItemField(item, id) {
  const text = item.disabled_he ? `${item.text} ${item.disabled_he}` : item.text;
  return { id, type: "checkbox", label: item.label, value: !!item.on, disabled: !!item.disabled, help: text };
}

/* "צעדים ראשונים": ששת המתגים. מוניטור ומייל נפתחים אחרי סגירת החלון — למוניטור יש חלון אישור משלו, ולמייל עמוד הגדרות. */
function welcomeFirstSteps(view) {
  const items = view.items || [];
  const fields = items.map((item) => welcomeItemField(item, "w-" + item.key));
  WELCOME.open = true;
  sheet({
    title: "צעדים ראשונים",
    sub: "ImageSrv מותקן. אלה היכולות שכדאי להפעיל עכשיו. כל מתג הוא אותה הגדרה שקיימת בהגדרות, והשינוי נרשם ביומן.",
    fields, size: "narrow", submitLabel: "החל את הבחירות", cancelLabel: "דלג", hint: WELCOME_HINT,
    onSubmit: async (values) => {
      const failed = [], later = [];
      for (const item of items) {
        const want = !!values["w-" + item.key];
        if (item.disabled || want === !!item.on) continue;
        if (item.how === "monitor") { later.push(() => monitorToggle(want)); continue; }
        const error = await welcomeWrite(item.how, want);
        if (error) failed.push(`${item.label}: ${error}`);
        else if (item.key === "mail" && want) later.push(welcomeOpenMailSettings);
      }
      if (failed.length) throw new Error("לא נשמרו: " + failed.join(" · "));
      toast("הבחירות נשמרו ונרשמו ביומן");
      if (typeof loadSettingsData === "function") loadSettingsData();
      return () => { WELCOME.open = false; later.forEach((run) => run()); };
    },
  });
  welcomeStyle();
}

/* "מה חדש": כל יכולת עם `setting` מקבלת מתג אמיתי; השאר טקסט. */
function welcomeWhatsNew(view) {
  const news = view.whatsnew || { sections: [] };
  const toggles = [];
  const fields = [];
  news.sections.forEach((section, si) => {
    fields.push({ type: "section", label: section.title });
    if (section.text) fields.push({ type: "html", html: `<p class="n-help">${esc(section.text)}</p>` });
    (section.items || []).forEach((item, ii) => {
      if (item.setting) {
        const id = `n-${si}-${ii}`;
        toggles.push({ id, setting: item.setting, label: item.label, was: !!item.on });
        fields.push({ id, type: "checkbox", label: item.label, value: !!item.on, help: item.text });
      } else {
        fields.push({ type: "html", html: `<div class="n-f"><strong>${esc(item.label)}</strong>${item.text ? `<div class="n-help">${esc(item.text)}</div>` : ""}</div>` });
      }
    });
  });
  WELCOME.open = true;
  sheet({
    title: `מה חדש בגרסה ${news.version || view.version || ""}`.trim(),
    sub: "רק מה שצריך הפעלה מופיע עם מתג, והשאר כטקסט.",
    fields, size: "narrow", submitLabel: toggles.length ? "החל את הבחירות" : "סגור",
    cancelLabel: toggles.length ? "סגור" : "ביטול", hint: "אפשר לפתוח שוב: עזרה, מה חדש",
    onSubmit: async (values) => {
      const failed = [];
      for (const t of toggles) {
        const want = !!values[t.id];
        if (want === t.was) continue;
        const error = await welcomeWrite("settings:" + t.setting, want);
        if (error) failed.push(`${t.label}: ${error}`);
      }
      if (failed.length) throw new Error("לא נשמרו: " + failed.join(" · "));
      if (toggles.length) toast("הבחירות נשמרו ונרשמו ביומן");
      return () => { WELCOME.open = false; };
    },
  });
  welcomeStyle();
}

function welcomeOpenMailSettings() {
  selectPageById("settings");
  activateTab(2 + (typeof settingsSecondariesAllowed === "function" && settingsSecondariesAllowed() ? 1 : 0));
}

function welcomeShow(view) {
  if (!view || !view.mode) return;
  if (view.mode === "first_steps") welcomeFirstSteps(view);
  else if (view.mode === "whats_new") welcomeWhatsNew(view);
}

/* אחרי הכניסה: מה שמגיע למנהל עכשיו. נרשם כנראה ברגע שנפתח — "דלג", X ו-Escape כולם משאירים אותו סגור. */
async function welcomeBoot() {
  if (!welcomeAllowed() || WELCOME.open) return;
  try {
    const view = await api("/welcome");
    if (!view || !view.mode) return;
    await post("/welcome/seen", { mode: view.mode });
    welcomeShow(view);
  } catch (error) { /* חלון ברכה שלא נטען אינו סיבה לחסום את הקונסולה; אין מה להציג */ }
}

/* מתפריט העזרה: פתיחה חוזרת, בלי קשר למה שנראה. */
async function welcomeReopen(mode) {
  if (!welcomeAllowed()) return;
  try { welcomeShow(await api("/welcome?mode=" + encodeURIComponent(mode))); }
  catch (error) { toast(error.message); }
}
