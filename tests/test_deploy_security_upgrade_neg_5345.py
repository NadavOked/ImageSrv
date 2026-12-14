"""#5345 -- negative control for `deploy/security-upgrade.sh`.

`test_security_pool_1411.py` builds a fake server (`World`: the tag's tree, a release directory with the
pool tar, apt/dpkg/curl that keep "installed" versions in a file) and pins the main paths.  A mutation run
over the script showed which answers were still free: every message and exit code of the packages.txt
check, the no-pool and already-applied answers, what a failed download / a wrong hash / a tar that does not
open / a pool without trixie each say, the exact apt command lines, the timesyncd swap, what the state file
records, and the two ways the final record can fail.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import sys
import tarfile
from pathlib import Path

import pytest
from test_installer_1131 import fake_tool, posix
from test_security_pool_1411 import ASSET, DAY, OLD, POOL, POSIX, World

TAG = "v0.80.0"
H = "עדכוני מערכת: "


@pytest.fixture()
def bindir(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def last(done) -> str:
    return done.stdout.rstrip("\n").splitlines()[-1]


def replace_pool(world: World, raw: bytes) -> None:
    """Whatever the release carries, and a lock that says exactly that (so only what is INSIDE is judged)."""
    (world.release / ASSET).write_bytes(raw)
    lock = world.repo / "deploy" / "security-pool.json"
    doc = json.loads(lock.read_text(encoding="utf-8"))
    doc |= {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
    lock.write_text(json.dumps(doc), encoding="utf-8")


def tar_of(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, payload in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    return buf.getvalue()


# ---- tools/iso/packages.txt of the tag ----------------------------------------------------------------

@POSIX
def test_a_packages_list_that_is_not_there_is_exit_2_and_nothing_is_downloaded(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.packages_txt.unlink()
    done = world.run()
    assert done.returncode == 2
    assert last(done) == f"{H}tools/iso/packages.txt של {TAG} לא נקרא — לא נבדק אילו חבילות חסרות בשרת"
    assert not world.calls("curl") and not world.calls("apt-get")


@POSIX
@pytest.mark.parametrize("text", ["", "# only a comment\n", "   \t  \n\n"])
def test_a_packages_list_with_no_package_is_exit_2(tmp_path, bindir, text):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.packages_txt.write_text(text, encoding="utf-8")
    done = world.run()
    assert done.returncode == 2 and last(done) == f"{H}tools/iso/packages.txt של {TAG} ריק או לא נקרא"


@POSIX
@pytest.mark.parametrize("bad", ["-dash", "+plus", "UPPER_case", "pkg;rm", "a/b", "name:amd64", "x=1"])
def test_a_package_name_that_is_not_a_debian_name_is_exit_2_and_named_with_grep_zero(tmp_path, bindir, bad):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.packages_txt.write_text(f"python3\n{bad}\n", encoding="utf-8")
    done = world.run()
    assert done.returncode == 2
    assert last(done) == f"{H}tools/iso/packages.txt של {TAG} לא תקין (grep 0): {bad}"
    assert not world.calls("apt-get")


@POSIX
def test_names_with_dots_pluses_and_dashes_and_a_comment_after_them_are_read_as_names(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed={**OLD, "g++-14": "14-1", "libfoo2.1": "1"})
    world.packages_txt.write_text("python3\t libssl3t64   # why\n\ndnsmasq-base g++-14\nlibfoo2.1 # x\n# last\n", encoding="utf-8")
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr


# ---- a release without a lock ---------------------------------------------------------------------------

@POSIX
def test_no_pool_and_a_package_the_tag_needs_is_exit_7_naming_the_package(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=None, installed=OLD, wanted=[*OLD, "ifenslave", "chrony"])
    done = world.run()
    assert done.returncode == 7
    assert last(done) == f"{H}הגרסה {TAG} אינה נושאת מאגר, ואין מאיפה להתקין את מה שהיא דורשת: chrony ifenslave"
    assert not world.calls("curl") and not world.calls("apt-get")


@POSIX
def test_no_pool_and_nothing_missing_says_there_is_nothing_to_install_and_exits_0(tmp_path, bindir):
    done = World(tmp_path, bindir, pool=None, installed=OLD).run()
    assert done.returncode == 0
    assert last(done) == f"{H}הגרסה {TAG} אינה נושאת מאגר עדכוני אבטחה — אין מה להתקין"


@POSIX
def test_no_pool_and_a_package_check_that_could_not_run_is_exit_4(tmp_path, bindir):
    done = World(tmp_path, bindir, pool=None, installed=OLD).run(FAKE_DPKG_QUERY_BROKEN="1")
    assert done.returncode == 4
    assert last(done) == f"{H}בדיקת החבילות המותקנות מול packages.txt לא רצה — לא הותקן דבר"


# ---- the lock and what was applied already -------------------------------------------------------------------

@POSIX
def test_a_lock_that_is_not_valid_is_exit_2_with_the_readers_own_words(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    (world.repo / "deploy" / "security-pool.json").write_text('{"asset": "x"}', encoding="utf-8")
    done = world.run()
    assert done.returncode == 2
    assert last(done) == f"{H}deploy/security-pool.json של {TAG} לא תקין: security-pool.json is not valid: asset: 'x'"
    assert not world.calls("curl")


@POSIX
def test_the_pool_that_is_already_applied_is_said_with_its_date_and_asset_and_exit_0(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    assert world.run().returncode == 0
    done = world.run()
    assert done.returncode == 0 and last(done) == f"עדכוני מערכת מתאריך {DAY} כבר מותקנים (המאגר {ASSET})"
    assert len(world.calls("curl")) == 1


@POSIX
def test_an_applied_pool_with_a_package_the_list_now_needs_is_said_and_applied_again(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={**POOL, "ifenslave": "2.14"}, installed=OLD)
    first = world.run()
    assert first.returncode == 0, first.stdout
    world.packages_txt.write_text(world.packages_txt.read_text(encoding="utf-8") + "ifenslave\n", encoding="utf-8")
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{H}המאגר {ASSET} כבר הוחל, אבל חסרות חבילות מהרשימה: ifenslave" in done.stdout


@POSIX
def test_an_applied_pool_whose_package_check_could_not_run_is_exit_4_not_already_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    assert world.run().returncode == 0
    done = world.run(FAKE_DPKG_QUERY_BROKEN="1")
    assert done.returncode == 4
    assert last(done) == f"{H}בדיקת החבילות המותקנות מול packages.txt לא רצה — לא הותקן דבר"


# ---- the download and what is in it -----------------------------------------------------------------------------

@POSIX
def test_the_download_is_announced_with_the_asset_the_size_and_the_source(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run()
    size = (world.release / ASSET).stat().st_size
    assert f"{H}מוריד {ASSET} ({size} בתים) מ-file://{posix(world.release)}" in done.stdout


@POSIX
def test_a_failed_download_is_exit_3_with_curls_words_and_leaves_no_work_directory(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    (world.release / ASSET).unlink()
    done = world.run()
    assert done.returncode == 3
    assert last(done) == f"{H}הורדת {ASSET} נכשלה: curl: (22) The requested URL returned error: 404"
    assert not world.calls("apt-get") and world.state() is None
    assert not (world.data / "security-pool").exists()


@POSIX
def test_a_pool_that_is_not_the_signed_one_is_exit_3_with_what_was_received_and_nothing_is_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, tamper=True)
    done = world.run()
    got = (world.release / ASSET).read_bytes()
    assert done.returncode == 3
    assert last(done) == (f"{H}{ASSET} שהורד אינו תואם לגיבוב שבגרסה החתומה "
                          f"(גודל {len(got)}, sha256 {hashlib.sha256(got).hexdigest()}) — נדחה")
    assert not world.calls("apt-get") and world.state() is None


@POSIX
def test_the_right_size_with_the_wrong_hash_is_refused_and_so_is_the_right_hash_with_the_wrong_size(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    lock = world.repo / "deploy" / "security-pool.json"
    doc = json.loads(lock.read_text(encoding="utf-8"))
    lock.write_text(json.dumps(doc | {"sha256": "0" * 64}), encoding="utf-8")
    assert world.run().returncode == 3
    lock.write_text(json.dumps(doc | {"size": doc["size"] + 1}), encoding="utf-8")
    assert world.run().returncode == 3 and not world.calls("apt-get")


@POSIX
def test_a_pool_that_does_not_open_is_exit_3_in_name(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    replace_pool(world, b"this is not a tar archive " * 40)
    done = world.run()
    assert done.returncode == 3 and last(done) == f"{H}פתיחת {ASSET} נכשלה" and not world.calls("apt-get")


@POSIX
def test_a_pool_without_dists_trixie_is_exit_3_in_name(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    replace_pool(world, tar_of({"pool-date": b"x\n", "dists/bookworm/main/binary-amd64/Packages.gz": b"x"}))
    done = world.run()
    assert done.returncode == 3 and last(done) == f"{H}ב-{ASSET} אין dists/trixie — אין מאגר"


@POSIX
def test_a_file_under_dists_trixie_is_not_a_component(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    replace_pool(world, tar_of({"dists/trixie/Release": b"Codename: trixie\n"}))
    assert world.run().returncode == 3


@POSIX
def test_an_index_that_is_empty_is_not_all_up_to_date_it_is_exit_4(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    replace_pool(world, tar_of({"dists/trixie/main/binary-amd64/Packages.gz": gzip.compress(b"")}))
    done = world.run()
    assert done.returncode == 4 and last(done) == f"{H}בדיקת הגרסאות המותקנות מול המאגר לא רצה — לא הותקן דבר"
    assert not world.calls("apt-get")


@POSIX
def test_a_version_check_that_broke_is_exit_4_and_the_pool_is_not_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(FAKE_DPKG_QUERY_BROKEN="1")
    assert done.returncode == 4 and last(done) == f"{H}בדיקת הגרסאות המותקנות מול המאגר לא רצה — לא הותקן דבר"
    assert not world.calls("apt-get")


# ---- packages the tag needs that the server lacks ------------------------------------------------------------------

@POSIX
def test_a_needed_package_that_the_pool_does_not_carry_is_exit_7_and_nothing_is_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=[*OLD, "ifenslave", "zzz-new"])
    done = world.run()
    assert done.returncode == 7
    assert last(done) == f"{H}חבילות שהגרסה דורשת אינן במאגר החתום של {TAG} ({ASSET}) — לא הותקן דבר: ifenslave zzz-new"
    assert not world.calls("apt-get") and world.state() is None


@POSIX
def test_a_needed_package_that_the_pool_carries_is_announced_and_installed_in_name(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={**POOL, "ifenslave": "2.14"}, installed=OLD, wanted=[*OLD, "ifenslave"])
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{H}חבילות חדשות בגרסה: ifenslave" in done.stdout
    assert world.installed()["ifenslave"] == "2.14"
    assert world.state() == {"date": DAY, "sha256": json.loads((world.repo / "deploy" / "security-pool.json").read_text(encoding="utf-8"))["sha256"],
                             "asset": ASSET, "tag": TAG, "upgraded": "2", "installed": "1"}


# ---- the apt command lines ----------------------------------------------------------------------------------------

@POSIX
def test_apt_is_told_to_see_only_this_pool_and_to_update_it_quietly(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run()
    work = posix(world.data / "security-pool")
    opts = (f"-o Dir::Etc::SourceList={work}/sources.list -o Dir::Etc::SourceParts={work}/sources.list.d "
            f"-o Dir::State::Lists={work}/lists -o Dir::Cache={work}/cache -o Acquire::Retries=0 -o DPkg::Lock::Timeout=120")
    apt = world.calls("apt-get")
    assert apt[0] == f"apt-get {opts} update -qq"
    assert world.sources().splitlines() == [f"deb [trusted=yes] file:{work}/repo trixie main"] * 2   # update, install


@POSIX
def test_the_install_names_the_lagging_packages_and_refuses_removals_recommends_and_prompts(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run()
    work = posix(world.data / "security-pool")
    opts = (f"-o Dir::Etc::SourceList={work}/sources.list -o Dir::Etc::SourceParts={work}/sources.list.d "
            f"-o Dir::State::Lists={work}/lists -o Dir::Cache={work}/cache -o Acquire::Retries=0 -o DPkg::Lock::Timeout=120")
    assert world.calls("apt-get")[1] == (f"apt-get {opts} -y -q --no-remove --no-install-recommends -o Dpkg::Options::=--force-confdef "
                                         "-o Dpkg::Options::=--force-confold install libssl3t64 dnsmasq-base")
    assert len(world.calls("apt-get")) == 2


@POSIX
def test_the_lagging_packages_are_announced_with_their_count_and_names(tmp_path, bindir):
    done = World(tmp_path, bindir, pool=POOL, installed=OLD).run()
    assert f"{H}2 חבילות לעדכון: libssl3t64 dnsmasq-base" in done.stdout


@POSIX
def test_only_the_last_twenty_lines_of_apts_answer_are_shown(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "apt-get", 'case " $* " in *" update "*) exit 0 ;; esac\n'
              'for i in $(seq 1 30); do echo "line $i"; done; exit 0')
    done = world.run()
    assert done.returncode == 6                                      # nothing was installed: the check afterwards says so
    shown = done.stdout.splitlines()
    assert "line 10" not in shown and "line 11" in shown and "line 30" in shown


@POSIX
def test_an_apt_update_that_failed_is_exit_4_with_the_last_line_and_nothing_is_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "apt-get", 'echo "first"; echo "E: Failed to fetch file:/x"; exit 100')
    done = world.run()
    assert done.returncode == 4
    assert last(done) == f"{H}apt-get update מול המאגר נכשל — לא הותקן דבר: E: Failed to fetch file:/x"
    assert len(world.calls("apt-get")) == 1


@POSIX
def test_nothing_to_update_does_not_run_apt_at_all_and_still_records_the_pool(tmp_path, bindir):
    installed = {**POOL}
    world = World(tmp_path, bindir, pool=POOL, installed=installed)
    done = world.run()
    assert done.returncode == 0 and not world.calls("apt-get")
    assert world.state()["upgraded"] == "0" and world.state()["installed"] == "0"


# ---- an install that failed ----------------------------------------------------------------------------------------------

@POSIX
def test_a_failed_install_is_exit_5_with_its_code_and_last_line_and_dpkg_is_repaired(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(FAKE_APT_UPGRADE_RC="100")
    assert done.returncode == 5
    assert last(done) == f"{H}apt-get install נכשל (קוד 100): E: Sub-process /usr/bin/dpkg returned an error code (1)"
    assert [c for c in world.calls("dpkg") if "--configure" in c] == ["dpkg --configure -a"]
    assert world.state() is None


@POSIX
def test_a_failed_install_whose_repair_also_failed_says_both(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "dpkg", 'case "$1" in --configure) exit 1 ;; --compare-versions) '
              '[ "$(printf "%s\\n%s\\n" "$2" "$4" | sort -V | tail -n 1)" = "$2" ]; exit $? ;; esac; exit 0')
    done = world.run(FAKE_APT_UPGRADE_RC="100")
    assert done.returncode == 5 and "apt-get install נכשל (קוד 100); גם dpkg --configure -a נכשל" in last(done)


@POSIX
def test_an_install_that_ran_past_its_ceiling_says_how_long_it_was_given(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(IMAGESRV_SECURITY_TIMEOUT="1", FAKE_APT_SLEEP="6")
    assert done.returncode == 5
    assert f"{H}apt-get install לא הסתיים תוך 1 ש'" in last(done)


# ---- the evidence after an install --------------------------------------------------------------------------------------

@POSIX
def test_an_apt_that_exited_0_but_changed_nothing_is_exit_6_naming_what_lags(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(FAKE_APT_NOOP="1")
    assert done.returncode == 6
    assert last(done) == f"{H}apt-get יצא 0, אבל לא עודכנו: libssl3t64 dnsmasq-base "
    assert world.state() is None


@POSIX
def test_a_needed_package_that_apt_did_not_install_is_exit_6_naming_it(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={**POOL, "ifenslave": "2.14"}, installed=OLD, wanted=[*OLD, "ifenslave"])
    done = world.run(FAKE_APT_NOOP="1")
    assert done.returncode == 6 and "apt-get יצא 0, אבל לא עודכנו:" in last(done)


@POSIX
def test_a_state_that_cannot_be_written_is_exit_6_and_says_the_updates_were_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    (world.data / "security-pool.json.tmp").mkdir()
    done = world.run()
    assert done.returncode == 6
    assert last(done) == f"עדכוני מערכת הותקנו, אבל {posix(world.data)}/security-pool.json לא נכתב"
    assert world.installed()["libssl3t64"] == "3.5.1-1+deb13u1"


@POSIX
def test_the_record_is_one_json_object_with_six_fields_in_order_and_no_temporary_left(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    assert world.run().returncode == 0
    text = (world.data / "security-pool.json").read_text(encoding="utf-8")
    doc = json.loads(text)
    assert list(doc) == ["date", "sha256", "asset", "tag", "upgraded", "installed"]
    assert (doc["date"], doc["asset"], doc["tag"], doc["upgraded"], doc["installed"]) == (DAY, ASSET, TAG, "2", "0")
    assert len(text.splitlines()) == 1
    assert not (world.data / "security-pool.json.tmp").exists()


@POSIX
def test_the_last_line_says_the_date_and_the_asset(tmp_path, bindir):
    done = World(tmp_path, bindir, pool=POOL, installed=OLD).run()
    assert last(done) == f"עדכוני מערכת מתאריך {DAY} מותקנים ({ASSET})"


@POSIX
def test_no_kernel_package_no_kernel_warning(tmp_path, bindir):
    assert "אזהרה: קרנל חדש" not in World(tmp_path, bindir, pool=POOL, installed=OLD).run().stdout


@POSIX
def test_a_new_kernel_warns_once_in_the_servers_own_words(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={"linux-image-amd64": "6.12.2"}, installed={"linux-image-amd64": "6.12.1"})
    done = world.run()
    assert done.returncode == 0, done.stdout
    warning = "אזהרה: קרנל חדש הותקן מעדכוני המערכת — בשרת עצמו הוא ייכנס לתוקף באתחול הבא"
    assert done.stdout.count(warning) == 1


# ---- the timesyncd -> chrony swap ------------------------------------------------------------------------------------------

def _swap_world(tmp_path: Path, bindir: Path, *, timesyncd: bool = True, swap_body: str | None = None,
                only_chrony: bool = False) -> World:
    """A server that has the tag's list plus chrony to get; `swap_body` is what the stub swap script does."""
    installed = {**(POOL if only_chrony else OLD), **({"systemd-timesyncd": "257.5-2"} if timesyncd else {})}
    wanted = [n for n in installed if n != "systemd-timesyncd"] + ["chrony"]
    world = World(tmp_path, bindir, pool={**POOL, "chrony": "4.6.1-1"}, installed=installed, wanted=wanted)
    done = f'echo "chrony 4.6.1-1" >> "{posix(world.tmp / "installed")}"'
    swap = world.repo / "deploy" / "timesync-swap.sh"
    swap.write_text('#!/usr/bin/env bash\nprintf "swap-sh %s\\n" "$*" >> "$FAKE_LOG"\n' + (swap_body or done) + "\n",
                    encoding="utf-8", newline="\n")
    return world


