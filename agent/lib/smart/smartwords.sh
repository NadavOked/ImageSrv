# smartwords.sh -- #2948: the operator's words for a SMART reason word (smart_reason_he) and for a verdict + reason
# (smart_why_he), split out of smart.sh (which sat on the 300-line wall) with NO change of behaviour. POSIX sh
# (busybox ash). Loaded right after smart.sh (imagesrv-agent, guibridge.sh); SMART_RO_HE is smart.sh's.

# #4654: what the operator does with a failure the server could not classify, and how its mark clears -- the same sentence as
# native-gui smart_reason_text (screens_rounds.c); never the bare words "לא סווג".
UNCLASSIFIED_NEXT_HE='לבדוק SMART ואת המגירה; הסימון מתנקה בכתיבה מוצלחת'

smart_wear_he() {
    # #2948 (Nadav 01/12, mock-up B item 6): $1 = how worn the disk is, 0-100 (smart_wear_pct) -> THE sentence, the same in the
    # console (SMART_WEAR_HE), the GUI (smart_reason_text_w) and here. No figure (not measured) = the old words, never a made-up 0.
    case "$1" in
        ''|*[!0-9]*) printf 'הדיסק שחוק — 90%% או יותר' ;;
        *) printf 'שחיקה %s%% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר.' "$1" ;;
    esac
}

smart_reason_he() {
    # $1 = a reason word; $2 = (ssd_worn only) the wear figure, if measured -- smart_classify/_smart_store's, or the server's cause of a
    # failed clone (ata_cause.py CAUSES) -> the operator's words. The same words as
    # console.js SMART_REASON_HE/FAILURE_CAUSE_HE and native-gui smart_reason_text;
    # tests/test_reasons_he_1861.py keeps the three in step with what smart.sh writes.
    case "$1" in
        ok|'') ;;
        health_failed) printf 'בדיקת הבריאות נכשלה' ;;   pending_sectors) printf 'סקטורים ממתינים (197)' ;;
        uncorrectable) printf 'סקטורים שלא ניתנים לתיקון (198)' ;;   readonly) printf '%s' "$SMART_RO_HE" ;;
        no_health) printf 'הדיסק אינו מדווח על בריאות' ;;   no_smartctl) printf 'smartctl חסר ב-initramfs' ;;
        timeout) printf 'smartctl לא ענה בזמן' ;;   open_failed) printf 'smartctl לא הצליח לפתוח את הדיסק' ;;
        no_smart) printf 'הדיסק אינו תומך ב-SMART' ;;   ro_unread) printf 'לא נקרא אם הדיסק במצב קריאה בלבד' ;;
        cmd_failed) printf 'פקודת SMART לדיסק נכשלה' ;;   no_attrs) printf 'הדיסק לא החזיר טבלת מאפייני SMART' ;;   # #1903
        health_unread) printf 'ה-SMART לא נקרא — ה-BIOS עלול לעצור ב-F1' ;;   # #2078
        critical_rose) printf 'מאפיין קריטי עלה מאז הסבב הקודם — להחליף את הדיסק' ;;   # #1859: the server learned it
        downshift_rose) printf 'ירידות מהירות SATA (183) עלו מאז הסבב הקודם' ;;   timeout_rose) printf 'פקודות שנתקעו (188) עלו מאז הסבב הקודם' ;;
        hot) printf 'הדיסק התחמם בכתיבה בסבב הקודם' ;;   reported_uncorrectable) printf 'שגיאות שלא תוקנו (187)' ;;
        reallocated) printf 'סקטורים שהועברו (5)' ;;   realloc_event) printf 'אירועי העברה (196)' ;;   spin_retry) printf 'ניסיונות סיבוב חוזרים (10)' ;;
        ssd_worn) smart_wear_he "$2" ;;   spare_exhausted) printf 'הרזרבה של הדיסק נגמרה' ;;
        # #1921 (נדב 20/10): כתום -- סימן מוקדם, הדיסק עובד; משפט שאומר למה. אדום: NVMe לקריאה בלבד.
        hot_now) printf 'הדיסק חם מעבר לסף שלו עכשיו — לבדוק אוורור' ;;   bad_blocks) printf 'הדיסק מצא בלוקים פגומים בזמן עבודה (183)' ;;
        unc_logged) printf 'ביומן הדיסק יש קריאה שלא תוקנה (UNC)' ;;   media_errors) printf 'הדיסק דיווח על שגיאות נתונים שלא תוקנו (NVMe)' ;;
        program_fail) printf 'הזיכרון של ה-SSD נכשל בכתיבה או במחיקה' ;;   data_path) printf 'שגיאות בנתיב הנתונים בתוך הדיסק' ;;
        selftest_failed) printf 'הבדיקה העצמית האחרונה של הדיסק נכשלה' ;;   nvme_reliability) printf 'הבקר מדווח שהאמינות של הדיסק נפגעה (NVMe)' ;;
        f1_observed) printf 'נצפה F1 בהדלקה' ;;   # #1858: a mark by serial (f1mark.sh), not a SMART word
        media_readonly) printf 'הבקר נעל את הדיסק לקריאה בלבד (NVMe)' ;;   no_table) printf 'טבלת הידע של SMART חסרה — לא נבדק' ;;
        standby) printf 'הדיסק במצב המתנה ולא הוער לבדיקת SMART' ;;   # #1775: smartctl -n standby
        cable) printf 'כבל/חריץ' ;;   disk) printf 'הדיסק' ;;   removed) printf 'המגירה נשלפה' ;;   network) printf 'הרשת נפלה' ;;   write_error) printf 'שגיאת כתיבה לדיסק' ;;   unclassified) printf 'לא סווג. %s' "$UNCLASSIFIED_NEXT_HE" ;;   # #4654: never the bare words -- what to do and how the mark clears
        *) printf 'סיבה לא מוכרת' ;;   # the word itself stays in the log and the disk_event
    esac
}

smart_why_he() {
    # $1 = verdict (warn|failed_last|fail|...), $2 = reason -> one Hebrew phrase for the
    # question, the skip and the replace lines (smartgate.sh) -- never the raw words.
    _sw_r=$(smart_reason_he "$2")
    case "$1" in
        failed_last) printf 'נכשל בשיכפול הקודם%s' "${_sw_r:+ — סיבה: $_sw_r}" ;;
        warn) printf 'SMART אזהרה%s' "${_sw_r:+ ($_sw_r)}" ;;
        fail) printf 'SMART תקול%s' "${_sw_r:+ ($_sw_r)}" ;;
        *) printf 'SMART לא נבדק' ;;
    esac
}
