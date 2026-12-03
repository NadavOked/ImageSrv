"""Remote mode ("מצב שלט", #3066): the deploy user's phone login on the console (443).

Nadav 13/11 + 30/11 + 01/12: remote mode is a path inside the console, not a separate port; the
deploy user enters it with the password alone (no MFA), and the switch in the settings is off by
default. Off = the deploy user is refused on the console exactly as before (#1073).

The session it issues carries `auth.PURPOSE_REMOTE`. It is **not** a console session: it is allowed
on `PATH_PREFIX` only, every other path answers 403 (deny by default), and the switch is read on
every request -- turning it off ends the session at once, like a role change does (#91). The screen
and the deploy actions (images and rounds only) are added under that prefix; nothing else is opened here.
"""

from server.db import get_setting, SqlConnection

SETTING = "remote_mode_enabled"
LABEL_HE = "מצב שלט: משתמש הפצה נכנס מהטלפון"
PATH_PREFIX = "/api/console/remote/"
OFF_HE = "מצב שלט כבוי בהגדרות"
#: #3066: מי רואה מוניטור בשלט (המוקאף שנדב אישר ב-01/12 מציג את הלשונית לשניהם). להצר -- כאן.
MONITOR_ROLES = ("admin", "deploy")


def enabled(conn: SqlConnection) -> bool:
    """Only an explicit "true" turns it on; a missing or unreadable value is off."""
    return get_setting(conn, SETTING) == "true"


def path_allowed(path: str) -> bool:
    return path.startswith(PATH_PREFIX)


# --- which screen does `/console/` serve (#3066, Nadav 01/12) ------------------------------------
#
# Same console address for everyone. From a phone the server serves the remote screen, from a computer
# the console exactly as today. Server side: Client Hints and User-Agent. A manual choice (`?ui=`, kept
# in a cookie) beats detection. Anything not certain is the console (principle 1: the default is the
# behaviour that already exists), and so is everything while the switch is off.

UI_COOKIE = "imagesrv_ui"
UI_REMOTE = "remote"
UI_FULL = "full"
PHONE, COMPUTER, UNKNOWN = "phone", "computer", "unknown"

_PHONE_UA = ("iphone", "ipod", "windows phone")
_COMPUTER_UA = ("windows nt", "macintosh", "x11;", "cros ", "linux x86", "linux i686")


def detect(headers) -> str:
    """phone / computer / unknown from the request headers (any mapping with case-insensitive `get`)."""
    hint = (headers.get("sec-ch-ua-mobile") or "").strip()
    if hint == "?1":
        return PHONE
    if hint == "?0":
        return COMPUTER
    ua = (headers.get("user-agent") or "").lower()
    if not ua:
        return UNKNOWN
    if any(token in ua for token in _PHONE_UA) or ("android" in ua and "mobile" in ua):
        return PHONE
    if any(token in ua for token in _COMPUTER_UA):
        return COMPUTER
    return UNKNOWN


def chosen_ui(query_ui: str | None, cookie_ui: str | None) -> str | None:
    """The manual choice: the query beats the cookie; a value that is not one of the two is no choice."""
    for value in (query_ui, cookie_ui):
        if value in (UI_REMOTE, UI_FULL):
            return value
    return None


def wants_remote(conn: SqlConnection | None, headers, query_ui: str | None = None,
                 cookie_ui: str | None = None) -> bool:
    """True only when the switch is on and (the person chose it, or no choice and this is a phone)."""
    if conn is None or not enabled(conn):
        return False
    choice = chosen_ui(query_ui, cookie_ui)
    return choice == UI_REMOTE if choice else detect(headers) == PHONE
