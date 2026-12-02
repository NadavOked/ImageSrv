"""#2594: ההגדרות הניתנות לכתיבה ואימותן יצאו מ-`console/api.py` ל-`console/settings_rules.py`, בלי שינוי התנהגות.

הטסטים הקיימים (`test_idle_logout_setting`, `test_journal_events_he`, `test_server_cap_3464` ועוד) הם ההוכחה שההתנהגות לא זזה;
כאן ננעל הגבול החדש: המודול אינו מייבא את `api` (עלה, בלי מעגל), ו-`api` מחזיק את אותם עצמים בשמות הישנים.
"""
from __future__ import annotations

import ast
from pathlib import Path

CONSOLE = Path(__file__).resolve().parent.parent / "server" / "console"
MOVED = ("IDLE_SETTING", "IDLE_MAX_MINUTES", "IDLE_REFUSAL_HE", "_idle_seconds", "WRITE_SETTINGS",
         "BOOLEAN_SETTINGS", "_setting_integer", "_validate_write_settings")


def _defined_in(path: Path) -> set[str]:
    out: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            out.update(t.id for t in node.targets if isinstance(t, ast.Name))
    return out


def test_the_settings_rules_module_is_a_leaf_of_api():
    tree = ast.parse((CONSOLE / "settings_rules.py").read_text(encoding="utf-8"))
    seen = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    seen |= {f"{n.module}.{a.name}" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module for a in n.names}
    assert "server.console.api" not in seen, seen


def test_the_rules_are_defined_there_and_no_longer_in_api():
    assert set(MOVED) <= _defined_in(CONSOLE / "settings_rules.py")
    assert not set(MOVED) & _defined_in(CONSOLE / "api.py")


def test_api_keeps_the_old_names_as_the_same_objects():
    from server.console import api, settings_rules
    for name in MOVED:
        assert getattr(api, name) is getattr(settings_rules, name), name