def _apt_installs(world: World) -> list[str]:
    return [c for c in world.calls("apt-get") if " install " in f" {c} "]


@POSIX
def test_chrony_is_swapped_in_after_the_other_packages_by_the_swap_script_with_the_same_apt_options(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir)
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{H}chrony תחליף את systemd-timesyncd בשלב נפרד, אחרי שאר החבילות" in done.stdout
    assert "chrony" not in _apt_installs(world)[0].split(" install ")[1].split()
    swap = world.calls("swap-sh")
    work = posix(world.data / "security-pool")
    assert len(swap) == 1 and swap[0].startswith(f"swap-sh {posix(world.repo)} {work}/repo -o Dir::Etc::SourceList={work}/sources.list ")
    assert swap[0].endswith("-o DPkg::Lock::Timeout=120")
    assert world.state()["installed"] == "1" and world.state()["upgraded"] == "2"


@POSIX
def test_what_the_swap_said_is_shown(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir, swap_body='echo "swapped ok"; echo "chrony 4.6.1-1" >> "' + "$FAKE_LOG" + '.x"')
    fake = world.repo / "deploy" / "timesync-swap.sh"
    fake.write_text(fake.read_text(encoding="utf-8").replace('>> "$FAKE_LOG.x"', f'>> "{posix(world.tmp / "installed")}"'),
                    encoding="utf-8", newline="\n")
    done = world.run()
    assert done.returncode == 0 and "swapped ok" in done.stdout.splitlines()


