"""#2531: `locations` ו-`backup_target` אינם מייבאים זה את זה (גם לא בתוך פונקציה) --
הם נפגשים רק ב-`server/storage/fstab.py`."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def imports(path: str) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse((ROOT / path).read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.update(f"{node.module}.{a.name}" for a in node.names)
        elif isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
    return found


def test_the_storage_locations_module_does_not_import_the_backup_target():
    assert not {i for i in imports("server/storage/locations.py") if "backup_target" in i}


def test_the_backup_target_does_not_import_the_storage_locations():
    assert not {i for i in imports("server/system/backup_target.py")
                if i.startswith("server.storage")}


def test_the_backup_mount_is_still_in_the_fstab_block(monkeypatch):
    from server.storage import fstab
    entry = {"source": "nas:/b", "target": "/mnt/b", "fstype": "nfs", "opts": "x"}
    monkeypatch.setattr(fstab, "fstab_entry", lambda _conn: entry)
    monkeypatch.setattr(fstab.sl, "list_rows", lambda _conn: [])
    assert fstab.fstab_entries(None) == [entry]
