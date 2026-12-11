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

**‏#2976 (הכרעת נדב 12/11, 15/11): שאלת חלוקת המקום של המשכפל (#1898) היא גם שאלה בערוץ הזה.** ‏`POST /api/v1/agent/ask-open`
‏`{"mac", "kind": "share", "rows": ["פורט|מחיצה|עכשיו|אחרי", ...]}` (שורות `share.rows` של `drawergate.sh`, בבייטים; עד 16, ספרות בלבד):
המשכפל פותח שאלה `point` = `SHARE` על עצמו (`entity` = `machine`), עם `round_id` של הסבב הפעיל שהוא חבר בגל שלו, האפשרויות
`split` ("אשר וכתוב") ו-`skip` ("דלג"), ברירת מחדל בטוחה `skip`, ו-`ttl_s` 1800 (תקרת שאלות המגירה בסוכן). **שני מקומות מציגים אותה
בנוסף למשכפל, ותשובה מכל אחד סוגרת אותה בכולם:** הקונסולה (הפעמון וחלון התשובה, כמו כל שאלה), ומחשב הבנייה שהסבב שלו הוא
הפצה ישירה ממנו (`room_rounds.source_kind` = `build_disk`, ‏`source_mac`): ה-hello שלו כולל אותה ב-`asks` עם
**שדה חדש `about_other`** (`true` = השאלה על מכונה אחרת; `false` בשאלה על המכונה עצמה), והוא עונה עליה ב-`ask-answer` (הכלל
"רק שאלה על עצמה" מורחב למי שיזם את הסבב; כל מכונה אחרת — 403). 200 `{"ok": true, "ask_id": N}`; ‏503 `ask_not_opened` (שורות פגומות או כשל כתיבה —
המשכפל שואל במסך שלו בלבד, כמו לפני #2976); ‏400 `bad_kind`/`bad_mac`/`bad_json`; אותו שער זהות. הפתיחה אידמפוטנטית: אותה שאלה פתוחה באותו סבב מחזירה את המספר הקיים.
**השרת הוא המקור היחיד לתשובה.** במשכפל, ‏`gui_ask_choice share` ממתין גם לשרת (`asks.json`): `answered split|skip` סוגר את הדיאלוג ומחזיר את התשובה. תשובה במסך המשכפל
עוברת דרך השרת (`ask-answer`, ‏`gui_ask_settle`) והמשכפל מבצע רק מה שהשרת החזיר: 200 — מה שנבחר; 409 — מה שהשרת רשם (הראשון שהגיע), ו-`expired`/`cancelled` או שרת שאינו נגיש — אין תשובה,
כלומר "דלג, לא נכתב" (עיקרון 1). שאלה שלא נפתחה בשרת (שרת ישן, 503) נשארת במסך המשכפל בלבד. ה-GUI מציג "התשובה נרשמה" רק כש-`answered_by` הוא ה-MAC של המסך עצמו; תשובת מכונה אחרת — "נענתה במחשב <MAC>". המשכפל אינו מצייר את השאלה שלו פעמיים — ב-`ask_gui_records` שאלת `SHARE` עם `about_other` שאינו `true` נשמטת.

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

## ‏#5022 (אפיק #3653, #3671) — תקרת הפינוי של מגירה שלא כותבת (A29): המוח רושם מה היה נותן

`server/brain/evictceil.py`, כלל `K-EVICT`, **בצל בלבד**. התקרה היא `drawer_disk_wait_seconds` (קלט של המשתמש, 120), והשרת מוסר אותה בתשובת ה-hello כמו קודם; הסוכן מעביר אותה ל-`chunkcast recv`
ול-`chunkcast apply` כ-`--evict-ms` (`CHUNKCAST_WRITE_STALL_MS`, `chunkrecv.sh` / `chunkfetch.sh`; הדגל של #5004 גובר על המשתנה). המוח לא שולח ערך משלו.

- **המקור:** `stall=waiting_disk` ו-`stall_s` בדיווחי ההתקדמות של הסוכן (`stall.sh`), הארוך ביותר לכל מגירה בגל, ומה קרה לה: `done` (שרדה) או `failed`. נאסף בזיכרון התהליך (`observe`), נקרא ונמחק במעבר הטרמינלי.
- **פסק:** `AGREES` (`would_give_s` = ההגדרה), `WOULD_RAISE` (מגירה שרדה עמידה ארוכה מההגדרה: `would_give_s` = הזמן הזה), `NO_STALL_SEEN` (אף מגירה לא נראתה עומדת; "לא נראה", לא "נכון"). מגירה שפונתה נרשמת
  (`evicted`, `evicted_stall_s`) ואינה נשפטת: הפינוי קטע את המדידה, ולא ידוע אם הייתה חוזרת.
- **הרישום:** שורה אחת למכונה במעבר הטרמינלי, `K-EVICT`/`EVICT_CEILING`, ישות `machine`, `outcome='n/a: shadow'`; הראיות: `setting_s`, `would_give_s`, `longest_survived_s`, `survived`, `evicted`, והמקור.
- **לא נבנה:** `enforce` (התקרה מהמוח בתשובת ה-hello) והוצאת ההגדרה מהמשתמש (#5023). המדידה היחידה הקודמת היא R20 (מדגם אחד), ולכן אין עדיין ערך שונה מההגדרה שאפשר להצדיק.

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
Bit i means packet group*32+i was missing. Its population count is loss in that group. Excess detail
and absent reports are unknown. **Entirely unseen chunks (#4440, 01/12)** are counted in `unseen_chunks`, and their data
packets (by the index's `zlen`, 1440 bytes each) in `unseen_packets`: every chunk some live target still lacked and the pass never counted.
`lost` is not changed; `lost + unseen_packets` is every data packet the pass lost. Meaningful for a pass that sends every chunk (round 1).
A receiver of an older release does not say the two keys: not said = not read, never 0. The server compares identities only with complete coverage.

An explicit `--fec` on the sender appends one type-4 packet per group after each compressed frame.
It has the DATA header with the group index in the sequence field and 1440 XOR bytes (zero-padded tail).
The receiver requires `--fec` and a verified BLAKE3 list to repair. Reconstructed frames enter the normal
XXH64/BLAKE3 verifier and durable-write path. No negotiation or automatic enablement. **`CHUNKCAST_FEC` (#4681):** an environment variable of `send` and `recv`, `off` (the default) or `on`. Unset or `off` changes nothing: the wire is the layout of every earlier release, no type-4 packet, byte for byte. `on` is exactly `--fec` for that process (a receiver still needs the verified BLAKE3 list, exit 2 without it); each side reads its own, so a receiver repairs only when its own switch is on. Any other value is refused before anything starts (exit 2). The variable never turns an explicit `--fec` off. The wire contract is unchanged; this only gives the server and the agent a way to turn the existing parity on without a new argument. **`CHUNKCAST_FEC=rs` (#4681, second slice) changes the wire, for the receiver and sender that ask for it, and only for them:** Reed-Solomon over GF(256) in interleaved codewords, about 5% extra packets, a new packet type **5 (RSPAR)**. Nothing is added to ANNOUNCE: the shape of a chunk is a function of its packet count `n` alone. `G = ceil(n / 240)` codewords (at least 1); data packet `seq` belongs to codeword `seq % G`, so a burst of `L` lost packets in a row costs each codeword `ceil(L / G)` of them. `r = ceil(ceil(n / G) / 20)` parity packets for every codeword. A type-5 packet has the DATA header with the parity index `s` (`0 <= s < G*r`) in the sequence field and exactly 1440 bytes; it is codeword `s % G`, parity row `s / G`, and the sender puts them after all data packets of the frame, row by row. Row `j` is `sum_i C[j][i] * D_i` over the codeword's data packets `i = 0, 1, ...` (`seq = g + i*G`), `C[j][i] = 1 / (j xor (r + i))` in GF(256) (polynomial 0x11d), a short last packet zero-padded to 1440. Any `e` parity packets of a codeword rebuild any `e <= r` of its lost data packets (for a 4 MiB chunk of about 2,800 packets: 12 codewords of 234, 12 parity packets each, 144 in all, 5.1%). `off` and `on` put the same bytes on the wire as before; a receiver ignores the parity kind it was not asked for (type 4 under `rs`, type 5 under `on`), so a mismatch repairs nothing and breaks nothing. The receiver needs the verified BLAKE3 list, exit 2 without it, and a rebuilt frame goes through the same verification as any other. `loss_shape` still describes what arrived, in groups of 32 data packets, whatever the repair; it counts the packets that were missing before repair. Wiring in `chunksend.py` / `chunkrecv.sh` is not part of this slice: nothing sets `rs` yet.

**סבב שנקטע בערוץ (#3674, אפיק #3653, מוקאפ מאושר 20/11 `m3674`)** — השאלה של `server/rounds/interrupt.py` (‏`D33` בקטלוג, ‏A37 במיפוי)
נפתחת גם כאן, ב-`server/rounds/interrupt_ask.py`. ‏`point = D33`, ‏`entity = (machine, <mac>)`, ‏`round_id` = הסבב, ‏`who = [admin]` (המשכפל
לא נשאל, רק מקבל הודעה), ‏`safe_default = close` ("לסגור את הסבב בלי לכתוב"), ו-`rewrite` ("לכתוב מחדש את הדיסקים שלא הושלמו") היא אפשרות
**לא הרסנית** (כחולה במוקאפ). ‏`rows` = הדיסקים שלא הושלמו לפי היומן (מגירה / דיסק / מצב). **מתי נפתחת:** ב-`interrupt.settle`, כשהגל שבו המשכפל
כבה נגמר (עד אז השעון לא התחיל, והשאלה בכרטיס הסבב בלבד); ‏`ttl_s` = מה שנשאר מ-`interrupt_ask_minutes` (לא פחות מ-60). מתג `brain_veto_mode = off` =
לא נפתחת. **שני המקומות עונים לאותה שאלה:** תשובה בערוץ (‏`POST /api/console/brain/asks/{id}/answer`) מיושמת דרך `interrupt.answer` (‏`answered_from =
brain-channel`; כישלון יישום = 500 בשם, וההכרעה נשארת רשומה); תשובה בכרטיס או בקיוסק (‏`POST /api/console/room/interrupt`) סוגרת את השאלה בערוץ כ-`ANSWERED`.
**פקיעה:** ‏`settle` שסוגר את הסבב בשעון שלו מפקיע את השאלה (‏`ask.expire_open`, ‏`EXPIRED`), לא כתשובה. **התקרה היא החלטה של המוח, בצל:** שורה
`D33` / `CEILING` / `WAIT` ב-`brain_decisions` לכל שאלה שנפתחה, עם מזהה השאלה והדקות; הזמן עצמו נשאר מדיניות בהגדרות (המלצה 7), והקוד הקיים מבצע.

**מסך כשל בערוץ (#3674, אפיק #3653, מוקאפ מאושר 20/11 `m3674` מסך 3)** — ‏`server/brain/failask.py`, ‏`point = A38`. ה-`prompt` של hello
שמתחיל ב-`FAILED:` (‏`ui_error_hold`, #906) פותח **שאלה אחת לכל "אירוע כשל"** על המכונה (‏`entity = (machine, <mac>)`, ‏`who = [admin]`: המסך
הנייטיבי של הכשל לא משתנה והמכונה אינה נשאלת בו). **בלי שעון:** ‏`Spec.ttl_s = None` -- בשאלה ב-`view`: ‏`no_clock = true`, ‏`ttl_s = null`, ‏`expires_in_s = null`;
בבסיס ‏`expires_at` הוא `ask.NO_CLOCK` (‏9999-12-31) והיא **אינה פוקעת** (אין "פקעה" בהיסטוריה שלה). אפשרויות: ‏`keep` (ברירת המחדל, "להשאיר דלוק על מסך
הכשל"), ‏`reboot` ("ניסיון חוזר" ו"אתחול" הם אפשרות אחת), ‏`windows`, ‏`poweroff`. **התשובה מתבצעת בערוץ הכוח הקיים** (‏`room_console.request_power`;
נמסרת פעם אחת ב-hello הבא כ-`power_action`): ‏`keep` = שום בקשה; **`power_action` מכיר עכשיו גם `"windows"`** (בלי שינוי סכמה: בקשת `reboot` עם סימון
`power.windows.<mac>` ב-`settings`, ש-`room_console.take_power` קורא ומוחק ומתרגם) -- הסוכן עושה כמו הכפתור במסך (‏`hold_windows`: BootNext לדיסק המקומי שנקרא בחזרה, ואז אתחול). אירוע הכשל נרשם ב-`settings`
(`failask.episode.<mac>` = מזהה השאלה): לא שואלים שוב על אותו מסך גם אחרי תשובה; hello בלי `FAILED:` סוגר אותו, ושאלה פתוחה נמשכת (`CANCELLED`, "המחשב עזב את מסך הכשל").
סוכן ישן מתעלם מ-`windows` (ערך לא מוכר = שום פעולה). מתג `brain_veto_mode = off` = לא נפתחת.

**סקטור פגום בשיכפול מקומי בערוץ (#3674, אפיק #3653, מוקאפ מאושר 20/11 `m3674` מסכים 4 ו-6)** — ‏`server/brain/badsectask.py`, ‏`point = LC-BADSECT`
(L3 במיפוי של #3653). הסוכן שואל את שאלת `badsect` של `lcraw.sh` בתוך `attended`, ולכן ה-hello נושא `prompt = BADSECTOR: <פורט>|<מחיצה>|<שניות>|<מערכת קבצים> -- <טקסט
למפעיל>`; הטקסט שלפני ` -- ` הוא מה שהשרת מפרק (צורה שאינה מוכרת = אין שאלה). השרת פותח שאלה אחת לאירוע: ‏`continue` ("להמשיך ולהעתיק את מה שנקרא", **ברירת המחדל**, נדב 22/10),
‏`stop` ("לעצור את השיכפול") -- **האפשרות ההרסנית היחידה, ואינה נבחרת לבד**. ‏`ttl_s` = מה שהסוכן ממתין (‏`LC_RESCUE_ASK_S`, דקה; לא פחות מ-60), ‏`who = [admin, machine]`,
‏`rows` = "מה לא נקרא" (מחיצה / מערכת קבצים / מצב). המכונה מקבלת אותה ב-`asks` של ה-hello, ובמסך המכונה היא מצוירת **מאחורי** שאלת `badsect` הנייטיבית (שלא משתנה).
**תשובה אחת סוגרת את שני המקומות:** תשובה מהקונסולה מגיעה לסוכן כ-`answered <option>` (‏`ask.sh`: `ask_find POINT FLOOR`, ‏`ask_decided`: רק "נענתה" ורק אפשרות שהקורא מכיר,
ורק שאלה שמספרה **מעל הרצפה** שנרשמה בתחילת השאלה -- שאלה ישנה שנענתה אינה התשובה), ו-`gui_ask_choice` מחזיר אותה כאילו נלחצה במסך; תשובה במסך נשלחת לשרת
(‏`ask_report` → ‏`ask_answer`) והקונסולה רואה "נענתה, המכונה". פקיעה = `EXPIRED` והסוכן ממשיך בעצמו (כמו היום); hello בלי ההודעה סוגר את האירוע (`CANCELLED`).

**מידע RAID ישן על מגירה בערוץ (#3673, אפיק #3653, מוקאפ מאושר 20/11 `m3673` מסך 2)** — ‏`server/brain/raidask.py`, ‏`point = RAID-META` (A11 במיפוי; חלוקת המקום
באותה נקודה במיפוי נכנסת כשאלה נפרדת). המשכפל שואל את `drawer_raid_gate` (#1808) בתוך `attended`, ולכן ה-hello נושא `prompt = RAIDMETA: <פורט>|<סוג>|<שניות> -- <טקסט
למפעיל>` (הסוג הוא מה ש-`raid_member_probe` מחזיר: `isw_raid_member` וכו'; הטקסט שאחרי ` -- ` הוא מה שהמפעיל רואה בקונסולה). השרת פותח **שאלה אחת לכל מגירה**: ‏`skip` ("לדלג על
הדיסק", **ברירת המחדל**), ‏`wipe` ("למחוק את המידע הישן ולכתוב את הדיסק", **האפשרות ההרסנית היחידה**, הפועל "מחיקת המידע", ואינה נבחרת לבד). ‏`ttl_s` = מה שהסוכן ממתין
(‏`WAIT_SMART_GUI_S`, 1800), ‏`who = [admin, machine]`, ‏`rows` = "מה נמצא" (מגירה / דגם וגודל הדיסק מהמלאי של המכונה / סוג המידע). מגירה אחרת על אותה מכונה = שאלה חדשה והישנה נמשכת
(‏`CANCELLED`). **תשובה אחת סוגרת את שני המקומות:** תשובה מהקונסולה מגיעה לסוכן כ-`answered <option>` (‏`ask_decided` מול `gui_ask_point raid`) ו-`gui_ask_choice` מחזיר
אותה כאילו נלחצה; תשובה במסך נשלחת לשרת (‏`ask_report`). **רצפת המספרים נלקחת לפני ה-hello ששואל** (‏`ASK_FLOOR` ב-`_drawer_ask`): שאלה שהשרת פתח בפעימה הראשונה היא
השאלה הזו, ולא "ישנה". פקיעה = `EXPIRED` והמגירה לא נכתבת (כמו היום); hello בלי ההודעה סוגר את האירוע. המסך הנייטיבי `raid` לא משתנה.

**חלוקת המקום בין המחיצות בערוץ (#3673, אפיק #3653, מוקאפ מאושר 20/11 `m3673` מסך 3)** — ‏`server/brain/shareask.py`, ‏`point = DR-SHARE`. ‏`drawer_share_gate` (#1898) שואל
**שאלה אחת לכל הדיסקים** שהחלוקה חלה עליהם, בתוך `attended`: ‏`prompt = SHAREPLAN: <שניות>|<פורט>:<מחיצה>:<MiB עכשיו>:<MiB אחרי>,... -- <טקסט למפעיל>`. **ההודעה חייבת להסתיים
ב-" -- "**: ה-hello מקצץ את ה-prompt ל-200 תווים (`PROMPT_MAX_CHARS`), ושורה שנקטעה אינה שורה -- בלי המפריד, עם שורה שאינה גדלה, או עם יותר מ-8 שורות (`MAX_ROWS`; הסוכן אינו שולח
יותר) אין שאלה בערוץ והמסך שואל לבדו, כמו היום. השרת פותח שאלה אחת: ‏`skip` ("לדלג על הדיסק", **ברירת המחדל**), ‏`split` ("לכתוב עם החלוקה הזו", **אינה הרסנית**: הדיסק ייכתב בכל מקרה
אם יאושר, ולכן הכפתור כחול). ‏`ttl_s` = מה שהסוכן ממתין (1800), ‏`who = [admin, machine]`, ‏`rows` = "מה ייכתב" (מחיצה / עכשיו (באימג') / אחרי; עמודת "מגירה" רק כשיש כמה דיסקים; עד
5 שורות ו"ועוד N מחיצות"; "הדיסק: N GB" מהמלאי של המכונה, כשהשאלה על דיסק אחד). חלוקה אחרת על אותה מכונה = שאלה חדשה והישנה נמשכת (`CANCELLED`). ההחזרה לסוכן כמו ב-`RAID-META`
(‏`gui_ask_point share`; `ask_decided`, `ask_report`, `ASK_FLOOR`): הקונסולה עונה `split` -> הדיסק נכתב (`share.ok`); כל תשובה אחרת, פקיעה או ביטול -- לא. המסך הנייטיבי `share` לא משתנה.
**שתי שאלות על אותה חלוקה (#2976 + #3673):** `drawer_share_gate` פותח גם את שאלת השרת (`ask_open_share`, נקודה `SHARE`, מספרה ב-`share.ask`) וגם את שאלת המוח (`DR-SHARE`). תשובה מכל אחד משלושת המקומות סוגרת את השתיים: מהמסך (`gui_ask_settle` קודם, ואז `ask_report` עם התשובה שמבוצעת), מ-`SHARE` (`gui_ask_remote`, ואז `ask_report` ל-`DR-SHARE`), מ-`DR-SHARE` (`ask_decided`, ואז `gui_ask_settle` ל-`SHARE`). זו שאלה אחת בשני מקומות (הכרעת נדב 04/12: "לא אמורה להוות התנגשות"): **התשובה שהגיעה ראשונה לשרת קובעת**. הקונסולה ענתה ב-`DR-SHARE` והשרת כבר נסגר בתשובה אחרת (409 ב-`gui_ask_settle`) -- מבוצעת מילת השרת, `ask_report` סוגר את `DR-SHARE` באותה מילה, והתשובה המאוחרת נרשמת ביומן ואינה משנה דבר. אין שאלת `SHARE` (שרת ישן) -- `DR-SHARE` לבדה, ובלי `DR-SHARE` (הודעה שנקטעה) -- `SHARE` לבדה.

**החזרת מחיצה שכווצה בקליטה בערוץ (#3673, אפיק #3653, מוקאפ מאושר 20/11 `m3673` מסך 4)** — ‏`server/brain/growbackask.py`, ‏`point = SHRINK-BACK` (A39 במיפוי). באתחול של מחשב הבנייה
`shrink_offer_disk` (#926) שואל בתוך `attended` (דרך `shrink_ask_back`): ‏`prompt = SHRINKBACK: <דיסק>|<שניות>|<מחיצה>:<MiB עכשיו>:<MiB במקור>,... -- <טקסט למפעיל>` (לשורה שנקראה
מהדיסק `idx|kind|partition_bytes|now_bytes`; `now` קטן מגודלה תמיד, כי מחיצה שכבר בגודלה אך מערכת הקבצים בה קטנה נשאלת לפי גודל הווליום). **ההודעה חייבת להסתיים ב-" -- "** (ה-hello מקצץ
ל-200 תווים; הסוכן אינו שולח יותר מ-8 שורות; בלי המפריד או עם שורה שאינה קטנה מגודלה אין שאלה בערוץ והמסך שואל לבדו). השרת פותח שאלה אחת לכל דיסק: ‏`leave` ("להשאיר כמו שהיא",
**ברירת המחדל**: שום דבר לא נכתב על דיסק בלי אדם שאמר כן), ‏`restore` ("להחזיר לגודלה במקור", **אינה הרסנית** במוקאפ המאושר: הכפתור כחול). ‏`ttl_s` = מה שהסוכן ממתין
(‏`WAIT_SHRINK_GUI_S`, 1800), ‏`who = [admin, machine]`, ‏`rows` = "מה כווץ". דיסק אחר על אותה מכונה = שאלה חדשה והישנה נמשכת (`CANCELLED`). ההחזרה לסוכן כמו ב-`RAID-META`
(‏`gui_ask_point growback`; `ask_decided`, `ask_report`, `ASK_FLOOR`): הקונסולה עונה `restore` -> המחיצות מוחזרות; כל תשובה אחרת, פקיעה או ביטול -- `leave`. המסך הנייטיבי `growback` לא משתנה.
**כיווץ המקור בקליטה בערוץ (#3673, אפיק #3653, מוקאפ מאושר 20/11 `m3673` מסך 5, B9)** — ‏`server/brain/shrinkask.py`, ‏`point = SHRINK-ASK`. ‏`shrink_before_capture` שואל בתוך `attended` דרך `shrink_ask_channel`
(`shrinkgui.sh`): ‏`prompt = SHRINKASK: <דיסק>|<שניות>|<מחיצה>:<MiB עכשיו>:<MiB אחרי>,... -- <טקסט למפעיל>` (מתוכנית הכיווץ `idx|guid|uguid|start|size|cur|new`; **ההודעה חייבת להסתיים ב-" -- "**, ה-hello מקצץ
ל-200 תווים; עד 8 שורות, שורה שאינה מתכווצת או מחיצה כפולה = אין שאלה בערוץ והמסך שואל לבדו). השרת פותח שאלה אחת לכל קליטה: ‏`cancel` ("לבטל את הקליטה", **ברירת המחדל**), ‏`continue` ("לכווץ ולקלוט"), ‏`plain`
("לקלוט בלי כיווץ"); **אף אחת אינה הרסנית** (הכיווץ על עותק בזיכרון, #1466: המקור לא נכתב), ולכן הכפתור כחול. ‏`ttl_s` = ‏`WAIT_SHRINK_GUI_S` (1800), ‏`who = [admin, machine]`, ‏`rows` = "מה יכווץ". תוכנית אחרת על אותה
מכונה = שאלה חדשה והישנה נמשכת (`CANCELLED`). ההחזרה לסוכן דרך גשר הכיווץ עצמו (`gui_shrink_choice`: ‏`gui_ask_point shrink`; `ask_decided`, `ask_report`, `SHRINK_ASK_FLOOR` שנלקח **לפני** ה-hello ששואל): הקונסולה
עונה `continue`/`plain`/`cancel` -> אותה תשובה כאילו נלחצה במסך; כל תשובה אחרת, פקיעה או ביטול -- `cancel`. **שידור ישיר (`CAPTURE_SINK=discard`) שואל באותן מילים אחרות ואינו בערוץ.** הדיאלוג הנייטיבי לא משתנה.

## 51. שער המעבר מצל לאכיפה: מדידה לכל כלל (‏#3563, אפיק #3653)

`GET /api/console/brain/shadow-gate` (מנהל; משתמש הפצה 403). **קריאה בלבד, ואינו מעביר שום כלל**: המוח מציע, והמעבר ל-`enforce` הוא החלטה של אדם. התשובה: `{thresholds: {min_samples, min_agreement_pct}, rules: [...], ready_for_canary: [rule, ...]}`. לכל כלל: `rule`, `mode` (`shadow`/`enforce`, לפי השורה האחרונה), `state`, `reasons`, `shadow_rows`, `measured`, `unmeasured`, `samples`, `agreement_pct` (`null` כשלא נמדד דבר), `last_at`. **`state`:** `READY` (מוכן ל-canary: המלצה בלבד), `NOT_READY` (`reasons`: `few_samples` ו/או `low_agreement`), `NOT_MEASURED` (אין אף שורת צל עם `matched`), `ENFORCE` (כבר אוכף; השער אינו חל). **הסכמה** = שורות צל עם `matched = 1` חלקי שורות צל עם `matched` (0/1). **`matched = NULL` (לא נמדד, כולל החלטה בלי `outcome`, #3750) אינו הסכמה**: לא במונה ולא במכנה, ונספר ב-`unmeasured`. **`samples`** = אירועים בלתי תלויים: שורות באותו `round_id` הן דגימה אחת. הספים הם הגדרות (`brain_gate_min_samples`, `brain_gate_min_agreement`, אחוזים, `GET/POST /api/console/settings`); ערכי ההתחלה 10 ו-90 הם הכרעת נדב, 23/11 (#3321; מקור: ההכרעה, לא מדידה). הקריאה דרך `memory.rule_tally`, כמו כל קריאה של `brain_decisions`. **`outcomes` (#4636):** רשימה, אחת לכל כלל, שורות הצל שלו לפי מה שאפשר לומר על התוצאה, כל שורה במצב אחד בדיוק: `measured` (יש `matched`; **רק זה ראיה**), `pending` (עוד בלי `outcome`), `interrupted` (נסגרה בהפעלה מחדש של השרת: לא נמדדה ולא נכשלה), `not_applicable` (`n/a:`, בכוונה אין תוצאה), `closed_unmeasured` (נסגרה בטקסט בלי `matched`). ספירה בלבד (`memory.outcome_states`). **מדיניות לפי סוג כלל (#4636, `server/brain/evalpolicy.py`):** כל שורה נושאת `kind` (`NUMERIC`/`BINARY`/`DESTRUCTIVE`/`ADVISORY`/`ENFORCING`) ו-`opportunities` (מונה ההזדמנויות הנפרד, `null` = המונה אינו מחובר לכלל). `state` יכול להיות גם `ADVISORY` (כלל חיווי: אינו מקודם לעולם). `NUMERIC` נושא `error: {n, bias_pct, mae_pct, p90_pct}`. `BINARY` שההתאמה שלו אינה ממקור עצמאי (`oldmatch.Pair.independent=False`, כמו K4) מקבל `not_independent` ואינו `READY`. `DESTRUCTIVE` אינו לפי שיעור: `reasons` מתוך `no_evidence`, `few_fault_injection_runs`, `harmful_mistake`, `few_clean_opportunities`, `no_human_approval`, `no_canary_group`, ו-`evidence` נושא את מה שנרשם (הגדרה `brain_gate_evidence`, שהקונסולה אינה כותבת; נרשמת רק דרך `evalpolicy.add_evidence`/`approve`, בידי אדם, עם שורת יומן `brain_evidence`). **לא נבנה:** replay על ההיסטוריה.

`GET /api/console/brain/stages` (מנהל; משתמש הפצה 403). **קריאה בלבד (#3563):** באיזה שלב עומד כל כלל, מהשלבים של `server/brain/stage.py`. התשובה: `{order: [SHADOW, REPLAY, CANARY, CANARY_WIDE, ENFORCE], rules: [{rule, stage, percent, since, by}]}`. כל כלל שיש לו החלטה וכל כלל שיש לו שלב; כלל בלי שלב הוא `SHADOW` (`since`/`by` = `null`), וכך גם כל הכללים כשההגדרה `brain_stages` אינה נקראת. `percent` = חלק היחידות שהשלב אוכף (אומדן, `stage.PERCENT`). **אין בקשת כתיבה:** אף נתיב אינו מזיז כלל (קדימה = `stage.advance`, אדם, מחוץ ל-HTTP), והקריאה אינה מריצה את `stage.check` ולכן אינה מחזירה כלל לצל. **הקידום והחזרה (#3563, קוד בלבד):** קדימה = `promote.promote` (אדם; השער עם מדיניות הסוג, ומ-CANARY ואילך גם `harm.check` = `OK`); החזרה = `stage.check`, אוטומטית, כשיותר מ-20% מההחלטות שנאכפו לא תאמו **או** כש-`harm.check` אומר `HARM` (זמן גל חציוני גבוה ביותר מ-10%, או יותר מ-2 נקודות אחוז של מחשבים שנכשלו, מול גלים אחרים של אותה תקופה, אותו אימג' ואותו גודל; הספים אומדן).

### Receiver rate proposals (#3564)

At chunk-wave completion the brain records a shadow `REPRESENTATIVE_RECEIVER` decision scoped to this wave. Evidence includes the requested cap (`asked_bps`), observed wire rate (`sent_bps`), and mean durable first-pass compressed bits/s per drawer by MAC. A complete eligible wave gets a lower-quartile `proposed_bps`, a `limiting_mac` and strictly slower `leave_behind` MACs. Incomplete measurements yield NOT_MEASURED. Interrupted or small waves yield UNDECIDED. No sender or future roster consumes these proposals.

The companion `RECEIVER_SPEED_STREAMS` shadow decision (#3565) carries the same wave evidence and eligibility. Its `fill` list contains MACs below 8,000,000 bit/s. Other MACs form `streams.slow`, `streams.medium` and `streams.fast`, equal-width bands ending at one third, two thirds and all of the fastest observed rate (inclusive upper bounds). Each MAC occurs once. Empty bands need no sender.

### שיתוף דגמי מחשבים ודיסקים מרצון (‏#2057, נדב 01/12)

**ברירת מחדל: כבוי.** ההגדרה `settings.share_models` — `"true"` / `"false"` (`POST /api/console/settings`, admin; ערך אחר — 400;
`GET` מחזיר `"false"` כשלא נקבע). **השרת לא שולח דבר.** המודול `server/system/model_share.py` אינו מייבא שום דבר שפותח חיבור,
וטסט נופל אם זה משתנה. הכרעת 23/10: השליחה עוברת דרך GitHub, **ע"י המנהל עצמו**, בחשבון שלו, בלי טוקן במוצר.

**התוכן — דגם וקצב בלבד:**

```json
{"schema": 1,
 "disks": [{"model": "WDC WDS240G2G0A", "median_mbps": 400, "samples": 3}],
 "computers": ["OptiPlex 7090"],
 "omitted": {"disks": 0, "computers": 0}}
```

- `disks` — מ-`model_speeds`: החציון של ה-MB/s שנמדד לדגם, ומספר המדידות. **בלי סידורי דיסק.**
- `computers` — דגמים שונים (`dmi.product_name`, בלעדיו לוח ויצרן), ממוינים. **בלי MAC, בלי שם מחשב, בלי IP, ובלי ספירה לדגם.**
- מחרוזת דגם שנראית כזהות לא נשלחת ונספרת ב-`omitted`: כתובת IP, כתובת MAC, רצף של 12 תווי הקסה, שם של מחשב שרשום אצלנו
  (`net_devices.description` או שם מחשב שסבב נתן), טקסט ארוך מ-80 תווים, תו בקרה, או שאינו טקסט.

**נקודות הקצה (admin בלבד; deploy מקבל 403):**

- `GET /api/console/model-sharing` → `{enabled, report, public: true, repo, github}`. ה-`report` הוא **תמיד** מה שהיה נשלח, גם כשהשיתוף
  כבוי, כדי שהמנהל יראה אותו **לפני** שהוא מדליק. ‏`github` הוא `null` כשכבוי; כשדלוק — `{url, with_text}`: קישור "דיון חדש" בריפו
  **הציבורי** `NadavOked/ImageSrv`, קטגוריה `hardware-reports`, עם הדוח ממולא. כשהדוח ארוך מדי לכתובת (מעל 7000 תווים)
  `with_text` הוא `false` והקישור פותח טופס ריק, והמנהל מדביק את הקובץ.
- `GET /api/console/model-sharing/export` → הדוח כקובץ JSON להורדה, לשרת בלי אינטרנט (מעלים אותו מכל מחשב אחר, בדפדפן, לאותו דיון).
  **תמיד זמין, גם כשהשיתוף כבוי** (המוקאפ המאושר, 01/12: "הורד קובץ" אינו מושבת; אותו טקסט נראה ממילא ב-`GET`); כל ייצוא נרשם ביומן `model_share_export`.

**הדוח ציבורי** (ריפו ציבורי): הכרטיס אומר זאת באזהרה. **הכרטיס** (`server/static/model_share.js`, מוקאפ פריט 22 של 01/12, אושר): בהגדרות, מתחת ל"עדכונים ותחזוקה"; מתג כבוי כברירת מחדל, אזהרה, "מה היה נשלח עכשיו" (גם כשכבוי), "פתח דיון" (פעיל רק כשדלוק) ו"הורד קובץ" (תמיד).
#### הכיוון השני: השרת לומד משרתים אחרים (‏#2057, נדב 01/12: "זאת המטרה")

**הקובץ המאוחד** `community/hardware-models.json` בריפו הציבורי. נבנה מהדיונים בקטגוריה `hardware-reports` ע"י workflow
(`.github/workflows/community-hardware-models.yml`, `tools/community/build_models.py`), שפותח PR ולא דוחף ישירות. **הפורמט (`schema` 1):**

```json
{"schema": 1,
 "generated": "2026-12-01T03:00:00Z",
 "disks": [{"model": "WDC WDS240G2G0A", "median_mbps": 410, "servers": 5, "samples": 31}]}
```

- `median_mbps` — **חציון של החציונים**: כל שרת נספר פעם אחת (חשבון אחד = דוח אחד, האחרון), כדי ששרת עם הרבה מדידות או אדם
  שפתח הרבה דיונים לא יזיז את המספר. ‏`servers` — כמה שרתים דיווחו על הדגם. ‏`samples` — כל המדידות שלהם יחד, ולכן `samples ≥ servers`.
- **אין שדה אחר**, לא ברמה העליונה ולא בדגם. ‏`schema` שאינו 1 נדחה. מחרוזת דגם עוברת **אותו מסנן זהות** כמו דוח יוצא
  (`model_share.clean`: IP, MAC, 12 תווי הקסה, תו בקרה, מעל 80) ועל מחרוזת בצורתה הרגילה (בלי רווחים כפולים או עודפים).
- **דוח פגום או מחרוזת שנראית מזהה לא נכנסים** — בבנייה (הדוח כולו או הדגם) ובקליטה (הקובץ כולו, עם הסיבה בעברית).

**קליטה בשרת, והשרת לא חייב אינטרנט (`server/system/community_models.py`):**

- `POST /api/console/community-models` (admin; deploy מקבל 403) — גוף הבקשה הוא הקובץ עצמו. תקין: `{"ok": true, "models": N}`.
  לא תקין: ‏400 עם הסיבה בעברית והטבלה לא השתנתה. ‏413 מעל מיליון בתים. קובץ תקין **מחליף את כל הטבלה** (`community_models`) בטרנזאקציה אחת.
- `GET /api/console/community-models` → `{enabled, url, repo, loaded: {models, generated, loaded_at, via}, last_pull}`. ‏`last_pull`
  הוא `null` כשלא נוסה מעולם, אחרת `{at, ok, detail}` (כשל אינו נבלע: שורת יומן `community_pull_failed` עם הסיבה).
- **משיכה מרצון:** ההגדרה `settings.learn_from_community` — `"true"` / `"false"` (ערך אחר — 400; `GET` מחזיר `"false"` כשלא נקבע). **כבויה כברירת
  מחדל.** כשדלוקה, פעם ביום (באותו שעון של `housekeeping`) השרת מבקש `GET` אחד מ-`raw.githubusercontent.com/NadavOked/ImageSrv/main/community/hardware-models.json`:
  בלי גוף, בלי עוגיות, בלי שום פרט מזהה. אירועי יומן: `community_loaded`, `community_rejected`, `community_pull_ok`, `community_pull_failed`.

**המוח משתמש בזה כידע מוקדם בלבד (`server/brain/community.py`, כלל `K-COMMUNITY`, פעולה `DISK_SLOW_PRIOR`, בצל):**
המקום היחיד שיש בו היום צפי לדגם הוא "איטי מהרגיל לדגם" (`learn/models.py:judge`, ‏#1845), שאומר `slow: null` כשאין בסיס מקומי. רק שם הקהילה נשאלת,
ורק כשיש לה לפחות `MIN_SERVERS` שרתים ו-`MIN_SAMPLES` מדידות (3 ו-5, **הערכה ולא מדידה**, בקטלוג `source=estimate`). **מדידה מקומית של אותו דגם
תמיד גוברת**: משיש בסיס מקומי הכלל אינו נשאל ואינו כותב. בצל: התשובה של `judge` והצבע לא משתנים, ונרשמת שורה ב-`brain_decisions` (ישות `disk`,
פסק `COMMUNITY_SLOW` או `COMMUNITY_OK`, ראיות: `"source=community"` ואובייקט עם הדגם, ה-MB/s, חציון הקהילה, מספר השרתים והמדידות ותאריך הקובץ).
`brain_veto_mode=off` — לא נרשם.

**המסך עצמו לא נבנה** — אין לו מוקאפ מאושר. הצעה (לא נבנתה) לכרטיס של #2057 שבפריט 22 של מוקאפי 01/12: שורה "למידה מהקהילה" עם אותו מתג, "נקלטו N דגמים מהקובץ
של <תאריך> (<ידני או יומי>)", "המשיכה האחרונה: הצליחה / נכשלה: <סיבה>", וכפתור "העלה קובץ".

## #3655 סעיף 4 (A5): "דיסק איטי" נקבע במוח, הסוכן שואל ומבצע

‏`POST /api/v1/agent/write-verdict` (פורט הסוכן; שער הזהות כמו `ask-answer`, מכונה רשומה בלבד, אותה תקרת גוף כמו שאר נתיבי ה-JSON של הסוכן).
גוף: `{"mac", "hdd": "on"|"off"|"", "disk": {"dev", "mbps", "kind": "מוצק"|"מכני"|"?", "floor", "note", "serial"}, "peers": [{"dev", "mbps", "kind"}]}`.
‏`floor` = הרצפה שחלה על הדיסק הזה (ל-HDD במתג דלוק: הציפייה שנלמדה, או 0 כשאין), `peers` = שאר המגירות שנמדדו באותו סבב.
תשובה: `{"ok": true, "verdict": {"verdict": "OK"|"SLOW", "reason": "<עברית>"} | null}`. ‏`null` = אין פסק (צל, `brain_veto_mode=off`, בקשה פגומה, או שהכלל נפל):
הסוכן **נשאר עם ההשוואה המקומית** (`_wc_slow_why`) -- "אין החלטה = ברירת המחדל הבטוחה שקיימת היום" (#3653), והסוכן לעולם אינו מחשיב "לא קיבלתי תשובה" כ"תקין".
כשיש פסק הסוכן **אינו משווה כלל**. הפסק חוזר רק ב-`enforce`; בצל וב-enforce נרשמת שורה לכל שאלה ב-`brain_decisions` (`K-FLOOR`, נקודה A5, פעולה `WRITE_VERDICT`, ישות `disk` לפי serial או `machine`).
‏`SLOW` בלי `reason` אינו פסק קריא: הסוכן חוזר להשוואה שלו. ההשוואה עצמה (`server/brain/writejudge.py`, `judge`) היא אותה השוואה כמו בסוכן, אותם מספרים: מתחת לרצפה, או פחות מחצי החציון של לפחות שתי מגירות אחרות מאותו סוג.
