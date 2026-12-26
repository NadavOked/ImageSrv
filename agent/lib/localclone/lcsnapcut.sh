# lcsnapcut.sh -- #5228: _snap_unhib and _snap_cut, moved out of lcsnap.sh (300-line wall) with no change. POSIX sh (busybox ash).

_snap_unhib() {
    # $1 idx, $2 the view's node, $3 its name. #2208: the hibernation dropped
    # on the view (the source is only read). 0 + $_sr/src_unhib = what was done;
    # else _snap_back's code: 3 = the store filled, 1 + LC_ERROR = the drop failed.
    log "local clone: partition $1 of the source is hibernated (Fast Startup) -- dropping it on the RAM view (#2208)"
    ntfs_unhibernate "$2"; _su_rc=$?
    _snap_valid "$3" || { log "the view of partition $1 is not valid after the drop: ${_sv_st:-no status}"
        LC_SNAP_WHY="העותק של מחיצה $1 אינו תקין אחרי ביטול ההשהיה (המאגר בזיכרון התמלא?) — הפרטים ביומן"; _snap_back 3; return; }
    log "view of partition $1: the drop rc=$_su_rc, its RAM store holds $_sv_use sectors (#2208)"
    if [ "$_su_rc" -ne 0 ]; then
        if [ "$_sn_u" = capture ]; then   # #2213: the owner's wording (mockup 13, 30/10)
        LC_ERROR="המקור במצב שינה של Windows (Fast Startup), וביטול ההשהיה בעותק של מחיצה $1 נכשל — לא נקלט. ב-Windows של המקור: ⁦powercfg /h off⁩, ואז כיבוי — המקור לא נכתב"
        else
        LC_ERROR="המקור במצב שינה של Windows (Fast Startup), וביטול ההשהיה בעותק של מחיצה $1 נכשל — אי אפשר לכווץ אותו לדיסק הזה, שקטן ממנו. ב-Windows של המקור: ⁦powercfg /h off⁩, ואז כיבוי — המקור לא נכתב"
        fi
        _snap_back 1; return; fi
    _su_a=unhibernated; [ "$NTFS_UNHIB_LOGFILE" = 0 ] || _su_a=unhibernated_logfile
    echo "$_su_a" > "$_sr/src_unhib" || { LC_ERROR="לא הצלחנו לרשום שההשהיה בוטלה בעותק — המקור לא נכתב"; _snap_back 1; return; }
}

_snap_cut() {
    # $1 idx, $2 the shrunk view's name, $3 the new length in sectors. A dm
    # linear over the view's first $3 sectors -- the partition at its new
    # size -- read back by table (over the view's own major:minor) and by
    # size (blockdev). _sc_node = its node; 3 + LC_SNAP_WHY otherwise.
    _sc_name="lc-cut-$1"; _sc_node="$DEVROOT/mapper/$_sc_name"
    echo "$_sc_name" >> "$_sr/snap/names"   # before create, as the view
    _snap_dm create "$_sc_name" --table "0 $3 linear $DEVROOT/mapper/$2 0" >> "$LOG_FILE" 2>&1 \
        || { LC_SNAP_WHY="לא הצלחנו להציג את העותק של מחיצה $1 בגודלו החדש (dmsetup create $_sc_name)"; return 3; }
    _sc_mm=$(_snap_dm info -c --noheadings -o major,minor --separator : "$2" 2>> "$LOG_FILE" | tr -d ' ')
    _sc_got=$(_snap_dm table "$_sc_name" 2>> "$LOG_FILE") && _sc_b=$(blockdev --getsize64 "$_sc_node" 2>> "$LOG_FILE") &&
    [ -n "$_sc_mm" ] && [ "$_sc_got" = "0 $3 linear $_sc_mm 0" ] && [ "$_sc_b" = $(($3 * 512)) ] && return 0
    log "the cut of partition $1 did not read back: table '$_sc_got' (want '0 $3 linear $_sc_mm 0'), size '$_sc_b' (want $(($3 * 512)))"
    LC_SNAP_WHY="העותק של מחיצה $1 לא נקרא בחזרה בגודלו החדש ($(($3 * 512)) בייט) — הפרטים ביומן"; return 3
}
