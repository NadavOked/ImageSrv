"""#3993: "set a new password" beside "clear" (Nadav 01/12, "both"), as the agent's tool does it.

Debian 13's chntpw (140201) has no "set new" entry in its user menu (measured 01/12), so the tool asks the binary it has
and refuses when the menu does not offer it -- nothing mounted read-write is written, and the answer is "could not do
it", never green. The write path is held against a fake chntpw that has the entry; a real SAM is metal (needs:metal).
The new password is a file, never an argument, never printed.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from test_tools_windows_part_3058 import fake, lab, lines, run

PW = "Tr1cky-Pass:word 7"

#: a chntpw like 0.99.6: its user menu offers "Edit (set new) user password"; option 2 reads the password and writes the SAM
CAPABLE = r'''
echo "chntpw $*" >> "$STATE/chntpw"
for last; do :; done
while read -r l; do
  case "$l" in
    q) echo "menu: 1 - Clear (blank) user password"; echo "menu: 2 - Edit (set new) user password" ;;
    2) read -r pw; echo "$pw" > "$STATE/pw-seen"; echo changed >> "$last" ;;
  esac
done
'''
#: Debian 13's: the menu has "Unlock and enable user account" in the place of "set new"
DEBIAN = r'''
echo "chntpw $*" >> "$STATE/chntpw"
echo "menu: 1 - Clear (blank) user password"; echo "menu: 2 - Unlock and enable user account"
'''


def with_pw(tmp_path: Path, env: dict[str, str], chntpw: str, *, password: str | None = PW) -> dict[str, str]:
    fake(tmp_path / "bin", "chntpw", chntpw)
    if password is not None:
        (tmp_path / "run").mkdir(exist_ok=True)
        (tmp_path / "run" / "winpw.new").write_text(password + "\n", encoding="utf-8", newline="\n")
    return env


def test_a_chntpw_without_the_set_entry_is_refused_and_nothing_is_written(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), DEBIAN)
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student")
    assert done.returncode == 2, (done.stderr, out)
    assert 'אינו מציע "קבע סיסמה חדשה"' in out and "הסיסמה לא שונתה" in out
    assert "הסיסמה לא שונתה" in out and "לא נכתב דבר" in out
    assert len(lines(tmp_path, "umounts")) == 1                      # unmounted on the refusal too
    assert not (tmp_path / "run" / "winpw.new").exists()             # the password file never outlives the run


def test_the_warning_about_dpapi_is_in_the_output_and_the_password_never_is(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE)
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student")
    assert "הסיסמאות והמפתחות השמורים" in out and "ניקוי סיסמה אינו מוחק אותם" in out
    assert PW not in out and PW not in done.stdout + done.stderr
    assert not any(PW in c for c in lines(tmp_path, "chntpw"))       # not an argument either


def test_a_chntpw_that_offers_it_writes_the_password_and_the_sam_is_proven_changed(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE)
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student")
    assert done.returncode == 0, (done.stderr, out)
    assert (tmp_path / "state" / "pw-seen").read_text(encoding="utf-8").strip() == PW
    assert [m.split()[1] for m in lines(tmp_path, "mounts")] == ["rw,nosuid,nodev"]
    assert len(lines(tmp_path, "umounts")) == 1
    assert not (tmp_path / "run" / "winpw.new").exists()


def test_a_reported_success_with_an_unchanged_sam_is_not_a_new_password(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE.replace('echo changed >> "$last"', ':'))
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student")
    assert done.returncode == 2 and "לא השתנה" in out


def test_no_password_given_is_refused_before_any_mount(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE, password=None)
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student")
    assert done.returncode == 2 and "לא נמסרה סיסמה חדשה" in out
    assert lines(tmp_path, "mounts") == []


def test_without_the_red_windows_confirmation_nothing_happens(tmp_path):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE)
    done, out = run(tmp_path, env, "win-blank-password", "set:/dev/sda3:student", confirm="wrong")
    assert done.returncode == 3, out
    assert lines(tmp_path, "mounts") == []


@pytest.mark.parametrize("spec", ["set:sda3:student", "set:/dev/sda3", "set:/dev/sda3:"])
def test_a_spec_that_is_not_dev_and_user_is_refused(tmp_path, spec):
    env = with_pw(tmp_path, lab(tmp_path), CAPABLE)
    done, out = run(tmp_path, env, "win-blank-password", spec)
    assert done.returncode == 2 and "נדרש DEV:USER" in out
    assert lines(tmp_path, "mounts") == []


def test_clearing_is_untouched_by_the_new_mode(tmp_path):
    env = lab(tmp_path)
    done, out = run(tmp_path, env, "win-blank-password", "/dev/sda3:student")
    assert done.returncode == 0, (done.stderr, out)
