#!/bin/sh
# secagents.sh -- #2558: warn after a capture that the image carries a security / monitoring agent.
#
# A Windows with such an agent keeps a machine identity (an agent id, a tenant key) that every clone then
# shares: all the machines look like one in the vendor's console until the identity is regenerated (sysprep, or
# removing the registration and registering again). The capture is not blocked and the disk is not changed: the
# check is read-only (ntfsls reads the raw partition, nothing is mounted), and its answer is a note in the same
# orange field as the BitLocker note -- the console and the GUI show it while the capture runs and on its "done".
#
# THREE answers per partition, never two (principle 5): found | not found | not checked. "Not checked" is its own
# note. The list below is an INITIAL one from the vendors' public install paths; the real list (services, folders,
# registry keys that hold a machine/tenant id) is built from the college's build machine and replaces it (#2558,
# principle 5b: a list from memory is a quotation, not evidence). Paths only for now; services and registry keys
# need the SYSTEM hive and wait for that list. Measured on a real image (01/12, LabRoot img_3fa17f, a clean HP Windows 11):
# HP Touchpoint Analytics is registered with HP's cloud (machine identity); Defender for Endpoint's folder and its
# "Sense" service exist on EVERY Windows 11, onboarded or not, so they are not evidence and are not in the list.

# id|name|path on the NTFS volume
security_agents_list() {
    cat <<'LIST'
crowdstrike|CrowdStrike Falcon|/Windows/System32/drivers/CrowdStrike
sentinelone|SentinelOne|/Program Files/SentinelOne
carbonblack|VMware Carbon Black|/Program Files/Confer
sophos|Sophos|/Program Files/Sophos
symantec|Symantec Endpoint Protection|/Program Files/Symantec
trellix|Trellix / McAfee|/Program Files/McAfee
eset|ESET|/Program Files/ESET
cortex-xdr|Cortex XDR|/Program Files/Palo Alto Networks/Traps
tanium|Tanium|/Program Files (x86)/Tanium
qualys|Qualys Cloud Agent|/Program Files/Qualys
rapid7|Rapid7 Insight Agent|/Program Files/Rapid7
splunk-uf|Splunk Universal Forwarder|/Program Files/SplunkUniversalForwarder
datadog|Datadog Agent|/Program Files/Datadog
hp-touchpoint|HP Touchpoint Analytics|/ProgramData/HP/HP Touchpoint Analytics Client
zabbix|Zabbix Agent|/Program Files/Zabbix Agent
LIST
}

# $1=node. stdout: one line per agent found ("name (path)"); rc 0 = checked (empty output = none), rc 2 = not checked
# (stdout = why). The control probe -- /Windows must list -- is what makes "not found" mean not found: ntfsls
# exits 1 for a missing path and for an unreadable volume alike.
security_agents_scan() {
    command -v ntfsls >/dev/null 2>&1 || { echo "הכלי ntfsls חסר"; return 2; }
    ntfsls -f -p /Windows "$1" >/dev/null 2>&1 </dev/null || { echo "לא נקרא Windows במחיצה (ntfsls)"; return 2; }
    security_agents_list | while IFS='|' read -r _sa_id _sa_name _sa_path; do
        ntfsls -f -p "$_sa_path" "$1" >/dev/null 2>&1 </dev/null && printf '%s (%s)\n' "$_sa_name" "$_sa_path"
    done
    return 0
}

# $1=disk $2=parts file (idx|guid|...). Appends the note to the target's error field, idempotent. Never fails the capture.
capture_agents_note() {
    _san_found=""; _san_unchecked=""; _san_n=0
    while IFS='|' read -r _san_idx _san_rest; do
        _san_node=$(partition_node "$1" "$_san_idx"); _san_fs=$(_fs_of "$_san_node")
        case "$_san_fs" in ntfs|ntfs-3g) ;; *) continue ;; esac
        _san_out=$(security_agents_scan "$_san_node"); _san_rc=$?
        if [ "$_san_rc" != 0 ]; then _san_unchecked="${_san_unchecked:+$_san_unchecked, }$_san_idx"; log "WARNING: $1: agents scan of partition $_san_idx not done: $_san_out"
        elif [ -n "$_san_out" ]; then
            _san_found="${_san_found:+$_san_found; }$(printf '%s\n' "$_san_out" | awk 'NR > 1 { printf "; " } { printf "%s", $0 }')"
            _san_n=$((_san_n + $(printf '%s\n' "$_san_out" | awk 'END { print NR }')))
        fi
    done < "$2"
    _san_note=""
    # The wording is a CONTRACT with the two screens that draw the table (console capture_detail.js, native agentsnote.c):
    #   <head>: <name> (<path>); <name> (<path>). אחרי שיכפול, ... לא שונה דבר בדיסק.     (interfaces.md, #2558)
    # A name or path in the list must never contain "; " -- test_capture_agents_2558.py holds that.
    if [ -n "$_san_found" ]; then
        if [ "$_san_n" = 1 ]; then _san_head="נמצא סוכן אחד שנרשם באימג' עם זהות מכונה"; else _san_head="נמצאו $_san_n סוכנים שנרשמו באימג' עם זהות מכונה"; fi
        _san_note="$_san_head: $_san_found. אחרי שיכפול, כל המחשבים יציגו אותה זהות מול שרת הניהול של הסוכן. לא שונה דבר בדיסק."
    fi
    [ -z "$_san_unchecked" ] || _san_note="${_san_note:+$_san_note · }לא הצלחנו לבדוק סוכנים במחיצה $_san_unchecked."
    [ -n "$_san_note" ] || return 0
    _san_old=""; [ ! -f "$RUN_DIR/targets/$1/error" ] || _san_old=$(cat "$RUN_DIR/targets/$1/error") || return 0
    case "$_san_old" in *"$_san_note"*) return 0 ;; esac
    printf '%s\n' "${_san_old:+$_san_old · }$_san_note" > "$RUN_DIR/targets/$1/error" || { log "WARNING: $1: could not record the agents note"; return 0; }
    log "WARNING: $1: $_san_note"
}
