# ImageSrv — ממשקי הנתונים: המוח והחלטות המשתמש

> חלק מ-[`interfaces.md`](interfaces.md) (התוכן והמספור הם של המסמך המפוצל, #2579). מספרי הסעיפים לא השתנו, וכל הפניה ל-"סעיף N" ול-"§N" נשארת נכונה.


## 50. ערוץ אחד שבו המוח שואל את המשתמש (‏#3654, אפיק #3653, הכרעת נדב 18/11)

יש שני מחליטים בלבד: **המוח**, והמשתמש בדברים מסוימים. הערוץ הוא המנגנון היחיד של "המשתמש": כלל של המוח מגיש
שאלה, אדם מכריע, התשובה נרשמת ב-`brain_decisions` יחד עם ההחלטה של המוח, ובלי תשובה חוזרת ברירת המחדל הבטוחה.
הקוד: ‏`server/brain/ask.py` (הכותב היחיד של `brain_asks`); הכלל בקטלוג: ‏`K14`. **הערוץ אינו מעביר אף שאלה קיימת**
(`interrupt`, ‏`drawergate`, ‏`shrinkoffer`, ‏`bootorphans`, ‏`hold`, ‏`lcraw` ממשיכות כמו קודם) ואינו מחליט מתי לשאול.

**השאלה (`ask.Spec`)** — נבדקת בבנייה (`ValueError`), לא מול מפעיל:
- ‏`point` — מזהה הקטלוג של הכלל ששואל (‏`A11`...). הוא ה-`rule` של השורות ב-`brain_decisions`.
- ‏`title_he`, ‏`options` — 2 עד 8 אפשרויות `{id, label_he, destructive, verb_he, consequence_he, outcome_he}`, מזהים `[a-z][a-z0-9_]*` שונים זה מזה. **מוקאפ 18/11:** ‏`label_he` עד **36 תווים**; ‏`verb_he` (עד 24) הוא מה שכתוב על הכפתור האדום ("מחיקת המידע") ו**חובה באפשרות הרסנית**, ובאחרות ריק = "אישור"; ‏`consequence_he` (עד 120) = ההשלכה שמוצגת כשבחרו בה, **חובה באפשרות הרסנית**; ‏`outcome_he` = מה קורה אחרי שנבחרה ("הדיסק לא ייכתב"), לא חובה. מעל חמש אפשרויות כל מסך מצייר שתי עמודות (`columns` = 2 בשאלה; `TWO_COLUMNS_FROM`). הפרות נדחות בבנייה (`ValueError`).
- ‏`safe_default` — מזהה אפשרות ו**אינה הרסנית, בהגדרה**: `Spec` שברירת המחדל שלו הרסנית נדחה.
- ‏`ttl_s` — תקרת המתנה, 60 עד 86400 שניות. **אין שאלה בלי תקרה, ואין שאלה שמחכה לנצח.**
- ‏`who` — מי רשאי לענות: ‏`admin` (קונסולה) ו/או `machine` (מי שליד המסך של המכונה שהשאלה עליה; אין שם משתמש מחובר).

**מצבים** (`brain_asks.state`): ‏`open` → ‏`answered` | ‏`expired` | ‏`cancelled`. שאלה פתוחה אחת לכל (נקודה, ישות, סבב) —
קריאה חוזרת ל-`open_ask` מחזירה את הקיימת. **המצב נשמר ב-DB, ושאלה פתוחה שורדת הפעלה מחדש של השרת.**

**מה נרשם ב-`brain_decisions`** (`action = ASK`, ‏`rule = point`, הישות והסבב של השאלה):
| `verdict` | מתי | ‏`outcome` |
|---|---|---|
| ‏`ASKED` | השאלה נפתחה | "הוגשה למשתמש; ממתינה לתשובה" (**לא** NULL: אחרת `memory` היה סוגר אותה כ"השרת הופעל מחדש" כשהיא עוד חיה) |
| ‏`ANSWERED` | אדם ענה | "‏<מי> ענה: <האפשרות>"; ב-`reason` גם התפקיד |
| ‏`EXPIRED` | עברה התקרה בלי תשובה | "לא נענתה; בוצעה ברירת המחדל הבטוחה: …". **פקיעה אינה תשובה**: אין שורת `ANSWERED` |
| ‏`CANCELLED` | הכלל ששאל משך את השאלה | "בוטלה: <סיבה>" |

**מה הכלל שמחכה לשאלה עושה** (`ask.resolution`): ‏`answered` → מה שנבחר, ‏`by_user=true`; ‏`expired`/`cancelled` → ברירת
המחדל הבטוחה, ‏`by_user=false`; ‏`open` → ‏`option=null` (ממתינים); שאלה שאינה קיימת → ‏`None`, **לא** ברירת מחדל. אפשרות
הרסנית מוחזרת **רק** כש-`by_user=true`. ברירת מחדל שנשמרה הרסנית או לא מוכרת (שורה פגומה) אינה מבוצעת (`option=null`).
‏`ask.open_ask` מחזיר `None` כשהכתיבה נכשלה: הקורא אינו ממתין לתשובה ופועל כמו כשאין תשובה.

**התשובה** (`ask.answer`) היא אפשרות אחת מהרשימה — בלי טקסט חופשי ובלי "הקלד שם" (הכרעת נדב, מוקאפי 10/10). שגיאות בשם
(`AskError`): ‏`unknown` 404, ‏`closed` 409 (נענתה, פקעה או בוטלה — תשובה מאוחרת אינה נקלטת ואינה דורסת), ‏`forbidden` 403
(התפקיד אינו ב-`who`), ‏`bad_option` 400. שני עונים בבת אחת: בדיוק אחד נקלט (`UPDATE` מותנה במצב `open` ובתקרה).

**פקיעה:** ‏`ask.expire_due` — מהשעון של השרת (באותה לולאת רקע של החדר), ובנוסף בכל פתיחה, תשובה וקריאה. לעולם אינו זורק.

**הנתיבים** (‏`server/brain/ask_api.py`). הקונסולה — מנהל בלבד (`console_only`: משתמש הפצה ומי שאינו מחובר — 403/401):
- ‏`GET /api/console/brain/asks` → ‏`{"open": [שאלה...], "recent": [שאלה...], "history": {...}}` — הפתוחות (הישנה ראשונה), ועד 20 שנסגרו (החדשה ראשונה, לפעמון), וההיסטוריה של דף "שאלות המוח" (הכרעת נדב 18/11: **30 יום**). פקיעה נקראת גם כאן, לא רק בשעון. ‏`history` = ‏`{"items": [שאלה...], "total", "days", "today": {"answered", "expired"}}`: החדשה ראשונה, עד 500; ‏`total` = כמה נסגרו בטווח **בלי** הסינון ("מוצגות 9 מתוך 14"); ‏`today` = מאז חצות לפי שעון השרת. פרמטרים: `days` (1-30), `state` (`answered`/`expired`/`cancelled`), `who` (`admin`/`machine` = מי ענה, `none` = אף אחד: פקעה או בוטלה), `kind` (סוג הישות), `q` (נוסח, ישות, מי שענה), `limit`. **ערך שאינו מוכר = 400**, לא "הכול". שאלה שנסגרה לפני יותר מ-30 יום נמחקת (ההחלטה נשארת ב-`brain_decisions`). בכל שאלה בהיסטוריה גם `closed_note_he` (למה בוטלה; `null` באחרות).
- ‏`POST /api/console/brain/asks/{id}/answer` ‏`{"option": "<id>"}` → השאלה כפי שנסגרה. ‏400 (אפשרות חסרה או שאינה ברשימה),
  ‏404, ‏409 (כבר נענתה/פקעה/בוטלה — תשובה מאוחרת אינה נקלטת ואינה דורסת). ה-`answered_by` הוא שם המשתמש.

המכונה — פורט הסוכן, ‏`POST /api/v1/agent/ask-answer` ‏`{"mac", "ask_id", "option"}`: שער הזהות (MAC מול חכירת ה-DHCP, ‏`ask-answer`),
מכונה רשומה בלבד (403 `unknown_mac`), **רק שאלה על המכונה עצמה** ורק כש-`who` כולל `machine` (403 `forbidden`; נבדק לפני
"נסגרה", כדי שמי שאינו בעל השאלה לא ילמד את מצבה). ‏400 `bad_mac`/`bad_answer`/`bad_json`, ‏409 `closed`, ‏200 `{"ok": true, "ask": {...}}`.
‏`answered_by` = ה-MAC, ‏`answered_role` = `machine`. הגוף עובר את תקרת הגודל והעומק של שאר נתיבי ה-JSON של הסוכן.

**שאלה** (`view`, אותו מבנה בשני הכיוונים): ‏`id`, ‏`point`, ‏`title_he`, ‏`detail_he`, ‏`options[{id, label_he, destructive, verb_he, consequence_he, outcome_he}]`, ‏`columns` (1 או 2), ‏`ttl_s`,
‏`safe_default` + ‏`safe_default_he`, ‏`who`, ‏`entity {kind, key}` (או `null`), ‏`round_id`, ‏`mode`, ‏`state` + ‏`state_he`,
‏`created_at`, ‏`expires_at`, ‏`expires_in_s` (רק לפתוחה), ‏`answer` + ‏`answer_he`, ‏`answered_by`, ‏`answered_role`, ‏`closed_at`.
**הנוסח והכפתורים מהשרת**: אותו טקסט בכל מסך.

**פירוט בשאלה** (#3673, מוקאפ מאושר 20/11, `.ba-rows`): ‏`rows` = `null` (אין) או ‏`{title_he, cols[], rows[[תא...]], more_he}`; תא =
‏`{text, style, tone, sub, sub_style, arrow}` (‏`style`/`sub_style`: ריק / `mono` / `ltr`; ‏`tone`: ריק / `warn` / `bad`). הכלל מצרף אותו
ב-`ask.open_ask(..., rows=ask.Rows(...))`; נשמר ב-`brain_asks.rows_json` (סכמה 27) ועובר גם ב-hello. **תצוגה בלבד**: הפעולה היא האפשרות
שנבחרה, ופירוט פגום (שנשמר או שנשלח) אינו עוצר שאלה אלא מוצג בלעדיו. מגבלות, נבדקות בבנייה: עד 4 עמודות ו-5 שורות (השאר נאמר ב-`more_he`,
לא נעלם), תא עד 60 תווים, כותרת עד 36, הערת תחתית עד 120.

**תשובת ה-hello** (סעיף 3) נושאת `asks` לכל מכונה **מוכרת**: ‏`[שאלה...]` = נקרא (גם ריק: אין), ‏`null` = **לא נקרא**
(כשל, או קריאה-בלבד) — המסך משאיר מה שיש לו ואינו מסיק "אין שאלה". לכל שאלה נוספים ‏`effective` (מה לבצע: `null` כל עוד פתוחה;
אחרי תשובה — מה שנבחר; אחרי פקיעה או ביטול — **ברירת המחדל הבטוחה, לעולם לא הרסנית**) ו-`by_user`. שאלה שנסגרה נשארת ברשימה
רבע שעה (`RECENT_CLOSED_S`), כדי שמסך שעוד מחכה ילמד מה קרה. סוכן ישן מתעלם מהשדה; שרת ישן אינו שולח אותו, והסוכן משאיר את הרשימה.

**הסוכן** (`agent/lib/core/ask.sh`): ‏`ask_keep` שומר את `asks` ב-`$RUN_DIR/asks.json` מכל תשובת hello (הלולאה הראשית ו-
`attended_keep`); ‏`ask_state N` → ‏`open` | ‏`answered X` | ‏`expired X` | ‏`cancelled X` | ‏`gone` (הרשימה נקראה ואינה כוללת אותה) |
‏`unknown` (אף רשימה לא נקראה) — **שני האחרונים אינם החלטה**, והקורא נשאר בברירת המחדל שהייתה לו; ‏`ask_answer N option` שולח
תשובה (‏0 = התקבלה, ‏2 = ‏409: נסגרה לפני כן — **אינו כשל**, ה-hello הבא אומר מה קרה; ‏1 = לא הגיעה); ‏`ask_wait N ceiling [prompt]` ממתין
להכרעה בדופק `attended_hello` (והקונסולה רואה "ממתין למפעיל").

**הקונסולה** (מוקאפ מאושר 18/11, `lab/design-ask-1118`; `server/static/brain_asks.js` + `brain_asks_page.js`; שרת משנה מחוץ להיקף):
- **דף "שאלות המוח"** בעץ, מתחת ל"סבב הפצה", עם מספר הפתוחות. לשונית "פתוחות": הסבר, ארבעה KPI, טבלה לפי הזמן שנשאר (פס וספירה חיה), ברירת
  המחדל ו"ענה". לשונית "היסטוריה": 30 יום, חיפוש (בדפדפן, כולל שם המכונה), סינון לפי תוצאה / מי ענה / על מה / טווח (נוסעים לשרת), ומגירת פרטים
  עם ציר זמן. שאלה שפקעה מוצגת "פקעה", לא כתשובה; כשל קריאה אומר "לא הצלחנו לקרוא" (ואם יש רשימה ישנה — כמה זמן היא ישנה), לא "אין שאלות".
- **חלון התשובה** (`sheet()`): הספירה, ברירת המחדל מסומנת מראש (אף פעם לא הרסנית), ההשלכה נפתחת רק כשבחרו באפשרות הרסנית, והכפתור אדום ונושא את
  `verb_he` של האפשרות. אין הקלדת מילה. שאלה שנסגרה מתחת לחלון סוגרת אותו ואומרת מה קרה.
- **הפעמון:** סעיף "שאלות מהמוח" (הפתוחות בלבד, עם "ענה") וכפתור "לכל שאלות המוח".

**הדיאלוג בגואי של המכונה** (מוקאפ שנדב אישר 18/11, `lab/design-ask-1118/native-ask.html`; ‏`native-gui/src/brain_ask.c`,
‏`screens_brain_ask.c`): ‏`ask_keep` שומר גם את רגע הקריאה בשעון **של המכונה** (`$RUN_DIR/asks.at`), ו-`ask_gui_records` מעתיק את
השאלות לקובץ המצב **בכל מסך** (דרך `gui_hello_state`) — ‏`bask=` / ‏`bask_opt=` (סעיף ה-guistate למעלה). הגואי מציג שאלה פתוחה עם
הספירה עד ברירת המחדל, ברירת המחדל מסומנת, ומקלדת: חיצים (בשתי עמודות גם ימינה/שמאלה), ‏1–8, ‏Enter — **בלי הקלדת מילה**. אפשרות
הרסנית שנבחרה הופכת את הכפתור לאדום עם `verb_he`, ו-`consequence_he` מופיע מתחת לתווית שלה. ‏Enter פולט `brain-ask|<id>|<option>`;
הגשר (`ask_gui_answer`, בלי כניסה — `machine` הוא מי שליד המסך) שולח רק לשאלה שהרשימה האחרונה מכירה ורק אחת מהאפשרויות שלה.
‏200 — התשובה של השרת על השאלה (`ask` בתשובה, נסגרה כ-answered) מחליפה אותה ב-asks.json מיד (`ask_took`), והמסך אומר "נרשמה" **ממה
שהשרת אמר**, לא ממה שנשלח. אחרי שנסגרה: נרשמה כאן / נענתה בקונסולה על ידי X / פקעה (בוצעה ברירת המחדל) — 5 שניות או Enter, ואז
**לא מוצגת שוב**. שאלה שנסגרה ולא הוצגה פתוחה במסך אינה קופצת כתוצאה; שאלה שבוטלה יורדת מהמסך (הודעה קצרה). השאלה ממתינה מאחורי חלון
שאדם באמצעו (כיווץ, שאלת סוכן, אישור, SMART, ביטול דיסק, סוף משימה, כפתור ההפעלה), ואינה מוצגת במסכי השיכפול המקומי.
**שורת המכונה במוקאפ ("CLONE-02 · מגירה 2 · WDC WD5000AAKX") אינה בסכמה:** שאלה על מכונה היא `entity` = ‏(`machine`, ‏mac) בלבד, ולכן
השורה העליונה היא "שאלה מהמוח" ושם המכונה (כמו בכותרת) — בלי מגירה ובלי דגם, ובלי שדה חדש.

## ‏#3655 (אפיק #3653) — הקצב שהדיסקים נדרשים לכתוב וגבולות הבקר: המוח מחליט, המנוע מבצע

`server/brain/writerate.py`. שני כללים, שניהם בצל (`brain_veto_mode`, כמו שאר כללי "המוח מחליט, השרת מבצע"), ובשניהם הספים לא
השתנו:

- **`K-WRITE` (S3), `WRITE_BASE`:** `--write-kbps` של מחיצה = הבדיקה האיטית שנספרה × `writerate.MARGIN` (0.9), לא מתחת לרצפה
  (`write_floor`, MB/s). בדיקה שלא נמדדה = הרצפה (`FLOOR`). דיסק שפיגר בגל חתיכות קודם (`chunk_rate.write_history`) אינו נספר, כל עוד
  נשאר דיסק בלי היסטוריה; כשלכולם יש, מוחרג רק מי שהתקרה שלו (מה שכתב × המרווח) מתחת לקצב הבדיקה האיטית (`writerate.left_out`).
  פסק: `PACE` או `FLOOR`. הראיות: הבדיקות, הרצפה, המרווח, ומי הוחרג (`behind[serial]=check ..MB/s, wrote ..MB/s in <גל>`).
- **`K-RATE-BOUNDS` (S4), `FEEDBACK_BOUNDS`:** `--rate-min` / `--rate-max` / `--rate-cap` של `chunkcast send` (פסק `SET`, והדגלים ב-`reason`).
  `--rate-max` = `writerate.RATE_MAX_FACTOR` (2) × `--write-kbps`, או המקסימום ש-K8 למד (`write_ceiling`) כשהוא גבוה יותר;
  `--rate-cap` רק במעבר מלא של מחיצה ורק כשהוא מעל `--rate-max`.

**המנוע (`ChunkEngine`) אוסף עובדות ומבצע:** מה כל דיסק מדד בבדיקת הכתיבה, ההיסטוריה שלו, והדגלים. `chunksend.WRITE_MARGIN` ו-
`chunksend.FEEDBACK_MAX_FACTOR` (וגם `chunk_rate.WRITE_MARGIN`, העותק השני של אותו 0.9) הוסרו, לא אליאסים. `chunksend.feedback_bounds`,
`feedback_grow_cap` ו-`probe_write_kbps` נשארו רק כהאצלה למוח, כי `brain.waveeta` (K3) קורא את אותם מספרים דרכם.

**אין החלטה = לא ממציאים:** כלל שנפל מחזיר `None` ושורת `UNDECIDED` אחת לגל. `--write-kbps` הוא אז הרצפה, והבקר ננעל על מה שהתבקש
(`--rate-min` = `--rate-max` = `--write-kbps`, או `--kbps` בלי קצב כתיבה), בלי `--rate-cap`. K8 (`chunk_rate.write_rate`) ממשיך להחליט על
ה-`--write-kbps` הסופי מעל הבסיס. הרישום: `ChunkEngine.brain_conn` (`server.app`); `None` (בדיקות) = אותן החלטות, בלי רישום.

## ‏#3655 (אפיק #3653) — רצפת הכתיבה לדיסק וציפיית ה-HDD: המוח מחליט (S34)

`server/brain/floorrule.py`, כלל `K-FLOOR` (`WRITE_FLOOR`), בצל. לכל דיסק, בהשלמה (`hdd_policy.RepairFloor.for_disk` -> `decision`):

| דיסק | פסק | רצפה |
|---|---|---|
| מקור, או דיסק שאינו HDD (`rotational` 0, או לא נקרא) | `FROM_SETTING` | `writecheck_min_mbps`, או `DEFAULT` (50) כשחסרה או פגומה (10-500) |
| HDD כיעד, `hdd_support` כבוי | `REFUSED` | אין: נדחה לפני כתיבה, עם `hdd_policy.REFUSED` |
| HDD כיעד, מתג דלוק, יש גל | `LEARNED` | חצי (`EXPECT_MARGIN`) מחציון `WINDOW` (10) הגלים האחרונים של אותו serial ודגם (`drive_rates`), לפחות 1 |
| HDD כיעד, מתג דלוק, אין גל | `ESTIMATE` | `INITIAL_MBPS` (20): הערכה, לא מדידה |

החלטה לדיסק נרשמת ב-`brain_decisions` (`entity` = `disk`/serial, ראיות: תפקיד, `rotational`, ההגדרה, המתג). קריאת הרצפה הכללית (`writefloor.mbps`,
נשאלת ב-hello ובמניפסט) היא אותו כלל (`floorrule.setting_floor`) אבל אינה נרשמת. `DEFAULT`/`MINIMUM`/`MAXIMUM` ו-`INITIAL_MBPS`/`EXPECT_MARGIN`/`WINDOW`
עברו מ-`writefloor.py` ומ-`hdd_policy.py` למוח והוסרו משם. **אין החלטה** (הכלל נפל) = הרצפה `DEFAULT` של דיסק מוצק, ושורת `UNDECIDED` אחת לדיסק. הסף
שהסוכן אוכף (`writecheck.sh`) לא השתנה; `DEFAULT` ו-`INITIAL_MBPS` הם התאומים של `WRITECHECK_MIN_MBPS` ו-`HDD_ESTIMATE_MBPS` שם, וטסט משווה את הראשון.

## ‏#3655 (אפיק #3653) — הלמידה שכותבת הגדרות: המוח מחליט (S37)

`server/brain/learnset.py`, כלל `K-LEARN`, בצל. עד כאן `learn/tuning.py` החליט לשנות הגדרה וכתב אותה ל-`settings` ול-`learning_changes` בלי שהמוח ידע. עכשיו:

- **`LEARN_RUN`** (`RUN_DONE` / `RUN_SHORT`): הסבב למד כשהגיעו `REQUIRED_WAVES` (2) גלים עם ראיה; אחרת לא משנים דבר ("לא נלמד: 1 מתוך 2").
- **`LEARN_SETTING`** (`RAISE` / `UNCHANGED`), לכל אחת משתי ההגדרות: `writecheck_min_mbps` = הנמוך מבין `FLOOR_OF_MEDIAN` (0.5) × חציון הדיסקים, `drive_rates.MARGIN` × הדיסק
  האיטי והזרם שהשרת מדד, עד `floorrule.MAXIMUM`; `learned_start_mbps` = הקצב שכל הגלים עמדו בו, מעוגל מטה, בלי אבדן מעל `LOSS_DOWN_RATIO`. **רק כלפי מעלה**, עד `MAX_STEP`
  (1.5) מהערך הנוכחי בסבב אחד; "לא מעל הנוכחי" הוא `UNCHANGED`. סינון המדידות (`measurement_sane`): לא מעל מה שהקישור מסוגל לו, ולא מעל `MODEL_OUTLIER` (3) מחציון הדגם.

**הרישום:** `entity` = `settings`/שם ההגדרה (או `learning_run#N`), `round_id` = הגל האחרון של הסבב, והראיות (חציון, האיטי, הזרם, הצעד). ההחלטה נרשמת **לפני** הכתיבה; אחריה נסגרת
התוצאה: `נכתב: learning_changes#N, <קודם> -> <חדש>`, `לא נכתב דבר: ההגדרה נשארה כמות שהיא`, או `לא נכתב: הסבב נסגר בתהליכון אחר`. **אין החלטה** (הכלל נפל) = לא משנים את ההגדרה, ושורת
`UNDECIDED` אחת לכל הגדרה (סבב ש"אין החלטה" על הכרעתו = לא למד). `tuning.py` אוסף את הראיות (מה כל גל מדד) ומבצע (הכתיבה, היומן, ה-`revert`); `FLOOR_OF_MEDIAN`, `MAX_STEP` ו-`MODEL_OUTLIER`
הוסרו משם. `tuning.REQUIRED_WAVES` נשאר שם אחד לתצוגה (`console/api.py`).

## ‏#3659 (אפיק #3653) — ניתוב ההשלמה: סף, מכסה ו"איטי משלים", המוח מחליט (S10, S11, S12)

`server/brain/repairrule.py`, כלל `K-REPAIR` (`REPAIR_PLAN`), בצל. עד כאן `THRESHOLD` (2) ו-`MAX_REPAIRS` (5) היו קבועים ב-`rounds/repair.py`, ו-`slow_reason` ישב שם:

- **S10:** `MULTICAST_MIN` (2): חתיכה שחסרה ל-2 מחשבים ומעלה משודרת שוב לכולם (`--chunks-file`), וחתיכה שחסרה למחשב אחד יורדת אצלו ב-HTTP Range. הפצה ישירה (#3161, אין קובץ בשרת):
  `threshold(direct=True)` = 1, וכל מה שחסר חוזר מהמקור במולטיקאסט.
- **S11:** `MAX_ROUNDS` (5): דיסק שעדיין חסר אחרי 5 סבבי השלמה נכשל, בשמו (`exhausted`, `exhausted_text`) -- גם בנתיב של מאחר שהמחיצה נסגרה בלעדיו (`ChunkEngine._answer`). **המוח קובע את המכסה:
  אין "כמעט"** (עיקרון 5).
- **S12:** `slow_reason`: דיסק שפיגר במעבר הראשון (`wrote = asked × taken / (taken + skipped) < floor`) משלים ואינו נכשל; נרשם ב-`Plan.slow` ובשורת יומן.

`repair.plan` רק חותך טווחים לפי הסף שקיבל (`threshold=None` = של המוח) ומפיל לפי המכסה; `ChunkEngine` מעביר את `threshold(direct)` ומוסר את התוכנית. **כל תוכנית (מחיצה x סבב) נרשמת ב-`brain_decisions`**
(`entity` = `round`/מזהה הגל), פסק `PLAN` / `DONE` / `EXHAUSTED`, ובראיות: הסף, המכסה, `direct`, כמה מחשבים, חתיכות במולטיקאסט, מי מוריד, כמה נכשלו ומהם מהמכסה, וכמה איטיים. `off` מחליט ואינו רושם.
`THRESHOLD` ו-`MAX_REPAIRS` **הוסרו**, לא אליאסים. `repair.slow_reason` נשאר כהאצלה של שורה אחת כי `brain.joinwatch` (B41) קורא דרכו. **לא הודלקו** `brain_peer_mode` ו-`brain_carousel`.

**S14 (`ChunkEngine._answer`, `REPAIR_ANSWER`).** מה עונים למשכפל שדיווח על מעבר: `ANSWER_RECEIVE` (להאזין למעבר של הסבב הנוכחי), `ANSWER_FETCH` (להוריד בעצמו: מי שבתוכנית `fetch`, או מאחר שהמחיצה
נסגרה בלעדיו -- האיחוד של מה שחסר, סבב `rnd + 1`), `ANSWER_DONE`, או `ANSWER_WAIT` (`poll` 2, ועם `whole` / `others` כמו קודם). ההחלטה במוח (`repairrule.judge_answer`); המנוע אוסף את העובדות (מה חסר לו,
התוכנית) ובונה את התשובה, ומכשיל בשמו מאחר שהמכסה נגמרה (S11). **תשובה ממתינה אינה נרשמת** (נשאלת בכל דופק); שאר התשובות נרשמות פעם אחת לכל (גל, מחשב, תשובה, מעבר), `entity` = `machine`/mac.
**אין החלטה = `wait`** (ושורת `UNDECIDED` אחת). **S17 (carousel)** כבר במוח: `brain.carousel` (B7, B12, B47) מחליט, ו-`ChunkEngine` רק מקבל את התוכנית שהוא מחזיר; `brain_carousel` כבוי ולא הודלק.

### Chunk-pass loss_shape (#3514)

On an ended receive pass, optional `loss_shape` carries the receiver's final stdout JSON summary.
`k=32`; `chunks` counts distinct observed chunks (first slot lifetime), `packets` their expected data packets,
`lost` missing originals and `longest` the longest consecutive gap within one chunk. `groups` counts affected
(chunk, group) pairs. `masks` contains up to 128 triples [chunk index, zero-based group, unsigned missing mask].
Bit i means packet group*32+i was missing. Its population count is loss in that group. Excess detail,
entirely unseen chunks and absent reports are unknown. The server compares identities only with complete coverage.

An explicit `--fec` on the sender appends one type-4 packet per group after each compressed frame.
It has the DATA header with the group index in the sequence field and 1440 XOR bytes (zero-padded tail).
The receiver requires `--fec` and a verified BLAKE3 list to repair. Reconstructed frames enter the normal
XXH64/BLAKE3 verifier and durable-write path. No negotiation or automatic enablement.

## 51. שער המעבר מצל לאכיפה: מדידה לכל כלל (‏#3563, אפיק #3653)

`GET /api/console/brain/shadow-gate` (מנהל; משתמש הפצה 403). **קריאה בלבד, ואינו מעביר שום כלל**: המוח מציע, והמעבר ל-`enforce` הוא החלטה של אדם. התשובה: `{thresholds: {min_samples, min_agreement_pct}, rules: [...], ready_for_canary: [rule, ...]}`. לכל כלל: `rule`, `mode` (`shadow`/`enforce`, לפי השורה האחרונה), `state`, `reasons`, `shadow_rows`, `measured`, `unmeasured`, `samples`, `agreement_pct` (`null` כשלא נמדד דבר), `last_at`. **`state`:** `READY` (מוכן ל-canary: המלצה בלבד), `NOT_READY` (`reasons`: `few_samples` ו/או `low_agreement`), `NOT_MEASURED` (אין אף שורת צל עם `matched`), `ENFORCE` (כבר אוכף; השער אינו חל). **הסכמה** = שורות צל עם `matched = 1` חלקי שורות צל עם `matched` (0/1). **`matched = NULL` (לא נמדד, כולל החלטה בלי `outcome`, #3750) אינו הסכמה**: לא במונה ולא במכנה, ונספר ב-`unmeasured`. **`samples`** = אירועים בלתי תלויים: שורות באותו `round_id` הן דגימה אחת. הספים הם הגדרות (`brain_gate_min_samples`, `brain_gate_min_agreement`, אחוזים, `GET/POST /api/console/settings`); ערכי ההתחלה 30 ו-90 הם הערכה ולא נמדדו. הקריאה דרך `memory.rule_tally`, כמו כל קריאה של `brain_decisions`. **לא נבנה:** canary, rollback, replay, ובדיקת זמן גל ושיעור כשל.

### Receiver rate proposals (#3564)

At chunk-wave completion the brain records a shadow `REPRESENTATIVE_RECEIVER` decision scoped to this wave. Evidence includes the requested cap (`asked_bps`), observed wire rate (`sent_bps`), and mean durable first-pass compressed bits/s per drawer by MAC. A complete eligible wave gets a lower-quartile `proposed_bps`, a `limiting_mac` and strictly slower `leave_behind` MACs. Incomplete measurements yield NOT_MEASURED. Interrupted or small waves yield UNDECIDED. No sender or future roster consumes these proposals.

The companion `RECEIVER_SPEED_STREAMS` shadow decision (#3565) carries the same wave evidence and eligibility. Its `fill` list contains MACs below 8,000,000 bit/s. Other MACs form `streams.slow`, `streams.medium` and `streams.fast`, equal-width bands ending at one third, two thirds and all of the fastest observed rate (inclusive upper bounds). Each MAC occurs once. Empty bands need no sender.