@POSIX
def test_a_swap_that_failed_is_exit_8_with_the_last_non_blank_line_of_its_answer(tmp_path, bindir):
    body = 'echo "step one"; echo "chrony did not start; back on timesyncd"; echo; exit 3'
    world = _swap_world(tmp_path, bindir, swap_body=body)
    done = world.run()
    assert done.returncode == 8
    assert last(done) == f"{H}chrony did not start; back on timesyncd"
    assert world.state() is None


@POSIX
def test_without_timesyncd_installed_chrony_is_an_ordinary_package_and_nothing_is_swapped(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir, timesyncd=False, swap_body="exit 9")
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert not world.calls("swap-sh")
    assert "chrony" in _apt_installs(world)[0].split(" install ")[1].split()


@POSIX
def test_a_timesyncd_check_that_broke_is_exit_4_and_nothing_is_installed(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir)
    fake_tool(bindir, "dpkg-query", 'for last; do :; done\n'
              '[ "$last" != systemd-timesyncd ] || exit 2\n'
              f'v=$(awk -v p="$last" \'$1 == p {{print $2}}\' "{posix(world.tmp / "installed")}")\n'
              '[ -n "$v" ] || exit 1\nprintf "install ok installed %s" "$v"')
    done = world.run()
    assert done.returncode == 4
    assert last(done) == f"{H}בדיקת systemd-timesyncd לא רצה (dpkg-query 2) — לא הותקן דבר"
    assert not _apt_installs(world)


@POSIX
def test_a_pool_where_chrony_is_all_that_is_missing_installs_it_through_the_swap_alone(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir, only_chrony=True)
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert len(world.calls("swap-sh")) == 1 and not _apt_installs(world)
    assert len(world.calls("apt-get")) == 1                              # the update that the swap needs
    assert world.state()["installed"] == "1" and world.state()["upgraded"] == "0"


# ---- the environment ----------------------------------------------------------------------------------------------------------

@POSIX
def test_the_tools_are_the_ones_the_environment_names(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    for src, dst in (("apt-get", "my-apt"), ("curl", "my-curl"), ("dpkg-query", "my-query"), ("dpkg", "my-dpkg")):
        (bindir / dst).write_bytes((bindir / src).read_bytes())
        (bindir / dst).chmod(0o755)
    done = world.run(IMAGESRV_APT="my-apt", IMAGESRV_CURL="my-curl", IMAGESRV_DPKG_QUERY="my-query", IMAGESRV_DPKG="my-dpkg")
    assert done.returncode == 0, done.stdout + done.stderr
    assert world.calls("my-apt") and world.calls("my-curl") and world.calls("my-query") and world.calls("my-dpkg")
    assert not world.calls("apt-get") and not world.calls("curl")


@POSIX
def test_the_download_ceiling_is_the_one_the_environment_names(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run(IMAGESRV_SECURITY_DL_TIMEOUT="77")
    assert "--max-time 77" in world.calls("curl")[0]


@POSIX
def test_a_release_from_github_is_fetched_from_the_release_of_the_tag_by_origin(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run(IMAGESRV_SECURITY_POOL_URL="", FAKE_ORIGIN="https://github.com/Acme/Srv.git/")
    assert world.calls("curl")[0].endswith(f"https://github.com/Acme/Srv/releases/download/{TAG}/{ASSET}")
    assert "--proto =https,file --proto-redir =https" in world.calls("curl")[0]


@POSIX
def test_a_trailing_slash_on_the_pool_url_is_dropped(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run(IMAGESRV_SECURITY_POOL_URL=f"file://{posix(world.release)}/")
    assert world.calls("curl")[0].endswith(f"file://{posix(world.release)}/{ASSET}")


# ---- the defensive answers: each check that can itself break, broken on purpose --------------------------------------

REAL = "PATH=/usr/bin:/bin "                       # a stub that wraps the real tool must not find itself


def only_for(bindir: Path, tool: str, when: str, then: str) -> None:
    """`tool` behaves as the real one unless `when` (a shell test on "$*") holds: then `then` runs."""
    fake_tool(bindir, tool, f'case "$*" in {when}) {then} ;; esac\n{REAL}exec {tool} "$@"')


@POSIX
def test_a_work_directory_that_cannot_be_made_is_exit_3_naming_it(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    only_for(bindir, "mkdir", "*security-pool*", "exit 1")
    done = world.run()
    assert done.returncode == 3
    assert last(done) == f"{H}לא נוצרה תיקיית העבודה {posix(world.data)}/security-pool"
    assert not world.calls("curl")


@POSIX
def test_an_origin_that_git_cannot_read_is_exit_3_with_gits_own_words(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "git", 'echo "fatal: No such remote origin"; exit 2')
    done = world.run(IMAGESRV_SECURITY_POOL_URL="")
    assert done.returncode == 3
    assert last(done) == f"{H}לא נקראה כתובת המקור של הגרסאות (git remote): fatal: No such remote origin"
    assert not world.calls("curl")


@POSIX
def test_an_origin_that_is_not_github_is_named_without_its_dot_git_and_is_exit_3(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(IMAGESRV_SECURITY_POOL_URL="", FAKE_ORIGIN="https://gitlab.com/acme/srv.git/")
    assert done.returncode == 3
    assert last(done) == f"{H}המקור https://gitlab.com/acme/srv אינו ריפו ב-github — לא ידוע מאיפה להוריד את {ASSET}"


@POSIX
@pytest.mark.parametrize("origin", ["https://github.com/acme", "https://github.com/acme/srv/extra", "http://github.com/a/b",
                                    "https://githubXcom/a/b", "xhttps://github.com/a/b", "https://github.com/a/b c"])
def test_only_a_whole_https_github_owner_slash_repo_is_a_source(tmp_path, bindir, origin):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    done = world.run(IMAGESRV_SECURITY_POOL_URL="", FAKE_ORIGIN=origin)
    assert done.returncode == 3 and "אינו ריפו ב-github" in last(done), origin
    assert not world.calls("curl")


@POSIX
def test_the_packages_check_that_breaks_after_the_version_check_passed_is_exit_4_with_nothing_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed={**OLD, "zzz-probe": "1"}, wanted=[*OLD, "zzz-probe"])
    only_for(bindir, "dpkg-query", "*zzz-probe", "echo 'dpkg-query: database locked' >&2; exit 2")
    done = world.run()
    assert done.returncode == 4
    assert last(done) == f"{H}בדיקת החבילות המותקנות מול packages.txt לא רצה — לא הותקן דבר"
    assert not world.calls("apt-get")


@POSIX
def test_the_pool_index_that_cannot_be_read_the_second_time_is_exit_4_in_name(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=[*OLD, "ifenslave"])
    marker = posix(tmp_path / "zcat-once")
    fake_tool(bindir, "zcat", f'if [ -e "{marker}" ]; then exit 1; fi\n: > "{marker}"\n{REAL}exec zcat "$@"')
    done = world.run()
    assert done.returncode == 4 and last(done) == f"{H}אינדקס המאגר לא נקרא — לא הותקן דבר"
    assert not world.calls("apt-get")


@POSIX
def test_an_index_that_reads_as_empty_the_second_time_is_not_a_pool_with_nothing_in_it(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=[*OLD, "ifenslave"])
    marker = posix(tmp_path / "zcat-once")
    fake_tool(bindir, "zcat", f'if [ -e "{marker}" ]; then exit 0; fi\n: > "{marker}"\n{REAL}exec zcat "$@"')
    done = world.run()
    assert done.returncode == 4 and last(done) == f"{H}אינדקס המאגר לא נקרא — לא הותקן דבר"


@POSIX
def test_a_grep_that_broke_while_comparing_is_exit_4_with_its_code_not_a_missing_package(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=[*OLD, "ifenslave"])
    only_for(bindir, "grep", "*-vxF*", "exit 2")
    done = world.run()
    assert done.returncode == 4
    assert last(done) == f"{H}בדיקת החבילות החסרות מול המאגר לא רצה (grep 2) — לא הותקן דבר"
    assert not world.calls("apt-get")


@POSIX
def test_a_version_check_that_breaks_only_after_the_install_is_exit_6_and_nothing_is_recorded(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    (bindir / "dpkg-query").rename(bindir / "dpkg-query.real")
    fake_tool(bindir, "dpkg-query", 'if grep -q " install " "$FAKE_LOG"; then echo "locked" >&2; exit 2; fi\n'
                                    f'exec "{posix(bindir)}/dpkg-query.real" "$@"')
    done = world.run()
    assert done.returncode == 6
    assert last(done) == f"{H}apt-get יצא 0, אבל בדיקת הגרסאות אחריו לא רצה"
    assert world.state() is None


@POSIX
def test_a_package_check_that_breaks_only_after_the_install_is_exit_6_and_nothing_is_recorded(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed={**OLD, "zzz-probe": "1"}, wanted=[*OLD, "zzz-probe"])
    real = bindir / "dpkg-query"
    real.rename(bindir / "dpkg-query.real")
    fake_tool(bindir, "dpkg-query", 'for last; do :; done\n'
                                    'if [ "$last" = zzz-probe ] && grep -q " install " "$FAKE_LOG"; then echo "locked" >&2; exit 2; fi\n'
                                    f'exec "{posix(bindir)}/dpkg-query.real" "$@"')
    done = world.run()
    assert done.returncode == 6
    assert last(done) == f"{H}apt-get יצא 0, אבל בדיקת החבילות המותקנות אחריו לא רצה"
    assert world.state() is None


# ---- what the second mutation run asked for -------------------------------------------------------------------------------

def with_status(bindir: Path, mapping: dict[str, str]) -> None:
    """dpkg-query answers `mapping[name]` for those names (exit 0) and as the harness does for the rest."""
    (bindir / "dpkg-query").rename(bindir / "dpkg-query.real")
    cases = "".join(f'  {name}) printf "%s" "{status}"; exit 0 ;;\n' for name, status in mapping.items())
    fake_tool(bindir, "dpkg-query", 'for last; do :; done\ncase "$last" in\n' + cases + "esac\n"
              f'exec "{posix(bindir)}/dpkg-query.real" "$@"')


def _opts(world: World) -> str:
    work = posix(world.data / "security-pool")
    return (f"-o Dir::Etc::SourceList={work}/sources.list -o Dir::Etc::SourceParts={work}/sources.list.d "
            f"-o Dir::State::Lists={work}/lists -o Dir::Cache={work}/cache -o Acquire::Retries=0 -o DPkg::Lock::Timeout=120")


@POSIX
def test_the_download_command_line_is_exactly_this_with_the_default_ceiling(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run()
    work = posix(world.data / "security-pool")
    assert world.calls("curl") == [(
        "curl -fsSL --proto =https,file --proto-redir =https --connect-timeout 20 --speed-limit 10240 --speed-time 60 "
        f"--max-time 1800 -o {work}/{ASSET} file://{posix(world.release)}/{ASSET}")]


@POSIX
def test_apt_runs_under_timeout_with_the_default_ceiling_and_a_kill_after(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "timeout", 'shift 2; exec "$@"')
    assert world.run().returncode == 0
    head = "timeout --kill-after=30 1200 env DEBIAN_FRONTEND=noninteractive apt-get "
    ran = world.calls("timeout")
    assert len(ran) == 2 and ran[0].startswith(head) and ran[1].startswith(head)
    assert ran[0].endswith(" update -qq") and " install " in ran[1]


@POSIX
def test_the_repair_after_a_failed_install_runs_under_its_own_shorter_timeout(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "timeout", 'shift 2; exec "$@"')
    assert world.run(FAKE_APT_UPGRADE_RC="100").returncode == 5
    assert world.calls("timeout")[2] == "timeout --kill-after=30 600 env DEBIAN_FRONTEND=noninteractive dpkg --configure -a"


@POSIX
def test_with_no_python_named_the_python3_on_the_path_reads_the_lock_and_the_state(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "python3", f'exec "{posix(Path(sys.executable))}" "$@"')
    done = world.run(IMAGESRV_PYTHON="")
    assert done.returncode == 0, done.stdout + done.stderr
    assert len(world.calls("python3")) >= 3 and all(c.startswith("python3 -I ") for c in world.calls("python3"))


@POSIX
def test_the_tar_is_opened_into_the_work_directory_without_taking_the_archives_owners(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "tar", f'{REAL}exec tar "$@"')
    assert world.run().returncode == 0
    work = posix(world.data / "security-pool")
    assert world.calls("tar") == [f"tar -xf {work}/{ASSET} -C {work}/repo --no-same-owner"]


@POSIX
def test_a_download_that_wrote_no_file_is_refused_and_says_the_size_is_unknown(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "curl", "exit 0")
    done = world.run()
    assert done.returncode == 3
    assert last(done) == f"{H}{ASSET} שהורד אינו תואם לגיבוב שבגרסה החתומה (גודל ?, sha256 ?) — נדחה"


@POSIX
def test_a_work_directory_left_by_a_killed_run_is_emptied_before_the_new_one(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    stale = world.data / "security-pool" / "repo" / "dists" / "trixie" / "stale"
    stale.mkdir(parents=True)
    (stale / "leftover").write_text("x", encoding="utf-8")
    assert world.run().returncode == 0
    work = posix(world.data / "security-pool")
    assert world.sources().splitlines() == [f"deb [trusted=yes] file:{work}/repo trixie main"] * 2


@POSIX
def test_every_component_of_the_pool_is_in_the_sources_line_in_order(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    index = gzip.compress(b"Package: libssl3t64\nVersion: 3.5.1-1+deb13u1\n\n")
    replace_pool(world, tar_of({"dists/trixie/main/binary-amd64/Packages.gz": index,
                                "dists/trixie/contrib/binary-amd64/Packages.gz": gzip.compress(b"Package: x\nVersion: 1\n\n")}))
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    work = posix(world.data / "security-pool")
    assert world.sources().splitlines()[0] == f"deb [trusted=yes] file:{work}/repo trixie contrib main"


@POSIX
def test_what_apt_update_wrote_on_stderr_is_in_the_refusal(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "apt-get", 'echo "noise"; echo "E: no release file" >&2; exit 100')
    done = world.run()
    assert done.returncode == 4 and last(done) == f"{H}apt-get update מול המאגר נכשל — לא הותקן דבר: E: no release file"


@POSIX
def test_a_failed_install_that_ends_with_blank_lines_still_names_its_last_real_line(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    fake_tool(bindir, "apt-get", 'case " $* " in *" update "*) exit 0 ;; esac\necho "E: the real reason"; echo; echo "  "; exit 100')
    done = world.run()
    assert done.returncode == 5 and last(done) == f"{H}apt-get install נכשל (קוד 100): E: the real reason"


@POSIX
def test_nothing_lagging_prints_no_updates_line_even_when_a_package_is_to_be_added(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={"ifenslave": "2.14"}, installed=OLD, wanted=[*OLD, "ifenslave"])
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "חבילות לעדכון" not in done.stdout and f"{H}חבילות חדשות בגרסה: ifenslave" in done.stdout


@POSIX
def test_a_packages_list_that_cannot_be_read_is_exit_2(tmp_path, bindir):
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.packages_txt.chmod(0)
    done = world.run()
    assert done.returncode == 2 and last(done) == f"{H}tools/iso/packages.txt של {TAG} לא נקרא — לא נבדק אילו חבילות חסרות בשרת"


@POSIX
def test_a_name_that_starts_with_a_capital_is_a_name_and_a_duplicate_is_said_once(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=[*OLD, "Xorg1", "zzz-new", "zzz-new"])
    done = world.run()
    assert done.returncode == 7
    assert last(done).endswith(f"({ASSET}) — לא הותקן דבר: Xorg1 zzz-new")


@POSIX
def test_a_package_that_is_half_installed_is_missing_not_installed(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed={**OLD, "zzz-half": "1"}, wanted=[*OLD, "zzz-half"])
    with_status(bindir, {"zzz-half": "install ok half-configured 1"})
    done = world.run()
    assert done.returncode == 7 and last(done).endswith("לא הותקן דבר: zzz-half")


@POSIX
def test_a_package_that_is_only_its_config_files_is_not_behind_and_is_not_touched(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD, wanted=["dnsmasq-base", "python3"])
    with_status(bindir, {"libssl3t64": "deinstall ok config-files 3.0-1"})
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"{H}1 חבילות לעדכון: dnsmasq-base" in done.stdout
    assert world.calls("apt-get")[1].endswith(" install dnsmasq-base")
    assert not any("deinstall" in c for c in world.calls("dpkg")), "its status line was compared as a version"


@POSIX
def test_the_comparison_asks_for_at_least_the_pools_version_not_strictly_newer(tmp_path, bindir):
    world = World(tmp_path, bindir, pool=POOL, installed=OLD)
    world.run()
    assert "dpkg --compare-versions 3.5.1-1 ge 3.5.1-1+deb13u1" in world.calls("dpkg")


@POSIX
def test_a_package_named_like_a_needed_one_with_more_after_it_does_not_stand_in_for_it(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={**POOL, "ifenslave-extra": "1"}, installed=OLD, wanted=[*OLD, "ifenslave"])
    done = world.run()
    assert done.returncode == 7 and last(done).endswith("לא הותקן דבר: ifenslave")


def _chrony_world(tmp_path: Path, bindir: Path, pool_extra: dict[str, str], wanted_extra: list[str]) -> World:
    installed = {**OLD, "systemd-timesyncd": "257.5-2"}
    wanted = [n for n in installed if n != "systemd-timesyncd"] + wanted_extra
    world = World(tmp_path, bindir, pool={**POOL, **pool_extra}, installed=installed, wanted=wanted)
    add = f'echo "chrony 4.6.1-1" >> "{posix(world.tmp / "installed")}"' if "chrony" in wanted_extra else "true"
    swap = world.repo / "deploy" / "timesync-swap.sh"
    swap.write_text('#!/usr/bin/env bash\nprintf "swap-sh %s\\n" "$*" >> "$FAKE_LOG"\n' + add + "\n", encoding="utf-8", newline="\n")
    return world


@POSIX
def test_a_package_with_chrony_in_its_name_is_an_ordinary_package_and_starts_no_swap(tmp_path, bindir):
    world = _chrony_world(tmp_path, bindir, {"libchrony0": "1"}, ["libchrony0"])
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert not world.calls("swap-sh")
    assert "libchrony0" in _apt_installs(world)[0].split(" install ")[1].split()


@POSIX
def test_with_chrony_and_a_neighbour_missing_only_chrony_waits_for_the_swap(tmp_path, bindir):
    world = _chrony_world(tmp_path, bindir, {"libchrony0": "1", "chrony": "4.6.1-1"}, ["libchrony0", "chrony"])
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    named = _apt_installs(world)[0].split(" install ")[1].split()
    assert "libchrony0" in named and "chrony" not in named and len(world.calls("swap-sh")) == 1


@POSIX
def test_timesyncd_that_is_only_config_files_is_not_swapped_out(tmp_path, bindir):
    world = _swap_world(tmp_path, bindir)
    with_status(bindir, {"systemd-timesyncd": "deinstall ok config-files 257.5-2"})
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert not world.calls("swap-sh")


@pytest.mark.parametrize("pool, installed, warn", [
    ({"linux-image-amd64": "6.12.2"}, {"linux-image-amd64": "6.12.1"}, True),
    ({"linux-libc-dev": "6.12.2-1", "foo-linux-image-x": "2"}, {"linux-libc-dev": "6.12.1-1", "foo-linux-image-x": "1"}, False),
])
@POSIX
def test_only_a_package_that_starts_with_linux_image_is_a_new_kernel(tmp_path, bindir, pool, installed, warn):
    world = World(tmp_path, bindir, pool=pool, installed=installed)
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("אזהרה: קרנל חדש" in done.stdout) is warn


@POSIX
def test_a_kernel_the_tag_newly_needs_warns_even_when_nothing_else_lags(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={"linux-image-amd64": "6.12.2"}, installed=OLD, wanted=[*OLD, "linux-image-amd64"])
    done = world.run()
    assert done.returncode == 0, done.stdout + done.stderr
    assert "אזהרה: קרנל חדש" in done.stdout


@POSIX
def test_a_package_apt_never_installed_after_nothing_lags_is_exit_6_naming_it(tmp_path, bindir):
    world = World(tmp_path, bindir, pool={"ifenslave": "2.14"}, installed=OLD, wanted=[*OLD, "ifenslave"])
    done = world.run(FAKE_APT_NOOP="1")
    assert done.returncode == 6
    assert last(done) == f"{H}apt-get יצא 0, אבל לא הותקנו: ifenslave"
    assert world.state() is None
