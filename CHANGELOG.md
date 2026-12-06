> Unreleased / Fixed (Closes #4789; patch: a refusal at the order, nothing the operator sees on a healthy manifest): a direct pull between secondaries (`server/interserver/peer_pull.py`) now refuses, at parse time and with 400 `peer_bad_request`, a manifest whose partition file is named `manifest.json` (any letter case). `_enter` writes the manifest into the staging folder under that name after every file passed its sha256, so such a file was downloaded, verified and then overwritten: an image with a missing partition entered the library after principle 6 had already said yes. `ImageLibrary._validate` and `safe_partition_filename` do not refuse the name (it is not an unsafe path), so the check sits in `_parse`. Not changed: the old `storage_transfer._pull` (its `inside(...)` check on each file is not in `peer_pull`; the issue says that is not a hole), duplicate file names in one manifest, and the shared `safe_partition_filename` (used by capture and upload too). Not run: the whole pull over mTLS (needs pyOpenSSL). Tests: `tests/test_peer_pull_manifest_name_4789.py`.

> Unreleased / Fixed (Closes #4782; patch: the builder only, nothing the operator sees): `tools/build_initramfs.sh` no longer looks a kernel module up with `_hit=$(find "$MODSRC" -name "$_mod.ko*" | head -1)` in its three loops (the watchdog pair, the optional display modules, the required platform and filesystem modules). Under `set -euo pipefail`, `head -1` leaves after the first line while `find` still has matches to write; `find` dies of SIGPIPE, the pipeline is 141, and the plain assignment makes `set -e` end the build with no message (the same mechanism as the `_tcti=` line of #4763). They are now `find ... -print -quit`: the first match, nothing left to write, and "no match" is still an empty answer, so a missing required module is still collected into `_missing` and stops the build by name. Measured in WSL (bash, GNU find) on a tree of 3000 matches: the old line exits 141, the new one 0. Not changed: the `GCONV_SRC=$(dirname "$(find ... | head -1)")` line (the inner status is discarded by `dirname`, and it already stops by name below it). Not known, not measured: whether any module of `REQUIRED_MODULES` matches more than once in LabRoot's kernel tree, so whether a real build ever hit this; no build was run. Tests: `tests/test_build_initramfs_head1_4782.py`.

> Unreleased / Fixed (Closes #4807; patch: a test, no behaviour change): `tests/test_installer_admin.py` runs the installer's admin block in a child process, with the password on the **child's** fd 3, instead of `os.dup2(read_end, 3)` on the test process itself. In a pytest-xdist worker fd 3 is the execnet channel (measured in WSL: `3 -> pipe:[...]`, `4 -> pipe:[...]`), so the old helper swapped the worker's command pipe for the length of the block; on 05/12 gate pf9 (public PR 263, part 3/8, Python 3.12) this test failed with `SystemExit: המתקין לא הבטיח מנהל`, gw0 got a `keyboard-interrupt` and crashed inside `test_iso_tab_404.py`, 1,567 tests did not run. The cause is a hypothesis that fits the facts (a worker whose fd 3 is a pipe, a block that read something else than the password, the same file passing 5 of 5 locally), not a reproduced crash: the gate failure was not reproduced. `test_operational_error_is_not_swallowed` patches `users.create` in the child (`before=`), because a monkeypatch in the test process cannot reach another one. Tests: `tests/test_installer_admin.py`.

> Unreleased / Fixed (Closes #4796; patch: a refusal on the inter-server port, nothing the operator sees on a healthy channel): an inter-server request whose request line or a header is not UTF-8, or whose `Content-Length` is not a number, gets `400` with the connection closed and one warning line with the source address (`interserver: request from <ip:port> refused with 400: ...`, `interserver: Content-Length 'abc' from <ip:port> is not a number -- refused with 400`). Before, `_read_http_head` raised `UnicodeDecodeError` and `_small_request` raised `ValueError` from `int()`, `_handle` caught only `SSL.Error`, and the connection's thread died with a traceback on stderr and the client with a closed connection and no answer (the first was reproduced on `origin/main` `f5e0268eb` on 05/12 by the Issue; the second is now reproduced too: `ValueError: invalid literal for int() with base 10: 'abc'`). `_handle`'s `except` is not widened to `Exception`, and the handshake order and the time ceilings are untouched. One more change that follows from the new rule: a `Content-Length` of `+5` or of non-ASCII digits (`int()` accepted both) is now a 400 too; HTTP does not allow either. Not changed: `_receive_stream`, whose `content_length` goes through `receive_image_precheck`. Not verified: what a client other than ours sees (a close or a reset), and the live mTLS tests in WSL (no pyOpenSSL there; they run in the queue). Tests: `tests/test_interserver_bad_head_4796.py` (no TLS), `tests/test_interserver_bad_head_live_4796.py` (real mTLS on loopback).

> Unreleased / Fixed (Closes #4799; patch: a lab tool, nothing the operator sees): `tools/lab/lab-deploy.sh --apply` sends `tools/lab/lab-deploy-lab.sh` of its own checkout to `/root/lab-deploy-lab.sh` on LabRoot on every deploy, before the host script runs, and reads it back by sha256 on the host. A different old copy is kept as `/root/lab-deploy-lab.sh.pre-<TAG>` (the same name pattern the hand replacement of 05/12 used, `.pre-1205`); a copy that reads back as other bytes stops the deploy with exit 2 before anything on the host is touched, and the host's copy stays as it was. Before, only the bundle was uploaded, so the host half was whatever someone had last put there by hand: on 05/12 it was a copy of 21/11 that checked port 8080. `DRY RUN` prints which file and which sha256 it would send. Run it from the checkout of `--ref`, or the host half is the version of the checkout you ran from. `LAB_HOST_SCRIPT=<file>` names another local file (the tests use it). Not run against a real LabRoot. `tests/test_lab_deploy_verify_tools.py`: the two tests that read "the first ssh call" now look for the `bash -s --` call (the first call is the upload). Tests: `tests/test_lab_deploy_evidence_4763.py` (five new, and the existing ones run unchanged against the stub that stands on the "host").

> Unreleased / Fixed (Closes #4813; patch: the simulation harness, nothing the operator sees): `tools/e2e/harness.py` no longer gives every process that imports it the fixed ports 8199-8202 (agent, the silent server, console, /boot). Each importing process claims the first free block of four ports from 8199 (steps of four) under a lock file in `/tmp` (`flock`; `msvcrt.locking` on Windows) that lives as long as the process, after checking that the four ports bind; `PORT`, `BASE`, `DEAD_BASE`, `CONSOLE_PORT`, `CONSOLE_BASE` and `BOOT_PORT` keep their names and their offsets (`PORT`, `+1`, `+2`, `+3`), so no phase module or test changes. On the public gate two xdist workers whose tests start the real simulation server at the same time collided and one died on `ListenerError: http_boot: ... (uvicorn exited 1 -- probably the port is taken)` (public PR 265 part 2/8 on 3.13 and PR 267 part 2/8 on 3.12, 05/12); which test met which worker decided it. A lone process still gets 8199. Not changed: `SENDER_PORTBASE` (30199), which the Issue does not name. Not measured: the gate itself (the collision was never reproduced; the new tests reproduce the choice of the same ports by two processes, not the crash). Tests: `tests/test_e2e_harness_ports_4813.py`.

> Unreleased / Fixed (Part of #4665; patch: a sender nobody listens to stops, nothing the operator sees on a healthy round): `_wait_pass` in `server/rounds/chunksend.py` waited with `process.wait()` and no limit for any pass but the carousel and the first pass whose listeners all said `ended` (#4646). Now, for every pass (a repair pass too, and a first pass whose listeners vanished without `ended`), when none of the machines that listened to it is live for `lost_wait()` seconds, the sender is terminated and the round goes on from the ledger, as after any pass; a machine back inside that wait does not cut it. `w.listening` is the listeners of the pass, and `_first_pass_over` now asks for round 1 explicitly. **Not done, still in #4665 and Nadav's decision:** a time ceiling for a pass whose listeners are live and silent (a big partition's pass can legitimately run long) and a journal line for the cut. Not verified: a real sender on metal (`needs:metal`); the tests use a fake sender that blocks like the real one. `tests/test_chunk_pass_nobody_listens_4665.py`. Negative control: `server/rounds/chunksend.py` at the base -- the two cut tests fail on "the sender went on".

> Unreleased / Added (Part of #2232; patch: a server installed from the ISO has the memory test's files at once, nothing new on screen): the ISO carries Debian's `memtest86+` (`tools/iso/packages.txt`, `[iso]`, GPL-2, 137KB, row in `THIRD_PARTY_NOTICES.md`) and `firstboot.sh` copies `/boot/memtest86+x64.efi` and `.bin` to the boot dir as `memtest.efi` and `memtest.bin` with `memtest.sha256`, through the new `tools/memtest-install.sh` (sums computed from the copies, files first and sums last, old files kept on any failure; exit 3 = no package, exit 1 = a missing or empty file). On the prebuilt payload too, which carries the initrds only: before this a server installed from the ISO had no memtest files until its first upgrade from a Release (PR 4814), and the button refused in the open. A failure is a named line in the first-boot log, not a failed install. Not verified: a real install from an ISO with this package (UEFI, BIOS, Secure Boot) and the pool build with the package (`make-pool.sh`). Tests: `tests/test_memtest_iso_2232.py`.

> Unreleased / Changed (Refs #3003, slice 3; patch, no behaviour change): `server/app.py` is split one step further, the code moved as it was. `server/app_boot.py` holds the boot side: the recorders of a boot step (`_record_verified`, `_off_vlan_decline`, `_probe_decline`), `_journal_uki_failed` with its throttle, `STRIPPED_CMDLINE` and `_boot_asgi` (the raw `/boot` ASGI app); `server/app_agent.py` holds `_add_agent_routes`. Every name is still importable from `server.app` and is the same object (`tests/test_app_split_3003.py` pins it and now lists the two modules); the moved code still logs as `imagesrv.app`. `app.py`: 981 -> 783 lines. One test changed where it patches: `tests/test_codeql_pr95_logs.py` aims `server_source` and `boot_identity_ok` at `server.app_boot`, where `_record_verified` looks them up. Still in `app.py`: `create_runtime` (537 lines), the boot-time reporters and `_fail_wave_too`. Not done, and not part of this slice: the ISO / Hyper-V / ESXi / metal criteria of the issue.
> Unreleased / Changed (Part of #3032; the screen changes a little: the monitor viewer card's empty states): the last empty state drawn by hand in the console, the monitor page's viewer card (`monitorViewerHtml`, switch off / nothing picked / machine out of the window / machine offline), now goes through `UI.empty` and has the two shapes Nadav decided on 12/11 (mockup 17, approved 01/12) and nothing else. Without an action ("המוניטור כבוי", "בחר מחשב לצפייה", "המסך פתוח בחלון נפרד"): one quiet gray row, the title and the sentence on the same line, no icon. With one (an offline machine and an admin: the WoL button): icon, title, sentence and the button, as the other empty states with an action. For a user who may not wake a machine the offline state is the quiet row, with no button. The `mon-empty` class and the wrapper `mon-wake` are gone (neither had a rule in the CSS). Tests: `tests/monitor_page.test.cjs` (new test; one assertion of the "switch off" test changed from the old markup to the new one). Negative control: `server/static/console.js` at the base -- the new test and the changed assertion fail on the markup.
> Unreleased / Changed (Part of #3663; patch: the same threshold, nothing the operator sees): the server's journal line `nic_link_low` / `nic_link_back` no longer decides what a low link is on its own. `nic_live.is_low` held its own copy of the 100 Mb/s floor (`LOW_FLOOR_MBPS`, removed) next to `linkwarn.link_low`, the brain's one threshold of the banner; it now asks `linkwarn.link_low`, so a change of `SLOW_MBPS` moves the banner and the journal together. The value is the same (100, or below the card's maximum). New `tests/test_nic_low_one_threshold_3663.py`. Not verified here: a cable test that returns a verdict (needs a card that supports `ethtool --cable-test`, `needs:metal`), a querier that yields (`needs:metal`).
> Unreleased / Changed (Part of #3660, Part of #3661; patch: the same values, no screen): four more agent timers come from the brain's channel `wait_ceilings` (K-WAIT, #3658) instead of being constants only the agent knows: `DRAWER_PLUG_SETTLE_S` (15, how long after a drawer is plugged in it is looked for), `DRAWER_OUT_GONE_S` (5, how long the kernel has to drop a node after a safe removal), `PL_WORD_S` (60) and `LINE_WAIT_ASK_S` (60), the two waits of a production line for a server that does not answer. New fields `drawer_plug_settle_s`, `drawer_out_gone_s`, `line_word_s`, `line_ask_s` (range 5 and up), the same "no decision = the agent's own constant" rule, and the same value today. Nothing was removed: the old timers (`verdict.sh`, `_db_tick`, `drawerhold.sh`, `prodline.sh`, `linewait.sh`) still decide, and moving them to enforce needs the K2 canary on metal, gate #3563 and Nadav. Not verified here: a machine that gives up after a value the brain changed (`needs:metal`).
> Unreleased / Changed (Part of #3667, point G3; patch: the same words from the server's number, nothing new for the operator): the build machine's direct send, in the stage where no cloner has reported a drawer yet, no longer divides its own clock by the block percent in `native-gui/src/screens_cloner.c`. `/api/v1/agent/state` gives a running `direct_send` task `estimate: {eta_s}` (`capture_detail.direct_estimate`: the mean pace since `started_at`, over the block percent of `source_progress`; none before `DIRECT_ETA_MIN_S` = 10 s or without a block count -- "not measured", never 0), `guistate.sh` already hands it over as `cap_eta_s`, and the screen only shows it. The sum is moved value for value; **not done, still in #3667:** the time left as a range on the cloner's own screen (the approved mockup is the console's, item 4 of bundle B, so that wiring waits for Nadav) and the brain rule that decides it. `tests/test_direct_eta_3667.py`.
> Unreleased / Added (Part of #3675; minor: a button the operator sees; mockup m3675 approved 20/11): the settings page shows the brain's suggestion for a setting the user decides -- a chip "המוח מציע <value>" and an "אמץ" button in the setting's row (admin only). `GET /api/console/settings` carries `brain_suggestions` (`usersetting.open_by_key`: the newest open `SETTING_SUGGEST` of each key, `{}` when none, never one the setting already has); the button is the ordinary `POST /settings` of the suggested value, and the server notes `adopts=` and closes the suggestion (part 2). Today only `hdd_support` has a producer, so that is the only chip a server can show. **Not done, still in #3675:** "התעלם" and the decision-history drawer of the mockup, the brain as an input to `MIN_FREE_GB` and `hdd_floors`, removing the old code in `minfree.py`/`timing.py`, and the evening check on the lab server. `tests/test_brain_setting_adopt_3675.py`, `tests/setting_adopt_3675.test.cjs`.
> Unreleased / Fixed (Part of #2061, finding C4; patch: an accessible name, nothing a sighted operator sees): the console header's refresh, bell and help buttons carry an `aria-label` (they had a `title` only), and the bell's name carries the open-alert count ("התראות: 2"), because a label hides the badge inside the button. `tests/polish_2903.test.cjs` runs `updateAlertBadge` and reads the name back.

> Unreleased / Fixed (Part of #2750, console slice: `PUT /machines/{mac}`, `POST /sessions`, `POST /sessions/{id}/close`, `POST /me/password` and `POST /settings`; patch: the same answers, nothing the operator sees): these five `async def` routes read the body on the event loop and do their sqlite work (the machine edit, the opening gate and the round, the session lookup, the failed-attempt counter and the password write, the settings validation and write) in `run_in_threadpool`. While another writer held the DB lock each of them stalled every other request on the server for up to `busy_timeout`. `tests/test_agent_port_async_2750.py` holds a lock for 2 s and checks a light `/me` is not delayed; their five entries leave both scan `EXEMPT` lists.
> Unreleased / Fixed (Part of #2901; patch: wording the operator sees only on an inventory stored before the server stopped keeping "None"): the machine model in the drivers coverage table, the machines list and its search, and the machine card no longer shows the string "None" that the VMware firmware reports for an empty DMI field ("VMware, Inc. None"). `drivers.js` and `console.js` took `product_version || product_name`, so "None" won over a real product name; one helper (`dmiReal`/`dmiModel`) now drops it. The server already cleans new inventories (`inventory.well_formed`); this is the old stored ones. `tests/test_dmi_none_2901.py` runs the real console files in node.
> Unreleased / Fixed (Part of #3124; patch: agent log lines, nothing the operator sees): two chunk-engine points decided without saying how. B-NET-15: the download of a partclone partition's map (`chunkrecv.sh`) logs curl's exit code, the bytes that came of those asked and the seconds, on success and on failure, and the failure names curl's code ("curl rc=22") -- it said only "not downloaded". B-TIM-05: the SIGTERM that stops the receiver when the round is closed or no stream is coming is logged once with its reason (`the round is closed` or `no stream`) and the receiver's pid; it was sent in silence. `chunkrecv.sh` stays at 300 lines (the five lines of the old `if ! curl` became five). Test: `tests/test_chunk_receiver_evidence_3124.py` (real shell, fake curl and receiver; the receiver that ignores SIGTERM proves "once"). Negative control: `chunkrecv.sh` at the base -- the three tests fail on the missing log lines.
> Unreleased / Fixed (Part of #2903): on the storage page, the card "קיבולת הספרייה" says its used and total sizes once. The line above the bar ("X בשימוש / מתוך Y · N אימג'ים", the mockup's) stays; under it the bar keeps its percent and its progressbar aria, and no longer repeats "X / Y". `UI.usage(total, free, withNums = true)`: the rows of the locations table pass nothing and keep their numbers. `tests/test_capacity_once_2903.py` runs the real console files in node.
> Unreleased / Changed (Part of #3132; docs only, patch: nothing the operator sees): `docs/research/touch-map-interserver.md` has its fourth round -- the last 41 of the 124 interserver candidates are judged in the code (all 124 now). None of the 41 is a swallow, so no code changed and there is no negative control; the file also says what #3132 still needs (the map file itself is outside the repo) and names one side finding, opened as #4796.

> Unreleased / Fixed (Part of #3126; patch: agent log lines, nothing the operator sees): the two uploads of the agent log say how big and how long. `agent_log_send` (B-NET-21) writes `touch B-NET-21: rc=<n> ms=<n> reason=<r> bytes=<n>` after the compress + upload (the old "sent" / "NOT delivered" lines stay, and it still returns 0); the watchdog's last upload before a reboot (B-NET-22) says `(bytes=<n>, <n> s)` on the console, because agent.log is RAM and the reboot takes it. A size or clock that cannot be read is `unknown`, never 0.

> Unreleased / Fixed (Part of #3127; patch: an agent log line, nothing the operator sees): the agent's fail-safe reboot (`die_local`, B-SYS-07) says what it did. Its bare `sync` and `reboot -f` left no trace; now `fatal: sync rc=<n> after <n>s` is in agent.log, and when `reboot -f` comes back (the machine is still on) `fatal: reboot -f returned rc=<n> -- the machine is still on (after <n>s)`, in the words of the other power paths. A clock that cannot be read is `?`, never 0. The function still returns reboot's own code.

> Unreleased / Fixed (Part of #4120; patch: CI of the public nightly, nothing the operator sees): the nightly's 3.13 shards no longer overrun the 60-minute job wall. Three measured causes (run 47245963872, 04/12): (1) `ci_shard_weights.json` was the 24/11 table and 489 of 1875 test files (26%) were not in it, so they were dealt by hash -- the old plan on the 04/12 seconds predicts 43.3 / 40.0 / 56.9 / 36.7 min per shard, the runner took 45.6 / 42.9 / 54.5 / 39.5 -- now rebuilt from that run's four 3.13 gate artifacts (1677 files, 44 min a shard when balanced); (2) `Locate the leaks` spent a fixed 9 min after a 54.5-min suite (55 + 9.5 > 60): it now spends the smaller of its 9 min and what the job has left minus 3 min (a new first step writes `JOB_T0`), says so with `::warning::` when it does not run, and a missing `JOB_T0` is CANNOT VERIFY; (3) `full 1/4 (3.12)` sat 29 min in `Install dependencies` (apt) before its suite started: the step now has `timeout-minutes: 15` and apt retries/timeouts of 30 s. The cause of that apt stall is not proven (its output is silenced). (4) the nightly now runs FIVE shards per Python (matrix, `--ci-shard K/5`, `merge --shards 5`, the whole-tree collect on shard 5; `tests.yml` stays at 4): by the weights ~35 min a shard instead of ~44, since 44 + set-up + locate was ~54 of 60. The next public nightly is the verification.
> Unreleased / Added (Part of #4195; patch: release tooling, nothing the operator sees): `publish-to-public.sh publish` now runs `release-sums.sh` on the public Release right after the security pool and the boot payload are attached: `SHA256SUMS` + `SHA256SUMS.sig`, signed with the release key and checked against the `deploy/release-signers` of the published tree, so OpenSSF Scorecard (Signed-Releases) finds a signature file. The tag is already public by then, so a failed sums step is a named non-zero exit ("IS published, but SHA256SUMS ... were not attached") with the command to re-run, not a silent 0. `make_gh_shim` in `tests/test_publish_to_public.py` answers `release view` in the tab format `release-sums.sh` asks for and keeps what it uploads, so the read-back is real. Not done, needs a real Release: the Scorecard score has not been re-measured.
> Unreleased / Fixed (Closes #4710; patch: agent internals, nothing the operator sees): `capped_run` (waits.sh) starts its job with `bg_detach_fds`. When the job is a shell function (`_probe_fresh`, `lc_inv_disk`) and the kill at the ceiling leaves a shell child behind, that child held a `$( )` open until it ended if the call sat under `fn >&2` (measured on busybox ash 1.37: 7 s against a 1 s ceiling); an exec'd external command never held it (close-on-exec). New scan `tests/test_bg_simple_scan_4710.py`: every simple background command (`cmd ... &`, `{ ...; } &`) in `agent/` is on an exact list that only shrinks (40 sites), and the three the call-graph scan reaches from a capture are exempt with a measurement each (`fail_show`: `die_local` reboots; `_lc_pcl_measure`: kills and waits; `drawer_answers`: the group's child is an exec'd `dd`). Not shown: that the real callers of `capped_run` sit under a redirected call inside a capture (the mechanism is); not run on metal; the full suite is in the queue.
> Unreleased / Fixed (Closes #4616; patch: a test, no behaviour change): `tests/test_chunk_nic_gate_2533.py` no longer reads the journal the moment `state` says `failed`. `ChunkEngine._fail` sets the state under its lock and writes `send_failed` after it (on purpose: `on_event` writes to the DB, so inside the lock it could deadlock), so a test that read the events right after `state == failed` could see none. The two assertions now wait for the event with the file's `wait_for` (5 s ceiling, no fixed sleep). Proof: with a 0.3 s pause injected between the state and the event, the old test fails and the new one passes; 20 runs of the file in a row on WSL.
> Unreleased / Changed (Closes #2474; patch, no behaviour change): `server/core/agent_version.py` is now `server/core/version.py` and `server/vm/agent_shell.py` is now `server/vm/shell.py` (`git mv`, every import, test, doc and `tools/git/ci_shard_weights.json` follow; `tests/test_agent_version.py` -> `tests/test_version.py`, `tests/test_agent_shell_timed_3127.py` -> `tests/test_shell_timed_3127.py`). The `agent_version` column, hello field and state key are NOT renamed: they are the agent's version on the wire, not the module. One visible string: the journal line `agent_shell <function>: rc=N in S s` now starts `shell <function>`.
> Unreleased / Fixed (Closes #4313): `tools/lab/lab-deploy-lab.sh` -- the host half of the LabRoot deploy, which lived only on the host as `/root/lab-deploy-lab.sh` -- is in the repo. It checks the boot payload on `:7711` (the stations' port since #4241; the host copy still said `:8080`), and every step now prints `LAB_STAGE <name>` and stops the script with the step's own exit code and `LAB_STAGE_FAILED <name> rc=<n>` when it fails: a service that is not `active` after the restart, a health endpoint that never answers and a firewall sync that fails no longer pass as `|| true`. `DEPLOY_OK <ref>` is printed last, after the HEAD read back from `/opt/imagesrv`, the service state, the health answer and `verify-boot-payload.sh` all agree. `tests/test_lab_deploy_lab_4313.py` runs it against a throwaway tree with stubbed `systemctl`/`curl` and a failure injected at each stage. Not run against a real LabRoot. Patch: a lab tool, nothing the operator sees.

> Unreleased / Fixed (Closes #4763; patch: lab tools and a builder message, nothing the operator sees): a LabRoot deploy no longer ends "done" on a failed step. `tools/lab/lab-deploy.sh` (its remote half) now stops with the stage named -- `lab-deploy-lab.sh` rc plus the `LAB_STAGE_FAILED <stage>` line and boot-payload-build's own "Build failed: ... --with-gui" line, or `UNNAMED` when the host script prints none (code 22) -- and prints `LAB_DEPLOY_DONE` only after positive evidence: the host script's `DEPLOY_OK <ref>` (26), `server-tools-build` rc 0 (23), `imagesrv-server` `active` (27), both initrd files non-empty and newer than the start of this deploy (28), and HEAD read back equal to `--ref` (25). `tools/build_initramfs.sh`: with `--skip-apt` every missing toolbox binary is now named up front with its package (`photorec(testdisk)`), before the compiles, instead of "missing binary: photorec" one binary per run; and the `_tcti=$(ldconfig -p | awk '...{print $NF; exit}')` line no longer lets awk leave while ldconfig is still writing -- under `pipefail` that was SIGPIPE, exit 141 and a silent `set -e` stop (the 04/12 log ended on "compiling netwatch..."; the same tree then failed once with exit 1). The 141 is inferred from where the log stops and from reproducing the mechanism, not caught on LabRoot. `/root/lab-deploy-1124d.sh` and `deploy-batch1204.sh` are outside the repo and still print DONE unconditionally: use `lab-deploy.sh`. Tests: `tests/test_lab_deploy_evidence_4763.py`, `tests/test_build_initramfs_toolbox_4763.py`. Not run against a real LabRoot.

> Unreleased / Changed (#3658; patch: the same values, no screen): the agent's wait ceilings have one source, the brain. New `server/brain/waitceil.py` (rule `K-WAIT`, A16/A20/A14, shadow, one `brain_decisions` row per machine and per change): every hello answer of a registered machine carries `wait_ceilings` (12 numbers: `stream_start_s` 600, `stream_start_later_s` 900, `drawer_drain_s` 300, `helper_s` 30, `shrink_gui_s` / `smart_gui_s` 1800, `writecheck_s` 30, `readback_s` 7200, `smartctl_s` / `nvme_s` 30, `discard_s` 180, `http_stall_s` 120), and `timing_take` applies them (`wait_ceilings_take`, a whole number in its range, else the agent's own constant; a variable the environment set wins). The two drawer waits stay the user's settings (#3675) on their own fields; the brain reads them as input and records them. No `WAIT_*_S` decides on its own any more: each is in the table or on a `# no-decision:` line in `timing.sh`, and `tests/test_wait_ceilings_3658.py` scans for one that is neither. Not on metal (`needs:metal`): a machine that gives up after a ceiling the brain changed.
> Unreleased / Fixed (Closes #3122, the last of the 38 swallows, B-NET-11): `progress_loop` says once when the server stops taking the progress reports (WARNING with the exit code) and once when it takes them again (with the count missed) -- never per beat. The loop itself still goes on whatever a report answers; no behaviour change besides the log line. The other 37 were handled in earlier PRs or by comments (see the issue).
> Unreleased / Added (Part of #3563, Part of #4636; patch: the brain's gate, the switch stays off, no screen): the evidence policy per kind of rule (`server/brain/evalpolicy.py`, Nadav's decision of 02/12 in #3321): numeric rules carry bias/MAE/P90 beside the 10/90 entry gate; a binary rule whose match the brain also read (K4, K-REPAIR) is `not_independent`; a destructive rule (K2, K10) is not a rate but fault injection + the rule of three (60 clean opportunities for 5%) + no harmful mistake + a person's approval + a canary group; the eight advisory rules are never promoted. `server/brain/harm.py` is the missing check of the issue, no worsening in wave time and failure rate, from the waves where the rule enforced against the others of the same period, per image and size; `stage.check` puts a rule back on `HARM` too, and `promote.promote` is the one way forward (the gate, then from CANARY on the harm check). A separate opportunity counter (`memory.opportunity`) for the rules that write a row only when the verdict changes (B29, K-CABLE, K-NICBANNER, DRAWER_HOLD), without a new table or a change to the log. Nothing calls `promote` and no rule asks `stage.enrolled` yet. The limits (5 fault runs, 5% harm, 10% slower, 2 points of failures) are estimates.
> Unreleased / Fixed (Part of #3125): the agent's disk touch points that were not measured leave a `touch` line in agent.log with duration and exit code: the GPT wipe after a failed or cancelled restore and its table re-read (B-DSK-07, B-DSK-08, with the second try of the cancel wipe apart), the `sgdisk --pretend` plan check (B-DSK-29), `mkswap` (B-DSK-31), the capture's `sgdisk -p` / `sgdisk -i` (B-DSK-32), the disk fsync and the flushes of the read-back (B-DSK-27), the source's return to its size after a direct send (B-DSK-14), the kill of a cancelled drawer's fifo reader (B-DSK-58), the fsync of a regular-file target in `fanout` (says `fsync ok|failed in N ms` in its stderr: B-DSK-57), and every registry write of `hivewrite` (computer name, TCP/IP names, the boot-storage DWORD, DevicePath: B-DSK-59). A wipe that ran past its ceiling says `timed_out=1`. Nothing the agent decides changes: same codes, same warnings.
> Unreleased / Fixed (Part of #4671, the `client_failed` half): the server's failure line (the member's `error` and the journal's `client_failed`) names the disk by its CURRENT name when a drawer came back under another one. The agent sends `node` (`drawer_back_json`, `drawerplug.sh`) beside `dev`, which stays the name the round chose it by; the server (`_target_name`, `reports.py`) names `node` when it is a valid device name. #2528: it said `sda` -- by then another disk's name -- for the failed `sdb`. Hardware half (pull, return, pull again on a real cloner): not tested.
> Unreleased / Fixed (#4666): a damaged chunk in the library is now named as the image's failure even when only one cloner (one disk) is in the wave. The "every receiver rejected the same chunk" rule needs two machines, so a class of one went through the repair passes until the cap and the disk was blamed. Now, when exactly one machine reports rejected chunks (not durable on it), the server reads those chunks (up to 16, ascending) from its own file and checks them against the index (`chunkformat.source_problem`: frame length, decompressed length, XXH64); a mismatch ends the wave at once with `SOURCE_FAILURE p<part>/chunk<k>` and the reason, and no repair pass is spent. A file that matches leaves the rejection to the repair pass as before; a check that could not run (no index, unreadable file, no zstd) is a log line, never "fine". Two or more machines are decided exactly as before. Not measured on metal; zstd decoding of a real 4 MiB chunk is not timed here.

# Changelog

> Unreleased / Fixed (#4647, Refs #4649; Nadav 02/12, metal on cloner 1; patch): the tune and the screen are said the moment the machine knows. **A cable pulled**: a carrier read 0 on every card (`stall.sh` `stream_cable_out`) is `netlost` and the `net=lost` record on the next tick -- not `NETLOST_AFTER_S`=30 s after the last byte; that wait stays only for bytes that stand with the cable in, where only the standstill says so. Between partitions, after the source ended and before the first durable chunk (no stream age to judge, so nothing was ever heard there) `stream_cable_tick` says it too, with no last-byte moment; "back" needs a carrier that reads 1 and a server answer since the outage, and never sounds while the cable still reads out. A drawer's `waiting_net` record is shown a second after its last byte when the cable reads out and the stream did not move in the same tick (the `STALL_SHOW_S` 3 / `CHUNK_STALL_SHOW_S` 6 gates stay for a disk, which has no carrier). **A disk pulled**: `drawer_dead_reason` calls it `pulled` when its ata port says so (`drawer_port_gone`: DevExch, or link down with no link up after and no media error) -- not after the WRITE errors and the node leaving sysfs (D25: 0.7 s instead of 11.6 s; the tune was heard 16 s after the pull). Not changed: the failure tune and `failed` only at the end of the `DRAWER_HOLD_S` window (the window already says `pulled`); the server's failure mark (#4646). Not measured on metal; ear check with Nadav.

> Unreleased / Fixed (#4653): the server no longer learns from a HTTP download that failed or a wave in which a drive was pulled. (1) The agent's `ended` of a fetch pass carries `fetch_ok` -- `true` only when curl AND apply both exited 0 -- and `chunk_fetch_rate` / `chunk_pass_counters.fetch_mbps` are written only for it (r2528, 02/12: "8.4MB/s" for a download cut with curl rc=23, apply rc=5, 430 of 7621 chunks); `false` says "נכשלה", a missing value (an older agent) says "לא נמדד". (2) A chunk wave in which a target failed (a member `failed`/`partial`, a `failed` drawer, a `disk_failures` row) teaches the rate model nothing (`skip=target_failed`; r2528 17:10:47 had taught loss=413 permille, and the next wave would have been cut for the pull, not the cable). `server/rounds/chunksend.py` is not touched: the route `POST /agent/chunk-pass` hands `fetch_ok` to `PassLog.fetch_told` before `ChunkEngine.report`.

> Unreleased / Added (#4645, slice 2 of 3: the build machine's round; owner 02/12): the room screen of the build machine draws the partitions' strip of the local clone -- the slowest writing drawer's across every cloner. A protocol addition (all optional, `schema` stays 1, documented in interfaces.md): the cloner's progress report says `part = {idx, in, total}` per writing drawer (`part_json`, chunkprog.sh; the stream bytes, not the compressed), `GET /api/console/room` carries it in `drawer_list[].part` and the image's partitions in `round.partitions`, and the build machine's agent (`gui_room_parts`, directgui.sh) writes the same `wave_part=` records as the cloner's. One writing drawer that does not say where it is: no strip. Depends on slice 1.
> Unreleased / Changed (Part of #3687; patch: the same value, no screen): the second silence ceiling of a direct round has one source, the brain. `SOURCE_SILENT_S` (120 s: how long after a direct round closed the build machine's source task waits for its end report before it is closed by name) moved from `server/rounds/direct_settle.py` to `server/brain/ceilings.py`, next to `SILENCE_GRACE_S`, and `direct_settle` takes it from `source_settle_s()`; there is no parallel constant left in the rounds code. The value did not move (Nadav, 18/11: no threshold change). Not done: the proof on metal (needs:metal) and the move to `enforce` through the #3563 gate.

> Unreleased / Added (Part of #3676; patch: a row in the decision history, no screen): a change of `intersite_rate_cap_mbps` (S52, the cap on a transfer between servers, the user's setting) is a `brain_decisions` row, the same channel as the settings of #3675: rule `B3676`, action `SETTING_CHANGE`, entity `settings`/`intersite_rate_cap_mbps`, evidence `key= old= new= by=`, recorded in every `brain_veto_mode` (a fact about the user's choice, not a brain verdict). The value, the default (0, unlimited) and the pacing in `transfer_cap` did not change. Not done (stays in #3676): S47 and S51 (the automatic deletions), G6, L6, the table inside a channel question, and the proof on metal.

> Unreleased / Added (#2804, minor -- a screen the operator sees): the photorec wizard of mockup 14 page 11 in the native GUI (`screens_photorec.c`) -- source (disk, partition), what to look for (filesystem, free space only or all), the file families, the options, the destination, the live run and the result, and an explicit "continue / start over" before step 1 when a run did not finish. The choices are one six-field argument of `tool-run|photorec` (`tools_photorec.sh`, a module of its own, split out of `tools_carve.sh`), each mapped to the `/cmd` words measured on the real photorec 7.2 (23/11). Measured limits, shown on the screen and not hidden: photorec has no percentage in its log (the run shows the pass and the files counted in the folder, and "לא ידוע" for the rest), no scripted resume ("continue" re-scans into the same folder and keeps what was saved), `options,expert` never returns and there is no partial-cylinder word (both drawn off, with the reason). New record `tool-stop|photorec`; new files `tool-progress`, `photorec-prev`, `photorec-dest` next to the state. Also: the partition lines the agent writes (`/dev/sda1|/dev/sda|..`) are now read by the GUI (it dropped every one of them).
> Unreleased / Added (#2804): the catalog id `photorec` now has a station module (`tools_carve.sh`): the whole disk, photorec's own file types, saved to the destination of the other carvers; the verdict is read from photorec's log, because the real 7.2 exits 0 on a syntax error. `testdisk` stays without a module (a wizard: which partitions to write is the operator's choice).
> Unreleased / Added (#3995): in the build machine's toolbox a destructive tool that takes a disk takes several, or all of them -- checkboxes, an "all the disks in the machine" row, ONE red window that names every disk, and a result line per disk (finished / failed / could not be checked, which is never "finished"); a disk that fails does not stop the others, and the clone stick is still never offered. The agent takes `/dev/a,/dev/b` as the tool's disk argument (`tools_run_many`). The run button of a destructive tool is red words with a red line, not a red fill (consistency rule 3), in the whole toolbox.
> Unreleased / Fixed (Closes #4766; patch: lab tools, nothing the operator sees): the LabRoot address is typed in ONE place, `labroot.addr` (and `labroot.key_alias`, the name its pinned host key is filed under) in `tools/lab/lab.conf`. `tools/dev/tr.py`, `brainreport.py`, `daystatus.py`, `tools/lab/lab-ssh-lib.sh` (so `lab-deploy.sh`, `lab-verify.sh`, `brain-outcome-count.sh`), `round.sh` and `metalrun` read it through `tools/lab/labroot.py` / `labroot-env.sh` instead of each holding `.54` or `.61`; `LABROOT_IP` overrides it for one run, and no address anywhere stops the tool instead of dialling an old one. When DHCP moves LabRoot again, one line changes. The metalrun examples no longer carry a `host =` line.

> Unreleased / Fixed (#4644, #4658): a cloner drawer that was pulled and came back is a plain writing row on the cloner's screen again -- no "מצטרף ומשלים" tag for the rest of the round -- with its own rate, its one bar and its one time, and under its line a second one, "משלים: נשארו N חתיכות", that falls as the chunks are written and is gone at 0 (it is not shown while the drawer stands: that is the wait line). `drawerfill.sh` wrote `targets/<dev>/rejoin` once, at the decision (metal 02/12, D25: 17408 for eight minutes while 30GB were written); while the HTTP fetch runs, a background loop (`DRAWER_FILL_TICK_S`, 2 s) now counts what the drawer lacks again from its own state file and says only a count that fell. The console's tag (`console-prodline.js`) and the server's ETA are not in this change. Test `tests/test_drawer_fill_live_4644.py`.
> Unreleased / Fixed (Closes #4697, second part; the `awake` part is #4726): a machine the server already marked lost (`w.away`, seen disappearing in the first pass) is no longer named a failed disk when it stays silent in a repair round (`chunksend._fail_silent`: "did not report for 330 seconds" next to "the machine was lost"). Of its disk the server knows nothing, so nothing is written as `chunk_disk_failed`, no cause is told for it, and the screen keeps the single reason "the machine was lost" (principle 5: not known is not failed). A machine that was never lost and went silent still fails by name, as before. `_silent` (who the veto is asked about) skips the same machines. Test `tests/test_chunk_lost_not_failed_4697.py`.
> Unreleased / Added (Part of #3563): `GET /api/console/brain/stages` (admin) shows the stage of every rule -- SHADOW / REPLAY / CANARY / CANARY_WIDE / ENFORCE, its share, since when and by whom -- from `brain_stages`, which the console could not see. Read-only: no verb moves a rule, a read never runs `stage.check` (so it never rolls a rule back), a rule with no stage and an unreadable setting are both SHADOW. Nothing enforces and no rule asks the stage yet. Not done: the stage in the console screen, the no-harm check on wave time and failure rate, replay on history, severity strata, and the shares / red line (estimates, Nadav's to decide).
> Unreleased / Added (Part of #2018, Part of #2017; docs only, patch): `docs/design/mbr-image-scope-2018.md` -- the scope of stage 3 of #2018 (an MBR image in the library: capture and restore), the document the Issue's definition of done asks Nadav to approve before any code. It names the seven places that assume GPT (capture, manifest, `images.py:600`, the 256 KiB GPT tail in `imagegeom.py`/`diskfit.sh`, `apply_gpt`/`expand_last`, the read-back, `vmdisk.py`), four decisions with a recommendation, and the order of the slices. No code, no behaviour change.

> Unreleased / Fixed (#4759): K7 (the HTTP budget) no longer sits on the 8 Mbps floor after the multicast ended. A card measurement below one step while the HTTP completion is already serving bytes used to keep the ASKED 900 Mbps as a broadcast (#3838), so `limit = ceiling - 900` was the floor and, in enforce, the completion was held there (metal 03/12, run 074: 3153 s, cut by the tool ceiling; shadow only recorded it, run 073). Now `budget.derive` takes what the card measured as the broadcast when the card carries only the files served plus noise (`served_bps > 0`); noise with nothing served still keeps the asked rate (#3838), a measurement of one step or more is unchanged (#3596), direct distribution still does not decide. Patch; needs:metal for the final proof (an enforce run).

> Unreleased / Changed (Part of #2531, cluster A slice 2): `server/rounds/direct.py` reads the reported-disk inventory (`_disks`) and the active round (`active_round`) from the leaf `room_state`, not through `room`; `room` keeps the same names as re-exports. No behaviour change. Still crossing `direct` -> `room`: `_validate_target_slots` and `fail_wave` (they need the DB write lock and `disk_rule`, so they go to a module of their own, next slice), then the eight local imports of `direct` in `room.py`.
> Unreleased / Added (Part of #4183; patch: a dev tool, nothing the operator sees; second slice): `tools/dev/testselect_shadow.py` has the two pieces the shadow period needs. `build-map COVERAGE.json` turns `coverage json --show-contexts` (a run with `--cov-context=test`) into the {source file: [test files]} map `testselect.py` reads; a file that ran only at import time stays out of the map (so testselect answers FULL for it), and a report without contexts or with a context that is not a node id is exit 2, not an empty map. `misses SELECTION.json FAILED.txt` takes the line testselect printed and the failures of the full run that still runs beside it, and lists every failing test file the selection did not name (exit 1); a FULL selection cannot miss, and an unreadable input is exit 2, never "no misses". Still open in #4183: running the map build on tr1, wiring both into the queue in shadow mode, the 2 weeks / 50 runs with 0 unexplained misses, and the savings report.

> Unreleased / Changed (Part of #4440): the passive network reading (`netpassive.read`) now times itself, and the plane's evidence says it: `PLANE_NET` carries `read_ms=<n>` -- the wall clock of the one reading a wave makes in the send path, which is the most that #4440 can add to the wave (the reading is only `/proc/net/snmp` and one bounded `ss`, SS_TIMEOUT_S 1 s). A reading that failed or was not timed writes no `read_ms` (not a 0). It is evidence only: no verdict, ceiling or rate reads it, and shadow stays shadow. This is the half of definition-of-done item 1 that does not need metal: on a real wave on LabRoot the cost per wave is read from `brain_decisions`, to be set against the wave's duration. Not done: the wave duration before/after on a real wave with two cloners (needs metal).
> Unreleased / Fixed (Part of #4318, capture review): a capture manifest whose two partitions name the same stream file (`p1.esp.pcl.zst` for both) is now refused by name ("partitions 1 and 3 name the same file") in `manifest_problem`, at the PUT, before anything enters the library. Until now every check passed (the file exists, its sha256 matches, it is not empty, `used_bytes` can be small), and the restore would write one partition's stream onto the other. A swap partition (no file) is not a duplicate. Found by reading `server/library/capture.py`; `directchunk.py` was the earlier slice (#4511), `capture_detail.py` and the rest of `capture.py` read, nothing else verified.
> Unreleased / Added (Part of #4195; patch: a release tool, no new screen): `tools/git/release-assets.sh --sums` runs `release-sums.sh` on the same repositories once the ISO and USB are uploaded and verified, so the signed `SHA256SUMS` / `SHA256SUMS.sig` also list them (step 13 of `sharsheret-shichrur` no longer needs a second manual command). The release key (`IMAGESRV_RELEASE_KEY`) is checked BEFORE anything is uploaded, and a failing `release-sums.sh` fails the run (its exit code) instead of leaving a green step 13 with no signature (`tests/test_release_assets_sums_4195.py`). Not done: the same call from `publish-to-public.sh` (a Release with no ISO still has no signature file); a run on a real Release.

> Unreleased / Fixed (Part of #4670, item 3, the brain's side): K5 no longer records "within the contract" for a download that ended with chunks still missing. `route._measured` read the clock only, so a completion that ended on curl rc=23 / apply rc=5 (430 of 7621 chunks, metal 02/12) got the outcome "ההורדה הסתיימה אחרי 36s, בתוך החוזה". Now the `FETCH_LEASE` outcome says "לא הושלמה: חסרות N מתוך M חתיכות לפי הדיווח העמיד האחרון" when the cloner's durable report of that same `ended` still lacks chunks, and "השלמה לא נמדדה" when it could not be read (never a silent success); the `HTTP_FETCH` row carries `left_chunks` and says it was not completed. Shadow only, no rate or verdict that anything reads changes (the measured rate sample is as before). Not done here: K3 DROP's "the disk is whole after 14s" (a different rule), and the agent's side (#4653).
> Unreleased / Fixed (Part of #3898, S3): `SessionStore.active_broadcasts()` lists every active multicast session, and K13's `busy_reason` (may dnsmasq be restarted now) asks about all of them, not about the oldest only. With the one-wave index in place nothing changes; once waves run in parallel the oldest can be a finished wave that stays "running" for its summary while a younger wave is live, and dnsmasq (DHCP and TFTP of every machine that boots) would have been restarted under it. Test: `tests/test_active_broadcasts_3898.py`.
> Unreleased / Added (Part of #4636, also covers item 6 of #4670): `GET /api/console/brain/shadow-gate` now carries `outcomes`, one entry per rule: its shadow rows split into `measured` (has `matched`; the only evidence), `pending` (no outcome yet), `interrupted` (closed by a server restart -- not measured and not failed; metal 02/12: 9 restarts cut 25 decisions), `not_applicable` (`n/a:`) and `closed_unmeasured`, each row in exactly one. Counting only (`memory.outcome_states`): no rule's state, the gate's verdict, or any threshold changes, nothing is enforced. Not done: the opportunity counter, the independent ground truth, the per-rule-type evaluators, the stage machine wiring and the other tracer steps of #4636.
> Unreleased / Fixed (Part of #3998, slice 2): a local-clone target row no longer says "100%" and "writing partition 2" while the copy is still running. Each `lc_tgt` line carries its own copy of the run's total (field 8), and slice 1 only made `lc_run`'s total unknown when the counter went past it, so the photo of 22/11 still showed both targets at 100% of 0.86 GB with 4.95 GB written. `lc_gui_run` now sends a target's total as `null` when the bytes written to that target are past it by more than the stream's own headers (5% and 64 MiB, the same rule as the run's, one helper `_lc_past_total` for both): the row draws its bytes in GB and no percent. Not done yet: why the two scales differ (the likely suspect is the `df` fallback of #1662 on a shrunk layout, where an ext4 partition's metadata is in partclone's stream and not in `df`; it needs the agent log of a metal run), the partition card, and the approved frame of each stage.

> Unreleased / Fixed (#4728): the brain's K3 `DRAWER_HOLD` no longer writes DROP ("completing is slower than rewriting") on completions that then end fine. `T_redo` was the whole image at the nominal stream rate (69-70 s in every run) against `T_continue` of 114-130 s, while a whole wave of the same runs took 165-205 s, and the two sides covered different work. `T_redo` now takes the wave's measured pace (chunks sent over the seconds since the wave began, loss and repair passes included) and covers the same work as `T_continue` (the rest of this wave plus the whole next one); the nominal rate stays as a floor, and a caller that gives no pace gets the old number. New evidence items `wave_rate_chunks_s`, `wave_s`, `wave_chunks`, `t_redo_wave_s`. Test: `tests/test_k3_fair_redo_4728.py`.

> Unreleased / Added (#4715, tests only, no behaviour change): `tests/test_capture_caption_render_4715.py` builds the native GUI, renders the capture screen (`progress`, `--png`) from a state file and reads back the text it laid out (`IMAGESRV_GUI_TEXTLOG`): "משוער · מחיצה 2 מתוך 4" under the estimated percent, "משוער" alone when the partition number is missing or past the count, and "קורא את מפת המחיצה…" with no percent while the map is read (#2974). Breaking `cap_seq` in `state.c`, the caption in `screens_capture.c`, or the `cap_map` line now fails a test; before, only a grep of the source and the agent's state file were covered.
> Unreleased / Fixed (Part of #1569, case 13): a build machine that finishes a capture or a direct send and cannot arm Wake-on-LAN now says why on the live GUI. `task_done_stays_on` wrote its reason only to the tty, which the GUI hides, so the screen showed "done" and not why the machine stayed on; it now also writes `power.fail`, the toast every screen draws (`gui_hello_state`), with the same Hebrew sentence the idle and restore paths use. A power-off that came back keeps its own message.
> Unreleased / Fixed (Part of #3122, C-HW-03): the native GUI says it when the kernel refuses `FBIOPAN_DISPLAY` on an fbdev screen. On a modern i915 the pan is what makes a frame reach the panel, and `backend_present` dropped its return code, so a refused pan looked like a pan that worked and the panel kept the last frame without a word in the log. Now one stderr line when the pan starts failing (with the errno) and one when it works again, none per frame; the frame is still written and the pan still tried every frame. Tested against a stub fb0 (`tests/test_fbdev_pan_said_3122.py`); what the real panel shows is not tested.
> Unreleased / Fixed (Part of #2032): the local clone's record of how it reads the source says what it does. `$LC/run/stream` (the file #4595 added for the metal measurement of #2032 B) said `shared|...` and the log "this build also reads it once for every target" even when `lc_readers` (`lclane.sh`, #2978) gave every target a reader of its own, so a run on an SSD source with two targets or more -- exactly the one the HDD-vs-SSD measurement compares -- was recorded as the opposite. `lc_readers` now writes `lanes|<why>` (source, `rotational=0` or the forced `LC_READERS=each`, and how many readers); a HDD source, one target, an unreadable kind and `LC_READERS=shared` stay `shared|`. The first line of `lc_stream_note` no longer claims one read for every target. No change to how the source is read. Still open in #2032: part B (the measurement on metal, cloner 2) and the rate adjustment it needs.

> Unreleased / Fixed (Part of #3125): every tool the host runs on a VM's disk copy (`losetup`, `ntfsresize -n`, `ntfsfix -d`, A-DSK-11, A-DSK-15) leaves one `touch vm tool` journal line with its duration and exit code (or the exception that ended it, which is still raised); the line names the tool, never its arguments. An image delete (A-DSK-25) says how many bytes and files went, how long it took, and that the folder is gone (read back). Nothing the server decides changes.
> Unreleased / Fixed (Part of #3126, second batch): ten more network touch points are measured, with no change to any answer or decision. Server: the readback / index / b3 lists of a partition say calls, failed and bytes once a minute (A-NET-10); the sender's priority says `lowered=true|false` (A-NET-23); the firewall's drop rules carry a `counter` and the health page logs the packets and bytes they dropped (C-NET-09), and whether the multicast ports the engine really takes are inside an accept rule (C-NET-10); `verify-boot-payload.sh` prints how long each /boot answer took (C-NET-13). Agent: `http_post_json`, `http_get`, `http_get_stream`, `trace_step`, the capture upload and the manifest PUT write one `touch` line with ms, the answer code and the bytes (B-NET-08, B-NET-10, B-NET-19, B-NET-20; B-NET-11's swallowed progress report is now a line there). A-NET-35 is gone with the wizard (#3414).
> Unreleased / Fixed (Part of #3126): the busiest network paths of the server are measured, one `touch` line per minute each, not per request: `POST /agent/hello` and `/agent/progress` say how many calls, how many failed (an exception or a 5xx) and how long (A-NET-11, A-NET-12); the HTTP file body of a partition (A-NET-09) says how many requests, how many bytes and the most downloads open at once. The answers to the agents are unchanged.
> Unreleased / Fixed (Part of #4654, the cloner's half): the cloner's own screens no longer say a failed-clone mark as the bare "לא סווג". The idle screen's reason line (`screens_standby.c`), `smart_reason_text` (`screens_rounds.c`: the SMART question and the failure rows) and the agent's drawer note (`smart_why_he`) now say "לא סווג. לבדוק SMART ואת המגירה; הסימון מתנקה בכתיבה מוצלחת" (one sentence; the C side is a literal inside `smart_reason_text`, because the tests compile that function alone). Known causes keep their words. #4667 did the console; what stays open there is the decision whether a record with no evidence at all should be yellow. Test: `tests/test_unclassified_next_step_cloner_4654.py`.
> Unreleased / Added (Part of #3676, first slice): the five points of group B of the brain epic (#3653) -- the user decides: orphan work-area deletion (S47, 24 h), table retention (S51, 90 days / journal 365), the inter-server transfer cap (S52, 0 = unlimited), the auto reboot after install (G6, 90 s) and the USB stick defaults (L6) -- are catalog items `CB-<point>` in `server/brain/catalog.toml` with file, symbol, line, the value the code holds and the decision that fixed it. `tests/test_brain_group_b_3676.py` fails when one is missing, when its file or symbol is gone, or when the catalog's `value` is not what the module (or the `.h`/`.sh` default) holds now. No production code touched; the brain rule, the `brain_decisions` row and the channel question per point stay open in #3676.

> Unreleased / Fixed (Part of #3843): the documented read count of a direct send was wrong. `directsend.sh` and `interfaces.md` said two reads of the disk (read 1, then the passes); the code does three per partition in a wave that needs no repair: `capture_disk` with `CAPTURE_SINK=discard` reads each partition twice -- the cut and the index, then the read-back (`rb_capture_json`, `fanout --readback -x`) that gives the live manifest its `readback_xxh64` (#1805, #2218) -- and the chunk pass reads it a third time. That is what the lab measured on 01/12 (about 8.7 GB read before the manifest on a 4.2 GB volume) and what #3843 found as "about 3 against 2". Comment and doc corrected; `tests/test_direct_read_count_3843.py` runs the real `capture_disk` and pins who reads the partition (two reads with the discard sink, one with the upload sink). No behaviour change. Measured per-stage disk reads of a whole wave still wait for #4452.

> Unreleased / Changed (#4764): two things that slow the batch down. (1) `CHANGELOG.md merge=union` in `.gitattributes`: two PRs that add a line at the same place no longer conflict (04/12: 37 of 40 PRs tried in one batch did) and both lines are kept; only that file, never `catalog.toml` or `public-manifest.list`, where a blind union turns a doubled or half-written line into a clean merge. (2) `publish-to-public.sh gate` stops, before the tree, gitleaks and any push, unless `--prefilter <dir>` holds the `prefilter.record` that `lab-prefilter.sh` now writes (sha, exit, time, accepted gaps) for exactly the gate's sha with exit 0; an exit 3 (declared gap not accepted) does not pass, `--dry-run` only says whether it is there, `stage`/`publish` are not affected, and `IMAGESRV_GATE_NO_PREFILTER=1` goes on and prints `PREFILTER: NOT CHECKED`. The record is the run's own word, not signed. Not changed: what the prefilter checks.

> Unreleased / Fixed (Part of #3129): five more readers say a damaged stored value once instead of folding it into "nothing there" in silence: a cloner's `udp_drops_json` and `cpu_json` (A-DB), the `targets_json` that decides which targets of a wave are done, the round-result columns of a direct send (`written_serials`, `target_slots_json`, ...), and a round's `closed_at`. Each keeps its safe answer; the line names the column, never the value.
> Unreleased / Added (Part of #3118): `tools/dev/touch_score.py` computes the touch-map score from `touch-map.tsv` by the definition locked in #3118 (measured = Y and logged != S, over all rows), so the "recount against main" is one command and the number carries its source (`--source` is required). Unclassified rows are counted apart, never folded; a file it cannot read is exit 2, not a score. On the 14/11 map it prints 111/345 = 32.2%, 66 swallowed, 38 swallowed with nobody deciding, the numbers in the issue. No exclusions list yet: it is empty, and any entry needs a second reviewer (Nadav 14/11). Test: `tests/test_dev_touch_score_3118.py`.
> Unreleased / Fixed (#4680): an old progress report no longer takes a finished machine back. The terminal check of `reports.ingest` (#771) read the member outside the write lock and the UPDATE did not look at the state, so a stale `verifying` that had passed the check (metal 03/12, run 011: the server answered in 3-10 s and old reports were handled together with the final one) wrote over a `done`; the machine that had finished and powered off was then marked `lost` and the round failed `written=0/1`. The UPDATE now claims the state (`AND state NOT IN ('done','failed','partial')`, as `_ingest_task` does since #535): a member that is terminal by then is left as it is, the answer is the same `ok`, and the transition's journal lines are not written a second time. Not changed: why the server was slow, and the agent's reporter that leaves a cut-off `curl` behind (`report_final`).
> Unreleased / Fixed (#4614): `tools/iso/install-test.py --medium fat32-usb` on a file that is not an ISO, or an ISO without `boot/grub/grub.cfg`, now ends as NOT RUN (exit 2) with a reason that names the ISO path, not as a `FileNotFoundError` traceback that looked like a failed install (`xorriso -extract` exits 0 and extracts nothing). Still never a pass.
> Unreleased / Fixed (#4612): `tools/usb/stick-install-test.py` ends as `FAIL: QEMU exited (N) before the sockets` (exit 1) plus the end of `qemu.log` when QEMU dies before it makes `serial.sock` and `mon.sock` (a flag it does not know, no KVM, a wrong OVMF), instead of a `FileNotFoundError` out of `connect()`. It stops waiting the moment QEMU is gone, and a QEMU that stays alive without the sockets for 60 s fails with its own message. Not exit 2: QEMU was started.
> Unreleased / Fixed (#4687): a drawer pulled as the read-back begins and pushed back before the ceiling (lab s10: back after 3 or 10 seconds) is read back again and completes; until now it stayed `failed` for good and the round ended with no `room_done`. `rb_pull_again` (new `agent/lib/restore/rbpull.sh`, called by `drawers.sh` right after `readback_drawers`) marks a drawer that FAILED in the read-back and whose disk LEFT the system (node gone from sysfs, or another disk under its name -- the evidence `drawer_left_mark` takes) as `pulled`, keeps the machine in the round up to `DRAWER_HOLD_S` (the server's lost_wait, as `drawerhold.sh`), finds it by serial and size with `drawer_back all`, and reads it back alone and in full, whatever the round's mode (the kernel dropped writes with the node; a sample would not vouch for them) -- the drawers that were verified are not read twice. Not back in time, back as another serial, or failing a second time: it stays failed by the read-back's own words (principle 4). A disk that still answers under its name and failed its read-back is not waited for. The plain file that the flush's own `dd` leaves where the removed node was is deleted when the drawer is marked (unverified on the VM: it is the reading of the lab's `blockdev: Inappropriate ioctl for device`). Tests: `tests/test_readback_pulled_drawer_4687.py`.

> Unreleased / Fixed (#4630): `tools/dev/ship.py` can submit a PR that deletes a production file. The proof `grep -c -F` ran on the fix tree for every `--revert` file, and a file the PR deleted is missing there, so grep exited 2 and the tool stopped (#4414 could not be submitted). Now a `--revert` file that exists at the base and that `git ls-tree` on the PR branch shows as absent is a deletion: it is not grepped in the fix tree, the symbol is counted only in files that exist there, and the proof for it is read back from the trees (absent in fix, present in neg, where the revert brought it back). Any other missing file still stops at grep rc=2, a deleted file left out of `--revert` is still refused, and a PR whose only controlled files were deleted records that the symbols were not counted. Dev tool only, nothing the operator sees. Test: `tests/test_dev_ship_4630.py`.
> Unreleased / Fixed (Part of #4671): the journal no longer says "הדיסק פיגר אחרי הזרם" (`chunk_drive_behind`) about a drive the agent itself marked failed/pulled in the same `ended` report (D25, 02/12: 136 skipped chunks of a drive pulled one second earlier). The skipped count stays in `chunk_pass_counters`; the failure is journaled by name. A live drive that fell behind still gets the line. (The other half of #4671 -- `client_failed` naming the round's `dev` after a drawer came back under another node -- is the agent's report, not the server's.)

> Unreleased / Fixed (#4611): `tools/export-measurements.py` refuses by name when `stream`, `drops` or `delivered` of a wave holds JSON that is not an object (a list, a number, a string): `refused, nothing written: wave N, column C: JSON that is not an object (list)` and exit 1, instead of an `AttributeError` traceback out of `.get`. Empty, `null` and unreadable JSON stay an empty cell, as before. The message names the type only, never the value.
> Unreleased / Fixed (#4657): a standstill the network began (`waiting_net`) is no longer renamed `waiting_disk` the moment the cable is back in -- the stream's datagrams come 2-3 s before the drawer's durable counter moves, and the agent used to call the whole 32 s / 113 s outage "the disk" (metal 02/12). Now the stream moving again ends the network's wait (`the network came back`, in the agent's log) and restarts the drawer's clock; a drawer that then stays behind is still named `waiting_disk`, after its own seconds. `agent/lib/restore/stall.sh` only.

> Unreleased / Fixed (#4642): `test_a_tree_whose_size_could_not_be_read_says_unknown` (tests/test_touch_map_wave2_server.py) passes on Windows too. It denied `os.walk` itself, which `shutil.rmtree` also uses there, so the deletion failed instead of only the size read; it now denies `walk` only in `cleanup`'s own view of `os`, and also asserts the tree was still removed. No production change; the `bytes=unknown files=unknown` assertion is kept.
> Unreleased / Fixed (Part of #2901, a console wording slice): the permissions page no longer shows Issue numbers (the notes under "הרשאות מפורטות" and the hover details) and says "הפרטים הטכניים" instead of "נתיבי ה-API"; a raw English sentence in a journal row of ANY event ("no DHCP lease for this mac", "missing field: name") now sits behind "פרטים טכניים" (the row says "פירוט טכני · הפירוט בפרטי האירוע"), a single name such as `LAB303-03` stays in the row; the three "דורש API" hover texts say "השרת עדיין לא מספק ..." instead of "אין endpoint ...". Wording only; no design change. Test: `tests/test_console_wording_2901.py`.
> Unreleased / Fixed (#2750, slice 9): `POST /write-backup`, `POST /write-backup/long`, `POST /room/keep-on` and `POST /room/poweroff` read the body on the event loop and do their sqlite work (the gate, the power requests, the journal line) in `run_in_threadpool`; a locked DB no longer stalls other requests. The responses are unchanged.
> Unreleased / Fixed (Part of #3802, item 2): the scan of which unmarked `( ... ) &` sites a `$( )` can reach followed function NAMES only; a function run through a variable that holds its name (`"${STALL_SRC_FN:-_stall_src}"` inside a capture in stall.sh, `CHUNK_FAIL`, `STALL_WHOLE_FN`, `_restore_writer`, `"${3:-_rb_read}"`) was invisible to it. `tests/test_bg_dynamic_reach_3802.py` lists those five variables exactly (a sixth fails until its values are written down), rewrites each run into the names it can hold and asks the reach scan again: no BASELINE function is reached that way (the only one reached at all stays `fail_show`, EXEMPT). No agent code changed.
> Unreleased / Fixed (Part of #2903, console slice of 03/12): three cosmetic items that were still broken on main. (1) Storage: the card "מיקומי אחסון" no longer carries a second primary "+ מיקום אחסון" button, only the header one is primary (F4); both buttons stay. (2) The ⋯ menu: a disabled item ("עדכן ב-VM… (רק לאימג' Windows)") is muted, with no hover background, instead of the colour of an active item (`.row-menu button:disabled`). (3) The theme button in the header is icon-only, and its title and `aria-label` now say what the click does ("מעבר למצב כהה" / "מעבר למצב בהיר"), not the current mode ("בהיר"). Test `tests/polish_2903.test.cjs`.
> Unreleased / Fixed (Part of #2901, GUI slice): the local clone's result card of a failed drawer says the sentence ("מחיצה 2: הכתיבה נכשלה אחרי 3.2 GB") and moves the tools' own words -- `(partclone rc=1, ממסר rc=0)`, fanout's line, partclone's last log line -- to a grey line "פרטים טכניים:" under it (`lc_error_split`, `lc_state.c`/`lc_text.c`). A reason with no technical words gets no such line; a reason with no Hebrew in it stays whole, never hidden. Test: `tests/test_lc_error_details_2901.py`. The "השרת ענה 200" footer and "פרטי session" were already fixed (#1503/#2900, #3025).
> Unreleased / Fixed (Part of #3996): on a cloner's "איך להפעיל את המחשב?" the agent's answer to Enter -- the local clone screen, the count stopping, the copy's phase -- reaches the glass without the state loop's whole second: `cloner_gui_state_loop` (clonergui.sh) now also ends its wait when the agent turns its screen, its count or its phase (`lc_gui_sig`, lcgui.sh), not only on a disk event. Nothing turned = the same one second, no spin. Still open: how long one `lc_gui_state` takes on a real cloner, and the metal run (Enter right away, then read the log for "was refused").
> Unreleased / Added (Part of #4681, second slice): `CHUNKCAST_FEC=rs` -- Reed-Solomon packet repair for `chunkcast send` and `recv`, beside `off` (default) and `on` (the XOR of the first slice, unchanged). GF(256), interleaved codewords (`G = ceil(n / 240)` per chunk, data packet `seq` in codeword `seq % G`), `ceil(ceil(n / G) / 20)` parity packets each -- about 5% extra, 144 packets for a 2,800-packet chunk -- in a new packet type 5 (RSPAR), so any `e` parity packets rebuild any `e` lost ones of a codeword: a whole 4 MiB chunk under 1% random loss (seeded) is rebuilt and written, where the XOR switch leaves it lost. The protocol contract changes only for a side that sets `rs` (`docs/architecture/interfaces.md`, `trident.md` section 8); `off` and `on` are byte for byte what they were, and a receiver ignores the parity kind it was not asked for. Not set by anything yet: the wiring in `chunksend.py` / `chunkrecv.sh` and a measurement on metal are open; encoder CPU cost is not measured. `agent/chunkcast_rs.c`, `agent/chunkcast_rs.h`, `tests/test_chunkcast_rs_4681.py`.
> Unreleased / Added (Part of #4681, first slice): `chunkcast send` and `recv` read `CHUNKCAST_FEC` (`off`, the default, or `on`; anything else exits 2 before starting): `on` is the same as `--fec`, the XOR parity of #3514 -- so the server and the agent can turn packet repair on without a new argument. Off is the wire of every earlier release, byte for byte; each side reads its own switch. Nothing sets it yet, and one XOR packet per 32 repairs one loss a group, which is not enough for 1% network loss (a 4 MiB chunk, ~2800 packets, 88 groups, independent loss: it survives in about 2 of 100, computed 03/12): the stronger code and the wiring in `chunksend.py` / `chunkrecv.sh` are still open. `agent/chunkcast_fecmode.h`, `tests/test_chunkcast_fec_switch_4681.py`.
> Unreleased / Changed (#3032, two items of the polish list): on the disks page the tab counts are drawn as the rest of the console draws them -- the name and a small number after it (`UI.objHeader` gets `[name, count]`) -- instead of "(n)" pasted into the label; and the red and orange tabs no longer repeat the "כל המצבים" select, since the tab already is the state (the all-disks tab keeps it, and a state picked there no longer empties the red tab where no select shows it). Search and the other filters are unchanged. `server/static/disks.js` only. Not done: the rest of the #3032 list (double primary button in images and ISO, three counters on the overview, role order in the dialog, search focus).
> Unreleased / Changed (Part of #3659, #4699): with `brain_veto_mode=enforce`, the brain's K5 verdict `HTTP_TAIL` (a small completion tail, T_A <= 60 s) is now executed: the engine's plan -- one more multicast pass of the chunks two cloners lack -- is replaced, before any cloner is told, by an HTTP-only plan (D9, `Plan.fetch`: every cloner downloads everything it lacks), so a lossy network does not lose the same chunks to a second pass (VM lab 03/12, `s12-2x1-loss5`: the multicast went on, both drives were wiped). The `COMPLETE_ROUTE` row is written as `enforce` and its `outcome` says what happened (executed, not needed, or not executed and why); the other verdicts and `shadow`/`off` are unchanged. The swap uses the engine's existing plan-replacement slot (`ChunkEngine.carousel`, after the carousel), wired in `server.app`. Not yet proven on metal.
> Unreleased / Fixed (Part of #4697): `/room` no longer says `awake: true` for a cloner the server marked `lost` (switched off mid-round). `_mark_lost` stamps the member's `updated_at` itself, and `awake` took that stamp as proof the machine spoke; for a `lost` member only `last_seen` and a fresh `held` report count now. Not in this change: the three different causes the server, the chunk engine and the brain write for the same moment, and the engine's "330 s" wording (see the comment on the Issue).

> Unreleased / Fixed (Closes #4691): `chunkformat.chunk_problem` no longer reports a check that did not run as a damaged chunk. A decompressor that could not start, was killed, or did not answer in time (`Underived`) now reaches the caller as `Underived`; only a frame the tool refused (`BadImage`: bad header, exit > 0) and the length/XXH64 mismatches are returned as the reason string, as `source_problem` already does. On a server without zstd a good chunk used to look damaged. `chunk_problem` has no production caller on main yet, so no served behaviour changes today. Not measured on metal.

> Unreleased / Fixed (Part of #4725): a multicast that does not reach a receiver at all (0 packets: IGMP snooping without a querier, a switch dropping 224.0.0.0/4) no longer waits 6 minutes and closes the round with "no way to know what was written" while the HTTP that works is never tried. The server tells a receiver that asks `listening` how long ago the pass finished going out (`sent_s`); `chunkcast recv` says `stream` at its first packet; a receiver with no `stream` line 20 s (`CHUNK_NOSTREAM_S`) after `sent_s` is stopped, logs why, and says `ended` with nothing durable -- the plan fetches the partition over HTTP. Not done: the multicast repair pass that two or more such machines still get once (`MULTICAST_ROUNDS`, #4684) goes out and fails the same way before HTTP (#3659 decides the route).
> Unreleased / Fixed (#4651): a cloner drawer pulled AGAIN while it completes after a return no longer fails the round three seconds later (metal 02/12, #2528: pulled 17:06:42, back 17:08:33, pulled again 17:10:28 -- "no drawer completed" 17:10:31). Every pull gets a window of its own (`DRAWER_HOLD_S`, the server's `lost_wait_seconds`, 180 s by default): the completion that fails because the drawer was pulled again is no longer marked `back_failed` (`drawerback.sh`), and `drawer_hold` (`drawerhold.sh`) opens a new window instead of leaving. Up to three returns in a round (`DRAWER_BACK_MAX`, counted in `targets/<d>/backs`); the next pull fails the drawer by name, with the rule in its reason ("לכל שליפה חלון חזרה חדש, עד 3 חזרות"), and nobody waits for it. Owner decision 03/12. Test: `tests/test_chunk_drawer_second_pull_4651.py`.

> Unreleased / Fixed (#4613): `tools/console_globals.py` (the console duplicate-name check) reads three legal forms it used to misread: a declarator list that breaks the line right after a comma (`const a = 1,` then `b = 2;` lost `b`), a declaration after a statement without `;` (`var one = 1` then `var two = 2` lost `two`), and a destructuring in a list (`let x = 1, {a, b: c} = obj` recorded `obj` as declared). `--check` on the real console stays 0. Not changed: a declaration that starts with a destructuring (`const {a} = obj;`) is still not read (#4700).
> Unreleased / Fixed (#4648): swapping the disk in a cloner drawer while no round runs no longer turns the drawer red ("SATA problem -- do not write") until the next boot. The waiting screen's pass (`idle_wc_scan`) now hands the drawers to `hw_drawers_seen` (hwissues.sh): a drawer that left and came back, or came back with another serial, gets a new baseline (`hw_rebase`: `.hw0` moves to the last line of dmesg and the words are read again), so the swap's own `SATA link down` is not a drawer that dropped. Not forgiven: a link down while the disk never left, a drawer that leaves again less than `HW_REBASE_MIN_S` (10 s, not measured on metal) after the last baseline, a drop under a round (the pass does not run under a hold), and dmesg that could not be read (the old baseline stands). `link_reset` is unchanged. No server change.
> Unreleased / Changed (#4643): on the cloner's write screen the minutes left are now the big line under the percentage ("כ-N דק' נותרו", 22px) and the expected hour is the small one under them ("צפוי להסתיים ב-HH:MM", 13px, still in the action colour), then "לפי הקצב בפועל" -- owner's decision of 02/12, the open question of mockup 1843-eta (now marked decided). Only when both exist: the history's hour with no minutes (rate not measured yet) stays the big line, and "הזמן שנותר טרם נמדד" / "אין עדיין הערכת סיום", the unproven-clock minutes and the standing-stream wording are drawn as before. The hero keeps one fixed room for all of them (#3270), so nothing moves when the stream stops and starts. Every rule of #1843 / #2144 / #2849 / #3270 is unchanged; the read-back screen and the console are not touched.

> Unreleased / Added (#4645, slice 3 of 3: the capture; owner 02/12): the build machine's capture screen ("קליטת אימג׳") draws the partitions' strip of the local clone from the server's own table of the running capture: `capture_detail.estimate` gives `partitions` in `/api/v1/agent/state`, `gui_capture_parts` (wavepartsgui.sh) writes the same `wave_part=` records as the cloner's (documented in interfaces.md), `screen_progress` draws "✓ הועברה" / the percent of the partition being read / "ממתינה" (not under 700px). A table out of shape says nothing. Depends on slice 1 (the cloner, `lc_parts_strip`).
> Unreleased / Added (#4645, the drawer's line; owner 02/12, the approved mockup of 17/10 screen 2): on the cloner a writing drawer's row says the partition it is in -- "כותב מחיצה 3 · Windows · 68 MB/s" -- from a new record `drawer_part=<dev>|<idx>` (`gui_wave_parts`, documented in interfaces.md): the drawer's first partition whose `stream.<idx>` is short of `readback_bytes`. No record: the line says what it said before. Depends on slice 1 (the strip's labels).
> Unreleased / Added (#4645, slice 1 of 3: the cloner; owner 02/12): the cloner's "שיכפול במקביל" draws the partitions' strip of the local clone -- a card per partition of the image, "✓ הועברה" on a partition every still-writing drawer holds, the percent on the first one that is not whole (the slowest writing drawer's, from `targets/<dev>/stream.<part>` out of the manifest's `readback_bytes`). New record `wave_part=` (`agent/lib/gui/wavepartsgui.sh`, documented in interfaces.md); a writing drawer that does not measure the stream leaves the strip unsaid; no strip on a held end or under 700px. `part_box` moved from `screens_lcrun.c` to `lcbay.c` as `lc_parts_strip` (the local clone's pixels are unchanged). The build machine's round and the capture screens: next slices.
> Unreleased / Fixed (Part of #4654): the console no longer shows a failed-clone mark as the bare words "לא סווג". A disk failure recorded with cause `unclassified` (the agent reported a failed target and the kernel said nothing the server can name) now reads "לא סווג — אין ראיה לסיבה. בדוק SMART ואת המגירה; הסימון מתנקה בכתיבה מוצלחת של הדיסק, או ב"נקה"" in the drawer tooltip, the machine drawer note and the red-disks table. The mark itself is unchanged: it still clears on the next full write of that disk (#1792) or with "נקה". The cloner's own screen (native GUI) says the same bare words and is not touched here.

> Unreleased / Changed (Refs #4649): the FIRST mail about an event the server already knows leaves at once (the next 15 s tick of the mail thread), not 60 s later: `email_alerts._enqueue_one` sets `next_at` to the event's own moment when there is no pending row for the (rule, kind, language) and no mail of it was sent in the last `RATE_WINDOW_SECONDS` (15 min). Gathering (`GATHER_SECONDS`, 60 s) and the rate window apply only to what follows a mail that already left, as before. Events that arrive before the first mail leaves still join its row. Owner rule: when the system already knows about a fault it shows and warns at once, no grace of X seconds. Not changed: the 15 s tick itself, the retry/backoff of a failed send.

> Unreleased / Fixed (Part of #4655): `/room` and the round suggestion no longer say `awake: false` for a cloner on the failure screen that waits for "כבה" (#2031). Its `held` beat goes to `held_at`, not `last_seen`, so `awake` (which read `last_seen` only) went false 30 s after its last hello while it answered SSH; the console counted it among the off machines and the pick grid promised "יידלק ב-WoL" for a machine WoL never reaches (#3590). A fresh held report (`held.FRESH_SECONDS`) now counts as awake (`room.awake_or_held`); a stale one, or a silent machine that never held, is still off. The hold is still not `last_seen`, so a wave that waits for it still fails in its name after the ceiling (unchanged).

> Unreleased / Fixed (Refs #4641, F7): the re-read of a drawer completed from its neighbours (`neighborfill.sh`) runs `blockdev --flushbufs` under `capped_run` (`WAIT_DRAWER_S`), as the GPT wipe in `failmark.sh` does. A disk that held the flush used to hold the completion, and with it `drawer_back all`, with no end; now the completion fails by name ("did not end within Ns"), nothing counts as written, and the missing chunks stay for the server. Test `tests/test_neighborfill_flush_clock_4641.py`.
> Unreleased / Fixed (#4684): a wave with two or more receivers no longer fails and wipes every disk on the first packet loss (VM lab, 03/12: 0.1% to 5%, 6 repair passes over the same 4 chunks, then `send_failed`). A chunk that two machines still lack was re-multicast forever (`repairrule.MULTICAST_MIN`) and a 4 MiB chunk is ~3,000 packets, so a re-broadcast over the same lossy network failed again. Now only `MULTICAST_ROUNDS` (1) repair round is multicast; a chunk still missing after it is fetched over HTTP by every machine that lacks it, exactly as with one receiver. Direct distribution (no file on the server) is unchanged, and the cap of 5 rounds still fails a disk by name. The recorded evidence says `multicast_min=never` for those rounds.
> Unreleased / Fixed (#4646): a round of ONE target whose drawer is pulled in a pass, pushed back and completes the partition over HTTP is no longer failed by the server (metal 02/12, d25-return: `send_failed` "no live machine with a disk left" 15 minutes in, and the agent wiped the GPT of the disk that had completed). The wave now WAITS (`PULLED_BACK_S`, 900 s) for a machine whose last `ended` says a drawer is `pulled`, and goes on to the next partition when the machine asks again without it; a drawer that never comes back, a machine that leaves, and a drawer that failed for good (no `pulled`) still fail the wave by name. The first pass is cut when every live machine that listened to it has told `ended` (it was multicast to an empty room for 15 minutes, 17GB); never while another machine still listens. The agent keeps the GPT of a drawer that completed the partition in progress when the SERVER closed the round (it is still failed, by the server's word; `keep_gpt`).

> Unreleased / Fixed (Refs #4641, F4): a receiver that has drained past the disk ceiling without a verdict is no longer waited for until `_chunk_run`'s silence ceiling (1020/1320 s, then a failure 99) -- the server's `ended` window is 330 s. `chunkcast` says `draining` once when it turns from the stream to its drives; `chunk_drain_held` (`chunkwatch.sh`) sees it, and when `CHUNKCAST_WRITE_STALL_MS` + 90 s (`CHUNK_DRAIN_CEIL_S` in tests) pass with no `pass`, the shell kills it, goes on with its written state and returns 4 ("stalled"): the ledger says what is durable and the server repairs the rest. A clock that cannot be read is not "held". Test `tests/test_chunk_drain_held_4641.py`.
> Unreleased / Changed (Refs #4649): a pulled network cable takes "שרת מחובר" down at once. The agent says what it already knows: new state record `carrier=0|1` (`agent/lib/gui/guilink.sh`, read from `/sys/class/net/*/carrier` like `stall.sh`; `0` only when EVERY interface that reads a carrier reads 0, none read = no record), written by `gui_hello_state` on every screen. `standby_conn()` returns OFF on `carrier=0` before it looks at the hello, so the build menu's server pill, the cloner standby's status line, the header dot and the failure screen's "אין קשר עם השרת" no longer wait for the next hello (up to ~25 s) and for a 200 to age past 120 s. The menu pill had its own literal 120; it now asks `standby_conn()`. It also says "לא מחובר" (red) when a hello RAN and got no HTTP answer (`hello_age>=0`, `hello_rc` empty), where it said "החיבור טרם נבדק" (grey) -- that wording is only for no hello yet (principle 5). Not changed: the 120 s window of "the hello still arrives", the cloner screen and the drawer strip (#4644/#4645), `stall.sh` / `roundbeep.sh` (#4647). `docs/architecture/interfaces.md`, `native-gui/README.md`.

> Unreleased / Fixed (#4638, Refs #4641 F1 F2 F3): a drawer that is slow or stuck in its LAST flush no longer holds back the `ended` of the whole machine. `chunkcast`'s drain used to make the final `fsync` on its own thread with no clock, `join` a flusher whose clock the writer could reset (one `busy_ms` for both threads), and give each drive its own 180 s in turn. Now the flusher makes the last `fsync` itself (so it is under `cc_watch`'s clock like every other flush), the writer and the flusher each have their own clock, and ALL drives share ONE drain ceiling (`CHUNKCAST_DRAIN_GRACE_MS`, 60 s on top of the write stall, in tests). A drive that is over it fails alone, by name, and the receiver still writes `pass` and its state. Test `tests/test_chunkcast_drain_clock_4638.py`; server half of F3 (`effective_lost_seconds` without the disk wait) is not in this change.
> Unreleased / Added (#3058, GUI half; mockup 19 of 01/12): the Windows password reset in the native GUI is two steps -- radio cards for the partition, "המשך" runs `win-users` on it (read-only, no window), the users are read out of its `chntpw -l` table and picked from cards (never typed), then "אפס סיסמה…" (red words, no fill) opens the red window named after the user, and only its red button sends `win-blank-password` as `DEV:USER`. A listing that is not a table is an orange "לא הצלחנו לבדוק", never "no users". `win-blank-password`'s args are now `winuser:<label>` (`docs/architecture/interfaces.md`). Merged with #3993 (owner 02/12: unite, do not choose): the cards are NOT every partition -- they are the Windows installs the agent found on its own (`$GUI_DIR/tool-winparts`, written with `tool-list`: the rows of `tool-parts` whose partition has a readable SAM), exactly one found is already chosen, and nothing is ever typed. None found is an orange "לא נמצאה התקנת Windows שאפשר לקרוא" (an encrypted disk looks the same), a scan that could not run is "לא הצלחנו לקרוא את המחיצות"; neither is "no Windows". `win-users` on its own (no argument) keeps #3993: it scans every NTFS partition. Not done: real Windows 11 on metal.
> Unreleased / Changed (#2558, the list follows a measured image): the first measured Windows 11 image (a clean HP one, 01/12) showed that Defender for Endpoint's folder exists on every Windows 11, so it no longer raises the warning (a warning on every clean image is noise); HP Touchpoint Analytics (a machine identity registered with HP's cloud) is added. The real college list still needs the build machine.
> Unreleased / Added (#3673, Refs): dead UEFI Boot#### entries after a restore or a clone (A40, "נמצאו N רשומות אתחול של דיסק שכבר לא קיים") now have an approval channel, which #2231 left waiting for a mockup. The question is **not blocking**: the round and the production line close as usual, the machine's hello carries the entries (`boot_orphans`, not a `prompt`, so no wave is held), and the question stays open in the console for 30 minutes. The default is "leave the entries"; after 30 minutes without an answer "leave" is applied (an expired question is not an answer). "Delete" is the only destructive option, a red button "מחיקת הרשומות", and it is carried out only on a person's answer, only while the machine is still up, and only for the numbers asked about, after a fresh scan (`bootorphans_clean`: all-or-nothing, the table read back). An answer that arrives after the machine went off is not kept as a permission: the next scan asks again
> Unreleased / Changed (#3673, Refs): the capture's shrink question (B9: "הקליטה תכווץ מחיצה במחשב הזה") is also asked in the unified channel, with the table of what will be shrunk (partition, now, after). One answer closes both places, as for the other questions of #3673. The default is still "cancel the capture" after 30 minutes (nothing shrinks without a person saying yes); none of the three answers is destructive (the shrink runs on a copy in memory and the source is never written), so the confirm is blue; an expired question is recorded as expired, not as an answer. The direct send asks in other words and still asks on the screen alone
> Unreleased / Changed (#3673, Refs): the grow-back question of a partition that a capture shrank and did not return (A39: "מחיצה N כווצה בקליטה ולא הוחזרה לגודלה") is also asked in the unified channel, with the table of what was shrunk (partition, now, size in the source). One answer closes both places, as for the old RAID metadata and the split of the room. The default is still "leave it as it is" after 30 minutes (nothing is written to a disk without a person saying yes); "return it to its size in the source" is not destructive, so its button is blue; an expired question is recorded as expired, not as an answer

> Unreleased / Fixed (#3058, agent half; mockup 19 of 01/12): `win-users` and `win-blank-password` take a PARTITION (`/dev/sdXN`, `DEV:USER`) instead of a typed SAM path -- the agent mounts it with ntfs-3g (read-only to list; read-write only when `ntfs-3g.probe` says the volume is clean, a hibernated / Fast Startup volume is refused, never forced), finds `Windows/System32/config/SAM`, unmounts on every exit (a failed unmount fails the run), and a reset is reported only when the SAM's sha256 changed. `win-users` with no argument is #3993's scan of every NTFS partition (read-only `ntfscat`, no mount); with `/dev/sdXN` it lists that one partition (the picker's step 1 -> 2). The typed SAM-path form still works for a caller that has a file. New `tools_gui_winparts` (`tools_windows.sh`) writes `$GUI_DIR/tool-winparts` with the same scan -- the picker's cards. NOT done here: `windows-ntfs-cat` partition+path; real Windows 11 + chntpw is verified on metal.
> Unreleased / Fixed (Refs #99): `test_a_receiver_writes_the_whole_partition_from_a_thread_pass` no longer fails when the kernel drops datagrams of its single unrepaired pass on a loaded CI box ("pass ended", 9 of 10 durable, `loss_shape` lost 860); a pass that ended short with kernel loss is run again (3 tries), one that ended short with none still fails. Tests only; `agent/chunkcast.c` is unchanged.

> Unreleased / Fixed (#2750, slice 8): `POST /machines` and `POST /machines/import` read the body on the event loop and do their sqlite writes in `run_in_threadpool`; a locked DB no longer stalls other requests. The response is unchanged.
> Unreleased / Fixed (#2921): accessibility only, no visual redesign -- the failed SMART chip (`.disk-smart.fail`) now sits on the red soft fill (4.5:1 and up in both themes, it was 3.45 light / 4.07 dark); the login field, the enroll-code cells and the email-alerts field keep a transparent 2px outline on focus so the ring survives forced-colors (it was border plus box-shadow only, or `outline:none`).

> Unreleased / Fixed (#4515): a disk whose GPT header is damaged on one side (a valid copy on the other) no longer floods the agent's log. `sgdisk -p` and `-i` of that disk (cloner 1, drawer 3, 01/12: 44 blocks of 12 lines in one scan) now leave ONE line per disk per scan with the reason, and a mark file `inv/<dev>.gpt` (`main` or `backup`) says which copy was read; any other stderr line of sgdisk still reaches the log as it was. The disk is not refused or changed: whether such a disk should be a source is not decided here.
> Unreleased / Added (#4427): the brain's network cap (`netcap`) now says, per wave and in shadow, whether a 10-second network capacity check would be needed before the wave -- only for a path (the distribution card, or a cloner) with no proof yet, never for the server disk. It is one evidence line on the existing `WAVE_NETCAP` row (`probe=NEEDED paths=...`, `NOT_NEEDED`, or `unmeasured` when no path was read); the wave's rate does not change. The 10 s is the catalog threshold `T-NETCAP-PROBE-S` (measured 01/12: 3 s spread 7.3%, 10 s spread 2.9% or less). Slice 2: the check now runs. The hello answer of an idle cloner with no proof for its path carries `net_probe` (one probe at a time in the whole server, none while a round or wave is open); the server streams zeros from memory for a fixed 10 s (hard ceiling 12 s, no disk on either side; one ticket opens one stream, and the stream is cut within about a second if a round or wave opens) and the cloner reports what curl measured. A whole measurement becomes the proof of `cloner:<mac>` in `learn` (only when no wave proved it; a wave with loss at the same or a lower rate cancels it); a failed or cut one is recorded as `UNMEASURED` and is no proof. Shadow: the wave's rate does not change.
> Unreleased / Fixed (#3132): two more swallowed failures in `server/interserver/` are said. A TLS error that ends an inbound connection (a rejected pinned certificate, a peer that dropped mid-transfer) now leaves one `log.info` line with the peer address, and a file that ends before the length `_send_file` promised is logged as a warning and the connection is closed, instead of staying keep-alive after a short body. 47 more candidates judged in `docs/research/touch-map-interserver.md` (83 of 124).

> Unreleased / Added (#2533): the console marks an image the server will not deploy for its format (`format_problem` in `GET /images`: `legacy_format`, `index_mismatch`) -- an orange "פורמט ישן" or red "אימג' פגום" tag in the list and the drawer, a banner above the table, a line on the home attention list, deploy switched off with the server's sentence, and a "קלוט מחדש" action that opens the ordinary capture window with the old image's name, description and folder. Admin only; the old image is not deleted. Guide: `docs/guides/recapture-old-format.md`.
> Unreleased / Fixed (#2061): three accessibility findings that mockup 16 (01/12) shows. C5: the focus ring on the dark top bar is white instead of indigo (2.73:1). NA2: the cloner's bottom status dot is red, not green, when a drawer failed. NA4: "כותב דיסק אחד במקביל" instead of "כותב 1 דיסקים", with "· דיסק אחד נכשל" (or "· N דיסקים נכשלו") added. C4, C6, C8, C10 and NA1 are not built (not approved).
> Unreleased / Added (#3935): the server screen (DCUI) says when `imagesrv-esp-sync` left GRUB or shim old on a drive: one orange card, an orange tag beside the version, a fourth row "עדכון קבצי האתחול בכל הכוננים" in the services tile, and the tile counts the rows that are there ("3 מתוך 4"). The script now writes its verdict to `/var/lib/imagesrv/esp-sync.state` (the apt hook exits 0 on purpose, so stderr was the only trace); a file that cannot be read is "not checked", never "ok". A healthy server, or one where the script never ran, looks as before. Servers installed before the script existed are #4519.

> Unreleased / Fixed (#4521): when `chunkcast recv` does not say "listening", the agent's failure line now carries the evidence: how long it waited, whether the pid is there (`kill -0`), its state, threads and wait channel, and what is in `recv.out` (empty is said as empty, an unreadable value as "not read"). Before, the partition failed with no trace of what the receiver was doing (public gate 27/11, #4235). The verdict is unchanged: the partition still fails and the server is still not told "listening".
> Unreleased / Changed (#3996): on "איך להפעיל את המחשב?" the "שיכפול מקומי" card is grey with its reason when the agent has not said how many disks the machine has: "המחשב עוד מכין את הרשימה. אפשר לבחור בעוד רגע." (mockup 13, owner 01/12). Until now `lc_local=` empty or missing was drawn as "one disk", which nobody had checked; `0` still says "במחשב יש דיסק אחד — אין לאן להעתיק.", and the card takes no click and no key 2 exactly while it is grey.

> Unreleased / Added (#2233): the disks tab of the machine card marks a disk that is mounted, active swap or held with an orange "בשימוש" badge and a sentence that says where, and a disk whose use could not be read with a gray "שימוש לא נבדק" -- never "free". The agent's hello carries `in_use` per disk (`disk_use_json`, the same reading the write gates use).
> Unreleased / Added (#1289): the machine card's "firmware and connections" group has a "הגואי" row -- "לא עלה", when, and what came up instead -- from the machine's last `gui_failed` journal event. No event, no row.
> Unreleased / Fixed (#2921, item 5): the console switches (`.switch`, `.win .n-sw`, `.page label.msw`) move their knob with `transform: translateX`, not by animating `inset-inline-*` (no layout in the animation); mirrored for `html[dir="ltr"]`. Test `tests/test_switch_transform_2921.py`.
> Unreleased / Fixed (#4580): the WoL learning's "did not wake" window (`learn.wol.ANSWER_S`) is now the longer of the room's two ceilings, 900 s (`silence.REWAKE_CUT_LIMIT_S`), not a fixed 540 s. A note that worked 540-900 s after a power cut (#3986) used to count as a failure although the room was still waiting for it. A wake that never answers is decided 6 minutes later than before, and a re-send inside that window is still the same wake.
> Unreleased / Changed (#3986): an open wave waits up to 15 minutes (12 re-wake notes, then the 180 s boot window) for a cloner that the server marked lost mid-wave in the same round -- the proxy for a hard power cut -- instead of failing the round after 9 minutes. The console's `round.missing` row of that cloner says "מחכה למחשב שיתעורר" with the note count and the minutes left. A cloner that was not lost keeps the old limit (6 notes, 9 minutes). Nadav's decision of 01/12; the 15 minutes is the catalog threshold `T-REWAKE-CUT`.
> Unreleased / Fixed (#4550): the test of the file-path cache for ranges (`test_a_thousand_ranges_of_one_file_do_not_scan_the_library_a_thousand_times`) no longer depends on the wall clock. It ran 1000 requests against a 10 s cache and on a slow disk (WSL on `/mnt/c`, 12 s) the entry expired mid-run, so two lookups were counted. The test now fixes the cache lifetime itself. No change to the server.
> Unreleased / Changed (#2922): the content of eight console screens (overview, images, machines, log, drivers, disks, services, network) moves every padding, margin and gap to the 4px scale, the same rule as .btn/.card and the settings screen: a tie rounds up (6 to 8, 10 to 12, 14 to 16), 9 and 7 go to 8, 5 and 3 to 4, one pixel to 0 and two to 4. 51 rules in `console.css` and one inline style in `console.js`; the header and the navigation tree are untouched. The other screens are separate PRs.
> Unreleased / Changed (#3032): the console's empty state has two shapes, as the owner decided on 12/11 and approved in mockup 17 on 01/12: with an action an icon, a sentence and a button (`.empty.act`), without one a quiet gray row. `UI.empty` draws both; the two hand-written icon copies (running round, brain questions) now call it. Refs: the other hand-written copies stay for PR #4346.
> Unreleased / Added (#2057): the server learns from other servers. `community/hardware-models.json` (public repository; per disk model: median MB/s, how many servers reported, how many measurements) is built daily from the `hardware-reports` Discussions by `.github/workflows/community-hardware-models.yml` and `tools/community/build_models.py`, as a pull request and never a push. A server takes it by `POST /api/console/community-models` (admin) or, with `settings.learn_from_community` on (off by default), a daily pull from raw.githubusercontent.com; a file that fails the schema or carries an identity-looking model text is refused whole, in Hebrew, and a failed pull is a journal row. The brain uses it as prior knowledge only (`K-COMMUNITY`, shadow, `source=community`): a local measurement of the same model always wins. New table `community_models` (SCHEMA_VERSION 30). The public repository's name in the report link is now `NadavOked/ImageSrv`.
> Unreleased / Added (#2057): the settings card "שיתוף דגמי חומרה" under "עדכונים ותחזוקה" (`server/static/model_share.js`, the approved mockup item 22 of 01/12): a switch (off by default), a warning that the report is public, what would be sent right now (also while off), "פתח דיון" (active only while on) and "הורד קובץ". `GET /api/console/model-sharing/export` now answers also while sharing is off (it used to answer 409): the approved mockup keeps "download" always active, and the same text is already shown by `GET /api/console/model-sharing`.
> Unreleased / Added (#3066, first slice): the switch `remote_mode_enabled` (Settings, Security, "מצב שלט: משתמש הפצה נכנס מהטלפון"), off by default, written by an admin only and recorded in the journal with the name of whoever changed it. On, a deploy user logs in on the console (443) with name and password alone -- no MFA -- and gets a `remote` cookie that opens only `/api/console/remote/`; every other path, and the agent port, still answer 403. Off (default), the deploy user is refused on the console exactly as before (#1073), and turning it off ends a remote session at once. The remote screen itself and the deploy actions under that path are not here yet.
> Unreleased / Added (#3066, second slice; minor: the phone sees a new screen from the same address): the same console address now answers by device when the remote-mode switch is on -- a phone (Sec-CH-UA-Mobile or User-Agent) gets the remote screen, a computer or anything not certain gets the console as today; a manual choice (`/console/?ui=remote` or `?ui=full`, kept in a cookie) beats detection, and with the switch off every device gets the console. Under `/api/console/remote/` the deploy actions exist -- images and rounds only (`/images`, `/room`, `/room/suggest|start|wake|drawer/cancel|close|interrupt`), built from the same functions the console calls; everything else there is 404 and the deploy role boundary is unchanged. An admin enters remote mode too (`"remote": true` in the login), with the password alone and no MFA; his remote cookie is 403 on every path of the full console, where MFA stays as today. The remote screen itself is `remote.html` + `remote.css` + `remote.js`, built from the mockup Nadav approved on 01/12 (login, switch-off screen, active round with an ETA range, round detail with per-drawer cancel and stop, new round with the server's suggestion, read-only images, account menu; a deploy user sees `waiting for an admin` on the interrupt question, an admin answers it and has `לתצוגה המלאה`); the console user menu has `למצב שלט`. Not here yet: monitor and touch, `שנה סיסמה` and the build-machine capture row.
> Unreleased / Added (#3066, third slice; minor: a new tab on the phone): the monitor in remote mode, from the mockup Nadav approved on 01/12 (machine list, view only, active control, zoom with a small map). `/api/console/remote/monitor/{mac}` is the console's own RFB bridge (same one-viewer-per-machine rule, same control request and answer, same limits) behind a remote cookie, for an admin and for a deploy user, and only while the remote-mode switch is on; turning the switch off closes an open bridge within 2 seconds. A remote cookie still opens nothing of the console's monitor (`/api/console/monitor/*` answers it 401/403 as before). View only is enforced by the bridge, not by the button: keyboard and mouse bytes are dropped until the holder posts `…/input` `{"on": true}`, and every new connection starts view only. On the phone a tap is a mouse click and a drag moves the pointer; two fingers move the picture, and the zoom steps are 150, 200, 300 and 400 percent of the fit. No keyboard and no clipboard from the phone. Not here: a live thumbnail and "off since" in the list (#4618), and one shared RFB client for the two pages (#4619).
> Unreleased / Fixed (#3127): when the DCUI graphic screen ends, the journal gets one line with how long it lived and its exit code (A-SYS-07); what the text screen says is unchanged.
> Unreleased / Fixed (#3127): the live installer's DHCP note on a NIC says how long udhcpc ran and its exit code (B-SYS-14); the state files are unchanged.
> Unreleased / Fixed (#3126): a health probe that could not run (`ss`, `systemctl`, the self HTTP check) is named once in the journal with its reason (A-NET-32, A-NET-33); what the health page shows is unchanged.
> Unreleased / Changed (#3555): the agent reports, per drawer, `util_first_max` -- the highest util of the wave's first pass alone -- beside `util_max` (the whole wave, which the HTTP catch-up keeps high). The server keeps it as sent; null = not read or an older agent. Nothing decides by it yet.
> Unreleased / Fixed (#2750, slice 3): console login (`/login`, `finish_login`) and the DHCP card routes `add_interface` and `describe` do their sqlite and password work off the event loop. The login runs under the same lock as the MFA routes, so parallel wrong passwords are still counted by the attempt limit one by one (a test with a slowed-down password check proves it). `finish_login` now takes the server context instead of the connection.

> Unreleased / Fixed (#2750): ten more console handlers (library: `edit_image`, `mark_system_partition`, `delete_image`, folders order/rename/add; api: `add_user`, `edit_user`, `put_slot_name`, `put_slot_map`) do their sqlite work in the thread pool. The scan test's exemption list shrinks from 52 to 42.

> Unreleased / Fixed (#2750): five more console handlers (`create_group`, `reorder_groups`, `rename_group`, `edit_node`, `set_disabled` of the storage nodes) do their sqlite work in the thread pool, not on the event loop. A scan test (`tests/test_async_sqlite_scan_2750.py`) fails on any `async def` that touches the database on the loop and is not on its declared exemption list (52 handlers not yet judged).
> Unreleased / Added (#3567): `server/brain/etasmooth.py` -- the inner part of a better ETA: an EMA of the live rate that restarts on a sharp change, a history key by image and machine model, a history-to-live blend, and a fast-slow range from past rates. Not wired to the screen yet and no operator text; missing is `None`, never 0.
> Unreleased / Changed (#2594): `server/main.py` loses the interface detection (`InterfaceDetectionError`, `ip -json addr`, the card of the server URL, the IPv4 of a card) to `server/net/iface_detect.py`, moved as it is. First slice of the gradual split Nadav approved on 30/11, one file per PR; `main` keeps the same names, so the tests that replace them and `main()` behave the same. No behaviour change.
> Unreleased / Added (#2974): a capture shows an estimated percent and time left from the partitions' `used_bytes` (console drawer, images list, build machine's native screen), marked "משוער", and "קורא את מפת המחיצה…" while partclone reads the partition map. The total no longer disappears with `done_bytes` (`capture_detail.estimate/pct/phase/partition_seq`; `task.estimate` in `/api/v1/agent/state`; `pct_est`/`cap_*` GUI records). `?v=` 14.21.

> Unreleased / Fixed (#3132): two more swallowed failures in `server/interserver/` are said. The identity of a secondary whose certificate or key file is gone or unreadable logs the field, the path and the error (it used to hand the TLS context a bare `None`), and a monitor tunnel whose handshake with the machine is reset is answered with the error, not with "did not finish within 5 seconds".

> Unreleased / Fixed (#3132): `can_export_keying_material` no longer reads a pyOpenSSL that is installed but broke as "not installed" in silence: a missing module stays quiet, any other failure is logged as a warning. Also `docs/research/touch-map-interserver.md`, the first touch map of `server/interserver/`.

> Unreleased / Fixed (#4413): restoring an xfs image (Rocky/RHEL default) was rejected by the restore plan gate ("מערכת קבצים לא מוכרת", disk untouched) although capture accepts xfs; `xfs` is now in the gate's filesystem list in `restore.sh`. Growing (`xfs_growfs` after a nouuid mount), the machine-name write and the machine-id reset already handled xfs. Refs #3415.

> Unreleased / Changed (#3674, Refs): a machine waiting on the failure screen (A38) is also a question in the unified channel, with no clock ("ממתין לאדם · בלי שעון"): keep it lit (the default), reboot (retry and reboot are one option), reboot to Windows, power off. The native failure screen is unchanged; the console's answer is carried out through the existing power request (new `power_action` value `windows`, same action as the screen's button), is recorded with who and when, and a machine that leaves the screen closes the question as cancelled -- never as expired

> Unreleased / Changed (#3674, Refs): the interrupted-round question ("המשכפל כבה או אותחל באמצע הסבב", D33/A37) is also asked in the unified channel ("שאלות המוח") once the cloner's wave ends -- a table of the disks not completed, "לכתוב מחדש" a normal (blue) option, "לסגור את הסבב בלי לכתוב" the safe default. One answer closes it in the channel and on the round card; an unanswered question closes the round as before and is recorded as expired, never as an answer. The wait ceiling is recorded as a shadow brain decision (D33/CEILING); the setting stays the policy

> Unreleased / Fixed (#3127): `run` in `deploy/setup-boot-server.sh` (apt-get, `systemctl enable --now`, the unit installs) now says on stderr how long a command took and how it ended when it took 2 s or more or ended non-zero (`setup: <command> took N s, rc=R`); a quick success stays quiet and the exit code is unchanged (C-SYS-09/10/11).

> Unreleased / Fixed (#3126): two points where "could not ask" was folded into an answer are said. `dhcp_host._addresses` (the NIC's addresses) logs a warning when `ip addr show` could not run or ended non-zero, and `update._verify_installed_tag` logs when the signature verifier could not run; both keep their safe answer (empty list, `False`) (A-NET-19, A-NET-30).

> Unreleased / Fixed (#3126): the agent's DHCP loop (`agent/init`) now says a NIC that has carrier but gave no lease (`probe rc=N`, once per NIC) and a NIC that answered the probe but would not bind a lease, instead of skipping both in silence (B-NET-02, B-NET-03).

> Unreleased / Changed (#2594): `server/console/api.py` lost its settings block -- `WRITE_SETTINGS`, `BOOLEAN_SETTINGS`, the idle-logout rule and `_validate_write_settings` -- to `server/console/settings_rules.py`, moved as they were, with `api` re-exporting every old name. No behaviour change; the file goes from 1686 to 1467 lines.

> Unreleased / Added (#3556): the sender counts its feedback ticks by decision (hold, decrease, retract, increase, missing, no-feedback, widen, damped) and prints them at the end of the `sendstats` line; the server parses them into `sendcounts` (null = not printed, an older sender). The data the feedback thresholds are calibrated from. Nothing decides by it.

> Unreleased / Changed (#2097 section 5, mockup 12 of 01/12): four DCUI texts say what they know -- the Caps Lock state is a pill on its own line under the password hint (it was cut beside it), a technical detail in the failure window has no sentence period, an unsigned ISO shows the chip "חתימה לא נבדקה" beside a clean version number (new `hdr` field `ver_chip`; was " · לא מאומת" appended to the number; the trust model itself stays #2578), and "לא נכנסו למסך (N)" is the sentence "עוד N פריטים לא מוצגים כאן: ... הכול ב-F2.".

> Unreleased / Documentation (#4185, #4186): `docs/design/rust-shadow-4185-4186.md`, the interface of the two Rust cores in shadow mode (the packet decoder, the agent core): inputs, outputs, how the shadow compares and what is recorded. No code.

> Unreleased / Fixed (#3129, C-FIL-04): the installer counts the `.pre-imagesrv.<time>` backups `write_file` makes in a run and says how many in its summary (they are never pruned). Writing itself is unchanged.

> Unreleased / Changed (#2531): `CLONERS_GROUP`, `_room_label` and `library_packages` moved from `server/rounds/room.py` to the leaf `server/rounds/room_state.py`, and `direct` reads them from there -- the first slice of the `room`/`direct` import cycle (seven symbols, four more to go). `room` re-exports all three; no behaviour change.

> Unreleased / Changed (#3755): the local clone's "עצור" button (while copying, cloner GUI) is red words on an outline (`BTN_GHOST_DANGER` in `lc_btn`), per the consistency rule of 01/12: the button that only OPENS a destructive confirm is not solid red (it blended with the red of a failed target) and not grey. The `progress`/`progress-fail`/`progress-fail-dark` mockup PNGs and their fingerprints in `tests/localclone_mockup.json` were regenerated from `localclone.html` with the same button; `CORR_RESTYLED` is untouched.
> Unreleased / Changed (#2594): `main()` of `server/main.py` hands its first five steps to functions of their own -- the firewall gate, the checks of the addresses on the command line, the console's TLS certificate, the deploy NIC, the agent's bind address -- the code moved as it was, in the same order, with the same words. `main()` goes from 570 to 455 lines. No change in behaviour.

> Unreleased / Changed (#3672): the local clone's result screen says who decided the source shrink's memory (mockup 14, owner 01/12). The brain refused for lack of memory: "השיכפול לא התחיל — המקור והיעדים לא נכתבו", with what the shrink needed and what it was allowed, and a one-line "what to do" in each drawer. The brain did not answer: the copy goes on with the usual value and the last line says so, so "did not answer" never reads as "agreed". The agent sends `lc_snap=answered|silent|reserve|needed|had`; a record that is not whole says nothing and the screen is what it was.

> Unreleased / Added (#649): the agent can write the partitions the operator picked back to the partition table (mockup 20, steps 3-5, agent half). The `testdisk` tool's argument `/dev/sda:gpt:START-SECTORS-CODE:...` is the write form: the old table (the first and the last MiB) is copied to the destination first and checked by size, ONE `sgdisk` call writes the table, and `sgdisk -p` reads it back -- rc 0 only when every partition returned with the asked start and size. A plan that is not GPT, empty, overlapping, outside the disk, of an unknown type, on a disk with something mounted or on the clone stick writes nothing (rc 2). The search itself is unchanged (read-only). The GUI screens of steps 3-5 are not in this change.
> Unreleased / Added (#3627): `agent/lib/lvm/lvmgate.sh`, a pure function that names the LVM structures capture will refuse (thin, RAID, mirror, snapshot, cache, a VG on two PVs, a PV without one metadata area) and answers "unknown", not "ok", on an empty listing. Not wired: LVM2_member is still refused.

> Unreleased / Fixed (#4369): B62 (`SLOW_DISK`) no longer says "אין היסטוריה של איטיות" about a disk the write check failed before. A disk that fails the check before a wave is never written, so it has no wave row; `slow_memory.of` now also reads its `disk_write_slow` journal row (the same reader `suggest.slow_before` uses, now `slow_write.last`) and answers `preflight`: grey information when it passes now, and the history joined to the red when it is slow now.

> Unreleased / Documentation (#3871): a secondary server paired before the 77xx port map keeps its saved address on port 8443; there is no migration, the troubleshooting guide says to unpair it and pair it again.

> Unreleased / Fixed (#4161): the agent's `disk_failure_cause` (`failmark.sh`) matches a `cable` failure to a slot only, never to a disk serial, like `failures_of` in the server (#4057): a disk moved to another slot no longer inherits the cable mark of the slot it left. The two test fixtures that modelled a cable by serial now model it by slot.

> Unreleased / Fixed (#4563): `HEAD` on the ISO that `/boot` serves to iPXE answers with the headers only (`Content-Length`, `Accept-Ranges`) and never opens the file -- iPXE sends it up to 11 times before the GET, and each one used to stream the whole ISO (about 6GB) into the void. The disk reads of the GET (`stat`, `open`, `seek`, `read`) now run in a worker thread, so one machine's ISO boot no longer stops `/boot` for the others. `GET` and `Range` are unchanged.
> Unreleased / Fixed (#3008): on the cloner card in the console a disk whose failure cause is `cable` is no longer marked "נכשל בשיכפול הקודם" -- the brain (`disk-rule.tsv`, new yellow row `cable_failed`) classifies it as the connection's fault and the card chip and line say "חיבור לא תקין", the same words and the same yellow as the disk-tab chip and the title "חיבור של <name> לא תקין". Colour, source/target permissions and a disk's own failure are unchanged.

> Unreleased / Fixed (#3906): the build machine's own restore ("שחזור לדיסק הזה", `single_restore_run`) now writes the machine name into a Linux image -- its registered name, the one the operator confirmed, with no round prefix; `name_this_machine` takes the name and the manifest as optional arguments. Before, the step was shown on the screen but only the station path called it, and the disk booted with the source machine's name.

> Unreleased / Fixed (#3008): a cable or slot cause is the connection's mark, not the disk's. The local clone, the SMART window, the cloner's waiting screen and the console say "חיבור של <name> לא תקין" instead of "נכשל בשיכפול הקודם" -- the name is the operator's own (the slot name, else "דיסק N" of the drawer the server mapped), and "חיבור של הדיסק לא תקין" when there is none, never a number worked out on the screen. The disk's own failure keeps its words.

כל שינוי שראוי לדעת עליו, לפי תג. הפורמט הוא
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), והגרסאות הן
[semver](https://semver.org/lang/he/) בתגים — הכלל לגזירתן כתוב
בהנחיות הפרויקט.

הכותרות הן הקטגוריות של Keep a Changelog בעברית: **נוסף** (Added),
**שונה** (Changed), **תוקן** (Fixed), **אבטחה** (Security). נוספה קטגוריה
אחת, **תיעוד**, לשינויים שכולם במסמכים — הפרויקט מתעד החלטות בקומיטים
נפרדים, ולקפל אותם ל"שונה" היה מסתיר אותם.

**ההיסטוריה כאן מתחילה ב-`v0.10.5`** — התג הראשון של יום העבודה של
2026-08-29, שבו יצאו 19 תגים (`v0.10.5` עד `v0.15.1`) וזה מה שהוליד את
הצורך בקובץ הזה. לתגים שלפניו יש `git log`, ולא נכתבו כאן בדיעבד.

---

## [Unreleased]

- (#2232, Fixed; patch: release tooling and the server upgrade, no new screen; Part of, not Closes): the memtest86+ of the memory test now travels in the READY boot payload of a Release. `deploy/boot-payload.py` declares it in the manifest like the iPXE (`memtest` section: the sha256 of `memtest.efi`, `memtest.bin`, `memtest.sha256`): `create` declares them when whole, refuses a partial set or a sums file that does not describe the two binaries, and with `--require-memtest` (now passed through by `tools/boot-payload-build.sh`) writes no manifest without them; `memtest --manifest M --dir D` checks a directory (0 verified, 3 declares none, 2 mismatch). `tools/git/release-sign.sh` stops a release whose manifest declares none (unlike the iPXE, a Release must carry it), checks all three files against the signed manifest, and attaches them to the Release with the initrds, reading the listed sizes back. New `deploy/memtest-release.sh`, called by `tools/server-upgrade.sh`: downloads the three files from the Release of the tag, checks them against the signed manifest, reads the copy back, and replaces the boot dir's files only when all match; a refusal is a warning in the upgrade status and the old files stay. `tools/git/gate-run.sh` and the release-sign error message give the build line with `--require-memtest`. Not here: the ISO (its pool has no memtest86+ package, so a server installed from an ISO gets the files at its first upgrade), the "last memory test" row, and the check on UEFI, BIOS and Secure Boot hardware. Tests: `tests/test_memtest_release_2232.py`; the payload fixtures of `tests/test_ipxe_release_404.py` and `tests/test_publish_to_public.py` now carry memtest86+.
- **Dead UEFI boot entries (Boot####) can be deleted from the machine card** (#2231, Added; minor: a new section and button the operator sees, mockup 17 approved 01/12): the agent now reports the whole NVRAM table in every hello (`boot_entries`: each entry, the boot order, and `dead` -- true only on positive evidence, null when a partition could not be read), not only after a restore. The cloner / build-machine card shows it as "רשומות אתחול", the dead ones in red, and "מחיקת רשומות מתות…" opens a red confirmation (no typed word). The request travels in the next hello answer (`boot_clean`); the agent runs it once per id, reads the table FRESH (an entry that came back to life is `revived` and stays), deletes only what the operator named through `bootorphans_clean` (read-back, PXE stays first), and reports the result (`boot_clean_done`). New: `GET /machines/{mac}/boot-entries`, `POST /machines/{mac}/boot-entries/clean` (admin), agent `bootlist.sh` + `bootclean.sh`, `server/agent/bootentries.py`; no schema change (kept in `settings`). Tested against a fake `efibootmgr`/`blkid`; real NVRAM is `needs:metal`.
- **K-FEC no longer reads a loss report cut at 128 rows as no report** (Fixed, Part of #3514; patch: internal, shadow rule, no screen): on 01/12 the brain's `FEC_POLICY` came back `unmeasured` in 9 of 9 waves, because the partition where the loss really was (windows, recovery) had more than 128 lossy groups: the agent keeps the first `LOSS_DETAIL` (128) rows and only counts the rest (`groups` > rows), and `fecrule._masks` refused any report whose rows did not equal `groups`. `fecrule._read` now reads such a cut report (exactly 128 rows, `groups` > 128, `groups` <= `lost` <= `groups` x 32, rows' loss <= `lost`) as incomplete, not as invalid: the partition still has no `peak`, `shared`, `private` or packet count (the rest of the loss is not known), but it carries `depth_at_least` (the deepest row, or the mean `lost / groups` rounded up, whichever is larger) and `truncated`. `judge` answers `reed-solomon` with `packets` and `timing` `None` when the proven depth is above 1 (XOR cannot repair two lost packets in a group, whatever the unsent rows hold), and `unmeasured` otherwise. A report that does not add up is refused as before. New cases in `tests/test_fec_brain.py`. Not done: what the other rows hold (a C change in `agent/chunkcast.c`, which is 3,241 lines: asked of Nadav in the design doc), and the ISA-L / Leopard-RS measurement on cloner 2 (metal).
- **The installer-screen unit is deleted** (Removed, Part of #3414; patch: a unit file nothing started, no screen an operator can reach; slice 4): `deploy/imagesrv-installer-gui.service` ran `imagesrv-station-gui --screen install` with no `--install-cmd`, which `main.c` refuses, and since #3413 nothing starts or enables it (the live installer starts the screen itself). Gone with it: its install line in `deploy/setup-boot-server.sh`, its name in `Before=` of `imagesrv-boot-splash.service` and `After=` of `imagesrv-shutdown-screen@.service`, and the second unit `tty1_taken` in `tools/iso/firstboot.sh` asked about (it now asks only whether the DCUI holds tty1; the failure-screen text says so). Tests that read the unit are deleted (`test_native_installer_unit_owns_tty1_then_hands_it_to_dcui`, `test_2517_the_unit_execs_the_installed_binary_and_names_its_beat`) or lose the unit from their list (`test_the_unit_runs_early_before_the_screens_and_starts_nothing`, the fake `systemctl` of the first-boot harness); `tests/test_wizard_removed_3414.py` now lists the unit as gone and refuses its name in shipped code. Not in this slice: the install screen's `rerun` field, the `installer-nic` and `installer-role` files, the cleanup of old wizard units on an upgrade, and the ISO install in QEMU (`tools/iso/install-test.py`, gates 3 and 4) -- not run.
- **Memory test button and cancel in the machine card, and memtest86+ packed into the boot payload: #2232, slice 2** (#2232, Added; minor-visible: a new button; Refs, not Closes): per the approved mockup of 01/12, the build machine / cloner card gets "memory test on the next boot..." (a plain blue confirmation sheet, no typed word), then an orange "next boot, once" card with "cancel the test". `POST` and `DELETE /machines/{mac}/memtest` (admin; `409` when the server does not serve the binary), `memtest_pending` on the machine row (`null` = not read). `tools/boot-payload-build.sh` copies Debian's `memtest86+x64.efi/.bin` from `/boot` to `memtest.efi/.bin` beside the initrd and writes `memtest.sha256` (never downloads; a missing package is a named warning, or a stop with `--require-memtest`). Not here: the "last memory test" row (no result reaches the server), and carrying the files through a prebuilt release payload. Tests: `tests/test_memtest_card_2232.py`.
- **The build-machine block is wired: #2220, slice 3** (#2220, Added; patch: internal -- no new screen; Refs, not Closes): `build_fw.sync` runs at server start, after every machine-list change and after a machine is moved between groups (a move leaves `known_macs` unchanged, so `_sync_known_macs` alone would miss it); a failure is journaled (`build_macs_firewall_failed`) and reported in the console's `network` field. `hello_fw.touch` is called from hello and from every accepted progress report (a writing machine sends reports, not hellos, #450), for a registered machine only (a spoofed MAC does not grow the set; a machine registered under another card refreshes the registered one, #524); a failure is journaled once per reason per five minutes and never fails the request. Every firewall reload calls `forget()` (`flush ruleset` empties `hello_macs`), failed or not. Also fixes `test_deploy_registered_only_1079` for the block rules slice 2 added before the `known_macs` accept. Not here: the check with Windows on a static IP, the 600 s timeout decision, and a stale-`nftables.conf` marker for servers upgraded from before the sets. Tests: `tests/test_build_wire_2220.py`.
- (#2579, Documentation; part): `docs/architecture/interfaces.md` (12,356 lines) is now a table of contents, and each of its 56 sections sits unchanged in one of seven `interfaces-<domain>.md` files next to it; section numbers did not change. Tests read the contract through `tests/interfaces_doc.py`. The schema test for the manifest and the task is not written.
- (#4454, Fixed; patch: no new screen -- slice 6 of the consistency audit, gaps 3, 15 and 6, Nadav's rule 1 of 01/12: "a verb on buttons, not an action noun"): every console button, link, menu item and confirm/modal button that was written as an action noun now says the verb: "מחק" / "מחק את X" (was "מחיקה", "מחיקת X"), "הסר" (was "הסרה", "הסרת X"), "שמור" / "שמור והחל" (was "שמירה", "שמירה והחלה"; also the default of `sheet()`), "העלה", "הורד", "העתק", "סגור", "חזור", "אפס סיסמה", "אתחל" (the machine, and the monitor: was "הפעלה מחדש"), "כבה" (the monitor, the server menu: "כבה את השרת…", "הפעל מחדש את השרת…"), "שנה" / "שנה שם" / "ערוך" (row links), "רענן", "בחר", "הגדר כרטיס…", "נתק את X" and more -- about 190 strings in 30 files. `console-full.html` (the approved mockup) follows, since the decision is later than it. Native GUI self power-off, gap 6: one wording -- "כבה את המחשב" for the lone button (held end), "כבה עכשיו" while a count runs (was a bare "כבה" in three places), and the hold sentence names "כבה את המחשב". New `tests/test_verbs_buttons_4454.py` scans every button context (tags, helpers, `submitLabel`/`cancelLabel`, row menus, `confirmSheet`/`openModalContent` third argument) of the console and the mockup against a declared list of action nouns, and has a self-test that each context is really scanned. Built on top of PRs #4500 and #4479 (same files; merge them first). Not done on purpose: "ביטול" and "אישור" (the standard dialog buttons, not an action on an object), aria-labels, titles, and the server sentence "לחצו 'כבה'" (room.py, locked by tests, console button there is still "כבה").
- (#4454, Fixed; patch: no new screen -- slice 5 of the consistency audit, the rest of the console wording): the same action reads the same everywhere. Wake again is "העֵר שוב" (was "שלח WoL שוב"); cancelling a capture is one window (name and the PXE note, `cancelCaptureVerified`) opened by "בטל קליטה…" in all four places and confirmed by "בטל קליטה" (was "בטל קליטה", "ביטול", "ביטול הקליטה…" and two different windows); the buttons that open a delete end in the dots (images bulk delete, delete class, delete folder in the images and ISO pages); a capability or setting is "disabled", not "turned off" ("השבת" for DHCP, a guard setting and a service, "הפעל מוניטור" instead of "הדלקת המוניטור"); "בדוק עכשיו" refreshes a status and "נסה שוב" (the primary button) follows a failure on a storage location; "שינוי" for the NIC speed link. `tests/test_wording_rest_4454.py` fails on the old wordings. Not done here: nouns to verbs on the other confirm buttons ("מחיקה", "שמירה" ...), because the approved console mockup uses the nouns for the delete openers; and the native GUI (next PR).
- (#4454, Fixed; patch: no new screen -- slice 3 of the consistency audit, Nadav's rule 1: a verb on buttons): stopping a round and powering off now read the same in the console and in the native GUI. Stop: the opening button is "עצור סבב…" in every place (it was "עצירת הסבב…", "בטל את הסבב", "עצור סבב" without the dots), the confirm button is "עצור סבב", one title "לעצור את הסבב?". Power off: one machine is "כבה" (the missing-machine button and confirm were "כבה אותו" and "כיבוי"), all cloners are "כבה את כל המשכפלים…" with the confirm "כבה את כל המשכפלים" (were "כיבוי כולם…", "כיבוי כל המשכפלים…" and the GUI's "כבה את כל החדר"). `tests/test_wording_stop_poweroff_4454.py` fails on any of the old wordings. Not built or screenshotted from the binary (`make png` needs Cairo): the C change is four string literals.
- **K-REWAKE reads `wol_arm_failed` as evidence** (Fixed, Refs #4427, #3653; patch: internal, shadow only -- no new screen): every K-REWAKE row (S24, the repeated WoL to an open wave) now carries `wol_arm_failed=n/quiet` -- how many of the quiet machines reported in the last `ARM_FAILED_LOOKBACK_H` (24) hours that the agent could not arm WoL before the shutdown, so a magic packet cannot wake them. `unmeasured` when the journal was not read, never 0. Evidence only: no verdict and no re-wake changes.
- **K-STUCK: the brain judges a stuck drawer from `recent_bps`, in shadow** (Added, Refs #4427, #3653; patch: internal module, no screen, the old decision is untouched): `server/brain/drawerstuck.py` reads each writing drawer's `recent_bps` and window age and records `STUCK` / `MOVING` / `NOT_MEASURED` (a stale window, no window yet or a drawer that is not writing is not measured, never `STUCK`). `rounds/room._pace` keeps deciding `rate_bps` exactly as before; the new verdict is compared with it at record time (`matched`: `MOVING` = the old code shows a rate) and they differ only for a drawer writing more than 0 and less than `STUCK_BPS`. The threshold is a catalog `estimate` (`T-STUCK`). `memory.record` gets a `matched` argument.
- (#3672, Changed; patch: internal -- no new screen; L2, Refs): the two memory limits of the local clone's source shrink (`LC_SNAP_RESERVE_MB`, `LC_SNAP_FIT_MB` in `lcsnap.sh`) are the brain's now: the hello answer of a cloner and a build machine carries `lc_snap` (`{"fit_mb": 1024, "reserve_mb": 1024}`, rule `K-SNAP`, one `brain_decisions` row per machine and change) and the agent applies it (`lc_snap_refresh`: a whole number 1..65536, anything else is the value it loaded). The values did not change, and neither did the refusal screen (it needs its own mockup). The idle write check's own four numbers are #4333's.
> Unreleased / Added (#2558, the table; mockup 20 of 01/12): the agents the capture found are drawn as a table (סוכן / נמצא ב) inside the orange box -- in the console's capture panel (`capture_detail.js`) and on the native done card (`agentsnote.c`) -- with the fixed "מה עושים" paragraph; the rest of the error stays its own note, and an error with no agents sentence is drawn exactly as before. No new field: both read the sentence `secagents.sh` already writes, whose wording is now the documented grammar (`נמצאו N סוכנים שנרשמו באימג' עם זהות מכונה: <name> (<path>); ...`; the sysprep advice moved from the note to the screens' paragraph). Not done: the real agents list (needs the college's build machine).
> Unreleased / Added (#2558, mechanism; mockup 20 of 01/12): after a capture starts, the image's NTFS partitions are checked read-only (`ntfsls` on the raw partition, nothing mounted) for known security / monitoring agents (`agent/lib/capture/secagents.sh`: CrowdStrike, SentinelOne, Defender for Endpoint, Carbon Black, Sophos, Symantec, Trellix/McAfee, ESET, Cortex XDR, Tanium, Qualys, Rapid7, Splunk UF, Datadog, Zabbix). A found agent adds an orange, non-blocking note to the capture's error field (the console and the GUI already show it, like the BitLocker note) saying which agent, where, and what to do (sysprep, or remove the registration); a partition that could not be read is its own note, never "clean". THE LIST IS AN INITIAL ONE from public install paths and will be replaced from the college's build machine (services and registry keys need the SYSTEM hive and wait for that list); the table view of mockup 20 in the console is not built yet.
> Unreleased / Added (#3556): the sender adds a backlog histogram to its `sendstats` line -- `fb_bl0..fb_bl3`, how many peer-ticks had the backlog below `fb_low`, up to `fb_high`, up to 2x `fb_high` and above. The server parses it into `sendcounts` (null = not printed). The bucket bound is a catalog item (`T-FBH`). Nothing decides by it.
- (#3497 #3568, Added; patch: internal, nothing acts on it; slice 2, shadow): `targets[].have` -- what a drawer says it holds now. The agent sends a snapshot (not a delta, no acknowledgement) beside `durable`, from chunkcast's state ranges (verified, written, flushed: a lower bound that never leads the disk); a partition with more than `HAVE_MAX_RANGES` (128) ranges or a damaged line sends nothing for it, never a cut list. The server keeps it in memory only (`server/brain/havebook.py`): a malformed one is refused whole and by name, the earlier snapshot is kept, the report stays ok. Nothing reads it yet: slice 3 feeds `rarest.plan` beside `choose`. Interfaces documented. Built on #4402.
- **P2P repair, first slice, shadow only and not wired** (Added, Refs #3497 #3568; patch: internal module + design doc, no screen): `docs/design/p2p-repair-3497.md` (protocol, brain data, thresholds, shadow-first order, metal plan, open questions) and `server/brain/rarest.py` -- a pure `plan()` that orders each cloner's missing chunks rarest-first and picks a primary and a backup donor by score (load, upload success, disk health; an unmeasured signal scores 0), with a window and an endgame tail. Nothing calls it. Nine `T-P2P-*` constants in the brain catalog, `source = "estimate"`.
- **The brain's "matches the old code" table covers K1 and K4, and every other rule is a recorded question** (#3321, Added, Refs #3321; patch: internal -- a brain table, no screen; on top of #4434/#4446): `oldmatch.PAIRS` gets `K1 LIVENESS` (`LOST` vs the old code's `client_lost`) and `K4 INTEGRITY` (`HALF_WRITTEN`/`DISK_FAILURE`/`SOURCE_FAILURE` vs `client_failed`/`client_partial`/`chunk_disk_failed`), fault side only: an "ok" verdict stays `None`, because the journal is the wave's and not the machine's. `oldmatch.QUESTIONS` lists the rest with the reason there is no definition (no old code, no old event, or per-entity), and a test fails when a rule in `forecast.PREDICTS` has neither. The definitions are a proposal until Nadav decides what counts as a match (#3321 section 3). README rows of K1, K4 and K-REPAIR say it.
- **`matched` is written against the old code's journal events at the end of a wave (slice b)** (Added, Refs #4426, #3321, #3653; patch: internal, no screen, builds on the slice a table of #4434): `oldmatch.settle` reads the table's events for the wave from the journal (only once `send_done` shows the wave ended; an unread journal is not an empty one) and `memory.fill_matched` writes `matched` for the decisions of the wave that have none, through the slice a judge; a verdict outside the table stays NULL. It runs at the end of the server senses' B58 note and after `netloss` records `NET_LOSS`. `memory.resolve` no longer erases an already measured `matched` with its own `None` (`COALESCE`). The definition per rule is still a proposal until Nadav decides (#3321).
- **The per-rule table of what "matches the old code" means, and a pure judge (slice a)** (Added, Refs #4426, #3321, #3653; patch: internal module, no screen, nothing wired): `server/brain/oldmatch.py` pairs B58 `SEND_LIMIT` (`SLOW_CLONER` / `NO_LIMIT_SEEN`), B58 `NET_LOSS` (`NET_GAP` / `OK`) and K-REPAIR `REPAIR_PLAN` (`EXHAUSTED` / `PLAN`, `DONE`) with the old journal events (`chunk_drive_behind`, `chunk_disk_slow`, `chunk_disk_held`, `chunk_net_gap`, `client_failed`, `client_partial`). `judge` says match, mismatch or `None` (not measured: another question, or a journal that was not read). Two of the three pairs are marked `independent=False`: the old event is the verdict's own input, so their match is by construction. The table is a catalog `estimate` until Nadav decides (#3321); `matched` is not written yet (slice b).
> Unreleased / Changed (#3673, Refs): old RAID metadata on a cloner drawer (A11) is also asked in the unified channel ("שאלות המוח"), with a table of what was found (drawer, disk model and size, kind of metadata). One answer closes both places: the console's answer reaches the agent in its hello and the screen's dialog returns it as if it was pressed; an answer at the machine's screen is posted so the console sees it answered. The default is still "skip the disk" after 30 minutes; "delete the old information and write the disk" is the only destructive option and is never chosen by itself, and an expired question is recorded as expired, not as an answer
> Unreleased / Changed (#3673, Refs): the split of the room between partitions on a new disk (A11: "חלוקת המקום בין המחיצות בדיסק החדש") is also asked in the unified channel, with the table of what will be written (partition, now in the image, after). One answer closes both places, as for the old RAID metadata. The default is still "skip the disk" after 30 minutes; "write with this split" is not destructive (the disk is written anyway once approved), so its button is blue; an expired question is recorded as expired, not as an answer. A message that was cut (the hello keeps 200 characters) or carries more than 8 rows is not a question in the channel: the screen asks alone, as before The server's own share question (#2976, point `SHARE`) and this one both exist: an answer from the screen, from the build machine or console on `SHARE`, or from the console on `DR-SHARE` closes the other; it is one question in two places: the answer that reached the server first is the one carried out, the other question is closed with the same word, and a later different answer is ignored and logged (Nadav 04/12: "no conflict" -- it was `skip`, nothing written, when the two differed).
- **Direct pull between secondaries, on the primary's orders: B gets the image from A** (#1233, Changed; patch: internal -- no new screen; Nadav 01/12, mockup 11, part three, on top of the routing part): with `intersite_location_routing` on, and the rule picking secondary A as the source for B, the transfer no longer goes out of the primary. The primary stays the only root of trust: it registers a one-time grant on A (`POST /pull-grants`: one image, one transfer, tied to **B's key**, each file served once, no Range; `START_TTL_S` 120 s to start and `TRANSFER_TTL_S` 4 h to finish, both estimates; in memory, so an A restart forgets it and the transfer falls back), then orders B (`POST /pull-from-peer`) with A's address and **A's key fingerprint**, the token and **the primary's manifest**. B connects to A pinned to that fingerprint and checks every partition file against the primary's sha256 in the staging area (principle 6) -- an A that serves other bytes, even with a matching manifest of its own, is refused -- and only then renames it into the library. Any failure (source, grant, connection, fingerprint, token, sha256, deadline, a lost answer) is journaled with its stage in Hebrew (`storage_transfer_peer_fallback`, a warning) and the image is sent from the primary as before; the grant is revoked either way, and no token reaches a journal or a transfer row. Off by default, so nothing changes until routing is turned on. Not carried: an image with a `db_update` file (no sha256 to check) goes from the primary, and the index sidecars are derived on B as for any pulled image. Documented in `interfaces.md` and `security-model.md`.
- **Routing by location: which server a secondary should get an image from** (#1233, Added; Nadav 01/12, approved mockup 11 -- part two, on top of the parallel-transfers part): a location text per secondary and for the primary, an optional preferred source per secondary, and one rule -- the preferred source, then any enabled secondary with the same location, then the primary -- using a stop only when it answered that it has the image ("could not ask" is skipped and reported, never taken as a yes). **Off by default** (`intersite_location_routing`), so nothing changes until it is turned on. The branches page gets the row "ניתוב לפי מיקום" and the table "מיקום כל שרת" (each row has a small "שינוי" button, which the mockup does not draw -- there has to be a place to edit). `GET /storage-nodes/{id}/source?image=` shows where the rule would take an image from. **Not in this change:** the secondary-to-secondary pull path itself (needs the primary to give a secondary the token and key pin of another one); transfers still leave the primary.
- **Parallel transfers to secondary servers, with a queue** (#1233, Added; Nadav 01/12, approved mockup 11 -- part one of the Issue): the new setting `intersite_parallel_transfers` (0-10, 0 = no queue, the default, so nothing changes until it is set) caps how many secondary servers receive an image at once. A push over the cap stays `queued` and starts when a slot frees, in the order they were opened; a secondary that already receives takes no second slot; pulls are not counted. The branches page shows the row "העברות במקביל" next to the WAN rate cap (both are shown on the empty page too, as in the mockup). Not in this change: "ניתוב לפי מיקום" (needs a location per server and a source-choosing rule that do not exist yet).
- (Part of #3032, Changed; patch: the order of two radio options and a tooltip word, no new screen; audit items 6 and 8) The two dialogs that pick a role ("משתמש חדש" and "שינוי תפקיד") list "מנהל" and then "הפצה", like the permissions page and its matrix did (they listed the other way round); the default choice in "משתמש חדש" stays `deploy`. The header refresh icon's title says "ריענון" like every refresh button ("רענן" was the last one). `?v=` is replaced by the server at serve time, so there is no pin to bump. `tests/test_console_roles_order_3032.py` runs both dialog functions in node and reads the option order they hand to `sheet`.
- **The learning window on the 4px scale** (#2922, Changed; Refs; patch: spacing of an existing window, no new screen; after the shared `.btn`/`.card`, the settings, account and eight console screens): every padding, margin and gap in the `.learn-*` rules (`learning.css`: the steps row, the three levels, the changes table, the offer for a new machine) is a multiple of 4px -- 10px to 12px, 14px to 16px, 6px and 7px to 8px, 5px to 4px, 2px to 4px (mockup m2922, ties go up). `tests/test_spacing_learning_2922.py` fails on any off-scale length in those rules. The connection-map recommendation row (`.smap-reco`, the same file) and the other screens move in their own PRs.
- **A deleted image stays in the brain's memory, in summary** (#3185, section 7; Added; Refs; patch: internal, no screen, the delete answers as before): before the console deletes an image (`POST /api/console/images/<id>/delete`) its manifest is summed into `brain_memory` (`image/<id>`, source `image_manifest`, new `server/brain/image_memory.py`): compression ratio (only when every partition with a file says its `used_bytes`; a BitLocker volume gives no ratio, not a lower-bound one), compressed size, the smallest disk it fits (`min_target_bytes`), the source disk size, name and date. A field the manifest does not carry is not written (never as 0); a delete that is refused (wrong name, image in use) remembers nothing; if the summary could not be saved the journal says `image_memory_not_kept` and the delete still goes on. Not done: the preparation time of a broadcast and the boot-check result (#2526) have no source yet, and the display of an image's knowledge in the library page.
- **The cloner's space-split question (#1898) is also shown on the build machine that started the round, with the answer buttons, and in the console; an answer from any of them counts** (#2976, Fixed; patch: no new screen -- the question is the brain's existing channel (#3654), drawn by its existing dialog and console sheet). Before: a direct send from the build machine showed "Waiting for the cloning machines to join the wave" there while the question sat on the cloner's screen only, so the round looked stuck. Now the cloner opens the question in the channel (`POST /api/v1/agent/ask-open`, `server/brain/share_ask.py`: options `split` / `skip`, safe default `skip`, 30 minutes); the build machine whose direct round it is gets it in the hello's `asks` (new `about_other`) and may answer it (its two hello loops, `direct_wait_running` and `_direct_chunk_loop`, keep `asks` like the main loop does); the console lists it in the bell; the cloner keeps its own dialog and waits for the server's word too; an answer on its screen goes through the server like any other, and the cloner carries out only what the server returns (two conflicting answers end as the one the server took first; an unreachable server is "not written"). A result card says "registered" only for this machine's own answer, and "answered at machine <MAC>" for another machine's. No answer within the ceiling stays "not written". The new field is in `docs/architecture/interfaces.md` section 50.
- **At 1280 wide the 'התחל סבב' window header no longer sticks to the source selector, and a long failure in the round page header wraps** (#2870, Fixed; patch: CSS only, built from the 01/12 approved package item 8): `.win .n-h` is `flex:none` (a short viewport shrank the header under the body), and the page header pill wraps inside its own column (`.page .obj-name .pill`) instead of running off the screen over the buttons.
- **The settings screen on the 4px scale** (#2922, Changed; Refs; patch: spacing of an existing screen, no new screen; part 2 after the shared `.btn`/`.card`): every padding, margin and gap in the `.page.settings` rules (`console.css`, `email_alerts.css`) is a multiple of 4px -- rows 11px to 12px, row gap 10px to 12px, group gap 22px to 24px, the footnote 6px to 8px, the breadcrumb gap, the tab bar and the tabs on this screen only (mockup m2922, ties go up). `tests/test_spacing_settings_2922.py` fails on any off-scale length in those rules. The other screens move in their own PRs.
> Unreleased / Fixed (#3128): the installer bridge (`run_bridge`, 3600 s) and the server screen's login command (`run_auth`, 120 s) now have a ceiling on the wait: the child is stopped, the action fails, and stderr says "gave no answer within N s" (C-HW-10, C-HW-11). Both values are estimates in the brain catalog, to be calibrated on metal.
> Unreleased / Documentation (#3871): a secondary server paired before the 77xx port map keeps its saved address on port 8443; there is no migration, the troubleshooting guide says to unpair it and pair it again.
- (#2233, Fixed; patch: internal -- no new screen; slice 3): the two write gates that stand right before a write of the clone path now ask whether the disk is in use -- mounted, swap or held by md/dm/LVM (`disk_busy_gate`, new `diskbusy.sh`, the one reading the toolbox's wipe tools already use): `disk_fits` (a restore, a local clone and a USB clone all call it) and `write_check` (its test writes). A disk in use, or a reading that could not be made, fails that drawer by name before any byte, in the words of the drawer gate. The USB clone has no write of its own (it runs the local-clone engine), so it is covered through `disk_fits`. The disk card's display of it still needs a mockup.
- **The brain's verdict "busy" can now be the one that decides, and the switch is off** (#3668, Added; patch: an internal mechanism and one setting with no row on the settings screen). `brain_busy_mode` (`off` / `shadow` / `enforce`, default `shadow`): in `enforce`, `auto_reboot.busy_reason` -- read by the scheduled reboot, "apply update" and `tools/server-upgrade.sh` -- returns the verdict of `server/brain/busy.py` (`DEFER` and `UNDECIDED` refuse in their own words, `PROCEED` is free), and the decision row is `mode=enforce`. A sensor that raised still raises; a brain that did not answer leaves the existing code deciding. Nothing moves the switch; the old chain is not removed yet (after proof on metal, through the gate of #3563, with Nadav's approval).
- **A number with its unit no longer flips inside a Hebrew sentence in eight more places of the console** (#2900, Fixed): the picker row's reasons ("הוא 256GB, האימג' צריך 300GB"), the image option in the new-round window, the system-partition picker's hint, the write speed before the wave in a drawer's reasons, the USB-stick download sheet, the backup policy help, the capture note and the transfer-cap toast now isolate each number+unit (`ltrRuns` for HTML, the new `ltrPlain` -- U+2066/U+2069 -- for plain text). `tests/test_bidi_console_sweep_2900.py` scans every line of `server/static/*.js` that has Hebrew and a number+unit without an isolate and fails on a new one, with the sites that stay (each with its reason) as a list that only shrinks. Refs #2900 (the GUI/agent sites and the `make png` shots of lcprogress-fail and round-end stay open).
> Unreleased / Changed (#2594): `build_parser`, the server's command-line flags, moves from `server/main.py` to `server/cli_args.py` as it is (slice 2 of the gradual split, `main` keeps the name). No behaviour change.
- (#4280, Added; patch: a design document, no code; first part of #1706): `docs/design/direct-streaming-index-4280.md` -- how a direct send can start before the whole index exists without writing an unverified chunk: the index grows in segments over the HTTPS channel, chained by a BLAKE3 chain whose last value replaces `index_xxh64` as the anchor; a chunk whose row has not arrived is not written. The alternatives (a hash in each packet, a staging area) and why they were rejected are in the document. The security review approved it with 13 conditions (comment on #4385), all written into the document: the chain detects after the fact and the TLS prevents; the receiver computes the chain itself; `chain_0` is committed to the image, partition and header; and caps, slot and gate rules.
> Unreleased / Changed (#2531): `server/storage/locations.py` and `server/system/backup_target.py` no longer import each other (the backup cycle CodeQL counts). The NFS/SMB mount options moved to a leaf, `mount_opts.py`; the fstab block and the backup target's leaving the network meet in `server/storage/fstab.py`. `fstab_entries`/`rewrite_fstab` take the backup line as a required `extra`. No behaviour change.
- **`smart.sh` split: the reason sentences moved to `smartwords.sh`, no change of behaviour** (#2948, Changed; patch: internal refactor): `smart_reason_he` and `smart_why_he` (`agent/lib/smart/smartwords.sh`, loaded right after `smart.sh` in `imagesrv-agent` and `guibridge.sh`); `smart.sh` goes from 300 to 256 lines so the wear figure can be carried next. The sentences are byte for byte the same.
- **The 'התחל סבב' window warns about a low cloner link before the round starts, as the brain judges it** (#3665 S20, Added; minor: a banner and a chip the operator sees -- built from the 01/12 approved package item 6): `GET /room` carries `link` per cloner (`linkverdict.chip`: low / ok / unread / undecided, the same threshold as the cloner's banner) and the new `GET /room/link-warn?image_id=` returns the brain's K3 warning with the forecast against a 1Gb/s link. The window shows an orange, non-blocking banner (`<name>: קישור נמוך, 100Mb/s ...`, `אפשר להמשיך; המגירות שלו לא יוחרגו מהשידור`) and an orange chip in the machine's header; a link that was not read is a grey chip, never 'ok'; when the brain did not decide only the measurement shows. The client-side slow-link note skips machines the brain already warned about.
- **The stages between shadow and enforce exist, with an automatic way back; the switch is off** (#3563, Added; patch: an internal mechanism, no new screen). New `brain/stage.py`: `SHADOW` -> `REPLAY` -> `CANARY` -> `CANARY_WIDE` -> `ENFORCE` per rule, kept in the setting `brain_stages` (not writable from the console). Forward is one step at a time by a named person, and the first step needs the gate to say `READY`. Back to shadow is automatic, with a journal row, when more than 20% of the enforced, measured decisions disagreed (at least 10 measured); fewer than that is `NOT_MEASURED`, not "fine". `enrolled(rule, unit)` is a stable hash per wave or round. **No rule asks `enrolled` yet, so every rule enforces exactly as before.** The shares (10/50/100%) and the red line are estimates, and the red line is prediction mismatch, not yet wave time or failure rate. Not built: replay on history, layers by hardware, the stage in the gate report.
- **P2P repair, first slice, shadow only and not wired** (Added, Refs #3497 #3568; patch: internal module + design doc, no screen): `docs/design/p2p-repair-3497.md` (protocol, brain data, thresholds, shadow-first order, metal plan, open questions) and `server/brain/rarest.py` -- a pure `plan()` that orders each cloner's missing chunks rarest-first and picks a primary and a backup donor by score (load, upload success, disk health; an unmeasured signal scores 0), with a window and an endgame tail. Nothing calls it. Nine `T-P2P-*` constants in the brain catalog, `source = "estimate"`.
- (#3567, Added; patch: internal, the operator sees nothing; shadow): the ETA's history store by image and disk model. `server/brain/etahistory.py` reads back the rate each drive wrote in finished waves (`drive_rates`, #447, joined to the wave's image in `sessions`), filed under `etasmooth.history_key` (image and normalised model); another image or model is never lent, the running wave and a rate of 0 are not history. The shadow row `K3/ETA_SMOOTH` (every 120 s per drawer) now carries `history_n`, `history_bps`, `blend_bps`, `blend_eta_s` and the `range_s` (from 3 past rates) beside the EMA and the ETA the screen shows. The thresholds of `etasmooth`/`etahistory` enter the catalog as `source=estimate`. Not shown to the operator: a range at the opening needs an approved mock-up (#3567 stays open).
> Unreleased / Changed (#3567): the room's drawer list feeds each writing drawer's window rate to the EMA of `server/brain/etasmooth.py` and, every 120 s per drawer, writes the ETA it gives beside the ETA on the screen (`brain_decisions`, shadow, point `#3567`). What the operator sees is unchanged.
- **`matched` is written against the old code's journal events at the end of a wave (slice b)** (Added, Refs #4426, #3321, #3653; patch: internal, no screen, builds on the slice a table of #4434): `oldmatch.settle` reads the table's events for the wave from the journal (only once `send_done` shows the wave ended; an unread journal is not an empty one) and `memory.fill_matched` writes `matched` for the decisions of the wave that have none, through the slice a judge; a verdict outside the table stays NULL. It runs at the end of the server senses' B58 note and after `netloss` records `NET_LOSS`. `memory.resolve` no longer erases an already measured `matched` with its own `None` (`COALESCE`). The definition per rule is still a proposal until Nadav decides (#3321).
- **The per-rule table of what "matches the old code" means, and a pure judge (slice a)** (Added, Refs #4426, #3321, #3653; patch: internal module, no screen, nothing wired): `server/brain/oldmatch.py` pairs B58 `SEND_LIMIT` (`SLOW_CLONER` / `NO_LIMIT_SEEN`), B58 `NET_LOSS` (`NET_GAP` / `OK`) and K-REPAIR `REPAIR_PLAN` (`EXHAUSTED` / `PLAN`, `DONE`) with the old journal events (`chunk_drive_behind`, `chunk_disk_slow`, `chunk_disk_held`, `chunk_net_gap`, `client_failed`, `client_partial`). `judge` says match, mismatch or `None` (not measured: another question, or a journal that was not read). Two of the three pairs are marked `independent=False`: the old event is the verdict's own input, so their match is by construction. The table is a catalog `estimate` until Nadav decides (#3321); `matched` is not written yet (slice b).
- (#2018, Added; patch: internal -- no new screen; stage 1, the mechanism only): `lc_mbr_copy` (new `agent/lib/localclone/lcmbr.sh`) copies an MBR disk whole and raw onto a target of the same size or larger -- every byte of the source, the rest of the target untouched. The incomplete-write mark of #2017 (the disk signature) is on the target from the first write of sector 0 and comes off last, only after a full sha256 read-back matches and sector 0 matches apart from the signature; a smaller target, a source that is itself marked incomplete, or a size that could not be read is refused before the first byte; a cut or a differing read-back leaves the target marked. Reasons are tokens, not sentences. NOT wired: the refusal in `lcinv.sh` stays, because lifting it needs the operator-facing line "copied raw, like dd", which waits for a mockup.
- **FLAKY reaches CI and the Issue** (#4182, second slice; Added; patch: CI and a development tool, no new screen): every shard keeps its junit under a name with `github.run_attempt` (the `overwrite: true` artifact of the gate loses the first attempt, and the failure with it), the `pytest` merge job runs `tools/dev/flaky.py --flaky-only` over all attempts and writes a table of the FLAKY tests to the job summary (`continue-on-error` while the declared list is empty: yellow, not blocking, and exit 2 when there are no files); `flaky.py --file-issues OWNER/REPO` comments on the open Issue `flaky: <test id>` or opens one, and an Issue that `gh` did not write is exit 2. Built on PR #4379.
- (#4182, Added; patch: a dev tool, nothing the operator sees; first slice): `tools/dev/flaky.py` reads the junit files of one gate run and gives each test PASS, FAIL or FLAKY (failed in one record, passed in another -- a rerun of a shard or of the queue). FLAKY is never counted as a pass and the first failure is printed with its file, message and duration. Not yet wired to the Actions rerun or to the declared list in `tests.yml`; that is the next slice.
- (#3672, Changed; patch: internal -- no new screen; L2, Refs): the two memory limits of the local clone's source shrink (`LC_SNAP_RESERVE_MB`, `LC_SNAP_FIT_MB` in `lcsnap.sh`) are the brain's now: the hello answer of a cloner and a build machine carries `lc_snap` (`{"fit_mb": 1024, "reserve_mb": 1024}`, rule `K-SNAP`, one `brain_decisions` row per machine and change) and the agent applies it (`lc_snap_refresh`: a whole number 1..65536, anything else is the value it loaded). The values did not change, and neither did the refusal screen (it needs its own mockup). The idle write check's own four numbers are #4333's.
> Unreleased / Added (#2558, mechanism; mockup 20 of 01/12): after a capture starts, the image's NTFS partitions are checked read-only (`ntfsls` on the raw partition, nothing mounted) for known security / monitoring agents (`agent/lib/capture/secagents.sh`: CrowdStrike, SentinelOne, Defender for Endpoint, Carbon Black, Sophos, Symantec, Trellix/McAfee, ESET, Cortex XDR, Tanium, Qualys, Rapid7, Splunk UF, Datadog, Zabbix). A found agent adds an orange, non-blocking note to the capture's error field (the console and the GUI already show it, like the BitLocker note) saying which agent, where, and what to do (sysprep, or remove the registration); a partition that could not be read is its own note, never "clean". THE LIST IS AN INITIAL ONE from public install paths and will be replaced from the college's build machine (services and registry keys need the SYSTEM hive and wait for that list); the table view of mockup 20 in the console is not built yet.
- **B58 reads who slowed the sender (`wire_ms` / `disk_ms`)** (Fixed, Refs #4423, #3653; patch: internal, shadow only -- no new screen): the wave summary's `passes` now keeps the sender's cumulative sleeps (they were only in the window rows), and `sendlimit.diagnose` writes into the reason and the `sender_pace` evidence whether the stream was held by `--kbps` or by `--write-kbps` (one at least `SENDER_PACE_DOMINANCE` = 2.0 times the other, a catalog estimate). A missing or broken value is `unmeasured`, never 0, and the old words stay. No behaviour change outside the brain.
> Unreleased / Changed (#3555): when a chunk wave closes, every drive whose sample did not keep up (`KEEP_UP`) is judged by its `util_first_max`: at or above `UTIL_FIRST_BUSY` (90%, a catalog estimate) the drive was the limit, below it the sender or the network was, no reading = unmeasured. The verdict is recorded in shadow (`brain_decisions`, point `#3555`); what the drive memory learns is unchanged.
- **Parallel transfers to secondary servers, with a queue** (#1233, Added; Nadav 01/12, approved mockup 11 -- part one of the Issue): the new setting `intersite_parallel_transfers` (0-10, 0 = no queue, the default, so nothing changes until it is set) caps how many secondary servers receive an image at once. A push over the cap stays `queued` and starts when a slot frees, in the order they were opened; a secondary that already receives takes no second slot; pulls are not counted. The branches page shows the row "העברות במקביל" next to the WAN rate cap (both are shown on the empty page too, as in the mockup). Not in this change: "ניתוב לפי מיקום" (needs a location per server and a source-choosing rule that do not exist yet).
> Unreleased / Added (#2804): the catalog id `photorec` now has a station module (`tools_carve.sh`): the whole disk, photorec's own file types, saved to the destination of the other carvers; the verdict is read from photorec's log, because the real 7.2 exits 0 on a syntax error. `testdisk` stays without a module (a wizard: which partitions to write is the operator's choice).
> Unreleased / Changed (#3674, Refs): the local clone's bad-sector question (L3: "מחיצה N במקור לא נקראת במלואה") is also asked in the unified channel, with a table of what was not read. One answer closes both places: the console's answer reaches the agent in its hello and the screen's dialog returns it as if it was pressed; an answer at the machine's screen is posted so the console sees it answered. The default is still "continue copying what reads" after a minute (Nadav 22/10); "stop" is the only destructive option and is never chosen by itself, and an expired question is recorded as expired, not as an answer
- **Routing by location: which server a secondary should get an image from** (#1233, Added; Nadav 01/12, approved mockup 11 -- part two, on top of the parallel-transfers part): a location text per secondary and for the primary, an optional preferred source per secondary, and one rule -- the preferred source, then any enabled secondary with the same location, then the primary -- using a stop only when it answered that it has the image ("could not ask" is skipped and reported, never taken as a yes). **Off by default** (`intersite_location_routing`), so nothing changes until it is turned on. The branches page gets the row "ניתוב לפי מיקום" and the table "מיקום כל שרת" (each row has a small "שינוי" button, which the mockup does not draw -- there has to be a place to edit). `GET /storage-nodes/{id}/source?image=` shows where the rule would take an image from. **Not in this change:** the secondary-to-secondary pull path itself (needs the primary to give a secondary the token and key pin of another one); transfers still leave the primary.
- **Parallel transfers to secondary servers, with a queue** (#1233, Added; Nadav 01/12, approved mockup 11 -- part one of the Issue): the new setting `intersite_parallel_transfers` (0-10, 0 = no queue, the default, so nothing changes until it is set) caps how many secondary servers receive an image at once. A push over the cap stays `queued` and starts when a slot frees, in the order they were opened; a secondary that already receives takes no second slot; pulls are not counted. The branches page shows the row "העברות במקביל" next to the WAN rate cap (both are shown on the empty page too, as in the mockup). Not in this change: "ניתוב לפי מיקום" (needs a location per server and a source-choosing rule that do not exist yet).
- (#404, Added; patch: internal -- no new screen; slice 3 of network boot from an ISO): `tools/ipxe-build.sh` builds the two loaders the ISO entry boots, `ipxe.efi` (UEFI) and `ipxe.lkrn` (BIOS, the cloners), from iPXE v2.0.0 (GPL-2.0, upstream, pinned to commit `12798ec2`; any other commit refuses to build), with the script of `boot.iso_serve.embed_script()` embedded, and writes `ipxe.sha256` and `ipxe.build-info` beside them. It fails by name on a missing tool, a failed fetch or make, a `make` that returns 0 without the file, or a binary that does not carry the boot address, and the previous files stay whole. `boot-payload-build.sh --ipxe-boot-base http://ADDR:PORT` runs it before anything in the payload is replaced. No binary enters the repo; no call site passes the flag yet (the address is the server's own).
- **New `docs/architecture/poseidon.md`: a short explanation of the brain (Poseidon) for readers from outside, and the name in the README component table** (#4191, Documentation; patch: a document and a manifest line, no behaviour change). What the brain decides today, from which evidence, the three layers (`observe`, `decide`, `veto`), shadow versus enforce and how to switch, how the veto holds a destructive action while a cloner shows life, and two examples taken from `tests/test_brain_fixture_1311_3064.py`. `docs/README.md` links it; the console keeps the plain word "המוח".
> Unreleased / Fixed (#3129, B-FIL-02): the machine verdict (`_machine_state`) no longer calls a drawer whose state file is missing or empty written. It counts as failed, so the machine says `partial` or `failed`, not `done`. Readable states are judged as before.
- **K-PLANES gets RTT and TCP retransmits, read passively, in shadow** (Added, Refs #4440, #3653; patch: internal, no screen, no new hello or progress field, the send command is unchanged): `server/brain/netpassive.py` reads, once per wave and only when the `PLANE_*` rows are about to be written, the median RTT of the server's open HTTP connections (`ss -ti`, bounded by a 1 s timeout) and the difference of the kernel's TCP `RetransSegs` since the previous reading (`/proc/net/snmp`). No packet is sent and nothing waits. A counter with nothing to subtract from, a reset counter, a missing file or `ss`, and no open connection are `unmeasured`, never 0. The plane still lacks the loss (not collected on this path), so it stays `NOT_MEASURED` and its evidence now carries `rtt_ms` and `retransmits`. chunkcast is UDP with no retransmission request, so the field is the HTTP's only.
> Unreleased / Fixed (#4452): the hello of a direct-distribution wave no longer names the server's address as `session.chunk.source`. The sender of a direct wave is the build machine, so a receiver that took packets only from the server dropped every one (`stray`) and the wave failed after 300 s. A library wave still names the server (#1079/#2485).

> Unreleased / Added (#3898, S3): a multicast wave now owns a slot in `broadcast_slots` (`server/rounds/wave_slots.py`) from the moment it opens, in the same transaction as its INSERT, and the rows of waves that are over are dropped. Nothing reads the slot yet and `one_active_broadcast` still allows one active wave, so a wave's slot is 0; the later slice that lifts the index starts from a table that was always written.
- (#3655, Added; patch: internal -- no new screen; Refs): the brain calibrates the size of the step up of `--write-kbps` (`WRITE_STEP_PERCENT`) from its own `WAVE_WRITE_RATE` rows -- in shadow. A `CUT` right after a `RAISE` of the same drives is an overshoot (halve the step, not under 5%); steps that were all taken add 5% (not over 20%); under three answered steps it is `UNDECIDED`. At the end of a wave one K8 row `WRITE_CALIBRATE` (shadow) says what the step would be; `chunk_rate.config` and every wave's rate are the opening constants. The four numbers are catalog rows with `source=estimate`. Not done: moving `config` (after three shadow rounds and the #3563 gate) and removing `WC_FLOOR` from `writecheck.sh` (shares files with #3646, #3650 and PR #3829).
- **A build machine without an active hello is blocked in the deploy firewall: #2220, slice 2 (not wired)** (#2220, Added; patch: internal -- no new screen; Refs, not Closes): Nadav 01/12: when the build machine boots a local system (Windows, Linux) and not ImageSrv, the server blocks its deploy network. `deploy/nftables-rules.sh` declares `build_macs` and the timed `hello_macs`, and drops the multicast ports from a MAC that is in the first and not in the second, before the `known_macs` accept (default and per-NIC modes). DHCP, TFTP, /boot and the agent stay open: they are the way back, and the next hello releases the block. `server/net/build_fw.py` writes `build-macs.nft` from the build-role groups and loads it; a failure comes back as a Hebrew reason, never as success. Not here: calling `build_fw.apply` on every machine-list change, the `hello_fw.touch` calls from hello and progress reports, and the check with Windows on a static IP. Tests: `tests/test_build_block_2220.py`; fixtures regenerated.
- **Voluntary sharing of computer models and disk speeds** (#2057, Added; Nadav 01/12, in v1): `settings.share_models`, **off by default**. The report is models and rates only -- disk model, median MB/s and sample count, and the list of computer models -- with no MAC, computer name, IP or disk serial; a model that looks like one of those is left out and counted. **The server sends nothing** (decision 23/10): `GET /api/console/model-sharing` shows what would be sent and, when on, a prefilled "new Discussion" link in the public repository, and `/export` gives the same text as a file for a server with no internet; the administrator sends it from his own GitHub account. The screen is not built: it has no approved mockup yet.
- **The four numbers of the waiting screen's sustained write check are the brain's** (#3672, A15, Changed): the segment size (`WRITECHECK_LONG_MIB`), the write's ceiling (`IDLE_WC_LONG_WAIT_S`), `curl --max-time` of the copy (`IDLE_WC_LONG_NET_S`) and the time budget (`IDLE_WC_LONG_BUDGET_S`) of `idlelong.sh` ride in the `idle_ceilings` object of the cloner's hello answer (`long_mib`, `long_wait_s`, `long_net_s`, `long_budget_s`; `idleceil.py`, K-IDLE, four new catalog thresholds) and the agent applies them with `idle_long_refresh`. Same values (256 / 120 / 180 / 30), so no change in behavior; no decision = the values of today. Refs #3672 (L2, `lcsnap.sh`, stays: its refusal text is on the local-clone screen and needs a mockup).
> Unreleased / Fixed (#3871): the dev-server command in `CLAUDE.md` points at the agent port 7712, not the retired 8080, and a test keeps retired ports out of that file.
- **Machine card: "מצב רשת" section** (Added, #2234; minor: a section the operator sees): seven checks in the order the link can break (link, cable and switch, address, gateway, DNS, TCP to the server, UDP) and one line saying where it broke, for cloners and the build machine, from what the hello already carries (`probe.nic`, `probe.netprobe.{cable,lldp,report}`). UDP is always "לא נבדק", and a layer that was not read is never shown as fine. Built from the approved 01/12 mockup 02; the "בדוק עכשיו" button and the gateway latency of the mockup are not built (the agent has no on-demand check and does not measure latency).
- **"צעדים ראשונים" after install and "מה חדש" after an update, with a real switch behind every toggle** (#3039, Added; **minor**: a new window the operator sees; mockup 4 of the 01/12 package, approved by the owner): one window from the console's own modal. Six toggles, each the very same setting as in Settings and written through that setting's existing route (so the journal names the user): auto-learning, monitor (its existing confirm window), end-of-clone beep, daily backup, mail alerts and SMART. Two settings were missing and are written now: `smart_check_enabled` (off = the server stops comparing SMART history between rounds; hello returns `smart_learned`/`smart_rose` empty and `ui.smart_check:false`; the agent's gate and a red or F1 disk are untouched) and `email_alerts_enabled` (off = no new event enters the mail queue); the mail toggle in the window is disabled with a reason until there is a sending account. "דלג" changes nothing. Shown once per admin and version, reopened from the help menu; "מה חדש" comes from `server/whatsnew/vX.Y.Z.json`. New: `server/console/welcome.py`, `server/static/welcome.js`, `GET /welcome`, `POST /welcome/seen` (`interfaces.md`). Tests: `tests/test_welcome_3039.py`, `tests/welcome_3039.test.cjs`. **Remains:** the release chain does not write the per-version file yet, and the agent does not read `ui.smart_check` (the server side stops the comparison).
- **The stick page knows which ImageSrv is on the stick** (#2219 part 1, Added; no screen yet). `GET /api/console/usb-stick` gets `software`: the stick's version read from `imagesrv-usb.json` on its boot partition, mounted read-only only (`device.open_stick(which="boot")` refuses a write), judged against the server's -- `same`, `older`, `newer`, `other_build`, or `unread` with the reason (not read is never "the same version"). A stick of another version is named with both versions (#2862). `updatable` is true only for `"format": 2`; every stick built so far is format 1 and is told to be written again, because FAT has no atomic replace of the kernel the stick boots from. **Nothing is written yet:** the update itself, the format-2 build and the screen are not in this change (design: handoffs/design-2219.md).
- **The stick has two software slots, and the server can update it without a moment in which it does not boot** (#2219 part 2, Added; no screen yet, not tried on a real stick). `tools/build_usb_clone.sh` now builds **format 2**: the kernel and initramfs sit in `/imagesrv/a`, an empty `/imagesrv/b` waits beside it, and which slot boots is said by a pointer file of exactly one sector per loader -- `slot.cfg` (`grub.cfg` does `source` on it) and `slot.sys` (`syslinux.cfg` does `INCLUDE` on it inside its one `LABEL`). The kernel line is unchanged (principle 2). `imagesrv-usb.json` says `"format": 2` and the sector of each pointer; `--publish` also leaves the stick's software in `<data_dir>/usb/slot/`. `POST /api/console/usb-stick/update` (admin, the digest of the plan `GET` showed, `confirm`) writes the slot the stick does not boot from, reads it back (sha256), and only then rewrites each pointer's sector in place and reads it back; a stick pulled at any point boots the old version whole or the new one whole (`failed` / `split` / `unverified` say which). The data partition -- settings, the drawer mapping, reports, `server-sync/` -- and the install partition are never opened. Refused by name: a format-1 stick (written again, #2862), a stick newer than the server, a server whose published stick software is not its own version, no room. The partition grows to hold two slots (156 MiB against 145 for v0.93.0's software, measured 13/11).
- **One stick clones and installs a server** (#2062, Added; Nadav 23/10 and 12/11). The clone stick's settings get a ninth item, "התקן שרת ImageSrv על המחשב הזה". `tools/build_usb_clone.sh --server-iso <iso>` writes the server's install ISO, byte for byte, as a third partition of the stick (label `IMAGESRV_INSTALL`, iso9660, MBR type 83; partitions 1 and 2 do not move and the boot does not read it) and builds the stick's one initramfs with `--installer`, so the install needs no internet and no second stick. The button does not reboot and erases nothing: behind a red confirmation with the focus on "ביטול" (no typed word, #1270) the agent closes the clone screen and execs the live installer of #1190 with that partition read-only on `/cdrom`; the disk is chosen on the installer's own screen and erased only after its red "החל התקנה". The medium is the stick the machine started from, never a disk that carries the label (#2431), so the stick is the disk the engine refuses; the dialog opens only on positive evidence (one partition, iso9660, the mount read back from `/proc/mounts`, `imagesrv-iso.json` with a version, the installer in the image) and shows the version it read. The build refuses an ISO that is not ours, a lab ISO, another release's ISO and an initramfs without the installer, and reads partition 3 back from the image against the ISO's sha256. `imagesrv-usb.json` gets `install`. Nine settings items are drawn in the height of eight (`DCUI_MAX_ITEMS` 9). `tools/usb/stick-install-test.py` installs a server from the stick in QEMU to `state=done` -- the stick's own kernel and initramfs, the button pressed through the monitor -- and compares the stick's partitions 1 and 3 afterwards (first run 12/11, TCG: 20 minutes, PASS). **Not verified on metal** -- see the PR.
- **release/v0.93.0: one static `?v=` for every include** (Changed). #2947 moved the includes to `13.07`, while #2789, #2823 and #2878 changed static files on `13.05`, and #2823 added `console-core.js` on `13.05`; the release branch sets one new value, `13.08`, in `index.html`, `monitor.html` and the tests that lock it (`test_console_static.py`, `test_usb_stick_static_1920.py`). `monitor.js` keeps its own `3.42`.
- (#404, Added; minor: a button, a window and a status line the operator sees -- mockup 21 of package B, approved 01/12; slice 3 of network boot from an ISO): the ISO tab. Every bootable ISO row gets the chip "מוכן לאתחול ברשת" and the button "אתחל מחשב מה-ISO…" (a data ISO says why it cannot, and an ISO that could not be checked is not offered). The window lists connected machines only (a cloner says it returns to the waiting screen if the boot fails, any other machine that it comes up from its disk), explains that it is one-time, expires after 15 minutes, and that the installer inside the ISO decides about the disk; the confirm is blue, not red, because ImageSrv itself deletes nothing, and nothing is typed. Above the table: a status line per request -- waiting with a countdown of the 15 minutes (the clock is the server's: `GET /api/console/iso-boot` now also returns `now`) and "בטל בקשה", or failed/expired in red with the server's reason, what the machine did, and "נסה שוב"; a failure older than six hours is not shown (the listing carries `at`). A list that could not be read shows no line, not "no requests".
- **Memory test (memtest86+) on the next boot, once: #2232, slice 1 (boot path and one-shot request; no button yet)** (#2232, Added; patch: internal -- the machine-card button of the 01/12 mockup is not here; Refs, not Closes): Nadav 01/12: bring memtest back, and the server detects UEFI or BIOS. A known machine with an armed request gets one hidden automatic menu entry; GRUB itself picks `chainloader ...memtest.efi` on UEFI or `linux16 ...memtest.bin` on BIOS, three tries, then the local disk (a cloner stops). The kernel line stays clean and the file ASCII. `server/agent/memtest.py` keeps the request in `settings`, removes it before it gives the flag and gives the flag only if the removal read back (a flag with the row still there would be a memtest on every boot), expires it after an hour, lets a task or a round go first, and requires `memtest.efi`, `memtest.bin` and a matching `memtest.sha256` in the boot directory. Not here: the console button and cancel, the packaging of the binary (GPL-2.0, from Debian `memtest86+`, with its sha256 in the build) and the last-result row. Tests: `tests/test_memtest_2232.py`.
- **An orange SSD says how worn it is, and what that allows** (#2948, Changed; patch: one sentence replaces another, no new screen or button; Refs, the metal check stays): "שחיקה 93% — עומד להיכשל. כמקור: חלון הודעה. כיעד: מותר." replaces "הדיסק שחוק — 90% או יותר" in the disks tab of the machine in the console (under the SMART pill), in the cloner's SMART warning window of the local clone, and in the agent's words (`smart_reason_he ssd_worn <figure>`, the orange note of a written disk). The figure is the agent's `smart_wear_pct`; it reaches the GUI as `lc_disk` field 20 (`$LC/inv/<dev>.wear`). Not measured = the old words, never "0%". The threshold stays 90% (Nadav 15/11); mock-up bundle B item 6, approved 01/12. `tests/test_wear_sentence_2948.py`, `tests/wear_sentence_2948.test.cjs`.
- **`smart.sh` split: the reason sentences moved to `smartwords.sh`, no change of behaviour** (#2948, Changed; patch: internal refactor): `smart_reason_he` and `smart_why_he` (`agent/lib/smart/smartwords.sh`, loaded right after `smart.sh` in `imagesrv-agent` and `guibridge.sh`); `smart.sh` goes from 300 to 256 lines so the wear figure can be carried next. The sentences are byte for byte the same.
- (#404, Added; patch: internal -- no new screen; slice 2 of network boot from an ISO): the server side. `POST /api/console/iso-boot` (admin) makes a one-time request with a 15-minute expiry for one registered machine; the next `/boot/menu` of that machine carries `iso_boot` and arms the request, and only then `/boot/ipxe?mac=` (iPXE script) and `/boot/iso/<id>.iso?mac=` (with `Range`) serve that MAC, for one hour. Cloners (Legacy BIOS, owner decision 01/12) get `ipxe.lkrn` through `linux16`, and every failure ends in the agent screen they have today; other machines get `ipxe.efi` and end on the local disk. A missing loader, a data ISO, an expired request or a missing file leaves the answer as it was today, the request `failed` with its reason in `GET /api/console/iso-boot`, and an `iso_boot_refused` journal line. memdisk was not chosen: it loads the whole ISO to memory and a Windows ISO does not fit. The selection screen waits for its mockup.
- **The publish guard also reads the issues a PR closes** (#4234, Fixed; patch: a release tool): `tools/git/security-label.sh` checked only the labels of the PR itself, so a PR without `security` that closes an issue with `security` passed as "is clear" (the 27/11 gate: #4216 closed #4210). It now reads `closingIssuesReferences` and refuses on the same label; an unreadable list is a refusal, and `--advisory` still releases. Only closing references are checked, not `Refs #N` in the text (Nadav decides, stays open in #4234).
- **`server/app.py` split, slice 2: the console routes moved to `server/app_console.py`** (#3003, Changed, Refs #3003 #2594; patch: internal -- structure only, no change of behaviour; on top of #4273): `_add_console_routes` (149 lines) and the imports only it used left `app.py` (1,140 to 954 lines); the function is still importable from `server.app`, which calls it from `create_console_app` and `create_app`. Every code line is in the old file or the new one (checked as a multiset; only the import lines differ). One test changed because a name moved: `test_storage_params_2468` patched `create_storage_locations_router` on `server.app`, and it is looked up in `server.app_console` now. Still in `app.py`: `create_runtime`, the four `create_*_app`, the boot recorders and the agent routes (tests patch them through `server.app`).
- **`server/app.py` is split into modules, with no change in behaviour** (#3003, #2594 step 4, Changed): `ServerRuntime` moved to `server/runtime.py`, the background clocks to `server/app_clocks.py`, the network and GRUB-lock helpers to `server/app_net.py`, and the console no-cache middleware, the version and the kiosk wake to `server/app_http.py`. The code was moved line for line; `server.app` still exports every name it had, and `create_runtime` and the four `create_*_app` stay in it. 1,614 -> 1,140 lines. Nadav, 30/11: split now, without waiting for the English cluster.
> Unreleased / Changed (#2401): every workflow now runs on `ubuntu-24.04`; the twelve that still said `ubuntu-latest` (codeql, gitleaks, semgrep, shellcheck and the eight agent workflows) are pinned, so a change of GitHub's image cannot move them. Nadav's decision of 01/12: CI stays on 24.04 and the 26.04 failures are their own Issue. `tests/test_ci_pin_2401.py` fails on any `runs-on` that floats with `-latest`.
- **A SAS/SCSI disk gets a connection, like SATA and NVMe -- first slice of "NVMe and SAS/SCSI are a drawer"** (Refs #3561, Added; patch: internal -- no new screen, nothing chooses such a drawer yet; Nadav 01/12): a disk behind a SAS/SCSI controller has no ATA `port`, so it had no connection key and no drawer number. The agent now reports `disks[].scsi` (`<PCI of the HBA>:<channel>:<target>`, `null` for ATA/NVMe/USB), the drawer mapping accepts `scsi:<that>` (`server/disks/drawer_slots.py`, ordered after NVMe), `drawer_list` carries `scsi`, and the agent's mapping file, `disk_key` and the room GUI's connection text know the kind ("SAS ..."). NOT done: choosing such a drawer, or an NVMe one, as a round's target -- the selection is still by `port` -- and the console's mapping window.
- (#2442, Added; patch: internal -- no new screen; slice 2 of the signed UKI): the three pieces that were left after the build tool. (1) `tools/uki_keygen.py` makes one key and certificate per server, mode 0600, outside the repository (a directory inside it is refused, an existing key is never replaced, `*.key` and `uki-keys/` are ignored). (2) `/boot` offers a UKI (`uki.efi`, `uki-recovery.efi`) only when its record from `tools/uki_build.py` matches the image, the kernel and the initrd on the server now, and its baked-in cmdline is exactly the one GRUB would give for that request (`boot/uki.py`); a stale or foreign one is logged with the reason and not offered. (3) On UEFI the agent entry tries the UKI first (three attempts, then `boot`); a UKI that does not load or does not start prints a line, reports `GET /boot/uki-fail` (one `uki_boot_failed` journal line per machine per ten minutes, identity-checked) and continues with the kernel and initrd of today. BIOS machines (cloners) and the graphic-screen initrd are untouched. A machine trusts the image only if its shim holds the certificate: that, and a shim that still refuses an unsigned image, are for the metal.
- **The receiver says how many packets never arrived at all** (#4440, Added; patch: one more key on a line that was already there). `chunkcast recv`'s `loss_shape` now carries `unseen_chunks` and `unseen_packets`: the chunks some live target still lacked and the pass never counted (`lost` saw only chunks a packet of which arrived), by the index's `zlen`; `lost + unseen_packets` is every data packet the pass lost. Meaningful for a pass that sends every chunk (round 1). The server already stores the whole `loss_shape`; the brain reading it is the next slice. Refs #4440 (the RTT/retransmits collection of the same Issue is not part of this).
- **The TPM clear moves from "erasing" to "hardware" in the console toolbox too** (Refs #3995, Changed; patch: a group name in the toolbox catalog, no new screen -- the same move as the agent's in #4292, Nadav 01/12): `server/tools_catalog.json` listed `tpm-clear` under "מחיקה לפני מסירה/מכירה"; it now sits in a fourth group, "חומרה", that holds only what was moved into it (`MOVED_ONLY` in `tools/tools-catalog-from-docs.py`; nothing else of TOOLS-CHOICE's 35 hardware rows enters). The risk stays `destroy`, so the red confirmation is unchanged, and the GUI's sample catalogue (`tools_sample.c`) puts it in `hw` like the real tool list.
- **"השאר דלוקים…" on the room page** (#3123, Added; minor: a new button and window in the room card; Refs -- the agent's GUI name is #4536): next to "כבה את כל המשכפלים…" (renamed from "כיבוי כל המשכפלים…", as in the approved mockup) a second button with the same red-text-and-border look, because it also turns computers off. It opens a red window ("אילו משכפלים להשאיר דלוקים?") with one switch per cloner by its display name (משכפל-N), nothing pre-chosen; the red "כבה את השאר" sends the chosen MACs to the existing `POST /room/keep-on`. An empty choice is refused in the window (it is not "power everything off"), a cloner in the middle of a round is not powered off (the server's rule, written in the window), no typed word. Mockup bundle B, item 5, 01/12.

- **A room wave that waits for cloners says who is missing, and starts by time when the brain keeps it** (#3569, Added; minor: the waiting state and the "התחל עכשיו" button are what the operator sees; Refs -- the GUI already has the button): the header pill reads "ממתין למשכפלים · 1 מתוך 3 מחוברים", the note names the cloners that have not connected and says "הגל יתחיל לבד כשכולם מחוברים, או בעוד 4:12 דקות (כך קבע המוח)", the tile of a cloner the wave waits for says "מחכה לחיבור" instead of "לא מחובר", and the one start action is "התחל עכשיו" (no count; the note's "התחל בכל זאת" has the same name now; "עצירת הסבב…" is "עצור סבב…"). Server: Nadav 01/12 -- a round starts by a minimum of cloners **or by time**: with `brain_veto_mode=enforce` and `brain_scheduled_cast=true` an open wave goes out with the cloners that are ready after `WAIT_BUDGET_S` (300 s, an estimate, catalog `T-SCHEDULED-CAST-BUDGET`); the switch defaults off, so by default nothing starts by time and the screen shows no countdown (`round.wait`: `enforced`, `remaining_s` only when enforced). Mockup bundle B, item 3, 01/12.

- **The brain's SERVER_PRESSURE and NIC_DROPS thresholds follow the waves LabRoot recorded** (#3558, Changed; patch: shadow decision, no screen; Nadav 16/11 "the brain must be calibrated"): `DISK_PSI_FULL` 0.05 -> 0.60 (it made 250 of 250 B58 verdicts SERVER_PRESSURE; the cloners' median MB/s is 231 below 0.5 and 132 from 0.6, -43%, permutation p=0.0005, 269 waves 15/11-01/12), `DISK_UTIL` 0.90 kept (-54% above it), and `NIC_DROPS_MIN` = 300 frames ("above 0" made 172 of 287 machines NIC_DROPS at a median 0.01 per mille; 83% of machines above 300 abandoned chunks, 28% below). All three are in the catalog with `source=estimate`: one distribution, one cloner model and images up to about 18GB, correlation and not cause. CPU and PSI limits untouched (no wave came near them). Shadow only. Pinned by `tests/test_brain_calibration_3558.py`.
- **The local clone says how it reads the source, by what the source is** (Refs #2032, Changed; patch: internal -- a log line and a file, no new screen; first slice, part B): `lc_stream_note` (`lctune.sh`) writes one line per copy -- `local clone stream: shared -- source sdc is mechanical (rotational=1): one read of it feeds every target, at the slowest one's pace (2 target(s))` -- and `$LC/run/stream` (`shared|<why>`), from `$LC/inv/<dev>.rot`. A `rotational` that was not read is its own sentence ("not read") and stays on the single read, never "not mechanical". Nothing about how the source is read changed. Test: `tests/test_lc_source_stream_2032.py`.
- **A test that the clone stick draws what the cloner draws, for mockups 07, 09 and 11** (Refs #2131, Added; patch: a test only, no runtime change; part 3): the stick runs the local clone's native screens with `lc_usb=1`, so the drawer frames and tint (07), the failure's words (09) and the check after the write, green filling blue (11), reach it through shared code. `tests/test_usb_screens_2131_part3.py` draws the real screen twice for the same state, with and without `lc_usb=1`, and requires the same words under the top bar and the same pixels of blue, green and red. It found no difference, so no production code changed.
- **The time left in the room is a range, "not measured" says when, and the brain's three lines stand under the room** (#3638, #3667, Added; minor: new on the screen the operator looks at; Refs, the metal check stays): "נותרו בערך 6 עד 11 דקות" replaces "נותרו ~8:46" (`round.eta_range_s` from the server: `ETA_RANGE_FAST` 0.78 / `ETA_RANGE_SLOW` 1.64, estimates from the one measured wave R2 18/11, catalog `T-ETA-RANGE-*`; the console draws it and does no arithmetic); at the start of the wave "זמן הסיום עוד לא נמדד, יחושב אחרי כדקה וחצי של שידור" (`round.eta_min_sample_s`). `/room.brain_notes[]` (`server/rounds/room_brain_notes.py`): a cloner that does not wake, a jump in packet loss (`netloss.latest_jumps`) and a wiring recommendation, in the colours of the existing notes; the brain suggests, a person decides. Not built: the cloner's own GUI still shows the exact figure (the range needs the `round=` state record). `tests/test_room_eta_range_3638.py`, `tests/eta_range_3638.test.cjs`.
- **A drawer that was fixed during the copy says so, in orange, first** (#2023, Fixed; patch: wording and order on an existing screen; Refs, the metal check stays): the end of a drawer whose inline read-back rewrote chunks (`repaired`) had no word in `end_problem` (`idle.sh`) and fell to "האימות אחרי הכתיבה לא נרשם" beside its true sentence; now it keeps its own line ("N חתיכות נכתבו מחדש ותוקנו — מומלץ לבדוק את הדיסק"), and without a line it is still orange, never clean. On the local clone's result card the orange reasons (the fixed chunks, "not checked") come right after the note, before the green checks, and the drawer's number takes the card's tone; the card arrays hold the 7 lines the card can have (they held 6). Failed = red and not checked = orange were already so (#2024). New demo card `lcdone-readback` (mock-up B item 19, approved 01/12). `tests/test_readback_states_2023.py`.
- (#4365, Fixed; patch: a comment only, no runtime change): the last "older server" in `agent/` -- the comment next to `writecheck_hdd_policy` in `writecheck.sh` -- now says "empty = the answer does not say", which is what it is (a hello answer without `hdd_support`, not a version). The entry for the file is gone from `ALLOWED` in `tests/test_no_older_server_compat_4342.py`, so the phrase can only stay in `usbsync.sh`, a real version comparison.
- **A warning that `mount` prints to stdout no longer ends up inside the `used_bytes` number** (#2794, Fixed; patch: internal -- no new screen): `_probe_mount` (`agent/lib/capture/manifest.sh`) redirected only stderr, and `_used_bytes` runs inside `$(...)`, so the util-linux btrfs `nologreplay` warning joined the captured value. stdout and stderr both go to the agent log now, where the cause stays readable. busybox `mount` (the initramfs) does not print it, so production did not see it; `tests/test_probe_mount_stdout_2794.py`.
- (#2061, Fixed, finding C1; patch: no visible change for a mouse): the row actions in the console tables ("רשום", "הסר", "פרטים") were hidden with `visibility:hidden`, which takes a button out of the tab order, so the keyboard could never reach them and `:focus-within` never fired. They are now hidden with `opacity:0` + `pointer-events:none` and shown on hover, focus-within, selection and in the touch layout as before. The cell still reserves its space, so nothing moves.
- **`round.sh` dials LabRoot at its current address** (#4363, Fixed; patch: lab tool, no new screen): `tools/lab/round.sh` defaulted to `192.168.68.61`, but LabRoot moved to `.54` on 26/11, so a default round could not reach it. The default is `.54`, and the pinned host key stays under its old name (`HostKeyAlias=192.168.68.61`, `LAB_HOST_KEY_ALIAS` overrides it; another `LABROOT_IP` uses its own address), on both the direct call and the cloner ProxyCommand.
- (#4358, Fixed; patch: internal -- no new screen): `installer/` is packed into the initrd by `build_initramfs.sh --installer` but was not in `INPUT_DIRS` of `deploy/boot-payload.py`, so a change to the installer did not change `input_hash`. It is now an input, and a test compares every sibling directory the builder reads with `INPUT_DIRS`.

- **The two ETA constants of the room are in the brain catalog** (Refs #3667, Changed; patch: internal, no new screen; first slice): `RATE_STALE_S` (30 s, estimate) and `ETA_MIN_SAMPLE_S` (90 s, measured 18/11 in #3638) get a `catalog.toml` item each and leave the `FROZEN` list of `test_brain_const_gate_3818.py` (56 to 54). No value and no behaviour changes. Left in #3667: moving the G3 ETA calculation out of `native-gui/` and the S38/S40 rules, which change what the operator sees.
- (#3977, Fixed; patch: internal -- no new screen): the brain no longer remembers as "the rate the cloner fell at" a fall in a wave where the machine's own report says its link fell (`carrier_changes` rose, `LINK_DROPPED`). On metal 21/11 two falls that were both a pulled cable made a wall that cost +28% time. A fall with no such report stays as it was; link reports that cannot be read leave the falls unread.
- (#1912 row #1359, Fixed; patch: CI only): the `report` job of `nightly.yml` had no `timeout-minutes` (default six hours); it now has 10. New guards: every job of `tests.yml` and `nightly.yml` declares its own timeout, and the `tests.yml` shard timeout is not lowered under 90 (#4242: 60 ran out three times).

- **A cloner drawer whose disk is mounted, swap or held (md/dm/LVM) is never written** (#2233, Fixed; patch: internal -- a failure reason on a drawer that already exists; Refs): the toolbox wipe tools already refused such a disk, the write path of a round did not. `drawer_busy_gate` (`agent/lib/restore/drawergate.sh`) is now the first step of `drawer_gates`, uses the same reading (`_tools_disk_in_use`), and fails the drawer by name; a source that could not be read is "not checked", not "free". Still open on #2233: the disk card display (needs a mockup) and the local-clone and USB-clone gates. `tests/test_drawer_in_use_gate_2233.py`.
- **A console partition table that could not be built is said in the agent log** (#3122, B-DSK-34, Fixed; patch: internal -- a log line; Refs): `capture.sh` swallowed a failing `cd_init` with `2>/dev/null || :` (twice per capture). `cd_init_said` (`agent/lib/capture/capturedetail.sh`) keeps the capture going and writes `cd_init failed (rc=N)` with the error. `capture.sh` stays at 300 lines. `tests/test_cd_init_said_3122.py`.
- **The local clone and the USB clone stick never write a target that is mounted, swap or held** (#2233, Fixed; patch: internal -- a failure reason on a drawer that already exists; Refs): `lc_run` (`agent/lib/localclone/localclone.sh`) now asks `_tools_disk_in_use` (the toolbox gate) for each target, fails an in-use one by name, and treats an unreadable source of that reading as "not checked", not "free". `tests/test_lc_in_use_gate_2233.py`.
- **The wear figure travels: the agent's hello entry, then the server's room drawers** (#2948, Added, second slice; patch: internal -- nothing the operator sees yet; Refs): `build_disk_entry` adds `smart_wear_pct` to a disk's hello entry only when the orange reason is `ssd_worn` and the figure was measured, and `drawer_list` passes it on as `room_drawers[].smart_wear_pct` (a whole number 0-100, else `null`). Absent means not measured or an old agent, never 0. The 90% threshold is unchanged and the sentence the operator reads is not part of this slice (a new text, so a mockup first). The field is in `docs/architecture/interfaces.md`.
- **The agent computes how worn an SSD is, from the same finding that says "past 90%"** (#2948, Added, first slice; patch: internal -- nothing the operator sees yet; Refs): `smart_wear_pct` (`agent/lib/smart/smartjudge.sh`) turns the `ssd_worn` finding and its knowledge-table row into a 0-100 figure (used life as is, remaining life as 100 minus it); a row that is no percentage prints nothing, not 0. The threshold stays 90% (Nadav 15/11). Still to do: carry it to the server and write the sentence in `smart.sh`, `console.js` and `screens_rounds.c` with a parity test. `tests/test_smart_wear_pct_2948.py`.
- **Review of `server/rounds/directchunk.py`: three findings fixed** (#4318, second slice; Fixed; patch: server hardening, no new screen): (1) an upload whose `spool()` failed kept its slot for good (`begin_upload` before the `try`), so after `max_uploads` such failures every upload was 429 until a restart: now 507 `no_spool` and the slot is given back; (2) a `Range` header with more than 4300 digits made `int()` raise and the frame route answered 500: the pattern takes at most 18 ASCII digits and the answer is 404 `no_file`; (3) an index could be uploaded under any partition number, each keeping a placeholder and up to 64MiB of index: only 1..128 are taken (400 `bad_part`, before the body is read). `server/library/capture_detail.py` was read too and has no finding. Built on PR #4401.
- (#4318, Fixed; patch: internal -- no new screen; first slice of the audit of `server/rounds/direct*`): the live manifest of a direct send (`PUT /api/v1/direct/<task>/manifest`) now refuses a partition `file` that is not a partition file name (`p<N>.<fs>.pcl.zst`), as the library path always did. Before, `../x`, `a/b`, `p1|x` or a newline went through to the receivers, which build the file URL from the name and split their manifest line on `|`.

- (#3898, Added; patch: internal -- no new screen; S3 in shadow): schema version 29 adds the table `broadcast_slots` (a slot for each live broadcast, so several waves can live together later). Nothing reads or writes it yet, and `one_active_broadcast` still enforces one active multicast session.

- (#4183, Added; patch: a dev tool, nothing the operator sees; first slice): `tools/dev/testselect.py` takes the changed files and a map {file: [tests]} and answers `SELECT` (the tests) or `FULL` (with the reason). It falls back to FULL on `conftest`/test helpers, `agent/`, C/sh/config/workflow files, a file the map does not know, and an empty list. The map itself (coverage contexts or testmon on tr1) and the shadow-mode logging in the queue are the next slices; the public gate stays full.
- **The lab tools dial LabRoot at its current address** (#4313, Fixed; patch): `tools/lab/lab-ssh-lib.sh` still defaulted to `192.168.68.61` and named the pinned host key after the address, so since the move to `.54` (26/11) a default `lab-deploy.sh` / `lab-verify.sh` / `brain-outcome-count.sh` run could not find its key. The default host is `.54` and the key keeps its old name (`HostKeyAlias=192.168.68.61`, `LAB_HOST_KEY_ALIAS` overrides it); another `--host` still uses its own address. The host-side `/root/lab-deploy-lab.sh` and its boot check on port 7711 are not in the repo and are not changed here.
- **The direct-wave test checks that the repair carried exactly what the machines lacked, not a number a slow host can change** (#4235, `tests/test_chunkcast_stdin_3161.py`; Fixed; patch: a test, no behaviour change): on the public gate (27/11, run 46058264613) the repair pass carried 4 chunks (`{1,2,3,4} == {1}`) where the test assumed that one dropped packet means one lost chunk. The test now reads each cloner's state file when its pass ends and asserts the repair was exactly the union of what they lacked (and that the dropped chunk is among them) and that `multicast_chunks` is that count. Not weakened to "at least": a repair that brings a chunk nobody lacked still fails.
- **The boot payload's input hash covers `server/tools_catalog.json`** (#4295, second slice; Fixed; patch: a build input, no new screen): `tools/tools-selection-all.py` (`--tools-all`, #3056) reads the catalog to decide which tool binaries the initrd packs, so a change to the catalog changed the initrd without changing `INPUT_FILES`' hash and a payload could be reused. The test now also compares what an `INPUT_FILES` helper reads from `server/` with the list, and a behavioural test shows a catalog change changes the hash. Built on PR #4359 (and so on #4290).
- **The boot payload's input hash covers `tools/initramfs-format.sh`, `tools/license_manifest.py` and `tools/nonfree-declared.txt`** (#4295, Fixed; patch): `tools/build_initramfs.sh` reads them, but they were not in `INPUT_FILES`, so a change to the license gate or the compression choice did not change `input_hash`. A test now compares the list with every `$SCRIPT_DIR/<file>` the builder names, so a new reader that is not registered fails there. `server/tools_catalog.json` and `tools/tools-selection-all.py` follow when PR #4290 (`--tools-all`) merges.
- (#3056, Fixed): the release and update initrds and the USB stick pack the toolbox: `build_initramfs.sh --tools-all` packs every catalog tool a station module runs, and `tools/boot-payload-build.sh` and `tools/build_usb_clone.sh` pass it; what the station offers is still the operator's choice, from the hello answer. Not yet checked on a real build (initrd size unmeasured).
- **the technician's disk-wipe tools say how long they ran** (Fixed, Refs #3125 B-DSK-49): the five wipe tools ended with an exit code and a text; their output now ends with `משך: N שניות` (`לא נמדד` when the clock cannot be read, never 0), and a refused one (rc 2/3, nothing started) gets none. The exit codes do not change.
- **a stuck `zstd` no longer hangs the chunk cut for ever** (Fixed, Refs #3124 A-DSK-29): `chunkformat._frame` ran the compressor with no ceiling (its mirror, the decoder, got one under A-DSK-28); a chunk that does not compress within `FRAME_TIMEOUT_S` (120 s) now fails the cut by name (`CutProblem`).
- **The DCUI's pre-install screens are deleted** (#3414, Removed, Refs #3414; patch: internal -- no screen an operator can reach; slice 2): nothing writes `state=wizard-running` any more (the wizard that wrote it went in slice 1), so `is_pre_install` was always false and the "installation" main screen, the temporary-static-address screen (`apply_preinstall_static`), the installer-card lookup (`/etc/imagesrv/installer-nic` read by the DCUI), `Snapshot.pre_install`/`installer_nic` and their samples and click-audit steps could not be reached. Also the three `failgui.sh` states nothing emits (`wizard-guard-failed`, `wizard-failed`, `installer-gui-failed`). Not in this slice: `imagesrv-installer-gui.service`, the install screen's rerun field, the remaining docs, the `installer-nic` file the installer still writes.
- **The words that still sent a person to the install wizard are gone** (#3414, Removed, Refs #3414; patch: a unit description, one notice line and a doc section -- no screen or button; slice 3): `tools/iso/imagesrv-firstboot.service` said "start installation wizard" in its `Description=` (now "apply the install answers"; the script does exactly that); the live installer's no-keyboard notice, repeated every minute, said "or install from the web wizard image" (an image that no longer exists; the notice now only says to attach a screen and keyboard); `docs/architecture/interfaces.md` loses its stub section 30 (the numbers of 31 and up stay). New cases in `tests/test_wizard_removed_3414.py` run the installer's hold for real and read the unit's `Description=`. Not in this slice: `imagesrv-installer-gui.service` (`setup-boot-server.sh`, `firstboot.sh`, two systemd units and three test files still name it), the install screen's rerun field, the `installer-nic` file, the cleanup of old wizard units on an upgrade.
- **The server sends with smooth pacing and a write lock by default** (#3552, Changed; patch: the same screens, a different default of the sender -- decided by the owner 01/12). `chunklog.sender_env` adds `CHUNKCAST_PACE=smooth` to every `chunkcast send --file` the server starts (the operator's value, `legacy` too, wins), and `--write-kbps` is locked at `DEFAULT_WRITE_LOCK_KBPS` = 1,836,000 unless `IMAGESRV_MEASURE_WRITE_KBPS` is set (`off` returns the write check and the K8 loop; a positive number is the lock). Metal 01/12 (cloner 1, `img_3fa17f`, n=1-2): smooth + lock 368/389 s, smooth 437 s, legacy 645/650 s. Refs #3552 (needs:metal, so it is not closed here).
- **A disk behind a USB bridge gets its SMART read with the bridge's own device-type hint, not "no SMART"** (#2560, Added; patch: internal -- the probe's disk row, no new screen): when `smartctl` cannot open a disk in `probe_disks`, the agent asks `smartctl --scan-open` (new `agent/lib/smart/smartdtype.sh`) for the `-d` word it printed for that exact device and reads again with it. No line for the disk, a timeout or foreign characters = no hint and no guess of `sat`; a hint that still fails is named in the failure (`... גם עם -d scsi`), never a green row. Refs #2560 (needs a real bridge on metal).
### Fixed

- `tools/dev/qcollect.py` (#4418): a captured `ERROR    logger:...` log line inside a failed test is no longer counted as a collection error, so a behavioural neg is not voided by it; only pytest's own `ERROR <file>.py...` / `ERROR collecting` entries count, and a real ImportError still voids the neg.

- **The network-senses table N4/N6/N8 in the "מצב הרשת" card, with an API** (#4546, continues #3879; minor: a table the operator sees): per cloner the three senses -- what was checked, the state as a word and a colour ("עוד לא נמדד" blue, "לא נבדק" grey, found/no flooding green, a positive sign of trouble orange) and the reason ("כמו N4" on N6/N8 when it is the same) -- built from the approved mockup 10 of the 01/12 package B. `GET /api/console/network-senses` (`server/brain/l2view.py`) returns the newest row `l2sense` recorded for each sense; it computes and judges nothing. Two deliberate differences from the mockup: the heading says "המצב נרשם לפני N" and not "הודלקה לפני N" (the server knows when the state was recorded, not when the machine was powered on), and a cloner not seen for 15 minutes is not listed (an old sense of a machine that is off would look current). A table that was not read says so, and a read with no cloner shows nothing. `docs/architecture/interfaces.md` documents the endpoint.
- **a cloner that just came up is "עוד לא נמדד", not "סוכן ישן"** (Fixed, #3879; patch: internal wording and a verdict key, no new screen): the network senses N4/N6/N8 now record `pending` while the first netwatch window is still open (a hello that carries `{"pending": true}`, or a first hello with no `netwatch` for up to 180 s), with the reason "חלון ההאזנה הראשון עוד לא הסתיים. התוצאה תופיע בעוד כדקה."; `not_checked` stays for a cloner that really sends no listening, with the instruction to update the agent or check `imagesrv-netwatch`. The brain journal shows both verdicts in words (`say.VERDICT_HE`). Built from the approved 01/12 mockup 14; the table of the mockup is not built (no console screen lists the senses today).
- (#3977, Added; patch: internal -- no new screen; slice 2, Refs): the brain reads two more inputs of the wave rate, **in shadow only** -- at the end of a chunk wave it writes K8 rows `WAVE_TIMEOUTS` (repair rounds per GB of stream; `HOLD` over `REPAIR_ROUNDS_PER_GB_MAX`) and `WAVE_RCVBUF` (`GUARD` when a cloner was given less receive buffer than it asked for). The rate of no wave moves; not measured is `UNDECIDED`, never `OK`. The thresholds are catalog rows with `source=estimate` for the metal to calibrate.
- **Hello-active set for the broadcast ports: the server side of #2220, slice 1 (not wired)** (#2220, Added; patch: internal module, no new screen; Refs, not Closes): `server/net/hello_fw.py` refreshes a dynamic nftables set `hello_macs` (Nadav 20/11: Trident 7713-7715 open only to a machine that said hello recently; 7712, DHCP, TFTP stay open). It runs `nft add element` with a timeout at most once per third of the timeout per machine, counts only a refresh that succeeded, returns the reason in Hebrew on failure and never raises, and refuses a non-canonical MAC before anything runs. The timeout (600 s) is a start value, not decided. Not here: the set and the rules in `deploy/nftables-rules.sh`, the hello and progress-report wiring, reload after `flush ruleset`, docs, and the Windows-with-a-static-IP check. Tests: `tests/test_hello_fw_2220.py`.
- **The settings rows stop stretching past about 1100px on wide screens** (#3030, Changed; Nadav 01/12, approved mockup 09): the cards still fill the whole area, but above 1600px the rows inside them (`dl.mkv`) are capped at 1100px, so at 1920 the label and its value are no longer 1500px apart. Below 1600px nothing changes. Side-by-side screenshots are in the PR.
- **'כתיבה לא הושלמה' in the 'התחל סבב' window: yellow, explained as a target, locked as a source** (#2217, Fixed; patch: a screen that already shows the disk gets a line and a lock, built from the 01/12 approved package item 5; Nadav 20/11: not red, the disk is healthy): as a target the chip carries `הכתיבה הקודמת נקטעה, הדיסק ייכתב מחדש` under it and the choice stays free; as a direct-send source (`roomSourceLock`, from the server's `disk.rule`) the disk shows the chip, `לא שמיש כמקור: הכתיבה אליו לא הסתיימה · נעול כמקור`, its option is disabled and `פתח סבב` stays off with the reason. The SMART column is wider (the chip was cut at 1280).
- **Four more internal words leave the operator's screens** (#4523, Changed; patch: wording only, no new screen; follows #2901): the capture space line and the capture check say "מקום פנוי באחסון המקומי" instead of "(loc_local)"; the health row for a missing list-making component no longer names `chunkcast`; the add-disk list that could not be read says "לא הצלחנו לקרוא את רשימת הכוננים — הפרטים ביומן השרת" instead of "lsblk לא נמצא במערכת" (the exact reason is in the server log, and the DCUI disk dialog gets the same sentence); the iSCSI disk card says "קורא את הדיסק…" and "לא נמצאה בו מערכת קבצים" instead of naming `blkid` and `lsblk`. Not done here: the drawer failure line of the local-clone screen (agent and native GUI), left to its own Issue. Pinned by `tests/test_internal_words_4523.py`.
- **Four more operator texts lose their internal words** (#2901, Changed; patch: wording only; Nadav 01/12, approved table in mockup 16): the services list says "קו מוצפן בין הראשי לשרת משנה" instead of "mTLS"; the free-space health row for the server's own storage says "מקום פנוי באחסון המקומי, לאורך זמן" instead of `loc_local`; the storage cards say "נקרא מהדיסק" / "נקרא ישירות מהכונן" instead of naming `lsblk` and `blkid`; the missing-component line in the overview says "בשרת חסר רכיב שמכין את רשימות האימג'ים לשידור" and "להריץ את כלי הבנייה בשרת" instead of `chunkcast`, `b3list` and a script path. New server test: a literal "None" in a DMI field never reaches the machines list or the stored inventory. Not in this PR: the failed-drawer line on the GUI (`fanout: write: ...`), which is C and agent shell.
- **Linux image card: the switch "תקן אתחול לינוקס לכל סוגי הדיסקים"** (Added, #1682; minor: a switch the operator sees): in the overview tab of a Linux image, off by default, saved as `fix_linux_boot` in the image manifest (`PUT /images/{id}`, booleans only; `GET /images` returns it). Off = today (an orange warning, the disk is not touched); on = the agent is meant to rebuild the initramfs inside the image. **The agent side is not built yet** (needs metal), so turning it on only records the choice. Built from the approved 01/12 mockup 18.
- (#4454, Docs; patch: documentation only -- slice 4 of the consistency audit): the DCUI text mockup `docs/design/dcui/5-confirm-f12.txt` and `README.md` no longer ask to type the server's hostname (F12) or `RESET` (F9) to confirm. The code dropped both in #1270 (10/10: no typed word confirms anything); the mockup now is the screen `render_power` draws (focus on `<Cancel>`, `<Tab>` to `<Restart now>`, `<Enter>` runs the marked button). `tests/test_dcui_docs_no_typed_word_4454.py` locks the two files to that.
- (#4454, Fixed; patch: no new screen -- slice 3 of the consistency audit, Nadav's rule 1: a verb on buttons): stopping a round and powering off now read the same in the console and in the native GUI. Stop: the opening button is "עצור סבב…" in every place (it was "עצירת הסבב…", "בטל את הסבב", "עצור סבב" without the dots), the confirm button is "עצור סבב", one title "לעצור את הסבב?". Power off: one machine is "כבה" (the missing-machine button and confirm were "כבה אותו" and "כיבוי"), all cloners are "כבה את כל המשכפלים…" with the confirm "כבה את כל המשכפלים" (were "כיבוי כולם…", "כיבוי כל המשכפלים…" and the GUI's "כבה את כל החדר"). `tests/test_wording_stop_poweroff_4454.py` fails on any of the old wordings. Not built or screenshotted from the binary (`make png` needs Cairo): the C change is four string literals.
- (#2966, Added; patch: internal, no screen; second slice, shadow by default): who writes `ca.img` and how a stale one is told. `ca_initrd.check` compares the file with a rebuild from the CA (`current` only on equality; an unreadable file is not `current`), and `ca_initrd.sync` is called by `server/main.py` at every start: the first start is the install, a replaced CA is the next one. A stale `ca.img` is never left where GRUB serves it (it would overlay the wrong CA on the initrd): rewritten with the new flag `--ca-initrd`, removed without it. Without the flag nothing new is written (shadow). A failing write never stops the server. The local initramfs build is NOT removed (Nadav 12/11, after a proof on metal).
- **The agent CA can ride as a second, tiny initrd that GRUB loads beside the generic one -- no local 8-minute initramfs build** (#2966, Added; patch: internal -- a boot file and a menu line, no new screen; first slice): `python -m server.agent.ca_initrd --data-dir D --boot-dir B` writes `B/ca.img`, a gzip'd newc cpio of exactly `etc/imagesrv/agent-ca.pem` and `agent-name` (the name is `tls.server_name(ca)`, bytes are a pure function of the CA). When the file exists and is non-empty, the GRUB entry says `initrd A B` in one command (a missing file fails the same 3-attempt load loop and falls back to the local disk, never a half-trusting initrd); without it the menu is byte-for-byte the old one, and the kernel line is untouched. Refs #2966 (boot path -- needs a machine; the build still bakes the CA until this is proven).
- **The incomplete-write mark on an MBR disk: the design, and the mark itself** (#2017, #2018, Added; patch: internal -- no screen or text; Refs): `docs/design/mbr-write-mark-2017.md` says where it lives without partition names (the 4-byte disk signature, `49535349` while the write runs), how it comes off (the source's real signature put back, read back, never invented) and what each cut leaves. `agent/lib/restore/writemark.sh` gets `writemark_mbr_state` / `writemark_mbr_put` / `writemark_mbr_clear`, and the hello's `write_mark` for an MBR disk is read from the signature instead of always `clean`. Not wired into any write yet, and local clone still refuses an MBR source.
- **The hello probe says whether the CPU has AES-NI** (#1076, Added; patch: one more field in a report that was already there, no new screen): `probe.cpu.aes` is `true`/`false` from the whole word `aes` on the `flags` line of `/proc/cpuinfo`, and `null` when there is no such line (ARM, an unreadable file) -- not measured is never "no AES". The agent channel is HTTPS (#3580) and Nadav asked on 23/11 for the clone speed with TLS on cloners without AES-NI to be measured; this makes the measurement readable per machine next to the round speed. The server stores the `cpu` object as sent, so nothing changes there.
- (#404, Added; patch: internal -- no new screen; slice 1 of network boot from an ISO): the GRUB generator understands `iso_boot` in the server's answer: a known machine with no task and no round gets a one-time `Boot from ISO` entry (`chainloader` of `/boot/ipxe.efi`, default, no menu, no timer) followed by the local disk, and every failure falls to the local disk; a malformed `iso_boot`, a cloner, a boot-guard machine or an unknown MAC ignores it. The ISO listing also says `bootable` (El Torito record present), `None` when the file could not be read. Nothing sets `iso_boot` yet, so no machine's boot changes.
- **`tools/uki_build.py`: one signed UKI (kernel + initrd + cmdline) per server and mode, built and verified, or nothing** (#2442, Added; patch: a build tool, nothing on the boot path and no screen -- slice 1 of the UKI decision of 23/11): it refuses a cmdline that carries anything the agent does not read from the kernel line (task, role, session, image, a non-https server, an unknown mode or knob -- principle 2), refuses a private key that sits inside the repository, builds with `ukify` and then checks the image with `sbverify --cert`; a non-zero exit, a build that wrote no image and an image signed by another certificate all end with no new image (the previous one stays). `<output>.json` records the sha256 of the kernel, initrd, image and certificate -- never the key. Still open in #2442: the per-server signing key, serving the image from `/boot`, the GRUB entry with a logged fallback to today's path, and the fact that BIOS cloners get nothing from a UKI.
- **A server installed before the apt hook gets it on upgrade** (#3935, part 2; Fixed; patch: server install/upgrade, no new screen): `deploy/esp-sync-install.sh` writes the ESP list, `imagesrv-esp-sync` and the apt hook by sourcing the installer's own `installer/lib/espsync.sh` (one copy), for the ESP mounted at `/boot/efi` and, on a RAID server (`/etc/imagesrv/raid`), the ESP of every member disk, the mounted one first; a BIOS-boot server is a clean exit, and what it does not understand (a member disk without exactly one ESP, a mounted ESP no member has, a failed `findmnt` or `lsblk`) is exit 2 with nothing written. `tools/server-upgrade.sh` runs it as step 3ה from the new tag (a failure is a warning in the status, not a rollback; a tag without it is skipped by name) and `deploy/setup-boot-server.sh` runs it after the packages. It does not run `grub-install`: the hook does at the next apt transaction. Not done: the DCUI health line, the proof on a VM with RAID1 and metal.
- (#3104, Fixed; patch: tests only): the journal lines of the background capture verification are now pinned by value -- `capture_failed` and `capture_done` carry the machine of the task, `capture_done` the author and the verified byte count (`tests/test_capture_verify_journal_3104.py`). mutmut had found these arguments unlocked; no production code changed.
- **A cloner stuck on a failure screen from the previous wave no longer holds the new wave without a word** (#4064, Fixed; patch): when a cloner is on and waiting for "כבה" (a disk problem), and the open wave still has other work, the brain (K10, `HELD_WAVE`) now records a decision in the cloner's name: which disks failed, why it will not join on its own (and that WoL will not wake it), what the wave is waiting for, and the advice -- `WAIT` while another cloner has not joined, `START_WITHOUT` once all the others have. When every cloner left is held, the existing `ROUND_END/CLOSE` decision now also names the disks. The brain suggests and does not disqualify, and K10 stays shadow: the wave itself is unchanged. Not built: the screen that shows the explanation on the open-wave card (needs a mockup).
- **Console port swap: the pending state and the automatic rollback decision** (#2445, Added; patch: internal module, no new screen; slice 2, on top of #4289; Refs, not Closes): `server/net/console_port_swap.py` holds the swap as a pure decision. A confirmation is only a request that arrived on the NEW port inside the window and in the same boot; a request on the old port, one with an unknown port, or one after the window is not a confirmation, and a different boot rolls back at once. The deadline is on the monotonic clock, as in #56. An unreadable marker is `None`, never "confirmed". The window (60 s, the #56 value) is a parameter: N is not decided yet. No listener is opened or closed here. Tests: `tests/test_console_port_swap_2445.py`.
- (#2445, first slice, Added; patch): `server/net/console_port.py`, the rules for changing the console port from the console (Nadav 20/11: the console only): a whole number in range, not the current port, not during an active round, not the product range 7700-7739 or DHCP/TFTP/NTP/proxy-DHCP, not a busy port (also a busy one under 1024), and a port that could not be checked is refused. Rules only: no endpoint, listener switch, automatic revert, firewall, GRUB or screen yet (Refs #2445).
- **A resume probe no longer holds a `$( )` capture open; the unproven list of background subshells now has its evidence** (#3802, Fixed): `_rs_read_mbps` (`resume.sh`), read as `$(_rs_read_mbps D)` by `resume_round`, now starts its job with `bg_detach_fds` -- a probe that overran RESUME_PROBE_S left its `dd | fanout` pipeline holding the capture until it ended. `tests/test_bg_capture_reach_3802.py` reads the call graph of `agent/` and fails when a BASELINE function (`test_bg_scan_3802.py`) is called from inside a `$( )`, unless it is exempt with a reason (`fail_show`: reached only on the `die_local` reboot path). Refs #3802 (item 3 -- the other sites are not reached from a capture by the scan; calls through variables stay unproven).
- **CI: the write-check fixture frees a busy device on a later round** (#4235, Fixed): the stage of v0.102.0 failed `test_a_disk_that_does_not_take_the_write_fails_by_name` only in its teardown (`teardown left behind: dm:wcerr4927x1 loop:/dev/loop4`): a dm node udev was still probing answered "busy" to the one `dmsetup remove`, the loop under it could not be detached, and the script only re-read the leftovers. The release (dm names, loops, tmpfs) now runs again on every round of the read-back, which is still the proof. Tests only; `tests/test_writecheck_teardown_4235.py` runs the real script against stub `dmsetup`/`losetup`.
- **The Windows users list finds the SAM by itself** (#3993, Added, slice 1 of 2): `win-users` in the toolbox takes no typed path any more. It asks every NTFS partition for `\Windows\System32\config\SAM` (`ntfscat`, read only; now packed with it), lists the local users of each install under the partition's name, and removes the copies afterwards. No SAM found, a partition `blkid` could not read, or a SAM `chntpw` could not open ends as not checked (rc 2), never as a clean list. The old path form still works for a caller that passes one. Not done yet: picking a user from the list and setting or clearing its password behind the red confirmation (a screen, needs a mockup), and the metal run on a machine with Windows.
- **The installer bridge says when the chosen card has no readable MAC** (#3131, Fixed; patch): `write_answers` in `installer/gui-bridge.sh` read the card address with `2>/dev/null || printf ''`, so a card whose address file could not be read became an empty `servers_mac=` in the answers and nothing said so. The answers are unchanged; the bridge log now names the card. Refs #3131 (C-NET-04).
- **Every plain empty state in the console is drawn by `UI.empty`** (#3032, Changed; Refs; patch: same markup, same text, no visual change): five hand-written `<div class="empty">` copies (the class-stations list, the notifications panel, three in the email alerts tab) now call `UI.empty`, and `tests/test_console_empty_state_3032.py` fails on a new one. This is the step before Nadav's two shapes of 12/11 (with an action: icon, sentence, button; without: one quiet grey line), so changing the shape is one place. The shapes themselves are not changed here: that waits for a screenshot.
- **The round page shows the brain's 'waves by capability' card, in shadow, only when the room holds more than one capability** (#1445, Added; minor: a card the operator sees -- built from the 01/12 approved package item 10): the B48 decision (`wavesplit`) now records the forecast of each wave (`fast_s`, `rest_s`), `GET /room` carries `round.wave_split` from it (`wavesplit.view`), and the round page shows the fast and slow wave with machines, drawers, rate and forecast, `חזוי עם פיצול` against `גל אחד בקצב האיטי`, and says `בפועל רץ רק גל אחד`. Nothing in the round changes (the engine streams one wave at a time); one capability, as at the college, shows no card.
- (#4454, Fixed; patch: no new screen -- slice 5 of the consistency audit, the rest of the console wording): the same action reads the same everywhere. Wake again is "העֵר שוב" (was "שלח WoL שוב"); cancelling a capture is one window (name and the PXE note, `cancelCaptureVerified`) opened by "בטל קליטה…" in all four places and confirmed by "בטל קליטה" (was "בטל קליטה", "ביטול", "ביטול הקליטה…" and two different windows); the buttons that open a delete end in the dots (images bulk delete, delete class, delete folder in the images and ISO pages); a capability or setting is "disabled", not "turned off" ("השבת" for DHCP, a guard setting and a service, "הפעל מוניטור" instead of "הדלקת המוניטור"); "בדוק עכשיו" refreshes a status and "נסה שוב" (the primary button) follows a failure on a storage location; "שינוי" for the NIC speed link. `tests/test_wording_rest_4454.py` fails on the old wordings. Not done here: nouns to verbs on the other confirm buttons ("מחיקה", "שמירה" ...), because the approved console mockup uses the nouns for the delete openers; and the native GUI (next PR).
- (#4454, Fixed; patch: no new screen -- slice 6 of the consistency audit, the native GUI part of rule 3): a button that opens a destructive confirm is red words with no fill (`BTN_GHOST_DANGER`), and only the confirm button inside the window is filled red. Three GUI buttons did not follow it: "עצור" in the local clone (neutral, now "עצור…"), "מחק ושחזר…" (filled red, now red words) and "ביטול השחזור" (neutral, now "בטל שחזור…"). `lc_btn` (`screens_local.c`) did not know the ghost kind and would have drawn it neutral, so it got a branch. Built and screenshotted from the binary (`make png` in WSL Debian): `4454-6-gui-lcprogress-light.png`, `4454-6-gui-restore-light.png`. `tests/test_native_opens_confirm_ghost_4454.py` pins the four.
- (#3078, Fixed; patch: internal -- no new screen): every package `tools/iso/packages.txt` asks for by name now has a row in `THIRD_PARTY_NOTICES.md`, and a test says so (`tests/test_notices_cover_packages_3078.py`): the two rows that were missing, `libjpeg-turbo-progs` and `lvm2`, are added with their licences as the Debian copyright files list them. A name in the document is "mentioned", not "licence verified". Split out of draft PR #3403.
- **the installer says why efivarfs was not mounted, and when the GUI's `--help` told it nothing** (Fixed, Refs #3131 C-DSK-12, C-SYS-08): the refusal's own words (not `2>/dev/null`) go into the "no NVRAM boot entry" progress line, and a `--help` that fails or names neither `--install-cmd` nor `--wizard-cmd` is noted with its exit code before the old fallback. No install decision changes.
- **Lab tool: `lt-cut.sh` is in the repo** (#2536, Added): `tools/lab/lt-cut.sh`, moved byte for byte from LabRoot's `labtools-1114` -- a cable cut or seeded `tc netem` packet loss on ONE machine of the deployment LAN, for N seconds, with a trap and a systemd dead-man timer. It can now be pointed at from a test and a PR. `tests/test_lt_cut_2536.py` runs it as a copy with its log and lease paths in the test directory, with `--dry-run` or a refusal only (no `tc`, no `nft`, no root): its refusals (no MAC, a multicast MAC, the 900 s ceiling, testrunner2, an IP not leased, `--loss` without `--seed`, `--mcast` when the room query fails) and the exact commands a dry run would install. Not done: the 90% scenario on the VM lab (a run, not a PR).
- **Lab tool: a multicast probe with numbers** (#2556, Added): `tools/lab/mcast_probe.py send|recv` -- a low, fixed-rate (default 50 pps, 200 bytes) multicast stream from the server to a cloner on the distribution card (`SO_BINDTODEVICE`, like `server/net/wol.py`), and a receiver that prints one JSON line: received, expected, lost, `loss_pct`, duplicates, reordered, one-way delay min/avg/max, and the numbers' source (host, iface, VLAN label, group, date). Loss comes from the total each packet carries; nothing arriving is exit 1 with 100% loss, a bad card or argument is exit 2. `tests/test_mcast_probe_2556.py` covers the arithmetic, the exit codes, the refusals, and a real send/receive over `lo` where the test drops packets on purpose. Not done: a run against a real cloner and the negative experiment (a switch with IGMP snooping and no querier) -- lab runs.
- **Three real CodeQL warnings closed** (#4294, Fixed; patch: code quality, no behaviour change): `tools/iso/check-pool.py` reads the package index inside `with open`; the unreachable `if not session_id` branch in `server/agent/reports.py:ingest` is gone (a report with neither `session_id` nor `task_id` still gets `bad_report`, now pinned by a test); `tools/usb/stick-install-test.py` no longer sets an `rc = 1` that every path overwrote. `tests/test_codeql_quality_4294.py`.
- **A signed `SHA256SUMS` for every Release asset** (#4195, Added; patch: a release tool and a document, no new screen): `tools/git/release-sums.sh --tag vX.Y.Z` builds `SHA256SUMS` from what the Release really holds (private and public), signs `SHA256SUMS.sig` with the existing release key (it is an SSH key, so an SSHSIG in a `.sig` file, `-n file`; no new key, the private half stays where it is), checks the signature back the way a user does, uploads, and reads both files back. It refuses a key that is not in `deploy/release-signers`. `docs/public/SECURITY.md` (the public SECURITY.md) says how to verify (`ssh-keygen -Y verify`, `sha256sum -c`); `tests/test_release_sums_4195.py` runs that block as written, with real signatures, and fails when one byte of `SHA256SUMS` or of an asset changes. Not run on a real Release yet, and not yet called from `publish-to-public.sh` or `release-assets.sh`: step 13b of `sharsheret-shichrur` runs it after the ISO and USB are up.
- **The stick's size is watched against the Release file cap** (#3050, first slice, Changed; patch: build and release tooling, no screen): `tools/build_usb_clone.sh` prints `usb-size: <bytes> bytes (limit N)` on every build and refuses a release stick over 1.9 GB (1,900,000,000) with `usb-size: OVER the limit` before any image is written (a `--lab-iso` stick only warns); `tools/git/release-assets.sh` refuses an ISO or stick over the same limit before it touches a Release. Measured on 12/11: 1,773,142,016 bytes, 126,857,984 under the limit. Not in this slice: the compressed attach with the raw image's sha256, and the burning instructions (#3050 stays open). `tests/test_usb_size_limit_3050.py`.
- **The shadow-to-enforce gate starts at 10 samples and 90% agreement** (#3321, Changed; patch): Nadav's decision of 23/11 (N=10, 90%) replaces the estimate of 30. `brain_gate_min_samples` defaults to 10; the 90% did not move. The gate is still a measurement tool (`READY` is a recommendation), and a rule moves to `enforce` only with Nadav's approval per rule. A stored setting is not touched.
- **`tools/dev/durations.py`: the instrument for #4181** (Added; patch: a development tool, no new screen): `table` turns `pytest --durations=0 --durations-min=0` output into the costliest tests by setup/call/teardown, `compare` sets two runs side by side (wall, phase sums, counts, timeouts) for one named variable such as `--dist load` vs `worksteal`. Both refuse a number without its source and environment, and a log without durations is "not read" (exit 2), never an empty table. The measurement itself (top 50 on tr1 and in the public CI, the worksteal/load experiment) is not done yet; #4181 stays open.
- **`preflight.py` runs CodeQL, and `gate-run.sh` refuses to start without a green preflight for the same sha** (#4180, second slice; Added; patch: development tools, no new screen): `--checks codeql` builds a python db with the public `codeql-config.yml`, runs `python-security-and-quality` and is red on an alert that sits on a line the branch added (file:line:rule); a missing CLI, a failed step, a SARIF that does not say `executionSuccessful`, or a `--sha` that is not the checked-out HEAD is exit 2, never a pass. `--record DIR` writes `preflight-<sha>.txt` when all three checks ran; `gate-run.sh` (gate, stage, publish) refuses without `private-files 0`, `repeat 0` and `codeql 0` for that exact sha (dry-run only warns; `--no-preflight "reason"` overrides and prints the reason). Built on PR #4352.
- **`tools/dev/preflight.py`: two of the three pre-gate checks of #4180** (Added; patch: a development tool, no new screen): `private-files` finds a test that the public repo receives and that reads a file the manifest keeps `[private]` (the #4175 class, by AST: path chains, `Path("a/b")` and `"a/b"` strings), and `repeat` runs every changed test file N times (default 20), serial and parallel, red on one red run (the #4176 class). A check that could not run is exit 2, never a pass; `--checks codeql` says it is not built. Not done yet: CodeQL on tr1, and `gate-run.sh` refusing to start without a green preflight for the same sha; #4180 stays open.
- (#2949, Added; patch: internal -- release tooling, no new screen): `tools/iso/gpl-sources.py` reads `pool_debs` from `imagesrv-iso.json`, keeps the packages whose own copyright file mentions the GPL or LGPL (and those whose copyright it could not read: unknown is not "not GPL"), maps each to its Debian source package and version, and downloads them with `apt-get source --download-only` (`tests/test_gpl_sources_2949.py`). Exit 0 only when every source has its `.dsc` and no file is empty. `sharsheret-shichrur` gets the step (13ב). The run on Debian 13 with deb-src and the 2 GB per-asset measurement are still open (metal). Split out of draft PR #3403.
- (#2135, Changed; patch: internal -- comments only, no behaviour change): the 26 code comments in CodeQL's suppression syntax (which GitHub's CodeQL ignores, and which read as if the alert was handled) in `agent/fanout.c`, `deploy/boot-payload.py`, `server/**` and three `tests/*.cjs` became ordinary comments, `false positive (CodeQL <rule>): <reason>`; every reason is kept. `tests/test_no_codeql_suppression_comments_2135.py` fails by name if the syntax comes back. Split out of draft PR #3403.
- **the capture upload line says bytes, seconds and MB/s** (Fixed, Refs #3125 A-DSK-19): `capture <task>: received <file>` was an arrival and nothing else; it now ends with `(N bytes in S s, R MB/s)`, and a size that cannot be read or a clock that did not move is `?`, not 0. Logging only; nothing decides from it.
- **The boot choice hears a click within a fifth of a second** (#3996, Fixed, slice 1 of 2): the loop of `lc_boot_choice` slept a whole second between two looks at the click's answer (`boot.decision`); it now sleeps that second in fifths and stops when a decision is there (`lc_boot_nap`, lcwait.sh). A click the bridge refuses (not the boot screen yet, or one disk for the local clone) is no longer silent: the log says the screen and `boot.local` it saw. Not done yet: the GUI's own one-second state refresh, a grey "local clone" card while it cannot be taken (needs a mockup), and a metal run.
- **The cloner's speed is the room screen's: the bytes of the last 10 s window** (#2980, Fixed): the cloner showed the average since the first sample its kiosk saw ("הקצב שנמדד בדיסק הזה"), the build machine's room screen the server's `recent_bps` (last window of 10 s or more) -- 67 vs 71 MB/s on the same round. `cloner_gui_window` (new `clonerwin.sh`, loaded by `gui_libs`) keeps `win.<dev>` per drawer and replaces the rate with the last closed window's; until one closes, or when it moved no byte, the average stays, and the end (`eta`) stays the average's (#3270). `CLONER_RATE_WINDOW_S` is the server's `RATE_WINDOW_S` (a test keeps them equal). Closes the third item of #2980; the first two were already in main (PR #3049).
- **The four numbers of the waiting screen's sustained write check are the brain's** (#3672, A15, Changed): the segment size (`WRITECHECK_LONG_MIB`), the write's ceiling (`IDLE_WC_LONG_WAIT_S`), `curl --max-time` of the copy (`IDLE_WC_LONG_NET_S`) and the time budget (`IDLE_WC_LONG_BUDGET_S`) of `idlelong.sh` ride in the `idle_ceilings` object of the cloner's hello answer (`long_mib`, `long_wait_s`, `long_net_s`, `long_budget_s`; `idleceil.py`, K-IDLE, four new catalog thresholds) and the agent applies them with `idle_long_refresh`. Same values (256 / 120 / 180 / 30), so no change in behavior; no decision = the values of today. Refs #3672 (L2, `lcsnap.sh`, stays: its refusal text is on the local-clone screen and needs a mockup).
- **Wiki: the firewall and the switch pages** (#3515, #3570, Added): `docs/guides/firewall-rules.md` (what to open in the college firewall, copy-ready, with a CSV block; and separately what stays inside the distribution VLAN, with direction) and `docs/guides/switch-setup-cisco.md` (what to configure in the switch before installing: the VLAN mapping, PortFast and BPDU guard on the stations, IGMP snooping and one querier; Cisco examples). Both are in `public-manifest.list`, so the next release's wiki has them. The ports come from `server/core/ports.py`, and `tests/test_wiki_firewall_switch_3515_3570.py` fails when a port of that file is missing from the firewall page. Nothing was configured on a real firewall or switch.
- (#4454, Fixed; patch: no new screen -- slice 1 of the consistency audit): `confirmSheet` is no longer red by default (`danger = false`); every call states its colour as the sixth argument. Red stays for delete, remove, cancel, stop and the like (cancel capture, delete folder, reset MFA, revoke sessions, remove NIC settings, disconnect a storage location, delete a group, mail account/rule/recipient removal, TLS reissue which restarts the server); blue for the setting switch-off (`console.js` "כיבוי" of a setting) and taking a disk out of a set. `tests/test_confirm_danger_4454.py` fails on a call with no explicit colour or a colour that does not match the action.
- (#4454, Fixed; patch: no new screen -- slice 1 of the consistency audit): `confirmSheet` is no longer red by default (`danger = false`); every call states its colour as the sixth argument. Red stays for delete, remove, cancel, stop and the like (cancel capture, delete folder, reset MFA, revoke sessions, remove NIC settings, disconnect a storage location, delete a group, mail account/rule/recipient removal, TLS reissue which restarts the server, turning off a `confirmOff` setting such as a security guard); blue for taking a disk out of a set and the ones that were already blue. `tests/test_confirm_danger_4454.py` fails on a call with no explicit colour or a colour that does not match the action.
- (#4454, Fixed; patch: no new screen -- slice 2 of the consistency audit): the monitor window's confirm dialog (`monitor.html`/`monitor.js`) is built like every other confirm window: cancel on the right and the confirm button at the left edge (the DOM order was reversed), a filled red confirm button, and a verb on it ("אתחל" / "כבה") with the question "לאתחל את X?" / "לכבות את X?" instead of a generic "אישור" and "כיבוי — אישור". The top-bar button that was "הפעלה מחדש" is now "אתחול מרחוק" (as on the machine card) and "כיבוי" is "כבה".
- **The machines page keeps a machine's name and its status on one line, and the phone tab row shows that it scrolls** (#2903, Fixed; patch: two cosmetic CSS rules, approved mockup 07 of 01/12): at 1024 "BUILD-PC" and the "לא נלמד" chip broke into two lines; they do not wrap now. On a phone the tab row was cut at its edge with no hint; it fades there. The GUI and DCUI items of #2903 are not in this change (they need the C compiler).
- **The task dock shows ONE row per round, with a summary and a result for every drawer** (#2885, Fixed; patch: rows that were already there say what happened -- built from the 01/12 approved package item 3): `/tasks[].round` now carries `drawers` (`direct_result.drawers`: written and verified / failed + reason / cancelled / silent = the cloner stopped reporting / unknown), `opened_by` and `created_at`. The dock merges the active round with its direct-send task (the start and the initiator are the ones the server knows, not `לא ידוע`), shows `1 מתוך 3 נכתבו · 1 נכשלה · 1 לא דווחה` under the name, a row per drawer (`✓ נכתב ואומת` / `✗ נכשל` + reason / `⚠ הפסיק לדווח`) and `הסתיים עם בעיות` in orange (`.task-table .pill.warn` had no style). A drawer nobody can vouch for is never counted as written. The start and the duration are their own RTL run, so `4 דק'` no longer reads `דק' 4`.
- **"החשבון שלי" on the 4px scale** (#2922, Changed; Refs; patch: spacing of an existing screen, no new screen; part 3 after `.btn`/`.card` and the settings screen): the page root carries `acct`, and its breadcrumb gap (6px to 8px), status gap (6px to 8px) and the theme switch's padding (2px to 4px) move on the scale under `.page.acct` only (mockup m2922, ties go up). The header pill is the shared component and stays for the screens that share it. `tests/test_spacing_account_2922.py` fails on any off-scale length in those rules.
- **No more `admin`/`admin`: the first start on an empty DB requires a chosen password, and no default user is ever created** (#2817, Security; patch: no new screen -- a start-up refusal and a removed default; owner decision 01/12): `users.ensure_admin(conn, password)` now needs an explicit password (empty and `admin` are refused) and `create_runtime` no longer creates anything on its own; `server.main` reads `IMAGESRV_ADMIN_PASSWORD` and exits 2 with a Hebrew reason when the DB has no admin and no password was given (the installer already passes one). The start-up banner "admin / admin" is gone, the e2e harness passes its own password, and `README.md`, `docs/architecture/interfaces.md` and two design docs no longer describe the default. Servers that were installed before keep their admin and the forced change. Tests: `tests/test_no_admin_admin_2817.py`; `test_login_mfa.py`, `test_hardening_1127.py`, `test_admin_default_2593.py` and `test_startup_stdio.py` seed their forced-change account explicitly.
- (#404, Added; patch: internal -- no new screen; slice 3 of network boot from an ISO): `tools/ipxe-build.sh` builds the two loaders the ISO entry boots, `ipxe.efi` (UEFI) and `ipxe.lkrn` (BIOS, the cloners), from iPXE v2.0.0 (GPL-2.0, upstream, pinned to commit `12798ec2`; any other commit refuses to build). **One generic binary for every server**: the embedded script (`boot.iso_serve.embed_script()`) holds no address; after DHCP it takes the server from `${proxydhcp/next-server}`, `${next-server}` or option 66 -- what `dhcp-boot` and `option:tftp-server` of `server/net/dhcp.py` send -- and the /boot port of the product (7711; `--boot-port N` builds for another). It is built once in the release chain (`tools/iso/build-iso.sh`, into the payload dir the installer copies to the server) and the server builds nothing: `firstboot.sh` and `server-upgrade.sh` run `tools/ipxe-install.sh`, which copies the finished files only if they match `ipxe.sha256`, both or neither (an ISO without them: said, not fatal). The source of the pinned commit travels with the binary (`ipxe-source.tar.xz`, GPL-2.0; `THIRD_PARTY_NOTICES.md` section H). It fails by name on a missing tool, a failed fetch or make, a `make` that returns 0 without the file, or a binary that does not carry the script, and the previous files stay whole. No binary enters the repo. Not yet: a server upgraded from a release that carries a newer iPXE does not receive it (only the copy the ISO left); and a server run with a non-default `--boot-port` needs a binary built for that port.
- (#404, Added; patch: internal -- no new screen; slice 4 of network boot from an ISO): **an upgraded server gets the iPXE of the release it upgrades to, and a server on a different port refuses in the open.** (1) The four files (`ipxe.efi`, `ipxe.lkrn`, `ipxe.sha256`, `ipxe.build-info`) are Release assets of the signed tag, and `deploy/boot-payload.json` (the trust anchor, carried by the signed tag) declares their sha256 in an `ipxe` section (`deploy/boot-payload.py ipxe-stamp`, run by `tools/iso/build-iso.sh` and by the release chain; `release-sign.sh` verifies all four against it before the tag is signed, and uploads them with the GPL source `ipxe-source.tar.xz` (checked against the `source_sha256` of `ipxe.build-info`) only then; a manifest that cannot be read is a stop, never "declares none"). `deploy/ipxe-release.sh`, a step of `tools/server-upgrade.sh`, downloads them, `boot-payload.py ipxe` matches every file to the manifest (also `ipxe.build-info`, which says the port), and `tools/ipxe-install.sh` checks again and installs both binaries or neither; a release that declares none changes nothing, and a download that failed, a file that does not match or an `ipxe` section that is not whole is not swallowed: it is a warning in the upgrade status and the working files stay. (2) The binary carries the `/boot` port it was built for (`boot_port=` in `ipxe.build-info`). When it differs from the server's `--boot-port`, or the file does not say, `POST /api/console/iso-boot` answers 400 with the reason in Hebrew, the request is left `failed` with that reason in `GET /api/console/iso-boot`, and an `iso_boot_refused` journal line says so; a request made before the binary changed fails the same way at the menu. (3) `deploy/boot-payload.py` knows the iPXE files and verifies them by sha256.
- **The public `tests` run is split into eight shards per Python, not four** (#3950, Changed; patch: CI only): shard 3/4 (3.13) was cut at the 60 minute wall at 88% on 20/11. The `tests.yml` matrix, `--ci-shard`, the merge `--shards` and the last-shard steps move from 4 to 8 (6 was planned; the weights refreshed on 04/12 put ~1,769 s on each of six shards, eight give ~1,327 s); `tests/test_ci_six_shards_3950.py` pins at least eight shards and a planned wall of at most 1,400 s per shard on the measured weights (4 shards: 1,916 s; 6: 1,277 s). One file (`test_gui_takes_the_verdict_3666`, #4152) still bounds the slowest shard. A workflow change: checked on the public gate, not on a private CI.
- (#4282, Added; patch: internal, nothing calls it; slice 2, shadow mode): `server/rounds/indexsegments.py` -- the server's side of an index that grows in segments, conditions 7, 8 and 12 of the security review (design #4280). A segment is final (the same bytes again are the same segment; other bytes fail the stream by name; a hole is refused and not stored; nothing after `seal`); `seal()` chains the segments it kept (`indexchain`, slice 1) and compares with the manifest's `index_chain` -- missing is refused, different fails the stream; live images only; `chunks` bounded before allocation; caps on a segment, on the segments of a partition and on the bytes of all the open indexes of one image. Memory only, no route, `LiveStore`/`MARK` untouched. Built on #4425. The rest of #4282 stays open.
- (#4282, Added; patch: an internal module, nothing in the stream calls it; first slice, shadow mode): `server/rounds/indexchain.py` -- the receiver's own computation and check of the direct-send index chain (design #4280, conditions 1-3 and 8 of the security review). `chain_0` is committed to the live image, the partition and the index header; each link carries `seq` and the length; the last value is computed from the bytes received and never taken from the sender, and a manifest without `index_chain` is refused. Not wired to the stream yet: the rest of #4282 stays open.
- **The agent's log says what `safe_poweroff` and the reboot did, their exit code and how many seconds** (#3127, B-SYS-03/04; Fixed; patch: the log lines that were already there say more): `sync` now logs `<job>: sync rc=N after Ns`, and when `poweroff -f` or `reboot -f` comes back (the machine is still on) its line ends `(after Ns)`; the reboot branch of `finish_and_stop` logs that return too, and returns its rc instead of the status of the last `case` arm. A clock that cannot be read says `?`, never a made-up number. Before, a slow `sync` before a power-off (a disk still flushing) left no trace of how long it took.
- **A disk whose only open failure is a cable may be a copy source, with a warning** (#3008, Changed; Nadav's decision of 23/11): in `agent/lib/data/disk-rule.tsv` the `cable_failed` row moves from kind `yellow` ("not a source") to a new kind `caution` (yellow, blocks neither source nor target; its sentence is the warning: a bad cable usually shows up as a slow link or CRC errors). The disk-card and the brain's decision carry `warning` / `warning_he`; capture and direct distribution no longer refuse such a disk. A failure of the disk itself (`failed_last`) is unchanged: not a source.
- **The direct-distribution silence ceiling is held by the brain, not by `directchunk.py`** (#3687, Changed; patch, no value changed): `SILENCE_GRACE_S` (150 s above `lost_wait_seconds`) moved from `server/rounds/directchunk.py` to `server/brain/ceilings.py`, and the server hands `DirectChunks` the ceiling the brain gives (`source_silence_s`), so there is no parallel constant. The B3687 shadow row records the same constant. `direct_settle.SOURCE_SILENT_S` (120) is still a shadow constant, and metal verification is still open.
- **Leaving a server context stops the branches page's live polling** (#4307, Fixed; patch): `resetServerCaches` called `stopBranchPolling`, a function that exists nowhere, behind a `typeof` guard that swallowed it; it now calls `stopBranchLivePolling`. Found by the tsc gate (#4187). The poll stopped itself one tick later, so the visible effect was at most one extra request.
- (#3109, Added; patch: internal tool, no new screen): the publish gate (`publish-to-public.sh`) now runs `negctl.py gate` for the PRs since the previous tag and prints it as an ADVISORY (Zeus 01/12): a production PR without a negative-control record is a WARNING line and never fails the publish; a range that could not be checked says NOT CHECKED. `logs/negctl/FLOOR` is 4395, so older PRs are not asked.

- **`testdisk` runs in the toolbox: a read-only partition search** (#649, Added; patch: the catalog row and the list entry were already there, and no screen is added): `tools_carve.sh` runs `testdisk /log /cmd <disk> partition_none,analyse,search` from the destination folder and shows the Results section of its log. It never writes the partition table (which found partition goes back is the operator's choice, mockup 14). The verdict is read from `testdisk.log`, not the exit code, and every unclear state is rc 2, and a 2 h ceiling (an estimate) stops a run that never ends. `tools_has_runner` now names no id, so `testdisk` is packed into the initrd with the rest. **Not measured on the real binary.**
- **Every chunk sender pass leaves a journal line with its seconds and exit code** (#3124, A-NET-05, Added; patch: internal -- one more journal line, no new screen; Refs): `chunk_pass_rates` said what a pass was asked, nothing said what it took (only pass 1 was timed, into a total). `PassLog.done` (`server/rounds/chunkpass.py`) writes `chunk_pass_done` once per (session, part, pass); a time or code that was not read says so, never 0. No schema change: the table would need `SCHEMA_VERSION` 29, and the journal line carries the same two facts. `tests/test_pass_done_3124.py`.
- (#3551, Fixed; patch: the K8 loop; metal verification pending): `--write-kbps` no longer stays frozen when a drive only skipped a negligible share of the chunks (metal 16/11, r14: 12 of 12 chunk waves at 156.949MB/s while the drive made durable 175-248MB/s). `HOLD behind_negligible` now becomes `RAISE behind_negligible_headroom` -- one step (`write_step_percent`), up to the drive's measured durable rate x margin (`_behind_kbps`) -- but only on positive evidence: the cap held the sender (`paced_ms.disk`) and every lagging drive has a measured rate above the held one. No measured rate, or a sender the cap did not hold, is still a `HOLD`; a climb that overshoots is cut by the share next wave, as before. The step and the 25% are the existing opening constants, untested-on-metal.
- **A USB stick that came back under another name is no longer offered as a disk to clone** (#3308, Fixed; patch: the stick was already excluded, now also under its new name): `usb-media.disks` was written once, at boot, so a stick pulled and put back as `sdc` instead of `sdb` was listed as a source or target by the local-clone inventory. `usb_media_refresh` reads the stick again before every inventory and ADDS what it finds to the written list; the old name stays excluded, and a stick that is out right now does not empty the list. Not measured on hardware that the name really changes: Refs, the Issue stays open.
- **A GUI that started with no `/dev/fb0` moves onto it when it appears later** (#2990, Fixed; patch: the screen already existed, it was only stuck in memory): when the display is not there at start (no screen connected, or a graphics driver that came up late) the GUI draws into `fb.mem` for the remote monitor and stayed there, so the physical screen showed the text console while the monitor showed the full GUI. The agent now starts it with `--fb-upgrade` in that case only (a forced `GUI_BACKEND=mem` does not), and on every wake the GUI looks for `/dev/fb0`: when it is usable the frame, the open window and the pointer's bounds move onto it, and `fb.mem` stays the monitor's as the mirror; if it is there but not usable yet the GUI says so once and looks again. Not measured on hardware: Refs, the Issue stays open.
- (#4282, Added; patch: an internal module, nothing in the stream calls it; first slice, shadow mode): `server/rounds/indexchain.py` -- the receiver's own computation and check of the direct-send index chain (design #4280, conditions 1-3 and 8 of the security review). `chain_0` is committed to the live image, the partition and the index header; each link carries `seq` and the length; the last value is computed from the bytes received and never taken from the sender, and a manifest without `index_chain` is refused. Not wired to the stream yet: the rest of #4282 stays open.
- **`arm_wol`, `safe_poweroff` and `finish_and_stop` moved out of `agent/lib/core/common.sh` into `poweroff.sh`, no behaviour change** (#3127, B-SYS-03/04; patch: internal -- no new screen): `common.sh` was at 299 of the 300-line wall. It sources `poweroff.sh` itself (`LIB_DIR`, then `/usr/lib/imagesrv`, then its own directory), so whoever loads `common.sh` alone -- `monitor.c`'s `sh -c`, the tests that source it by path -- still finds `safe_poweroff`; the initramfs flattens every lib into one directory, so the file is packed without a build change. A missing `poweroff.sh` is said loudly on stderr, not skipped.
- **The agent's GUI names a numbered machine as the operator does** (#3123, Changed; Refs; patch: a name on existing screens, no new screen): the cloner's "where" line, the build machine's login and restore cards and the brain's question tag said `cloner-3` / `build-3`; they now say `משכפל-3` / `בנייה-3`, by the same rule as `server/core/machine_names.py` (only `cloner-N` / `build-N`, N 1..99, no leading zero; any other name stays). `state.c` fills `machine_label` from `machine_name=`; the typed confirmation keeps the technical name. `tests/test_gui_machine_label_3123.py` runs the real `state_parse`. The keep-on picker on the room page still needs a mockup and stays open.
- (#2637, Fixed; patch: tests only): a shell tool in `tools/lab/` that handles `--self-test` but is not run with it by `tests/test_lab_tools_2637.py` now turns the round red, by name (`tests/test_lab_tools_selftest_2637.py`). Split out of draft PR #3403.
- **`ts_gate` reads a types file: the console's tsc baseline goes from 247 to 116 findings** (#4187, step 2; Changed; patch: a CI check, no served file changes): `.github/typecheck/console-dom.d.ts` types `document.getElementById` and `document.querySelector` as `any` (131 findings were "Property X does not exist on type Element/HTMLElement" off them, where the markup fixes the kind and tsc cannot know it), and `ts_gate.py` hands it to tsc (a run whose file is missing is `CANNOT VERIFY`, exit 2). The baseline only went down (no key is higher, no threshold changed); `server/static/*.js` is byte-for-byte what it was. The price is named in the file: a misspelled property of such an element is no longer found by tsc. 116 remain, 141-ish of them in `console.js`. Built on PR #4308.
- **Type check of the console's JavaScript, with no build step: step 1, the gate** (#4187, Added; Refs; patch: a development tool, no screen): `ts_gate.py` runs `tsc --noEmit --allowJs --checkJs` (pinned 5.6.3) over `server/static/*.js` together, as the classic scripts they are, and is red only on a finding that is not in `ts-baseline.txt` (247 findings today, noVNC's vendored code not judged), like `mypy_gate.py` for `server/`. No served file changed. tsc not installed or of another version is exit 2, never a pass. Not done yet: `@ts-check` and JSDoc per file, running it in CI (`typecheck.yml`) and on the queue host.
- **The public CI installs the pinned tsc for the console type gate** (#4187, Fixed; patch: CI only -- no new screen): the runner image's own `tsc` (7.0.2 on 01/12) made `test_the_console_on_main_has_no_finding_outside_the_baseline` say CANNOT VERIFY, since the baseline is for 5.6.3. `tests.yml` now installs the version named in `ts_gate.py` (`TSC_VERSION`, one source) and points `IMAGESRV_TSC` at it; the baseline and the check stay as they were. Chosen over a new 7.0.2 baseline, which would turn every message into a new finding and leave developers on 5.6.3 with a different list.
- **Network map: a long server name, an IPv6 network line and a long NIC line no longer overflow their boxes** (#4506, Fixed; Refs #1912, #1064; patch: three `clipText` calls, the full text was already in the tooltip): writing the guard for #1064 showed the bug had come back in the rebuilt map. `nm-st`, `nm-m` and `nm-i` were drawn unclipped (a 56-character server name against room for 33). `tests/network_page.test.cjs` now measures every `<text>` of the map against its box.
- **The toolbox's recovery folder has a size cap, and a run can be deleted from it without typing a name** (#649, Added; patch: no new screen -- shell functions only, nothing the operator can click yet): `TOOLS_RECOVERY_CAP_KB` (2 GB, an ESTIMATE -- `T-TOOLS-RECOVERY-CAP` in the brain catalog; the number is Nadav's to decide) -- a run that does not fit under it is refused before it starts, a folder over it after a run is a partial run (rc 2), and a size `du` could not read is a refusal, not room. `tooldest_recovery_list` / `tooldest_recovery_delete` (a closed name, no symlink, not while a tool runs). The cap counts what the carvers recover, not the `rescue/` images of ddrescue/safecopy (as big as the disk). Not enforced in the middle of a write.
- (#3675, Added; patch: internal -- no new screen; part 2, Refs): the brain can suggest a value of a setting the user decides -- one `SETTING_SUGGEST` row (shadow) with the current value, the suggested one and the facts; it never writes the setting. Writing the suggested value is the adoption (the `SETTING_CHANGE` row says `adopts=<id>` and the suggestion closes); another value closes it too. First producer, daily in housekeeping: `hdd_support` is off and the machines report rotational drives. The adopt button (mockup m3675) is not built.
- **The brain holds a cloner's write ledger until it can come back, in shadow** (#2528, Added; patch: internal brain decision, no new screen; Refs, not Closes): on metal on 21/11, twice, K-LOST at 180 s deleted the ledger and a Wake-on-LAN is only possible 190 s after a power cut (#3504) plus about 35 s to boot, so a resume after a power cut never happened. K2 on `EXPIRE_LEDGER` (D21) now answers HOLD while the cloner has been silent less than `Config.resume_s` (260 s, catalog item KT-RESUME); in `shadow` (the default) it only records "the veto would have blocked" and the ledger is still deleted. The silence is measured in `room._mark_lost` before the `lost` mark overwrites `updated_at`. Not built: no re-ask for D21 in `enforce`, and a one-cloner round still closes at K-LOST. Tests: `tests/test_brain_ledger_wake_2528.py`.
- (#1289, Fixed; patch: internal -- no new screen): a cloner whose native GUI is gone (`cloner: native GUI unavailable -- the write runs headless`) now reports it: one non-joining hello with `gui_failed` screen=cloner (`cloner_gui_down`, localboot.sh, sent in the background), and the server journals `gui_failed` "הגואי לא עלה" with the machine. The write is never held and nothing reboots. The machine-card row is NOT part of this: it needs an approved mockup.
- **Lab experiment: sample the server while a 146GB image goes to four drawers, and compute the read amplification** (#1910, Added; patch: lab tool, no screen): `tools/lab/exp/1910-ta-sampler.py sample|summarize` reads (no write, no drop_caches) MemAvailable, Cached, Dirty, PSI memory/io and the sectors the image disk read, every N seconds in one bounded remote loop, and divides the disk bytes by the bytes sent. PASS only with >= 80% of the expected samples, no gap over 3 intervals, a counter that never goes backwards and a device that is in diskstats; otherwise NOT_MEASURED. Items 3 (slow receiver with dm-delay) and 4 (full-test-matrix) are not done by it.
- **Lab experiment: sweep QCAP / FB_HIGH / reader-thread on metal, one knob per sweep, mixed order** (#3557, Added; patch: lab tool, no screen): `tools/lab/exp/3557-calibration-sweep.py plan|run|analyze`. `run` sets one `CHUNKCAST_*` variable in a LabRoot systemd drop-in, restarts `imagesrv-server`, and counts the run only after reading the variable back from `/proc/<pid>/environ`; a `finally` removes the drop-in and proves no `CHUNKCAST_` is left (else FAIL). `analyze` is PASS only with 3 valid runs per value. Dry run on an ESXi VM with a stand-in unit and real systemd; found and fixed a Windows-path bug (backslashes eaten by shell splitting).
- **Lab experiment: boot time to the initrd, TFTP+GRUB versus UEFI HTTP Boot, per machine type** (#2549, Added; patch: lab tool, no screen): `tools/lab/exp/2549-http-vs-tftp.py` reads LabRoot's journal (read only) and turns each boot into one number (DHCPDISCOVER of the MAC to `served boot file initrd` for the IP it got), with the PATH proven from the log (HTTPClient vendor class = http, a `dnsmasq-tftp sent` line = tftp, else the run is listed `unproven` and not counted). PASS only with >= 5 proven runs for every machine on both paths; otherwise NOT_MEASURED with the missing cells. The server cannot offer HTTP Boot yet, so the http cells stay NOT_MEASURED until a DHCP that does exists.
- **Lab experiment: boot time to the initrd, TFTP+GRUB versus UEFI HTTP Boot, per machine type** (#2549, Added; patch: lab tool, no screen): `tools/lab/exp/2549-http-vs-tftp.py` reads LabRoot's journal (read only) and turns each boot into one number (DHCPDISCOVER of the MAC to `served boot file initrd` for the IP it got), with the PATH proven from the log (HTTPClient vendor class = http, a `dnsmasq-tftp sent` line = tftp, else the run is listed `unproven` and not counted). PASS only with >= 5 proven runs for every machine on both paths; otherwise NOT_MEASURED with the missing cells. The server cannot offer HTTP Boot yet, so the http cells stay NOT_MEASURED until a DHCP that does exists. Dry run read LabRoot's real journal (read only).
- **Lab experiment: measure the GRUB-to-first-GUI-frame window from screenshots** (#1740, Added; patch: lab tool, no screen): `tools/lab/exp/1740-boot-window.py` takes a folder of PNG frames (ESXi `capture` mode, or ffmpeg frames of a phone video with `--fps`) and prints the longest black gap, whether a cursor blinks in it, how long an identical GRUB frame stays, and the count of text-like frames; no GUI frame, fewer than 5 frames or an undecodable frame is NOT_MEASURED. Stdlib-only PNG decoder (8-bit, all five row filters), dry-run on 74 real ESXi frames.
- **Lab experiment: the self-answerable cells of the server platform matrix (Hyper-V / ESXi / metal)** (#1387, Added; patch: lab tool, no screen): `tools/lab/exp/1387-platform-matrix.py --ssh root@<server>` reads (no write) the hypervisor kind, the bound DRM driver (hyperv_drm / vmwgfx expected), `imagesrv-dcui` and `imagesrv-server` active, and that `getty@tty2` is not active (#2634). A plain Debian guest or an ssh failure is NOT_MEASURED, a wrong cell is FAIL; install-from-ISO, the screen on the host display, Alt+F2 and the update button are always printed NOT_MEASURED (hands).
- **Lab experiment: a disk whose SMART FAILED stays red after the BIOS F1 stop is switched off** (#2214, Added; patch: lab tool, no screen): `tools/lab/exp/2214-smart-red.py` reads `smartctl -i -H` over ssh (read only) and the console's own `GET /machines` disks, and says PASS only when a smartctl-FAILED disk shows `fail` on the console; a machine with no failed disk, an unreadable ssh (255) or a missing console view is NOT_MEASURED, a failed disk shown `unchecked` is FAIL (the issue's `smartctl -s on` fallback). Dry run on an ESXi VM with a stub smartctl.
- **Lab experiment: does a restored GPT Linux disk keep LBA0 boot code and the bios_grub (EF02) bytes?** (#2561, Added; patch: lab tool, no screen): `tools/lab/exp/2561-biosgrub-compare.sh SOURCE RESTORED` reads both disks (dd + `sgdisk -p`, no write) and compares the first 440 bytes and the whole EF02 partition by sha256; last line `RESULT: PASS|FAIL|NOT_MEASURED`, a short read or a missing EF02 on the source is NOT_MEASURED, never a hash of nothing. Dry run on an ESXi VM (loop images): equal -> PASS, zeroed LBA0 -> FAIL, changed EF02 -> FAIL. Booting the restored disk in BIOS (F9) stays a human step.
- **`tools/lab/lab-tso.sh`: TSO off on the lab server NIC, with a readback** (Refs #1424, Added; patch: lab tool, no new screen): reads `ethtool -k` (default, read only) and with `--apply` sends `ethtool -K <nic> tso off` and reads it back; "off" is what the readback says, and a read that could not be made is exit 2, never "off". Runtime only: it does not survive a reboot of the host. Nadav approved switching TSO off on the distribution NIC (07/11); running it on the lab server is still to be done.
- (#404, Added; patch: internal -- no new screen; slice 3 of network boot from an ISO): `tools/ipxe-build.sh` builds the two loaders the ISO entry boots, `ipxe.efi` (UEFI) and `ipxe.lkrn` (BIOS, the cloners), from iPXE v2.0.0 (GPL-2.0, upstream, pinned to commit `12798ec2`; any other commit refuses to build). **One generic binary for every server**: the embedded script (`boot.iso_serve.embed_script()`) holds no address; after DHCP it takes the server from `${proxydhcp/next-server}`, `${next-server}` or option 66 -- what `dhcp-boot` and `option:tftp-server` of `server/net/dhcp.py` send -- and the /boot port of the product (7711; `--boot-port N` builds for another). It is built once in the release chain (`tools/iso/build-iso.sh`, into the payload dir the installer copies to the server) and the server builds nothing: `firstboot.sh` and `server-upgrade.sh` run `tools/ipxe-install.sh`, which copies the finished files only if they match `ipxe.sha256`, both or neither (an ISO without them: said, not fatal). The source of the pinned commit travels with the binary (`ipxe-source.tar.xz`, GPL-2.0; `THIRD_PARTY_NOTICES.md` section H). It fails by name on a missing tool, a failed fetch or make, a `make` that returns 0 without the file, or a binary that does not carry the script, and the previous files stay whole. No binary enters the repo. Not yet: a server upgraded from a release that carries a newer iPXE does not receive it (only the copy the ISO left); and a server run with a non-default `--boot-port` needs a binary built for that port.
- **mypy: nine new findings on `server/` fixed in the code, no behaviour change** (Fixed, Refs #2810): the gate's two-week advisory period ended 2026-11-29, so findings that were only a warning before (`writerate.py`, `chunksend.py`, `room_console.py`, `health.py`) turned `main` red. Types, a narrowing `assert` and a renamed local; the baseline, the threshold and the gate are untouched.
- (#2750, Fixed; patch: internal -- no new screen; part B slice 6): the MFA routes `POST /me/mfa/verify`, `/me/mfa/enable`, `/me/mfa/disable`, `/login/mfa` and `POST /sessions/revoke` were `async def` doing sqlite on the event loop -- and the last two checked a password hash there -- so a held write lock or a slow hash stopped every other request. The body is still read on the loop (`/login/mfa` keeps its capped `read_json` there); the work runs in `run_in_threadpool`, and the answers are unchanged. Because these routes used to run one at a time on the loop, the move would have let parallel requests slip past the attempt limit and use one challenge or one TOTP code twice; so `/login/mfa`, `verify`, `enable` and `disable` run under one lock, the challenge is claimed with an atomic DELETE before the code is checked, and `mfa_last_step` moves only forward (`tests/test_mfa_race_2750.py`). `tests/test_mfa_async_2750.py` scans the module and holds the write lock while `/me` is requested. The rest of #2750 (api.py users/machines/sessions/settings, library, netcfg, rooms) is still open.
- (#2750, Fixed; patch: internal -- no new screen; part B slice 4): `POST /groups`, `PUT /groups/{id}`, `POST /groups/order`, `PUT /me/theme` and `PUT /me/view` were `async def` that wrote sqlite on the event loop, so a held write lock stopped every other request (hello, the console, the streams) for up to the 5-second busy timeout. The body is still read on the loop; the DB work now runs in `run_in_threadpool`. `api.py` is in the #2750 scan with the 12 routes not converted yet named in `EXEMPT`, and a behaviour test holds the write lock while `/me` is requested. The rest of #2750 (api.py users/machines/sessions/settings, mfa, library, netcfg, storage_locations, rooms) is still open.
- (#2750, Fixed; patch: internal -- no new screen; part B slice 5): the storage-location routes `POST /storage-locations`, `POST /{id}/add-disk`, `POST /{id}/mount`, `POST /{id}/format` and `DELETE /{id}` were `async def` doing sqlite -- and the mount, disk-format and fstab hooks -- on the event loop, so a held write lock or a slow mount stopped every other request. The body is still read on the loop; the work runs in `run_in_threadpool` (the 404 for a missing location still comes first). `tests/test_storage_locations_async_2750.py` scans the module and holds the write lock while `/me` is requested. The rest of #2750 (api.py users/machines/sessions/settings, mfa, library, netcfg, rooms) is still open.
- **The machine drawer shows what a cloner lost in a chunk wave, not only the kernel counter** (#3168, Fixed; patch: a row that was already there says more): "זריקות בגלים" now carries, beside `rcvbuf`/`inerrors`, the chunks the receiver abandoned, what the CPU's input queue dropped and what the card dropped. The agent has reported them since #3064 and the server kept them, but `net_history.wave_drops` (what the console reads) returned only the first two. A counter that was not read says "לא נמדד", never 0. Diagnosis only: nothing fails a disk.
- **A chunk wave that lost a lot in its first pass is shown as "קפץ", not as "ניתוק, לא נבדק"** (#3164, Fixed; patch: the health row and the journal line that were already there): until now every wave with `chunk_net_gap` was "not checked" whatever it lost, so even 2% packet loss never showed a jump (VM 18/11, 23/11). A wave with `chunk_net_gap` whose first-pass loss (chunks that did not arrive, in permille of the chunks) is over `netloss.NET_JUMP_PERMILLE` (500) is now a `jump` -- with no baseline: the journal line says `first_pass=...permille (threshold 500)`, the health row warns, `B58` says `JUMP`; at or under the threshold it stays `net_gap` (low loss is hidden), and a first-pass loss that was not measured is never a jump. The threshold is the brain's (item `T-NET-JUMP` in its catalog, source `estimate`, not an operator setting); it sits between the two VM waves of 23/11 and is not calibrated on metal. `X10` still does not judge such a wave.
- **K-STALL no longer says "the stream stopped" when one drawer already holds all its bytes** (#3723, Fixed; the case of 19/11, direct distribution, where `send_done` was held back by a late reporter): `silence.judge_stall` does not count a drawer whose `bytes_written` reached `bytes_total` (positive evidence only: unread bytes stay in the vote). With one waiting drawer left, the verdict is `NOT_MEASURED` (a single drawer that stopped is the drawer), and no `STREAM_STALLED` row is recorded.
- **The two dead tables `smart_asks` and `trusted_browsers` are dropped** (#2863, Changed): both were empty, unread and unwritten (the SMART question went in #2044, "remember this browser" in #1243) and stayed only so that going back a version would work. Nadav decided on 30/11 to delete them. `SCHEMA_VERSION` 27 -> 28 (26 and 27 were taken by then): a server on 27 drops both tables on its next start, a fresh database never creates them, and the older release that expects them now refuses this database (#1894) -- restore `imagesrv.db.pre-upgrade` to go back. `interfaces.md` no longer describes them.
- (#4259, Fixed; patch): the B72 note in `server/brain/catalog.toml` no longer says `crc_warn_threshold` is a setting that survives; it says the threshold was removed in #2861. A comment only, no runtime change.
- (#3992, Fixed; patch): on a secondary server, saving a network setting no longer leaves the inter-server listener (7700) down until a reboot. When the card's address vanished for a moment during the restart, `Listeners.rebind` closed the listener and forgot it was wanted, so the address coming back opened nothing and the primary kept saying "does not answer". The listener is now remembered as wanted, and reopens when the address returns (a bind that failed also retries). A listener the operator switched off stays off.
- (#3556, first slice, Added; patch): the chunk sender's `sendstats` counters other than `read_ms`/`readq_empty_ms` (`over_ms`, `readq_full_ms`, `lag_forgiven_*`, `forgiven_ms_*`, `enobufs`, `eagain`, `eintr`, `refused`) are no longer lost when the wave ends: they are summed over the first passes into `rate_outcome["sendcounts"]` and kept in `wave_rates.stream.chunk.sendcounts`. A partition that was not read makes it `null` (not measured). Still open in #3556: the backlog histogram and the `cc_feedback_tick` count by reason (`agent/chunkcast.c`).
- **Tests: the computer name lands on C:, not on the OEM partition in front of it** (#2998, Added): `tests/test_hostname_oem_before_c_2998.py` covers two layouts `test_system_partition_1875.py` does not -- two windows partitions of the same size with no capture mark (p1 is mounted, has no `Windows\System32`, is released, and the name goes into p2), and an OEM partition larger than C: where the capture's `system` mark decides (the OEM partition is never mounted). Tests only; the real Windows that answers `hostname` is still #2998's metal part.
- **Tests: the build machine's direct-send screen wakes an off cloner that has no drawer** (#2982, Added): `tests/test_smart_warning_window.py` gets a `mode:direct` in its driver and two tests -- an off cloner picked by its name, with zero drawers known, is woken by one `room-wake` carrying only its MAC (and nothing is sent when nothing is picked), and once the cloner reports a ticked drawer "פתח סבב" sends `direct-open` with it. The code already did this (`room_wake`, #17/10); nothing covered `MODE_DIRECT`. Tests only; the real wake of a powered-off cloner stays a metal check.
- **The alert mails are tested against a mail server that really speaks TLS** (#1751, Added; patch: tests only, nothing the operator sees). New `tests/test_email_tls_1751.py` puts a real handshake (stdlib `ssl`, no new dependency) under the two encrypted paths of `email_alerts.send`, which the plain-text fake never walked: STARTTLS comes before AUTH and the password and the mail travel only inside the channel (the server refuses AUTH in the clear), implicit TLS delivers the same mail, a certificate the client does not trust stops the send before the password leaves, and the whole path (queue, stored 0600 password, he + en recipients, `deliver_due`) delivers with the right text per language.
- (#4232, Fixed; patch): `console.js` declares `imagesVisible` once. The first copy (folder filter only) was dead code, shadowed at load time by the second (folder and text filter); the operator sees the same filtering as before. `tests/test_console_globals_2579.py` no longer lists any known duplicate.
- (#3030, Tests; patch): `tests/test_settings_full_width_3030.py` locks Nadav's 12/11 decision that the settings column has no `max-width`. No behaviour change. The side-by-side screenshots the decision asked for are still missing.

- (#3129, A-DB-13, Fixed): a machine's `last_seen` or `progress_seen` stamp that cannot be read is said in the server log once per distinct value (place and size, never the value) by the three readers that still folded it away: the hello throttle (`db._net_seen_unchanged`), `db.agent_seen` and `room._fresh`. Each keeps its safe answer (the throttle and `agent_seen` write over the bad stamp; `_fresh` says "not awake").
- **The build machine's SMART window names the connection the way the operator named it** (#4046, Fixed; patch): a cable cause said only "disk N" from the drawer mapping, because `disk_slot=` did not carry the connection's name (`slot_names`, #704). It now carries it as an optional fourth field, and the window says "חיבור של <name> לא תקין" (#3859), then "disk N", then no number at all. Tested in the real `main.c` driver; not checked on a build machine.
- **`room._fresh` no longer raises on a stamp with no time zone** (#4252, Fixed): a `last_seen` without an offset (an imported DB, an old build) made `now(utc) - seen` raise TypeError, which the `except ValueError` did not catch, and every caller (`local_copy_now`, the machines list, the monitor) fell over. Such a stamp is now "not fresh". Every writer in `server/` stamps with `db.now_iso()` (UTC offset), so no writer of a zone-less `last_seen` was found.
- **The brain catalog now decides that dnsmasq's "busy" is a separate verdict from the server's** (#3685, Changed; patch: catalog and test only, no code): item K13 records why. A dnsmasq restart cuts DHCP/TFTP/PXE for a machine booting into a round, but it does not stop the server process, so capture, uploads, site-to-site transfers, VM update and a machine's local copy do not matter to it. The three checks of `services.busy_reason` (active room round, live wave, pull) read the same `room_rounds` and `sessions` rows as `busy_db.reason`, so they are a subset of the server's verdict, not a parallel computation. `tests/test_brain_k13_busy_scope_3685.py` holds the subset, the deliberate gap (capture, a `closing` round) and "a check that failed is busy".
- **The brain keeps the hardware of a machine for ever, in summary** (#3185, section 5, Added; patch: an internal summary, no new screen). The firmware images of a MAC that fall out of the last-20 window (`fw_snapshots`: SATA mode AHCI/IDE/RAID, UEFI/BIOS, Secure Boot, BIOS version) are summed into `brain_memory` (`machine/<mac>`) instead of deleted. A field that was not reported is counted as none of its values. Not built: hot-plug slots (not in the image), and section 7 (image preparation time, compression ratio, boot-test result).
- **The production line keeps the cloner with the lowest number on, also for `cloner-N` names** (#3123, Fixed; patch: the brain's input, no new screen). `room._line_cloners` took a cloner's number only from an all-digit suffix, so since #3123 every numbered cloner (`cloner-3`) reached B24 with no number and was ordered by name, where `cloner-10` comes before `cloner-2`. It now reads the number with `machine_names.number_of`, and an old digit suffix keeps its number.
- **The shadow-to-enforce gate disqualifies a rule that does not distinguish** (#3563, Added; patch: an internal read-only tool, no new screen). A rule with enough independent samples (the `brain_gate_min_samples` threshold) and the same verdict in all of them (B58: 27 of 27) is `NOT_READY` with the reason `indistinct`, because agreement with reality says nothing about a rule that always says the same thing. The report shows `verdicts`, the number of different verdicts that were measured. Fewer samples than the threshold: not judged (`few_samples` already says it). Still not built: canary, rollback, replay, wave time and failure rate.
- **USB network adapters in the initramfs** (#2227, Added): `r8152`, `ax88179_178a`, `cdc_ether` and `usbnet` are declared required modules (packed by name, the build stops without one), and with no NIC from modalias the USB host controller loads before the NIC drivers. Not yet built or tried on a real dongle; initrd size not measured.
- **CI: the GUI tests count a screenshot's pixels in milliseconds, not minutes** (#4242, Fixed): `_png_rgb` and `_count_color` of `test_cloner_gui.py` walked every byte in pure Python (about 4 s plus 1.5 s for a 1280x800 image; over 10 minutes per test under coverage on the 3.13 shard, which is what `faulthandler_timeout` named in #4244). The PNG unfilter is now a 25-line C function compiled once per process with the gcc these tests already need (pure-Python fallback with the same answers), and the colour count is a `translate` table per channel. Same pixels, same counts; `tests/test_png_pixels_4242.py` checks both paths against the old algorithm on all five filter types. Tests only.
- **A cable that reads out is the network's wait, not the disk's** (#4238, Fixed): `drawer_stall_tick` (stall.sh) named a drawer `waiting_disk` whenever the stream had kept coming 2 s after the drawer stopped, even with every carrier at 0 and the stream silent in that tick (a durable counter that lags the datagrams by a flush looks so when the cable is pulled). The screen and the brain were told "the disk". Now a carrier that reads out and a stream that did not move in this tick are named `waiting_net`; a disk that was named first keeps its word, and a stream that still moves is still the disk's. Display only, as before. Not measured on metal.
- **The TPM is no longer filed under disk erasing** (#3995, Changed, slice 1 of 2): `tpm-clear` moved from "מחיקת דיסקים" to "חומרה" in the toolbox, and the red warning of a tool with no disk or partition to choose says "ודאו שזה המחשב הנכון" instead of "המחשב והדיסק". Still behind the red confirmation, no typed word. Not done yet: choosing several disks, or all of them, under one confirmation (needs a mockup).
- **K5 no longer answers `NO_NEW_HTTP` because of chunks the receivers abandoned mid-stream** (#4270, Fixed; patch): like K7 (#4028), those chunks are the demand for the HTTP completion, so stopping HTTP because of them preferred a multicast pass over the repair of the same chunks. `abandoned` stays in the evidence (`abandoned_kept=N`); `rcvbuf` and a loaded server disk still stop new HTTP. K5 is shadow: the server does not change. `guard_reasons(abandoned_stops=True)` restores the old behaviour.
- **README: the NTP time server in the ports table, and the clone stick that also installs a server** (#2161, Documentation; patch: a document, no behaviour change). Checked against `server/core/ports.py`, `deploy/nftables-rules.sh`, `tools/build_usb_clone.sh` and the links and screenshots: 123/udp (the per-card time service, `nic_services.py`) was opened by the server and missing from the table, and the `--server-iso` stick of #2062 was not mentioned. Everything else (7711, 7712, 443, 7700, 7710, 7713-7714, 7717-7729, versions, install, screenshots) matches.

- (#2885, Fixed; part): a task the server closes itself (`ups.stop_all_work`, `reconcile_on_start`) now closes its targets that are not final with the task's own state, so the dock no longer draws a stuck bar under a finished task. The per-drawer result, the one-line summary and the wording still need the mockup (Refs, not Closes).
- (#2944, tests only): the second guess of the Issue is closed with a real refusal: a monitor refusal is written on the canonical MAC of the machine in the URL (also when the browser sends it in capitals with dashes) and never appears in another machine's history. No production change.
- (#3675, Fixed; part): the decision history shows a changed user setting as "שינוי הגדרה" and not as the raw action code `SETTING_CHANGE`. The brain's suggestion with an "adopt" button and the brain as input to `MIN_FREE_GB`/`hdd_floors` are still open (Refs, not Closes).
- **New page `docs/benchmarks.md`: every measurement with its source and environment; the README links to it instead of saying there are no numbers** (#4189, Documentation; patch: a document only, no behaviour change). The table holds only numbers already written in published documents (spec, admin guide, server and interfaces docs, this changelog), each with image, machines and drives, engine (udpcast, Trident or unknown), network, date and where it is written. The 12/09 office365 figure (13 min, 6 disks on 3 machines) is marked quoted and unverified. The Trident measurements from a metal round are listed as still missing. `docs/benchmarks.md` is `[public]` in `tools/git/public-manifest.list`; the private ledger stays `[private]` (#2161).
- **A local-clone counter past its total is no longer drawn as "4.96 / 0.86 GB"** (#3998, Fixed, slice 1 of 3): when the bytes copied exceed the manifest's total by more than the stream's own headers (5% and 64 MiB), `lc_gui_run` sends the total as unknown (`null`), like a partition that was not measured: the screen says "הסך לא ידוע" and draws no percent and no time left, and the counter stays. Not done yet: why the two scales differ (needs the agent log of a metal run), and a named stage with its own bar after the write (needs a mockup).
- **Two swallowed failures now say so** (#3128, Fixed): the SMART gate logs when `disk_failures_refresh` or `smart_learned_refresh` could not be read (the previous file stays, as before; the disk is still written), and the GUI says once on stderr when its heartbeat file cannot be written. No behaviour change otherwise.
- **Two operator texts without repo paths or first person** (#2901, Fixed): the empty driver-packages page no longer points at `tools/drivers/build-package.py`, `manifest.json` and `docs/guides/...`, and the USB-stick scan says "the server's disk list could not be read" instead of "I could not run lsblk". The other findings of the 12/11 audit are not in this change.
- **A guard for the GUI's pointer move** (#1912 row #699, Tests): `tests/test_pointer_move_dirty_699_1912.py` holds the contract of `main()`'s event loop that fixed the laggy cursor -- a `UIEV_MOVE` alone never sets `scene_dirty` (only a changed hover does), it asks for a present so the cursor follows, and `app_draw` stays under `scene_dirty`. No behaviour change.
- **A guard for a late capture verifier** (#3104, Tests): `tests/test_capture_verify_gone_3104.py` holds `capture._verify_failed`'s `WHERE state = 'verifying'` and its `gone` answer -- a verifier that lost the race to another decision changes neither the task, its staging area nor the journal. No behaviour change.
- **The toolbox's partition picker shows the partitions the agent really writes** (#4059, Fixed; probably also the "אין מחיצות במחשב הזה" of #3994): `tools_gui_parts` writes `/dev/sda1|/dev/sda|..` and `parts_parse` (screens_tools.c) dropped every line whose device name held a `/`, so a tool with a `part:` picker (extundelete, the NTFS scan) showed no partition on a real machine. Only the `/dev/` prefix is taken off now; what is left must still be a bare name. The same hunk is in #4058 (the photorec wizard, stacked on #4053), which will merge without conflict.
- **The system-partition picker's sizes no longer flip on the native screen** (#2900, Fixed): `cand_label` (`screens_syspart.c`) formatted "מחיצה 2 · 238.5 GB · 120.3 GB בשימוש" without an isolate, so a size in front of a Hebrew word read "GB 120.3 בשימוש". Both sizes are in LRI..PDI now. `tests/test_bidi_gui_sweep_2900.py` scans `native-gui/src/*.c` for a formatted number+unit in a Hebrew string and fails on a new one (the five tiles whose string is the number and unit alone are listed, with the reason). Refs #2900 (the `make png` shots of lcprogress-fail and round-end stay open).
- **A drawer that failed the read-back can be verified instead of wiped -- the agent's side of B30** (#3064, Added, first slice): when the brain's answer to the report that named the differing chunks carries `verify` (enforce, and `brain_verify_repair` on -- off by default), the agent (`agent/lib/restore/rbrepair.sh`, called from `_rb_apply`) fetches only those chunks over HTTP, reads the repaired partition back in full, and judges the disk again; verified/sampled and the drawer goes on with a `note`, anything else and it fails as before, naming the attempt. A word that is not exactly the chunks the agent named is not followed. No word (shadow) = the same failure words as before. Not verified on metal.
- **K11 weighs each partition's predicted read-back against the ceiling it gave the agent** (#3670, Fixed; patch): a disk reading just under 10 MB/s got "resume", the agent cut the read-back at `bytes / 10 MB/s + 60 s`, and the partition was written from the start. Now such a partition leaves the calculation (written whole, no ledger credit), the reason and the evidence (`over_ceiling=3`) name it, and if every partition is over the verdict is RESTART. K11 stays shadow; no threshold changed.
- (#3129, A-DB-05, Fixed): a `wave_rates` row whose JSON cannot be read (`decision`, `stream`, `delivered`) is said in the server log once per distinct value, with its place and size and never its content (`server.core.unreadable`), instead of being dropped from the rate memory in silence. The next wave still starts from the same safe rate; only the missing line is new.
- **The testrunner key alias is a name, not a host, and a test keeps it that way** (#3767, Changed; patch: docs and a test): the `menahel-testrunner` skill (both copies) says `192.168.68.55` is only the `HostKeyAlias` of the saved key; `tests/test_testrunner_alias_3767.py` fails when a tool connects to `test@192.168.68.55` or when the alias differs between `tr.py`, `ship.py` and `qcollect.py`. `known_hosts_lab` and the machine itself are untouched; that part of #3767 stays open.

- **A DCUI command that could not run says so in the journal** (#3127, Fixed; patch): `run_argv` (`server/dcui/data.py`) turned a 15 s timeout or a missing binary into `CommandResult(None, ...)` and every screen showed "unknown"; it now also writes one line to the service stderr (the journal) with the command, the seconds and the reason. The result the callers get is unchanged. Refs #3127 (A-SYS-06).
- **A tune that could not write its lock owner says so in the agent log** (#3122, Fixed; patch): `_rb_lock` in `agent/lib/core/roundbeep.sh` wrote the owner pid of `beep.lock` with `|| :`; a pid that could not be written leaves a lock `_rb_unlock` will not release and nothing named it. One log line now says it; the tune still plays. Refs #3122 (B-FIL-05).
- **The server upgrade log says how long each stage took** (#3127, Fixed; patch): `tools/server-upgrade.sh` recorded when each stage began (the status stamps) and the start and end of the whole run, so a slow stage was told from a fast one only by subtracting stamps. One line now closes every stage, `server-upgrade: stage <name> took <n> s`, and the stage that fails says `failed after <n> s`. Nothing decides from them. Refs #3127 (C-SYS-18).
- **The install log is copied to the installed server, not lost at the reboot** (#3131, Fixed; patch): the live installer wrote the engine log to the live system's tmpfs (`/run/imagesrv/install.log`) and nothing copied it, so an install the operator is asked about later left no log on the server. `keep_install_log` (`installer/lib/finish.sh`) now copies what the log holds to `/var/log/imagesrv-install.log` (0600) after the clock check and before the target is released; the bridge hands the engine the path as `INSTALL_LOG`. A copy that fails is said and never fails the install. Refs #3131 (C-SYS-06).
- **Every installer step says how long it ran** (#3131, Fixed; patch): `must_run` in `installer/imagesrv-install` judged partitioning, RAID, mount, chroot and grub-install steps by exit code alone. It now writes `installer: <code> took N s` (or `failed after N s`, then fails by name as before) to the install log; a clock that cannot be read says `?`, never 0. Refs #3131 (C-DSK-02, C-DSK-06, C-DSK-08, C-DSK-09, C-SYS-05, C-CFG-01).
- **An agent function run for the image-update VM says how long it ran and how it ended** (#3127, Fixed; patch): `agent_shell.call` (`server/vm/agent_shell.py`) ran the partclone/ntfsresize/grow steps with a timeout of up to three hours and judged each by exit code alone. Its default runner is now `run_timed`: one journal line `agent_shell <function>: rc=N in S s`, a warning on a non-zero exit or a timeout (still raised). A runner the caller passes is used as it is. Refs #3127 (A-SYS-12).
- **The command that starts the image-update VM host says how long it took and how it ended** (#3127, Fixed; patch): `vmhost._run` gave its caller `(ok, text)` and left nothing in the journal for a `systemd-run` that took 29 of its 30 seconds, timed out or was not there. It goes through `run_timed` now (`vmhost systemd-run: rc=N in S s`, a warning on a failure); the answer the caller gets is unchanged. Refs #3127 (A-SYS-11).
- **`POST /api/console/room` with a body that is not a JSON object answers 400, not 500** (#4347, Fixed; patch): `open_` read the body bare and a broken one raised `JSONDecodeError`; it now refuses with a Hebrew message and opens no round (it does not fall back to an empty body). Found on LabRoot v0.102.2, 30/11.
- **The agent no longer claims compatibility with an older server** (#4342, part 2 of #2862, Changed): of the 20 places that said "older server", one was a real compat layer and is gone -- `peerfill.sh` no longer has a built-in speed floor (`PF_SPEED_BPS`/`PF_SPEED_S`); the brain writes `speed_kibs`/`speed_s` in every `peer_fill` instruction, so an instruction without them is refused by name. A hello answer without `now` is now said in the log (it was silent). The other 16 were comments next to code that handles an answer without the field (a poll, a broken answer) -- the code stays, the comment no longer blames a version; one more is a real version comparison (`usbsync.sh`) and one waits for #3182 (`writecheck.sh`). `tests/test_no_older_server_compat_4342.py` pins the two that are left.
- **The wave forecast no longer takes the completion tail of an image of a very different size** (#4331, Fixed; patch): `learn/eta.py` took `fixed_s` (wave total minus the first pass) as a constant, but on a slow drive it holds the HTTP completion tail, which grows with the image: on 28/11 K16 forecast 27 minutes for a 7.5GB wave of 3 minutes, from 26/11 waves on an 18.5GB image (a tail of 1430s). A wave now counts as history only when the bytes written per drawer are within a factor of 2 (`SIZE_RATIO`, either way) of the image forecast; a machine with no such wave is `no_history` ("no estimate" on the screen, `UNPREDICTED` in K16), never a number from another image size.
- **The native GUI no longer claims compatibility with an older agent or server** (#4343, part 3 of #2862, Changed): of the 28 places that said "older agent" / "older server", one was a real compat layer and is gone -- a `room_missing=` record of five fields (no `local_copy`) was valid for "an older agent" and drew the orange box; the agent always writes six, so a five-field line is now malformed and draws nothing. The other 27 were comments (and `README.md`) next to code that reads a short record as "not measured" / empty -- the code stays, the comment no longer blames a version. `tests/test_no_older_agent_compat_4343.py` pins that none is left.
- **The chunk receiver says when it could not read back its receive buffer** (#3124, B-NET-17, Fixed): `chunkcast recv` ignored the result of the `getsockopt(SO_RCVBUF)` that reads back what the kernel granted, so a failed read was reported as `rcvbuf 0` and "receive buffer 0 bytes" -- a size nobody read. It now says `rcvbuf -1` and "receive buffer not read (asked N)", as the sender's `sndbuf` line does; the agent's report already turns anything that is not a number into `null`. Tested with a `getsockopt` shim that fails (`tests/test_chunkcast_rcvbuf_read_3124.py`).
- **The server refuses a USB stick of another major.minor version, by name** (#2862, first slice, Changed; patch: the stick page shows a sentence, no new screen or button): before the stick's log is read, `המקל מגרסה X, השרת Y — עדכנו את המקל` (409 `usb_stick_version`, nothing written). Only the patch may differ (Nadav 30/11: v0.102.1 against v0.102.2 needs no re-burn). The stick's version is the first line of its data partition's `README.txt`, which the build already writes; a `git describe` form is read by its tag; a README that cannot be read, a version that does not parse as `vX.Y.Z`, or an unknown server version, is a refusal too, not a pass. Not in this slice: removing the "older server/agent" compatibility layers from the agent and the native GUI (#2862 stays open). `tests/test_usb_stick_version_2862.py`.
- **console.js split, slice 3: the journal page moves to `console-journal.js`** (#2475, Changed; patch: internal, no behaviour change; Refs, not Closes; stacked on slice 2): 161 lines (filters, loading, rows, detail) cut as-is, loaded before `console.js` for the same reason as slice 2 (`PAGES` holds `logs` and `loadJournalData` as values at load time). `console.js`: 11,274 -> 11,113 lines. `tests/test_console_split_2475.py` pins the names and the load order.
- **console.js split, slice 2: the permissions page moves to `console-permissions.js`** (#2475, Changed; patch: internal, no behaviour change; Refs, not Closes): 189 lines (users table, role matrix, user sheets) cut as-is. Unlike slice 1 it loads BEFORE `console.js`, because `PAGES` there holds `render: permissions` as a value at load time and a function declared in a later script does not exist yet (found by `tests/small_pages_wol.test.cjs`). `console.js`: 11,467 -> 11,277 lines. `tests/test_console_split_2475.py` pins the names and the load order.
- **`console.js` split, slice 1: the TLS certificate and the server name moved to `console-tls.js`** (#2475, Changed; Refs; patch: no change of behaviour, no screen or button): 88 lines cut as they are (`loadHostCfg`, the certificate sheets, `hostnameSheet`), loaded right after `update_screen.js` (a test pins that one right after `console.js`). `console.js` is 11,467 lines (11,555 before). `tests/test_console_split_2475.py` fails when a top-level name is declared in two console files or a console file is not loaded, so the next slices need no new test. The cache-buster is the page-wide `__IMAGESRV_V__`.
- **The browser install wizard's code is deleted, slice 1** (#3414, Removed; Refs; patch: nothing reachable, no screen or button): `server/wizard/` (port 443 wizard, its guard and bridge), `deploy/imagesrv-wizard.service`, `deploy/imagesrv-wizard-rerun.service`, `deploy/nftables-wizard.sh`, its entries in `deploy/setup-boot-server.sh` (the two unit installs and the `IMAGESRV_WIZARD_HANDOFF_FD` handoff), its mypy baseline lines and CI shard weights, and the tests that only tested it (`test_wizard*.py`, two `.test.cjs`, and the wizard cases in seven shared test files). Since #3413 first boot starts none of it; a system without `/etc/imagesrv/answers` shows a message only. Kept: `setup-boot-server.sh`, `firstboot*.sh`, `installer/`, the install screen of the native GUI, the DCUI, and `dcui_wizard_rerun` in the journal. Not in this slice: the DCUI pre-install paths (`state=wizard-running`), `failgui.sh` states, `imagesrv-installer-gui.service`, the install screen's rerun field, the rest of the docs.
- **First boot records the management NIC as soon as it finds it** (#3991, Fixed; Refs, root cause still open): `firstboot-answers.sh` wrote `servers_if=` to `/etc/imagesrv/firstboot.status` only at `state=done`, and the console reads the management NIC from there (`management_interface`), so a first boot that stopped in a later stage left it `null` for a NIC it had already resolved by MAC. It is written with `state=installing` now. This does not explain the missing DHCP DISCOVER on the secondary of 21/11 (v0.97.0, ESXi); `tests/test_firstboot_mgmt_nic_3991.py` measures only the status file.
- **An apt upgrade of GRUB or shim now reaches every ESP of an installed server** (#3935, Fixed; Refs): the installer writes `/usr/local/sbin/imagesrv-esp-sync` and an apt `DPkg::Post-Invoke` hook. It compares `EFI/debian/grubx64.efi` and `shimx64.efi` on every ESP in `/etc/imagesrv/esps` with the signed files in `/usr/lib`, runs the installer's own `grub-install` where they differ (extra ESPs without an NVRAM entry), and reads them back; a mismatch is named on stderr and in the journal. Before, `grub-efi-amd64-signed` and `shim-signed` upgraded `/usr/lib` and left the ESPs at the install-day loader (measured 20/11, VM r2625). Not yet measured on a real apt upgrade, Secure Boot or metal; servers installed before this keep the old behaviour.
- **CI: a Debian 13 job with the production apt packages** (#2588, Added): `tests.yml` gets the job `debian13` -- the server tests (`tests/test_server_*.py`) in a `debian:13` container pinned to a digest, with the `python3-*` packages read from `tools/iso/packages.txt` (the installer's own list), and a check that something ran and not everything was skipped. It starts with `continue-on-error: true`: its duration and whether the native and uinput tests work in a container are not measured, and it can be proven only in the public CI (`staging/**`). Once it is green there the line comes off. The 3.12 + 3.13 matrix is untouched. `tests/test_ci_debian13_job_2588.py` guards the job's shape. `tools/git/ci_local.py` (the lab's copy of the public gate) skips a job with `container:` by name, so the lab host never runs that job's `apt-get install`.
- **OSV findings on the pinned requirements are triaged in `server/osv-scanner.toml`** (#4198, Fixed; patch: a config file for the public scan, no new screen or button): 19 records on 7 pins (`anyio` 4, `cryptography` 11, `pyOpenSSL` 4; measured 30/11 with the OSV API), one `IgnoredVulns` entry per ID with a tag (`fixed-in-debian`, `wheel-only`, `not-reachable`), a link and an `ignoreUntil` of 28/02/2027. The Scorecard "Vulnerabilities" check does not read this file. `tests/test_osv_ignores_4198.py`, `SECURITY.md`.

- **K7 no longer cuts the HTTP budget for chunks the receivers abandoned mid-stream** (#4028, Fixed; patch): those chunks are the demand for the HTTP completion, which is what the budget serves. In a 45% loss wave (22/11) they cut the budget in half every 10 s down to the 8 Mbps floor while the completion was served at 75 Mbps. Now `abandoned` stays in the evidence and the reason (`abandoned_kept`), does not cut and does not count as quiet; loss of the network (`rcvbuf`, `tx_dropped`) still cuts. A `brain_decisions` row opens when abandoned chunks start without a cut. K7 stays shadow until `enforce`; `Config.abandoned_cuts_budget=True` restores the old behaviour.
- **The agent channel's certificate renewal is written to the journal, and the CA's expiry is a health row** (#4000, items 1 and 4; Fixed; patch: no new screen -- one more health row and two journal lines): the hourly hot reload used to log a failed renewal to the server log only, so the operator learned of it when the leaf expired and the machines stopped connecting. Now `agent_tls_renewed` (a new leaf was issued and loaded) and `agent_tls_renew_failed` (the renewal or the load failed; the same text is written once, not every hour) are journal rows with Hebrew labels, and the health screen has `agent_tls_ca` ("תעודת ה-CA של ערוץ הסוכן"): green, orange in the last 365 days, red when expired, and "not checked" when the file cannot be read. Items 2 (health probe of the listener and the initrd's CA) and 3 (firewall) of #4000 are still open.

- **A new health row, "ערוץ הסוכן (TLS)": does the listener pass the agent's handshake, and do the initrd and `ca.img` carry this server's CA and name** (#4000, item 2; Fixed; Refs; patch: no new screen -- one more health row): a server whose initrd was built against another CA (a restored data dir, a replaced server) stayed green while every machine refused it and booted from its local disk. The row makes the handshake the agent makes (this server's CA, the name derived from it, strict verification) against the address and port the machines use, says "off" when the operator turned 7712 off, and compares the CA and name in `ca.img` (or in each initrd's `.ca.pem`/`.agent-name` sidecars) with the server's -- a generic initrd with no `ca.img`, a stale `ca.img`, another CA or another name is red and names the file; what could not be read is "unknown", never green. Item 3 (firewall) has nothing to add: there is no separate TLS port in main, the agent port 7712 is the TLS port and the generated firewall already opens it.

- **The brain can ask about the server itself: a "server" entity kind** (#3676, Added; Refs; patch: no screen or button of its own, the existing questions page shows the word): `server` joins `memory.KINDS` and gets its Hebrew name ("שרת") in `server/brain/say.py` and in `BRAIN_KIND_HE` of the console's questions screens (Nadav's decision 10 of 20/11). Before, `open_ask` refused an entity of that kind (the question was not asked) and the console would have shown `server` untranslated. This is the first slice of #3676 only; the five points (S47, S51, S52, G6, L6) and their rules are not in it.

- **`ruff` and `semgrep` install with hashes too** (#4197, second slice; Changed; patch: CI, no new screen): `lint.yml` and `semgrep.yml` run `pip install --require-hashes -r .github/ci-requirements/ci-ruff.txt` / `ci-semgrep.txt` (compiled by `compile.sh`'s own command on Python 3.13, the version of both jobs: 918 hashes for semgrep's 66 packages), so the two tools `UNHASHED` still listed are gone from the test (the list is empty). A new test keeps `RUFF_VERSION` / `SEMGREP_VERSION` equal to their lock. Built on PR #4306.
- **Which of the six packed tools really run** (#2820, Changed): `REAL_BINARIES_USED` said these were not busybox applets. Measured on busybox-static 1:1.37.0-6+b9: `blockdev`, `sha256sum`, `od`, `umount`, `df`, `mount` are applets and win over PATH, and the options the agent passes work in the applet; the comment now says so. `mount` on a real vfat/ext4/btrfs/xfs is not measured.

- **The spec no longer quotes two performance numbers that no record backs** (#4208, Documentation): "about 13 min for 6 disks on 3 machines (12/09)" is now what the server DB shows for 12/09 (one machine, 771 s, 40.7GB written; three machines with a smaller image, about 2 min), and the 933 s of 10/09 is named the stream time only, with the restore failure (#648) of that run. In the verification table the 10/09 run lost its check mark for the restore. `docs/benchmarks.md` (PR #4205) still carries the old rows and needs the same fix when it lands.

- **Every `pip install` in the workflows is hash-pinned** (#4197, Changed; patch: CI only): `.github/ci-requirements/` holds eight `ci-*.in` lists and the `ci-*.txt` that `pip-compile --generate-hashes` made from them (`compile.sh` rebuilds), and `busybox-ash`, `c-hardening`, `lighthouse`, `mutation`, `nightly`, `order-and-repeat`, `tests` and `typecheck` install from them with `--require-hashes`; `pip install --upgrade pip` became `ci-pip.txt`. `tests/test_ci_pinned_pip_4197.py` fails on any other `pip install`, on a requirement without a sha256, and on a server pin that the lock no longer matches. Left on a version pin only, named in the test: `ruff` (lint.yml) and `semgrep` (semgrep.yml). Checked: all eight files install with `--require-hashes` on Python 3.13 (Debian), and `ci-tests.txt` downloads with hashes for 3.12 (win_amd64); not run on a public runner, so the public gate after publishing is the check.

## [v0.102.2] - 2026-11-29

- **CI: three gate failures that were not the code** (#4235, #4242, Fixed): the e2e server's three TCP ports are picked together and cannot collide (`--boot-port` == `--port`); `test_netprobe` waits for the background job to finish (it raced the job's `.at` stamp, the cache stayed fresh for the whole TTL); the shard cap is 90 minutes, not 60, and a test over 10 minutes prints its stack (`faulthandler_timeout=600`) -- shard 2/4 (3.13) was pixel counting in pure Python, not a hang.
- **Cloners built with the technician overlay accept a login again** (#4089, Fixed): v0.102.1 set root's shell to `/usr/bin/dash` but wrote no `/etc/shells`, so the overlay's login service refused the shell and every remote login to a cloner failed. `tools/build_initramfs.sh` now writes `/etc/shells` with `/bin/sh` and the chosen shell, and `tests/test_ssh_power_4089.py` fails when the shell is missing from it. Found on cloner 2, 28/11.
- **The README shows the console: a live round, the image library, the cloner progress screen and the installer, each in a light and a dark version** (#4192, Added; patch: documentation, no new screen or button): eight PNG files in `docs/screenshots/`, shown through `<picture>` like the logo, and `docs/screenshots/` is `[public]` in `tools/git/public-manifest.list`. Taken from a local development server and the native GUI built locally (`make png`), with demo data (generic names, `10.0.0.x` addresses), not from the lab.

## [v0.102.1] - 2026-11-28

- (#4044, Fixed; patch): the server waits at least the network wait plus 30 seconds before it marks a cloner lost (`agent_timing.effective_lost_seconds`), so a cloner that is still waiting for the stream is no longer called lost.
- (#4089, Fixed): an image built with an overlay gives root a dash login shell, so a typed `reboot`/`poweroff` over ssh reaches `imagesrv-power` and not the busybox applet. Not yet checked on a cloner.
- (#3898, S2b+S2c, Changed): every active round is ticked, and closing a round takes its `round_id` (409 without it when several are active); still behind `PARALLEL_ROUNDS=False`.
- (#2579, C0+C1, Changed): console tests read the console through `tests/console_src.py`, and a new `tools/console_globals.py` maps the console's top-level names and fails on a name declared twice (one known: `imagesVisible`, #4232).
- (tests, Fixed): `test_netprobe` waits 20s for the background refresh; three brain fixture tests wait for `send_failed` (#4235 tracks the CI-load timing failures).

## [v0.102.0] - 2026-11-27

- **The console speaks Hebrew where it still showed English labels and system diagnostics** (#3973, Fixed; minor): the operator sees the new wording on the cloner, machine and diagnostics screens.
- (#4213, Fixed): the console crawler connects to the HTTPS agent.
- (#2992, Fixed): a refused partition expansion names the source disk as the cause, without ntfsresize.
- (#4073, Fixed): chunk repair counts are isolated from bulk loopback traffic.
- (#4196, Fixed): Dependabot version updates cover GitHub Actions only.
- (#3898, S0+S2a, Changed): rounds are read by wave or by machine, behind `PARALLEL_ROUNDS=False`; ports per wave are documented.
- (native GUI, Fixed): the theme chip no longer shows F2 on a failure screen where F2 runs a button (#3397).
- (#4207, #4209, #4210, #4211, Documentation): the stalled-drawer timeout, the IGMP querier guidance, raw BitLocker capture and the PXE boot paths are corrected in the docs.
- (#3673, part 1, Added): a question in the brain's channel can carry a detail table (`ask.Rows`, the approved `.ba-rows`): `brain_asks.rows_json` (schema 27), shown in the console answer window between the message and the countdown. Display only: the answer is still one option, and unreadable rows leave the question without a table. The machine screen and the agent records are the next slice.
- (#3770, Fixed): the monitor machine list and `_target` run the clock-step detector (`clockstep.guard`) before judging presence, so a wall-clock step no longer shows a live machine as disconnected (forward) or a silent one as connected (backward) until another heartbeat runs it.
- (#4194, Docs): the 13/09 native GUI mockup moved to `docs/design/archive/`. The 18/09 mockup is the approved one, and no test reads the 13/09 file. Its manifest line, the link in `docs/README.md` and the path in `native-gui-redesign-status.md` follow the move; the file's content is unchanged.
- **`server/brain/README.md` no longer says the chunk engine "exists only there" and no longer names internal paths** (#4188, Documentation; patch: a document and a test, no behaviour change). The engine (`server/rounds/chunksend.py`, `server/rounds/repair.py`, `agent/chunkcast.c`) is on main, so the README now says where it is; the `lab/` and `handoffs/` references became "internal document". `tests/test_brain_readme_public_paths_4188.py` fails on any path in that README that starts with `lab/` or `handoffs/`.
- **New `docs/architecture/trident.md`: the chunk engine's protocol, for readers from outside** (#4190, Documentation; patch: a doc page, one manifest line and two links, no behaviour change). What Trident is and how it differs from udpcast (no waiting for ACKs, the wire rate apart from the write rate), the packet layout, session / chunk / pass, the rate feedback, how what is missing is repaired (another multicast pass, HTTP Range, a neighbour), the XXH64 and BLAKE3 checks before a write, the trust boundaries and the known limits; every claim points at a function or constant (`file:symbol`).
- **`docs/guides/troubleshooting.md`: an FAQ and a troubleshooting guide for the IT admin** (#4193, Documentation; patch: a document and a manifest line, no behaviour change). A short FAQ, then seven faults that are already documented in the repo: PXE that does not come up, IGMP snooping and the querier, Secure Boot (three different signs), a machine that boots from its disk instead of the menu (and why an unregistered MAC does so on purpose), a slow disk, BitLocker, and a silent server. Each has the sign, how to check, and the fix. Linked from `README.md` and `docs/README.md`; the public Wiki builds a page for it from `docs/` on the next release. The file is classified `[public]` in `tools/git/public-manifest.list`.

## [v0.101.0] - 2026-11-26

- **New switch in Settings → Brain: "המתנה למשכפלים לפני שידור"** (#3569, Added; minor): Scheduled-Cast runs in the brain in shadow, and the switch (off by default) lets it hold a wave for cloners that are still coming (#4062).
- **The public Wiki is built from `docs/` on every release** (Added): installation, switch and firewall pages are generated from the same documents as the repository (#3925).
- (#3057, part, Fixed): a toolbox tool (`tool-run`) now runs in the background of the kiosk (`tools_gui_bg`), so the record loop keeps reading records (`touch`, the screen's other actions), and a running tool counts as activity for the idle power-off (`tool.running`, read by `idle_exempt`). A second tool is refused while one runs. NOT done here: a progress record, a stop record, and the metal check (ddrescue of a whole disk on a cloner).
- (#2922, part 1, Changed): the shared `.btn` and `.card` (`.card-h`, `.card-b`, `.page .card-*`) take every padding, margin and gap from the 4px scale, ties rounding up (6 to 8, 10 to 12, 14 to 16, 7/9 to 8); `console.css?v=` 14.21. The other screens follow one PR each. `tests/test_spacing_scale_2922.py` reads the rules and fails on any off-scale length in those selectors.
- (#2921, part, Fixed): text on status fills keeps 4.5:1 in both themes: new `--on-fill` token (dark ink on the bright dark-theme fills) for the alert badge, password-rule ticks and `.tag.has-alerts`; `.vmu-*.bad` use `--clr-danger-fg`. `?v=` 14.31. Contrast test `tests/test_css_contrast_2921.py`.
- (#4176, Fixed): `test_no_ledger_for_an_image_whose_index_is_not_verified` no longer races the chunk engine's sender thread -- it asks the ledger directly (`note_report`) instead of through `POST /progress`, which answered `not_open` whenever the thread had already closed the wave on the missing index. Tests only; no production change.
- (#4174, Changed): the brain catalog (`server/brain/catalog.toml`, `server/brain/README.md` and the layer folders `decisions/`, `invariants/`, `learning/`, `log/`, `senses/`, `thresholds/`) moves to `[public]` in `tools/git/public-manifest.list` (Nadav, 26/11): the chunk engine it described is already published. The 18 tests that were private only because they read these files left the private list too. `docs/brain-memory-rules-3064.md` and the `brainreport` tests stay private. Manifest only; no product code changes.
- **A storage-location path reaches `Path`/`mkdir`/`is_dir` only after `_inside_allowed`** (#4178, Fixed; patch): `apply_mount` and the local branch of `test_connection` take `realpath` of the stored mount point and refuse it (FAILED in Hebrew, a one-line log, no directory created, no mount run) unless it is inside `data_dir`, `/srv`, or a real mount point that is not under a system tree -- the same roots `local_path_problem` permits at creation, now also when the path is used. This is the code answer to CodeQL `py/path-injection` alert 1204 (the same alert 789 was dismissed and came back when the lines moved). `mount()` and `df()` are not guarded: their callers are. Three existing tests moved their fake mount point under `data_dir` (`test_storage_log_3949`, `test_storage_params_2468`); `/mnt/smb` and `/mnt/loc\nINJECTED` are outside every root.
- **Every initramfs build writes the list of the packages it ships, and a non-free package nobody declared stops the build; the USB stick and the ISO ship the list, and `THIRD_PARTY_NOTICES.md` covers `firmware-amd-graphics`** (#3077, Fixed; patch: a build gate and documentation, nothing the operator sees). `firmware-amd-graphics` is on the stick on purpose (#1937, the HP 6005 Pro's Radeon needs its microcode for KMS; it is not from #2876, so it stays) but had no list and no notice. New `tools/license_manifest.py` (run by `build_initramfs.sh` after the licence copy): `usr/share/doc/licenses/packages.tsv` (name, version, section, license ids, from dpkg and the copyright file), and exit 1 for a package of a `non-free` section that `tools/nonfree-declared.txt` does not name, or whose section is empty. `build_usb_clone.sh` writes it beside the image (`imagesrv-usb-<version>-packages.tsv`) and refuses an initrd without it; `build-iso.sh` does the same at the ISO root (`imagesrv-live-packages.tsv`). Section F of the notices gets the two AMD ids as Debian's copyright file states them. **Not verified here:** a full build (needs Debian 13 and root); the three declared packages are the non-free ones the build is known to pack, so a build that packs another non-free package will now stop, by design. Test: `tests/test_license_manifest_3077.py`.

## [v0.100.2] - 2026-11-26

- **The server texts name the "הגדרת רשת הפצה…" button, not a "רשת הפצה" tab that does not exist before setup** (#4026, Fixed; patch): the unconfigured-deploy-network hint (`GET /net/deploy`, the health row) and the health row of a deploy NIC that vanished. A text change only.
- (#3099): `tools/lab/vm-it.sh` documents why the `pytest.log` redirect is not under sudo (`# shellcheck disable=SC2024` with a reason), so `shellcheck --severity=warning` exits 0. No behaviour change.
- **A drawer that fails because the server went silent past the receiver's wait ceiling is `cause=network`, not `unclassified`** (#3844, Fixed; patch): the message "השרת לא ענה במשך N שניות" does not paint the disk, the console and the cloner screen say "הרשת נפלה", and K9 says `NETWORK`. No new wait threshold; kernel evidence still wins.
- (#3753): the approved unified-GUI mockups of 12/11 (`docs/design/mockups-1112-gui-unified/`, incl. `06-bay-states-*.png`) are in the repo; the code of that branch (`lcbay.c` etc.) is not.
- **A view-only console is not disconnected while a round runs** (#2874, Fixed; patch): the page reads `GET /room` in the last minute before the idle limit and, in view-only, once a minute, so the server does not revoke the cookie under it (a hidden tab polls nothing, #2414) and a round that ended there ends the view-only (the regular idle logout). No round: the regular logout, unchanged. No server change.
- **On Hyper-V the clone stick page says it is not supported** (#2693, Changed; patch: no new screen or button, one message instead of one): when `systemd-detect-virt` says `microsoft` the page shows "ב-Hyper-V אין תמיכה במקל — להעלות דרך הקונסולה" instead of the sync button, `GET /usb-stick` returns `state: unsupported` without scanning and `POST /usb-stick/sync` is refused 409 `usb_stick_unsupported`. A metal server, ESXi, another VM, or a platform that could not be detected behave as before (no guessing). The hint under the empty page no longer offers a Hyper-V pass-through disk.
- **The deploy network's chunk stream carries the server's source address, so a receiver takes packets from the server only** (#1079, #2485, Security; patch). `session.chunk.source` (the IPv4 of `--server-url`, none when it is a hostname or loopback) is now sent in hello (`chunksend.source_of`), and `chunkcast send --from` binds the sender to it. Until now the receiver read the field but no server sent it, so it took any source.

## [v0.100.1] - 2026-11-24

- **The agent's progress report is valid JSON when a drawer's file disappears while it is being read** (#4095, Fixed): every optional file of the report is read once; an absent value is omitted or null, where `"rejoin":` used to go out with no value.
- `tools/iso/esxi-install-test.py` waits through an empty first screenshot (#4094, tooling; Fixed).

## [v0.100.0] - 2026-11-24

- **The end-to-end simulation covers the late drawer of the chunk engine** (#3546, Fixed; patch: a test tool only): new phase 9c, two cloners and three drawers, one drawer late (its `chunk-pass` lacks chunk 0 of a 3-chunk partition). The server's engine (the sender is `simsend`, like phases 9 and 9b) answers it `fetch` of exactly that range, the HTTP Range the drawer downloads equals the source file's range, the journal holds one `chunk_repair` with `multicast=0`, the server's `chunk_ledger` holds every chunk of every drawer (`written=N/N`), and the round closes 3/3. Phases 9 and 9b only cover a receiver that got everything (`SimMachine._chunk_wave` fails the run on a `fetch`). The 403 of the deploy user at the agent port was already fixed by ac35e5725 (#3223); `--sender-simulate` switching the chunk engine off is gone with #3173 (the simulation no longer passes it). Side finding: #3803 (`--rate-cap` of a tiny partition is refused by `chunkcast`).

- (#4029, tooling; Added): `tools/iso/esxi-install-test.py` installs an ISO on the lab's ESXi in one command, the way a person does (UEFI, GRUB, the live GUI typed with `govc vm.keystrokes`, one key per call, every screen proved from the screenshot's rail, the reboot onto the installed disk), then reads `/api/console/health/live` and exits 0 only when the version was read and equals the ISO's. It needs `govc` and `esxi.env` (only its `GOVC_*` lines are read) and no SSH to ESXi, and it deletes only the `eit-` VM it created. Step 11 of the release chain points to it.
- (#3870, tests only): the chunkcast rig's `free_port` hands out a block P..P+3 below the kernel's ephemeral range, locked per process in `/tmp`, so a parallel run cannot lose its data or control port to another socket. Loopback packet loss under load is a separate cause and is not touched.

## [v0.99.0] - 2026-11-22

- **A machine with no EDID (behind a KVM switch) comes up at 1024x768, not 800x600 or 640x480** (#2876, Fixed). The agent's GUI draws on fb0, whose size the kernel picks; with no EDID the connector lists only the kernel's fallback modes and fb0 came up under 1024x768. Now, when fb0 is under 1024x768 and the connector has no EDID mode of 1024x768 or more (no preferred mode, or a small one such as DP's no-EDID 640x480) and lists 1024x768, the GUI sets 1024x768 (60 Hz when listed) itself over KMS. A display that sent its EDID keeps fbdev exactly as before, and at 1024x768 or more is not even probed. No KMS, another DRM master or a refused modeset keeps fb0. The agent log says which, in one `native-gui: display: ... (#2876)` line. GRUB and the kernel command line are unchanged (#1663).
- (#3627, part 2; Added): the initramfs packs the LVM tools with device discovery and activation configured for boot without udev. The build checks the packed LVM binary's shared libraries.
- **One stick clones and installs a server** (#2062, Added; Nadav 23/10 and 12/11). The clone stick's settings get an eighth item, "התקן שרת ImageSrv על המחשב הזה". `tools/build_usb_clone.sh --server-iso <iso>` writes the server's install ISO, byte for byte, as a third partition of the stick (label `IMAGESRV_INSTALL`, iso9660, MBR type 83; partitions 1 and 2 do not move and the boot does not read it) and builds the stick's one initramfs with `--installer`, so the install needs no internet and no second stick. The button does not reboot and erases nothing: behind a red confirmation with the focus on "ביטול" (no typed word, #1270) the agent closes the clone screen and execs the live installer of #1190 with that partition read-only on `/cdrom`; the disk is chosen on the installer's own screen and erased only after its red "החל התקנה". The medium is the stick the machine started from, never a disk that carries the label (#2431), so the stick is the disk the engine refuses; the dialog opens only on positive evidence (one partition, iso9660, the mount read back from `/proc/mounts`, `imagesrv-iso.json` with a version, the installer in the image) and shows the version it read. The build refuses an ISO that is not ours, a lab ISO, another release's ISO and an initramfs without the installer, and reads partition 3 back from the image against the ISO's sha256. `imagesrv-usb.json` gets `install`. Nine settings items are drawn in the height of eight (`DCUI_MAX_ITEMS` 9). `tools/usb/stick-install-test.py` installs a server from the stick in QEMU to `state=done` -- the stick's own kernel and initramfs, the button pressed through the monitor -- and compares the stick's partitions 1 and 3 afterwards (first run 12/11, TCG: 20 minutes, PASS). **Not verified on metal** -- see the PR.
- **Restore can update the machine's UEFI security database (Microsoft's signed db) as part of preparing it** (#86, Added; PR #3900). On by default, with an off switch in Settings › Cloning and distribution (`secure_boot_db_update`).
- **One disk name on every screen, and an 'elapsed' time on the cloner that matches the room screen** (#2980, Fixed; PR #3049). A restore on a build machine says "the computer's disk", not an unmapped SATA port.
- **The CRC-warning threshold is gone from the server and the console** (#2861, Removed; PRs #3926, #3931). The USB stick part shipped in v0.98.1.

## [v0.98.1] - 2026-11-22

### הוסר
- (#2861, part 3 of 3; patch): מסך ההגדרות של הדיסק-און-קי כבר לא מציג את סף אזהרת ה-CRC, ושדה `crc_warn_threshold` הוסר מ-`settings.json` ומהתשובה של המקל (`agent/lib/usb/usbset.sh`, `usbclone.sh`). דיסק-און-קי ישן שעוד שומר את השדה ממשיך לעבוד, והשדה פשוט מתעלמים ממנו. ב-PR #3934, ‏Closes #2861.

## [v0.98.0] - 2026-11-22

> גרסת המכללה (22/11/2026). הקובץ לא נחתך מאז `v0.75.1`, ולכן הסעיף הזה מכיל את כל מה שהצטבר בין התגים הפנימיים עד `v0.98.0`. הפריטים לפי קטגוריה, בסדר שבו נרשמו.

### נוסף
- (#3977, part; patch): the wave rate of the chunk engine (K8) reads two inputs it did not get when the old sender was removed (#3173). (1) The goodput of each cloner: `wave_rates.stream.chunk.goodput` keeps what a cloner's drawers made durable in the first passes, per drawer and second, and before a climb `chunk_rate.adjust` compares the rates that were tried over the same stream -- a rate above the best at which no cloner of the wave wrote more than 3% more stops the climb (`chunk_peak`). (2) The rate a cloner fell at: a cloner the server lost in a first pass (`rate_outcome.away_macs`) is remembered with the rate asked (`brain_decisions`, K8 `CLONER_DROP`); two falls that no later clean wave refuted are a wall, and a wave with that cloner goes out one step under it (`chunk_unsafe`) until three clean waves spend it. Both only hold or lower the rate, and not measured is no decision. **Shadow by default** (owner 21/11: three rounds in shadow, then one enforced, each checked): the new setting `brain_rate_inputs` (`off` / `shadow` / `enforce`, `POST /api/console/settings`, admin only, no row on the settings screen) -- in `shadow` every verdict is a `brain_decisions` row with `mode=shadow`, the rate without the input (`aimd_bps`) and the rate with it (`would_bps`), and the wave goes out at the AIMD's rate; `enforce` moves the rate; a fall is remembered in both. New module `server/brain/rateinputs.py`; thresholds in `server/brain/catalog.toml` (LR27, LR28, `T-GOODPUT-*`, `T-UNSAFE-*`), all estimates, untested on metal. Not built: the per-GB repair input and the receive-buffer guard of the same issue.
- (#3815, part 2): the B59/RX_LIMIT evidence (`server/brain/rxlimit.py`) carries the card's `rx_bytes`, `ring_rx`/`ring_rx_max`, the pause-frame counters (`tx_xon`, `tx_xoff`, `rx_xon`, `rx_xoff`) and the pause setting (`pause_rx`/`pause_tx`: on/off), kept by `wavesense.numbers`; a sense the driver did not say is `unmeasured`, never 0 or "no pause". Evidence only: no threshold, the verdict does not move. Not here: K7 evidence, `rx_bytes_per_s`, the metal check.
- (#3815, part): the wave senses (`wavesense.sh`, `server/brain/wavesense.py`) also carry the card's `rx_bytes` (sysfs), its pause-frame counters (`ethtool -S` `{tx,rx}_flow_control_{xon,xoff}`) and its pause setting (`ethtool -a`), since the wave began; a driver without them says null, never "no pause". Evidence only, no threshold and no behaviour change; the K7/B59 evidence fields and the metal check are not in this change.
- (#2547): Capture can shrink ext4 and single-device btrfs Linux partitions on RAM snapshots for restore to smaller disks.
- (#3110): `tools/git/sync-ic-main.sh` makes whoever merged to `main` push it to `/srv/ic.git` on the testrunner (fast-forward only, no `--force`) and read the SHA back; exit 0 only when it matches `origin`, 1 on a gap, 2 when it could not check. `--check` only compares.
- (#3816): the agent reports what `drawer_tune` chose (decode, nice, O_DIRECT, live drawers, CPUs) in `senses.tune`; the brain records it in shadow as `K17/DRAWER_TUNE`. No new threshold, no behaviour change.
- (#3514): Chunk receivers report packet loss by group. The brain records a shadow FEC policy per wave. Explicit lab mode supports XOR repair with BLAKE3 verification.
- **A new time/threshold constant in `server/rounds/` or `server/brain/` with no row in `server/brain/catalog.toml` now fails a test** (#3818, Added; patch: a test only, nothing the operator sees). `tests/test_brain_const_gate_3818.py` finds, by AST, module-level numeric names ending in `_S`, `_MS`, `_MBPS`, `_PCT` or `_MAX`, and fails on one that is neither cataloged (file + symbol) nor in a frozen list of the 50 that existed (#3817, #3820 move them). The list only shrinks. Refs #3653.
- **The #3818 gate now sees constants assigned as a tuple** (#3932, Fixed; patch: a test only). `A_S, B_S = 1, 2` was invisible to the scan; it now counts when the tuple lengths match. Nine such constants (`ask.py`, `joiner.py`, `route.py`, `chunksend.py`, `room_names.py`) join the frozen list once, on purpose (47 to 56), and leave it as #3817 / #3820 catalog them.
- **The cloner draws the PCI-bus banner the brain decides: on the wait screen and, while cloning, between the metric cards and the destinations table** (#3776, Added; Refs #3776). Wording (a) of the mockup Nadav approved on 19/11 (`docs/design/mockups-1119-pcibus`): "the network card sits on an old bus (PCI) -- the speed is limited and the cloning will be slow, a PCIe card is recommended". When the link is also low (the #3663 banner) it is ONE banner that names both, never two stacked. The agent carries `link_verdict.bus_banner` as `nic_bus=<0|1>` (`nic_bus_banner_record`, a record of its own: `nic_link=` keeps its shape); the screen draws on 1 and holds no threshold. `sb_nic_banner` is now shared by `screens_standby.c` and `screens_cloner.c`.
- **The hello carries the bus of the active network card (`nic_bus`: PCIe link speed and width, conventional PCI, or unknown), the console shows it in the machine's details, and a new shadow rule `K-NICBUS` recommends a banner and a per-machine ceiling learned from the chunks that machine abandoned at different send rates** (#3776, Added; shadow: no rate changes and no banner on the cloner screen, which waits for an approved mockup). Not read is `unknown`, never PCIe; there is no fixed threshold in the code.
- **The brain judges the four proven SMART counters (5 / 187 / 197 / 198) in shadow: above 0 or rose since the previous round, and a counter that was not printed is "not known", not "fine"** (#3566, Added; patch: nothing the operator sees -- the colour on screen does not change). New `server/brain/smartgate.py`; `diskcolor.decide` calls it only for a disk the table already coloured green, and records `K3/SMART_GATE` (`GATE_ORANGE` / `GATE_NOT_KNOWN`, mode shadow) when it would colour it otherwise. `agent/lib/data/disk-rule.tsv` is unchanged: a green disk turning orange or grey (a Samsung 860 EVO prints no 197/198) is Nadav's decision. Refs #3566.
- **K-WRITE's base uses each drive's own write floor, so an HDD is not held to the SSD floor** (#3828, Fixed; patch). With `hdd_support` on, `writerate.judge_base` applied the global floor (74MB/s) to a `rotational=1` drive whose own expectation (K-FLOOR, half the median of its waves) was ~7MB/s, so `--write-kbps` stayed 592000 while the disks wrote 17-46MB/s (LabRoot 19/11). New `hdd_policy.disk_floors` asks `floorrule.judge_floor` per drive (the server already has `rotational` in `net_devices.disks_json`; no new agent field), `ChunkEngine._write_base` passes the result, and each drive gives max(its floor, check x 0.9) with the slowest setting the pace. An SSD keeps the global floor, unchanged. The K-WRITE evidence carries both: `floor=` (global) and `floor[serial]=` (the drive's). Based on #3822 (`fix/3822-clamped`, on #3809 and #3772), same file. Not changed: the `max(write_floor, ...)` after K8's loop in `_ruled`, and the wave-start path (`_start_rate`).
- **K8's answer, the wave-start path and K3's prediction are bounded from below by the lowest own floor of the wave's drives, not the global floor** (#3830, Fixed; patch). `ChunkEngine._ruled` applied `max(write_floor() * 8000, K8's answer)`, which put an HDD's `--write-kbps` back at the SSD floor after #3828 had given it its own. Now `_ruled` uses the lowest floor among the counted drives (`hdd_policy.disk_floors`), `_start_rate` passes the per-drive floors to `left_out`, and `probe_write_kbps` (K3, `waveeta._rate_cap`) takes them too. No new number; an SSD-only wave keeps the global floor. Based on #3829 (#3828). Not changed (not verified either way): `--rate-min` in `writerate.bounds` still uses the global floor (`min(floor, write_kbps)`).
- **K-WRITE's base uses each drive's own write floor, so an HDD is not held to the SSD floor** (#3828, Fixed; patch). With `hdd_support` on, `writerate.judge_base` applied the global floor (74MB/s) to a `rotational=1` drive whose own expectation (K-FLOOR, half the median of its waves) was ~7MB/s, so `--write-kbps` stayed 592000 while the disks wrote 17-46MB/s (LabRoot 19/11). New `hdd_policy.disk_floors` asks `floorrule.judge_floor` per drive (the server already has `rotational` in `net_devices.disks_json`; no new agent field), `ChunkEngine._write_base` passes the result, and each drive gives max(its floor, check x 0.9) with the slowest setting the pace. An SSD keeps the global floor, unchanged. The K-WRITE evidence carries both: `floor=` (global) and `floor[serial]=` (the drive's). Based on #3822 (`fix/3822-clamped`, on #3809 and #3772), same file. Not changed: the `max(write_floor, ...)` after K8's loop in `_ruled`, and the wave-start path (`_start_rate`).
- **K-WRITE says when the floor beat the measurement** (#3822, Fixed; patch: the decision is unchanged, only its evidence and reason). When the slowest counted disk x 0.9 is below the floor, `judge_base` adds `clamped=floor` and `measured=<N>MB/s` to the evidence and the reason says "the floor (74MB/s) beat the measurement" instead of "not below the floor". The verdict stays `PACE` and `--write-kbps` is the same number. Based on #3809 (which rests on #3772), same file.
- **`--rate-cap` the brain decides never exceeds what `chunkcast` accepts** (#3803, Fixed; patch). `writerate.grow_cap` multiplied the wire rate by (uncompressed bytes / file bytes), so a tiny file gave 434,793,089 and `chunkcast send` refused it (exit 2, `bad option '--rate-cap ...'`) and the wave failed. The result is now bounded by `writerate.CHUNKCAST_RATE_LIMIT` (100,000,000, the bound in `agent/chunkcast.c`; a test reads it from there), and the decision records `cap_limit=` in its evidence when the bound was reached. In the real images measured on LabRoot (19/11) the ratio is at most 4.3, so this was not reachable there.

- **The brain records the image-preparation ceiling (F2) and the build-machine relay timeout (F3); the code keeps the values as a starting point** (#3817, Changed; patch: shadow, the same values, 300 s + 1 s per 10 MB / 30 s). New `server/brain/ceilings.py`, rules `B3817a` (one `brain_decisions` row per image preparation, wave or pull: bytes, base, rate, ceiling, applied ceiling, `agree=`, source) and `B3817b` (one row per direct round at open: `timeout_s=`, source), both `estimate:` with where the number came from, not a bare number. `indexprep.CEILING_BASE_S` / `CEILING_FLOOR_BPS` and `directchunk.RELAY_TIMEOUT_S` stay in the code and are the brain's input (no parallel copy); `MAX_UPLOADS` is a resource guard, not a decision (group C). Catalog items `B3817a` / `B3817b`. Not built: the code does not take the ceiling from the brain -- that is the enforce step (#3563).
- **The brain decides what to answer a cloner that reported a pass (S14: receive / fetch / done / wait); the engine builds the answer** (#3659, Changed; patch: the same answers, compared with a verbatim copy of the old `_answer` over a grid). Part of `K-REPAIR`: every non-wait answer is a `brain_decisions` row once per (wave, machine, answer, pass); no decision = wait. S17 (the carousel) was already the brain's (`brain.carousel`, `brain_carousel` off) and is only mapped in the catalog.
- **The brain decides the repair routing (S10), the cap (S11) and "slow, not failed" (S12); `repair.py` only cuts ranges and `chunksend` hands the plan over** (#3659, Changed; patch: the same 2 / 5 and the same formula). New `brain/repairrule.py`, rule `K-REPAIR` (shadow): every repair plan (partition x round) is a `brain_decisions` row with its evidence. `THRESHOLD` and `MAX_REPAIRS` are removed from the code, not aliased; a disk still missing after the cap still fails (principle 5). `brain_peer_mode` and `brain_carousel` stay off.
- **The brain decides what the automatic learning writes to the settings (S37); `tuning.py` only gathers the evidence and executes** (#3655, Changed; patch: the same numbers 2 / 0.5 / 1.5 / 3, still only upward). New `brain/learnset.py`, rule `K-LEARN` (shadow): every decision is a `brain_decisions` row BEFORE the write and its outcome (`written: learning_changes#N`) after it; no decision = no setting changes. `FLOOR_OF_MEDIAN`, `MAX_STEP` and `MODEL_OUTLIER` are removed from `tuning.py`, not aliased.
- **The brain decides the write floor of a disk and an HDD's expectation (S34); `writefloor.py` and `hdd_policy.py` only gather the facts and execute** (#3655, Changed; patch: the same numbers 50 / 20 / 0.5 / 10). New `brain/floorrule.py`, rule `K-FLOOR` (shadow; every per-disk decision is a `brain_decisions` row). The constants moved there and were removed from the two files, not aliased. No decision = the solid-disk floor.
- **The brain decides `--write-kbps` (S3) and the feedback's bounds (S4); the engine only gathers the facts and writes the flags** (#3655, Changed; patch: the same numbers). New `brain/writerate.py`, rules `K-WRITE` and `K-RATE-BOUNDS` (shadow, every decision a `brain_decisions` row with its evidence). `chunksend.WRITE_MARGIN` / `FEEDBACK_MAX_FACTOR` and the second copy `chunk_rate.WRITE_MARGIN` are removed, not aliased. No decision = the floor, and the feedback pinned to the rate asked.
- **The brain decides whether to run the live cable test (A10) and whether the cloner draws the "slow link" banner (G2); the agent and the GUI only execute and show** (#3663, Changed; patch: the same thresholds, 1000 for the cable test and 100 / below the card's maximum for the banner). New `server/brain/linkverdict.py` (rules `K-CABLE`, `K-NICBANNER`, shadow, recorded in `brain_decisions` when a machine's verdict changes). The hello's `nic_link` now carries the facts (`carrier_changes`, `carrier_first`, `cable_tested`) and the answer carries `link_verdict`. `cablelive.sh` lost its threshold and its counter comparison and runs only on `RUN`; `screens_standby.c` lost its `<= 100` and draws only the flag (`nic_link=` field 4). No verdict = no cable test and no banner. One safe addition: no cable test while ANY room round is live on the server, not only when this cloner's own answer carries one.
- **The brain decides the limits of a completion (K-FILL, A27); the agent's constants are only "no decision", and it says when it used one** (#3659, Changed; patch: nothing the operator sees -- the values are the ones the agent already had). `NF_BAD_MAX` (3), `PF_SPEED_BPS`/`PF_SPEED_S` (1MiB/s, 30 s) and `FILL_WORD_S` (6 s) now come from `fill.limits` (`server/brain/fill.py`): one `K-FILL`/`FILL_LIMITS` row per (wave, drawer, partition) in `brain_decisions` (shadow by default), and in `enforce` `fill[serial]` carries `bad_max` and `word_s`, `peer_fill[serial]` carries `speed_kibs` and `speed_s`. No decision (shadow, an older server, a plan that is `PASS`/`NONE`, a word that is not a whole number in range) = the agent's own constant, and the agent log names it ("no word from the brain for: ...", "no decision: neighbours first, then HTTP"). `NF_CAP_MAX_MIBS` (100MiB/s) no longer clips a word: it applies only when there is none, and the ceiling over a word is the brain's `CEILING_BPS`. `word_s` takes effect from the next measure. Refs #3659 (does not close it: S10-S14, S17 and S16 are other PRs; the metal run is `needs:metal`).
- **The GUI takes a disk's verdict and no longer works it out; a machine with no server gets it from the agent, from the same table** (#3666, Changed; patch: the same colours and words). `native-gui/src/disk_rule.c` lost its table, its sentences and `DiskFacts`: it takes a delivered verdict (colour, source, target, reason, sentence). The room takes the server's (`room_drawer_rule=` field 7 is the sentence); the local clone (no server, no brain) and the cloner's waiting screen take `lc_rule=` / `cdisk_rule=` from `agent/lib/smart/diskrule.sh`, which applies `disk-rule.tsv` (packed into the initramfs) to the facts the machine holds. No verdict = "not checked" (grey), never green, even if the SMART field says ok. Refs #3666.
- **The brain decides the ceilings of the waiting-screen write check (A15); the agent applies them** (#3672, Changed; patch: the same values, 300 / 60 / 10 seconds). New `server/brain/idleceil.py` (rule `K-IDLE`, shadow, one `brain_decisions` row per machine and per change): the hello answer of a cloner carries `idle_ceilings` (`busy_wait_s`, `upload_s`, `kill_wait_s`). `idlecheck.sh` / `idlegate.sh` / `idlerecover.sh` read them through `idle_ceilings_refresh` (a whole number 1..3600, else the value of today: no decision = what the agent loaded). Not touched: a busy disk is still never written and a round under test is never cut -- the ceilings say how long to wait before refusing a disk by name.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.13 -> 14.14. Refs #3666.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.14 -> 14.16. Refs #3666.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.17 -> 14.18. Refs #3666.
- **The brain classifies a disk's colour (K3/DISK_COLOR), from one table** (#3666, Changed; patch: nothing the operator sees -- the colours and the words are the ones approved). The colour of a disk was decided in four places (`disk_rule.py`, the console, the GUI and the agent). The table is now one file, `agent/lib/data/disk-rule.tsv` (group (c) of #3653: a fixed policy and hard safety -- a red disk is not written; not weakened), and `server/brain/diskcolor.py` applies it, records the classification as a decision on the disk in `brain_decisions` (RED / YELLOW / ORANGE / GREEN / NOT_CHECKED, the reason in Hebrew, the evidence -- a fact not read is `null`, not `false`) only when it changes, and hands the colour, the source/target permissions and the reason (the sentence too) out ready: the room's `drawer_list[].rule`, the refusal to open a round and `GET /api/console/machines` (`disks[].rule`, new). The record depends on `brain_veto_mode`; the classification does not (`off`: a red disk is still red and not a target). Not moved yet, still sensors that feed it: the agent's SMART verdict (A7), F1 marks (A9, S39), failure escalation (S35), "learned" and heat (S36). Refs #3666 (epic #3653), which stays open.
- **The brain classifies a disk's colour (K3/DISK_COLOR), from one table** (#3666, Changed; patch: nothing the operator sees -- the colours and the words are the ones approved). The colour of a disk was decided in four places (`disk_rule.py`, the console, the GUI and the agent). The table is now one file, `agent/lib/data/disk-rule.tsv` (group (c) of #3653: a fixed policy and hard safety -- a red disk is not written; not weakened), and `server/brain/diskcolor.py` applies it, records the classification as a decision on the disk in `brain_decisions` (DISK_RED / DISK_YELLOW / DISK_ORANGE / DISK_GREEN / DISK_NOT_CHECKED, the reason in Hebrew, the evidence -- a fact not read is `null`, not `false`) only when it changes, and hands the colour, the source/target permissions and the reason (the sentence too) out ready: the room's `drawer_list[].rule`, the refusal to open a round and `GET /api/console/machines` (`disks[].rule`, new). The record depends on `brain_veto_mode`; the classification does not (`off`: a red disk is still red and not a target). Not moved yet, still sensors that feed it: the agent's SMART verdict (A7), F1 marks (A9, S39), failure escalation (S35), "learned" and heat (S36). Refs #3666 (epic #3653), which stays open.
- **The cloner's 100 Mb/s banner gets its record on a real cloner: the kiosk now has `IFACE`, and a record that cannot be written is a log line** (#3644, Fixed; patch; Refs #3612 #3277). `imagesrv-agent` gets `IFACE` by sourcing `net.conf` (a plain assignment) and `gui_parent` started `imagesrv-kiosk`, a process of its own, with `export SERVER MAC IP RUN_DIR LIB_DIR GUI_SCREEN` -- no `IFACE`. In the kiosk `nic_link_record` took its `_nl_iface_ok || return 0` and printed nothing, so `gui/state` never had `nic_link=` (100 and 1000 alike) while the hello, built in the agent, did carry the link and the server journalled `nic_link_low`/`nic_link_back` (cloner 1, LabRoot `472c2cf37`, 18/11). `IFACE` is now in the export line; `nic_link_record` returns 1 when it has no usable interface, and `cloner_nic_link` (`clonergui.sh`) replaces the `|| :` with a log line once per reason (`nic_link_record is not defined in this process`, or `no usable IFACE in this process`), still never freezing the drawers. The tests of #3277 ran the function in one shell with `IFACE` exported by the test, which is why they passed: the new `tests/test_nic_link_kiosk_3644.py` runs the agent process, the export line parsed out of `guiparent.sh`, and the kiosk wrapper parsed out of `build_initramfs.sh`. Not verified here: a cloner at 100 Mb/s showing the banner (`needs:metal`).
- **Uploading an ISO from the console works again: the console guard lets that one path carry `application/octet-stream`** (#404, Fixed; patch; Refs #404, which stays open for booting a machine from an ISO over the network). `iso.js` sends the ISO as the raw body with `Content-Type: application/octet-stream`; `fetch_guard` (#1633/#3005) allowed only `application/json` and `application/x-tar` on the console port (8081), so every upload from the browser got `415 body_type` before it reached `/isos/upload` (VM lab 17/11, `lab/vm-1114f` `890c1e3e2` and `origin/main` alike; with an `x-tar` header the rest of the path worked: 6GB with a matching sha256, a non-ISO and a wrong sha256 refused). The tests of the ISO tab missed it because they call the combined app, which has no guard. The exception is one entry of `PATH_BODY_TYPES`, keyed by exact `(POST, /api/console/isos/upload)`: no other path, not even the same one with a trailing slash, accepts `octet-stream`, and the Fetch Metadata/`Origin` checks apply to it as before. `docs/architecture/interfaces.md` (#1633 guard). Tests: `tests/test_iso_upload_guard_404.py` (reads the header out of `iso.js` and runs it through the real console app).
- **K3 learns the slow drive of a chunk wave also when its serial has spaces** (#3574, Fixed; patch). `ChunkEngine` journaled `chunk_write_behind` with the serial as a bare word and `waveeta._BEHIND` read it with `(\S+)`: the APS of cloner 2 (`t10.ATA     APS-SL3N-512 ... SICSD40302WL`) did not match, was never learned, the fast Samsung took its place, and the wave's ETA came out 54-55% under the real time (metal 17/11, RD2-2 and IN2-1). The serial is now a quoted JSON string in the line (`<wave> "<serial>" check=<N>MB/s wrote=<N>MB/s in=<wave> <state>`), so no character of a serial can end a field, and a line K3 cannot read is a WARNING with the event's name instead of a silence. **Not in this change:** a drive with no write history in a wave where another drive has one is still predicted as a normal ETA (K3 has no confidence marking to put it in; #3574 stays open for it), and `wrote=49` against the 42-43MB/s it sustains is #3295.
- **The server sends a library file with the sender's own reader thread by default** (#3535, Changed; patch: a default, nothing the operator sees). `chunklog.run_process` starts every `chunkcast send --file` with `CHUNKCAST_READER=thread` in its environment, unless the server's environment already has `CHUNKCAST_READER` (the operator's value wins, `inline` to go back) or `CHUNKCAST_AHEAD` (`thread` refuses it), and never for `--stdin` or `--device` (the build machine, a repair). `chunkcast` itself still defaults to `inline`. Metal 16/11 (LabRoot, cloner 2, `img_3fa17f`, partition 3, 17.8GB; `lab/metal-1116-r16/results.md`, `lab/metal-1116-r18/results.md`): p3 317/318/318/321 s with the thread, 326/328/328/330 s inline (n=4 each, -9.5 s, 2.9%, ranges do not overlap; one cloner, one disk model, one image). A forbidden combination the operator made (`READER=thread` with `AHEAD`) is a visible failed wave (the sender exits 2), not a silent fall to `inline`. `docs/architecture/interfaces.md` (`CHUNKCAST_READER`). Test: `tests/test_chunk_reader_default_3535.py`.
- **The server sends chunk waves in the mixed order by default** (#3522, Changed; patch: a default, nothing the operator sees). `ChunkEngine` now passes `--order mixed` to every `chunkcast send` it starts, completion passes included, with nothing set; until here it passed `--order` only when `IMAGESRV_CHUNK_ORDER` existed, so every ordinary wave went out in file order. Metal r14 (16/11): file order 464/469 s, `mixed` 388/390 s, udpcast 429 s. The order comes from the environment (`IMAGESRV_CHUNK_ORDER`, as it is: a wrong value is refused by the sender and the wave fails by it), else the setting `chunk_order` (`mixed` or `seq`, not on the settings screen; any other value is the default and a log line), else `mixed`. A build machine's direct send is unchanged (its own `chunkcast send --stdin` / `--device` commands carry no `--order`). Tested: a drawer that joins in the middle of a mixed pass is completed whole by a second mixed pass and over HTTP, scattered lacks are filled from neighbours (`neighborfill`, `peerfill`), and a whole wave with a real server, `chunkcast` and agent sends `--order mixed` in every pass.
- **Shadow-to-enforce gate: a measurement per rule, no transition** (#3563, Added; patch: an internal read-only tool and one endpoint, no new screen). New `brain/shadowgate.py` and `GET /api/console/brain/shadow-gate` (admin): per rule in `brain_decisions`, the independent samples (rows of one wave are one sample), the agreement (`matched = 1` over decisions with `matched` set) and `READY` (ready for canary) / `NOT_READY` (`few_samples`, `low_agreement`) / `NOT_MEASURED` / `ENFORCE`. **A decision with no `matched` (no `outcome`, #3750) is not agreement**: it is in neither numerator nor denominator and is counted as `unmeasured`. The two thresholds are settings (`brain_gate_min_samples`, `brain_gate_min_agreement`); their start values 30 / 90% are an estimate, not measured. `READY` is a recommendation: nothing moves a rule to `enforce`. Not built: canary, rollback, replay; and no check of wave time or failure rate.
- **The catalog lists `SMART_WARN_S`, `TOP_GBPS`, `CEILING_MBPS` and the `wiring_net_margin` default** (#3820, Added; patch: catalog rows only, no value and no behaviour changes). `T-SMART-WARN` (300 s) and `T-CEILING-MBPS` (1.5 -> 140 is an estimate, so the whole row is `estimate`, not `measured`) are `source = "estimate"`; `T-TOP-GBPS` (6.0, owner 17/11, #3591) and `T-NET-MARGIN` (1.1, coordinator 18/11, "not a measurement") are `source = "decision"`. Refs #3653.
- **A local clone of a dying disk keeps a map of what it could not read, asks for it again, and stops when the disk goes** (#2527, Added; Nadav 15/11: part of v1). The rescue read (#2017) was `busybox dd conv=noerror,sync`: sectors it could not read were zeros and a count, with no address, no second ask, and a disk that vanished mid-copy would have been zeros to the end. It is now `agent/rescuecat.c` (`rescuecat read`): the same O_DIRECT read, a bad unit asked once in the first pass, every unread range in `rescue.map` (start, length, errno; `# complete` ends a whole map -- a map without it is no evidence), and a disk that stops answering (a device error, or 64MiB unread in a row) ends the read short with rc 4 so every target fails by name. After the stream `lc_rescue_retry` runs `rescuecat retry`: the unread units again, round after round (3 rounds, 600 s at most), a unit that reads is written into every target and leaves the map. The map is kept beside each target and the first ranges go to the log. The status bar says "מנסה שוב סקטורים שלא נקראו (סבב X מתוך N)" in grey while it runs (`lc_retry=`, `rescuecat retry -P`; Nadav 15/11: the status bar's own line and dot, no new component); the rest of the screen is unchanged. Not covered: capture to the server (`capture.sh`) has no rescue mode, and the first pass is still in disk order. `rescuecat` is compiled in `build_initramfs.sh`.
- **The brain's long-term memory on the existing pages** (#3185, Added; Nadav 14/11: every piece of knowledge lives on the page of its entity, the journal is events only). Disks page: a "trend" column and a disk card that opens from a row (overview, SMART over time, writes, history). Machine drawer: "collected data" as a summary with the raw rows folded behind "5 latest samples", "what was in the slots", and the brain's decisions in the history with their outcome (an unknown outcome is shown as unknown, never as done). Rounds history: a "rate and loss" column and a row that opens to a summary. The drawer tabs after the overview are `.page.drw` again, so their timeline has its design. One static `?v=`: 13.41.
- **Cloner and build machines are named by number; "keep on" powers off the rest** (#3123, Added; Nadav 14/11). In a cloner or build group the operator types a number (1-99) and the server sets the name: `cloner-3` is stored (the hostname stays ASCII) and shown as `משכפל-3`; a build machine becomes `build-3`, shown as `בנייה-3`. A taken number is refused in every registration path, and a role change keeps the number and changes the prefix. Machines registered before keep their names; there is no migration. `GET /machines` and `GET /room` carry `number` and `display_name`. `POST /api/console/room/keep-on` (admin) and `keep_on` on `POST /room` keep the chosen cloners on, by name or number, and ask the rest to power off through the agent; a machine in a live wave or copying locally is never powered off, a list that cannot be read powers off nothing, and the journal says who was powered off and why. Console static `?v=` 13.40. Not in this change: the keep-on window in the room page (needs a mockup) and the agent screen, which still shows the technical name.
- **Free scanners in the public CI** (#3093, Added). OpenSSF Scorecard, zizmor, OSV-Scanner, actionlint (blocking) and Lighthouse on the console and the monitor page, each new action pinned to a full SHA. `tests.yml` uploads coverage to Codecov from the 3.13 shard, with `continue-on-error`, so it never colours `pytest (3.12)`/`pytest (3.13)`. The existing workflows are not pinned yet (#3087).
- **lychee and first-interaction in the public repository** (#3097, Added). A weekly link check of `README.md` and `docs/**/*.md` (the report is in the run summary; three hosts that answer 403 to bots are excluded by name), and a bilingual greeting on a first issue only. No published workflow uses `pull_request_target`, and a test holds it.
- **A nightly scan of the private main on the testrunner, and a pre-commit hook** (#3101, Added). gitleaks, Semgrep CE, zizmor, actionlint, Grype, ruff and shellcheck on a fresh clone of main at 03:00, deferred while a gate holds the lock; the summary says new, existing and resolved, and a tool that broke is "not scanned", never "resolved". `tools/git/install-hooks.sh` turns on `tools/git/hooks/pre-commit`: gitleaks on the staged diff (missing gitleaks blocks the commit), placeholder markers in files that would be published, ruff and `shellcheck -s busybox` on `agent/`.
- **Sanitizers and cppcheck on the agent's C, and shellcheck with the busybox dialect** (#3102, Added). A public-only job builds `fanout.c`, `lldpsniff.c`, `hivewrite.c`, `monitor.c` and `uevent.c` with ASan and UBSan through a gcc wrapper and runs the tests that use them; cppcheck 2.13.0 fails on a finding outside the baseline. `shellcheck.yml` uses the official 0.11.0 binary (sha256 checked) with `-s busybox` for the agent's files. The product build is not changed.
- **mutmut, AFL++ and Syft/Grype/debsecan scripts for the testrunner** (#3103, Added). Lab tools only: mutation testing of the guards, a fuzz harness for the LLDP parser, and a scan of the packages an ISO installs. Nothing in the product calls them.
- **The public repository gets a code of conduct** (#3089, Added). Owner's decision, 13/11. `docs/public/CODE_OF_CONDUCT.md` reaches the public tree as `CODE_OF_CONDUCT.md` through `public-overlay.sh`, and it is scanned there like the other overlay files. The private one stays private.
- **A bug report waiting for details is closed only after it was asked and nobody answered** (#3089, Added). `.github/workflows/stale.yml` runs in the public repository only, on issues labelled `needs-info` only: a notice after 14 days with no reply, and a close 7 days later. The message says to reply and the report is reopened. A reply resets the count. PRs and confirmed bugs are never touched.
- **`docs/README.md`: one entry page for the documentation** (#3089, Added). One line for each main document under `docs/`.
- **The public repository takes bug reports through one bilingual form** (#3076, Added). Owner's decision, 13/11: the public repository accepts bug reports from outside only, through `.github/ISSUE_TEMPLATE/bug.yml`. Each field is in Hebrew with English below it: version, kind of machine, what was expected, what happened, log or screenshot. Blank issues are off, and `config.yml` points vulnerabilities to `SECURITY.md`. The form comes from `docs/public/ISSUE_TEMPLATE/` through `public-overlay.sh`. README and `docs/public/CONTRIBUTING.md` say the same.
- **Boot timings from the initramfs (`up=`) are stored and shown in the console** (#2830, Added). `agent/init` has always sent `up=init:..,modules:..,nic:..,link:..,dhcp:..[,gui:..]` with the `agent-net` crumb, but the server only wrote it to the uvicorn log, so without SSH or the server's disk nobody could read it. Now every boot with a valid `up=` is one row in the new `boot_marks` table (seconds of `/proc/uptime` as the machine measured them; NULL = the point was not reached, never 0; a malformed value drops the whole list; a crumb refused by the identity check leaves no marks; the same list twice is one row; 20 per machine, 90 days). `GET /api/console/machines/{mac}/data` returns `boot_marks` (`net_s` = when DHCP answered, `took` = each stage from the previous mark), shown in the machine drawer as "זמני עלייה (initramfs)". No journal event: one line per boot of a whole class would flood it. Time to hello is not in `up=` and is still `boot_step_times`. Static `?v=` 13.08 -> 13.09.
- **Computer name per disk in a cloner-room round** (#2786, Added; approved mockup PR #2788). The "התחל סבב" window gets a "שמות מחשב" section: a switch (off = the image's name stays), "תבנית" (prefix, optional instructor disk `-INS`, students `-01`…) or "פרטני" (a name per disk), and a live preview in one order: cloner by the number in its name, then SATA 0, 1, 2. The round does not open on a name longer than 15, a character Windows and Linux do not both accept, an all-digit name, or an empty per-disk field; a refused character never enters the field (the short line says why), and the prefix is capped while typing to 15 minus the longest ending of the round. An image with Windows and Linux asks which side gets the name. The server validates the same rule (`hostname_rule.computer_name_refusal`, 400 in Hebrew), stores the name per `(mac, port)` on the round (`room_rounds.hostnames_json`), and hands each cloner `session.hostnames` / `session.hostname_os`; the agent (`name_drawers`, `drawernames.sh`) writes each done drawer's name through the existing `write_hostname` (#62/#89/#107), so a failed disk keeps its number. Names are refused for a round of more than one wave and for a direct round. New settings tab "שמות מחשב": padding (default 2) and instructor suffix (default `INS`). Static `?v=12.99`.
- **"Manual -- no time server": a server with no internet can have its time set by hand, and the clock is information, not a problem** (#2765, Added; the zone moves with it, #2764, Fixed). A third source next to automatic and the organisation's server, in the installer (step 5) and in the console (settings -> time source). Chosen, the health row `time_sync` is the new state `info` ("שעה ידנית (בלי שרת זמן) · הוגדרה לאחרונה <date> · MFA codes and the TLS certificate's validity lean on this clock"), not counted in "needs attention", and the server screen (DCUI) shows no orange tag and no problem card. Nothing is measured and the row says so; from 30 days it says how old the time is, still as information. **A time server that was chosen and does not answer is still a warning**, and MFA's skew check does not depend on the source. The settings `ntp_manual`/`ntp_manual_at` are written in one transaction, and only after the clock was set and read back. The installer sets the clock and the hardware clock inside the target's chroot (the time typed on step 5 plus what passed since), and a failure there fails the installation by name -- unlike an unanswered time server. Answers key `clock_manual` (`docs/architecture/interfaces.md`). #2764: the "אזור זמן" field moved from step 4 (server name) to step 5 (server clock), where the time it explains is; the table "איפה השם יופיע" has one right edge for every value, the `Hostname:` line included. Static `?v=12.95` -> `12.98` (round/1108j: one value with #2781, 12.97). The keyboard on the screen (#2778) opens on the clock step's fields too -- the zone, the organisation's servers and the manual time.
- **The clone stick reads `server-sync/` only after it verified it, and the "קישור" (3/6 Gb/s) column is drawn** (#2694, Added; side of the stick of #1920, refs #1920). `usb_sync_load` (`agent/lib/usb/usbsync.sh`, called from `usbclone_main` right after the data partition is mounted and before the boot diag) checks, on RAM copies, that `server-sync/` is a real directory with a `manifest.json` (the server writes it last), that every file is a regular file under 1 MiB, the manifest schema/kind/exact key set, each file's size and sha256, `rates.json`'s schema and every entry, and that `smart_table_version` is what the two tables hash to. Anything wrong is named (file or field) in the log and on the stick's screen notice, nothing from `server-sync/` is used, and the stick keeps its own tables. The server's SMART tables take over (`SMART_KB`) only when the server's version is not older than the stick's; an older server is a finding (the stick's tables stay), and versions that cannot be compared are a failure, not a guess (principle 5). `rates.json` is verified and kept, but nothing on the stick reads it yet. The clone report kept on the stick gets `link_gbps` (the slowest SATA link among the clone's disks: 1.5/3.0/6.0, `null` when any of them could not be read; `clone_link_gbps` in `disklink.sh`), the server's schema accepts it (any other value rejects the record), and the page draws the column between the controller and the size, as in the approved mockup. A record imported before this keeps its `record_id` (the link joins the hash only when there is one). Not stored in the DB; `SCHEMA_VERSION` unchanged. Static `?v=12.90` -> `12.93` (round/1108a: one value with #2708, #2714, #2715).
- **The local clone says, on the screen, that the source is in Fast Startup and that the copy is cleaned** (#2069, #2084, Added/Fixed). #2208 already drops the hibernation on the source's RAM view and shrinks it, but the selection screen said nothing, as mockup 09 section 3 (approved 24/10) shows it. Now the measure (`lcinv.sh`) leaves `$LC/measure/<src>.hib` when `ntfs-3g.probe` says 14, and the kiosk bridge (`lcgui.sh`) appends `|hibernated` to `lc_src` only then (a clean, dirty or unreadable source, and an older agent, send the line as it was). The native screen draws, on the drawer that needs the shrink, "המקור במצב שינה — ההשהיה תבוטל בעותק" in front of the shrink line, and in the foot, in orange and not as a refusal, "המקור במצב שינה של Windows. בעותק ההשהיה מבוטלת, והמקור עצמו לא משתנה." A target that takes the source whole gets no note. Also tests for what #2084 fixed without them: `lc_state.c cpy` never cuts a reason inside a 2-, 3- or 4-byte letter (the broken character), and the refusal in the mockup's words stays inside its card at 960x540 and 1024x768 and names no device and no capture. Interface: `lc_src` field 5, `docs/architecture/interfaces.md`. Metal (a Windows boot from the copy, the 870 still HIBR) is not covered.
- **The cloner's wait screen warns when a SATA connection moved, and "זה מכוון" saves it; the agent sends the controller mode and the BIOS** (#2080, refs, mockup 06 section 2, Nadav 25/10). A cloner whose disk moved to another SATA connection, or vanished, since the last power-on (or since the image "this is the right setting" saved) gets `fw_warning` in its hello answer; the wait screen draws an orange frame "החיבורים השתנו מאז ההדלקה הקודמת" with the text and a "זה מכוון" button, and the status bar says so. The button posts `POST /api/v1/agent/firmware-accept` (a registered cloner, only for itself): the image becomes the right one and the journal says "אושר במשכפל <name>"; the agent counts it done only on the server's 200. A cloner's own controller mode is not its warning -- it writes disks for other machines -- so only connections warn there; the console is as it was. **The agent now sends `sata_mode` and `bios`** (`agent/lib/hw/fwimage.sh`, by the PCI class of the storage controllers and DMI): until now the server expected them and nothing sent them, so a controller-mode change was never seen on a real machine. A mode that cannot be said as one value (AHCI next to a VMD) or a class that cannot be read is left out, never guessed. Not done, still on #2080: the image match before a round ("IDE controller, image captured in AHCI") needs the capture to record the source's mode. Not verified on metal: the PCI class on the HP 8100 in both modes, and the screen on a real cloner. See `docs/architecture/interfaces.md` section 41.
- **The console says "המכונה לא הגיעה" after a Wake-on-LAN, and mentions F1 only for a disk it knows stops the BIOS** (#1858, mockup 10, Added). `GET /api/console/machines` gets `never_woke` (`server/learn/never_woke.py`): the machine's latest WoL (#1847) was not answered, it was not seen since, and `max(180 s, 2 x its learned typical time)` passed. `f1` names the drawer, model and reason only when the last hello reported a disk with SMART red because its health check failed or was unread (#2078) -- the same rule as the cloner's idle power-off window (`app_f1_disk`); otherwise `f1` is `null` and no text says "F1" (principle 5a: the server cannot see the BIOS screen). A failed read is `{"state":"unchecked"}`, never "arrived". The machines page shows a "לא הגיע" / "לא הגיע · ייתכן F1" pill (over "דיסק אדום"), an orange banner per machine with "שלח WoL שוב", and an "N לא הגיע" chip in the header; `?v=12.82`. Not here: an F1 *observed and recorded* per disk (the mockup's second source) -- nothing records it yet. Needs metal for the cloner screen (`refs #1858`).
- **The console says "המכונה לא הגיעה" after a Wake-on-LAN, and mentions F1 only for a disk it knows stops the BIOS** (#1858, mockup 10, Added). `GET /api/console/machines` gets `never_woke` (`server/learn/never_woke.py`): the machine's latest WoL (#1847) was not answered, it was not seen since, and `max(180 s, 2 x its learned typical time)` passed. `f1` names the drawer, model and reason only when the last hello reported a disk with SMART red because its health check failed or was unread (#2078) -- the same rule as the cloner's idle power-off window (`app_f1_disk`); otherwise `f1` is `null` and no text says "F1" (principle 5a: the server cannot see the BIOS screen). A failed read is `{"state":"unchecked"}`, never "arrived". The machines page shows a "לא הגיע" / "לא הגיע · ייתכן F1" pill (over "דיסק אדום"), an orange banner per machine with "שלח WoL שוב", and an "N לא הגיע" chip in the header; `?v=12.82`. Needs metal for the cloner screen (`refs #1858`).
- **"נצפה F1 בהדלקה" is remembered per disk, by serial** (#1858, mockup 07/11, Added). New table `disk_f1_marks` (schema 13). An operator marks it ("סמן F1 לדיסק…" on the "לא הגיע" banner, or the row menu of the disks page; "נקה סימון" there), and the server marks it by itself when a machine shown as "לא הגיע · ייתכן F1" comes back (`source: auto`, shown and journaled). A marked disk is red and skipped in cloning like any disk that causes F1 (the 24/10 rule), and says "נצפה F1", not "SMART תקול"; the machine's "לא הגיע" names it as the known F1 disk, and the cloner's drawer shows "נצפה F1 בהדלקה (תאריך)". The same F1 notice as the idle power-off window now also shows in the end-of-task power-off count (#1560); without an F1 disk both screens are as before. Hello carries `f1_observed`; `cdisk=` gets fields 14-16. `?v=12.82`. Needs metal for the cloner screens (`refs #1858`, `refs #1560`).
- **Moving an image to a secondary server, and pulling one from it, now starts from the image's ⋯ menu** (#1781, mockup approved 07/11, Added/Changed). "העבר לשרת משנה…" and "משוך משרת משנה…" open one window with a direction switch, the secondary server, and the storage location on the receiving side. A location the image does not fit in is disabled with the numbers (image + 256 MiB + the receiver's system reserve against free space); when nothing fits the start button is disabled and the note says needed / free / missing. A value that could not be read is said as unread, never shown as "fits". The "Transfers" tab of the secondary servers page and the per-secondary "Transfers" tree page are gone; running transfers show in the tasks dock (a pull shows its source and lands on the main) and on the Overview tasks tab, which also cancels a running pull. The inter-site rate cap moved to the servers tab. The server side (`location_id` on push and pull) was already in v0.85 (#2572). UI wording follows the 18/10 rule: "שרת משנה", not the mockup's "סניף".
- **The cloner's own screen says when the wave is expected to end** (#1843, Added; mockup 07/11, approved by Nadav). Under the big percentage: "צפוי להסתיים ב-HH:MM", then what it rests on, and "כ-N דק' נותרו" stays under it. Three states: the measured rate (the hour is now + the minutes left, "לפי הקצב בפועל"); the rate not measured yet but the server has history of that cloner with the same drawer count ("לפי היסטוריה · הקצב עוד לא נמדד"); no history ("הזמן שנותר טרם נמדד" and "אין עדיין הערכת סיום (אין היסטוריה)" -- never an invented number). The server puts `session.forecast` (`ends_at` epoch, `why`, `clock`) in the hello a running room wave starts a cloner on, from the same estimate as `round.forecast`; the agent passes it to the screen as one `forecast=` record. **No hour is drawn unless the server proved its clock synced** (`clock`, from chrony, cached 60 s; a failed or missing reading is "not proven") -- not even the one computed from the measured rate (#2144). No hour while the stream stands (#2055), during the read-back, or at the end. An older server sends no field and the screen is as it was. The console still shows its hour without checking the server clock (not part of this change). See `docs/architecture/interfaces.md` (`session.forecast`).
- **A disk's set and sticker ("קוריאים · xx-7") now show wherever the disk does** (#1857, mockup 04, Added). `disk_labels` was sent in every hello answer and nothing read it. The cloner screen draws it as a chip beside the drawer's name when idle and as the first words of the size line in a round (`agent/lib/hw/disklabels.sh` turns the answer into `cdisk_label=<dev>|<text>` records, keyed by device like `cused=`; the native GUI reads them). In the console the same text is on the machine drawer's disk boxes, in the tooltip of every drawer, in the red-disks table (so the person knows which disk to pull), on the round's drawer list (`drawer_list[].set_text`) and in the journal lines `disk_failure` / `disk_failure_cleared`, resolved at read time so a disk assigned after its failure is named in the old line too. A disk with no set looks exactly as before; the name is never written to the disk.
- **ISO tab in the images page: upload, list and delete ISO files** (#404, Added; mockup approved 07/11). A fourth tab "ISO" (admin only, main server only) with the same shape as the images: folder tree, search, table (name and original filename, size, short sha256 with the full one on hover, uploaded, a red delete in the row menu, no typed word). `POST /api/console/isos/upload` takes the file as the body and lets it in only after the server proved it is an ISO 9660 image (descriptor at offset 32768; a ZIP, tar or any other file is refused in the open with what it looks like, and nothing stays on the disk) and that the sha256 read back from the disk equals the one computed on the stream; an optional `X-Expected-Sha256` header must match too. Same-name, space-reserve and non-admin refusals are covered. Files live in `<images>/isos/<id>/` (`image.iso` + `iso.json`) and never appear as images. **Booting a machine from an ISO is not built:** how the server serves an ISO on the network (memdisk, iPXE or HTTP) and how that lives with Secure Boot is still undecided, so there is no boot button and no network-boot column. See `docs/architecture/interfaces.md` section 46. `static` bumped to `?v=12.86`.
- **"דיסק-און-קי" page under Infrastructure: the clone stick plugged into the server, and a two-way sync** (#1920, Added, mockup approved 07/11, refs #1914). Admin only (deploy gets 403 and no tree node); the stick is found by positive evidence only (label `IMGSRV_DATA`, FAT, USB bus, the `IMGSRV_USB` sibling, not mounted) and named by its USB serial, never `/dev/sdX`. Looking is read-only; nothing is written until the operator approves one summary ("סנכרן"): the stick's `reports/clone-*.json` come in under a hard schema (a serial or SMART key rejects that record by name, the rest still go in, once each, marked source=usb with the stick's id), and `server-sync/` (rates per computer model, the SMART table, a manifest with sha256) goes out and is read back before the result says ok. `reports/` and `settings.json` on the stick are never touched. The download button of #1914 moved here from Settings. New tables `usb_records`/`usb_syncs` (`SCHEMA_VERSION` 13). Open: Hyper-V has no USB passthrough and a disk handed to the guest as SCSI is refused by name; the stick-side code does not read `server-sync/` yet.
- **The cloner's wait screen opens a table of every SMART attribute, in Hebrew** (#1859, Added; mockup approved 07/11). Under each drawer that has one: "כל מאפייני ה-SMART (N) ›" and an S key; a click on the drawer or S opens a drawer from the side (600 px, 16 rows at 1024x768; Tab the next disk, the arrows and the wheel scroll, Esc closes). Read only, and the disk's colour is not touched. The Hebrew name sits beside the number; an attribute the tables do not know is shown by the name the vendor reported with "לא מוכר", never as fine. "קריטי" is a neutral tag; orange is the row background and a tag only where the agent judged orange (5/187/10/196 over 0, a worn SSD -- the 20/10 rules); "בסף היצרן" is **red** (Nadav: "if I have to press F1, it is red" -- the mockup drew it grey). The "עלה" column exists only when the server compared with a previous round: new `smart_rose` in the hello answer (`[{"serial", "rose": {"5": 3}}]`, only for a disk that has a previous round); without it the banner says "אין עדיין השוואה" (or that the answer was not read), never "יציב". New state records `csmart=` / `csmartrow=` (`agent/lib/smart/smarttable.sh`, written on the idle screen only -- a table during a round is not built). See `docs/architecture/interfaces.md` (#1859) and `native-gui/README.md`.
- **A local clone from an SSD gives each target a reader of its own** (#2032, Changed). `agent/lib/localclone/lclane.sh`: when the source is not rotational and there are two targets or more, every target is a lane (its own `partclone -c`, `fanout` and run files in `$LC/run/lane.<target>/`) instead of one shared stream paced by the slowest disk; a lane that finished is verified (`lc_finish`, one at a time) while the others still copy. A rotational source, or one whose kind could not be read, keeps the shared stream. The choice is automatic and logged (`LC_READERS=shared|each` forces it for measuring). Shared files were separated (plan file, drawer watcher's dmesg, manifest lock, one bad-sector question per partition); the buffer budget is divided by the lanes. With #2023's inline read-back, the per-partition inline choice is made over every lane's disk (`LC_LANE_PEERS`), so a rotational target beside an SSD one sends both to the after-copy full read-back, as in the shared stream -- a lane deciding by its own disk alone left its HDD sibling "not checked". Not measured on metal; the HDD-source half of #2032 (sequential reads vs head jumps, read-back timing) is still open.
- **The console shows what each machine will receive on its next boot** (#2550, Added). A new "באתחול הבא" column in the machines table and a card at the top of the machine drawer: task, open round, wait screen, auto-boot, or the selection menu, with the reason from the server's own decision code (`# decision:` in the GRUB file) -- e.g. "the boot-loop guard fired: sent to the agent 3 times in a row". One read-only call for the whole room, `GET /api/console/machines/boot-preview`; refreshed automatically every 10 s on the machines page, with a "בדיקה מחדש" button in the drawer. It runs the real decision (`hello.build_answer(read_only=True)` -> `bootguard.peek` -> `grub_menu.decide`), so it cannot disagree with the boot, and it changes nothing: no boot-attempt counter, no loop guard, no `net_seen`/hello, no `unknown_mac` journal line, no round started or advanced. What the server could not check is shown as "לא ידוע", never guessed (principle 5). Not in the kiosk allowlist: a `deploy` user is still refused by the console gate (#1073). See `docs/architecture/interfaces.md` section 45.
- **Active sessions screen for admins** (#2552, Added). A new "Sessions" tab under "Users and permissions" (admin only, main server only) lists who is signed in to the console: user, address, since, last activity and a short session id. `DELETE /api/console/sessions/{sid}` revokes one session and the browser gets 401 on its very next request (`auth.revoke_hash` into `revoked_tokens`, the same mechanism as logout); an open monitor bridge on that cookie is closed with it. "Sign out of all devices" (the existing `POST /sessions/revoke`) is offered per user and for yourself, with a warning that your own session closes too. No typed confirmation (a red button), the current session cannot be revoked from the list, and a deploy user gets 403. `GET /sessions` gained `sid`, `role`, `current` and `monitor`; the token and the full hash never leave the server (`sid` is the first 6 hex characters of the sha256). Every revoke writes a `session_revoked` journal row (who, whose, from where). `static` bumped to `?v=12.78`.
- **Automatic learning and SATA wiring advice** (#2028, mockup approved 06/11). A new switch next to the automatic rate, off by default, learns from the next 2 real clonings; nothing is written to a disk just to measure. If both are not good evidence nothing changes and the screen says "not learned". The write floor and the multicast opening rate can only rise, by at most x1.5 per run, each with previous and new value, the number behind it, and a revert; a manual change wins. Agent-reported write speeds count only for a registered machine on the wave's roster, within what its link and model allow, and the floor never exceeds the stream the server measured itself. New machines get a learning offer. The connections map shows link, CRC and advice for the model from 2 machines and 5 clonings, and flags a single suspect port with no threshold; the advice never changes a mapping. Admin only.
- **The cloner screen says the network is gone, and when it is back** (#2067, refs, mockup 08 approved 24/10). While no byte has come for 30 s the cloner shows a red bar over the hero, "הרשת נותקה לפני X שניות", with the receiver's own ceiling ("אם הקשר לא חוזר תוך N דקות, הסבב ייכשל"); when the bytes move again, a green bar "הרשת חזרה אחרי X שניות" for 5 seconds and then it is gone. The agent keeps the last-byte and outage moments next to the tune's own transitions (`roundbeep.sh`: `stream_net_record`, the `net=` state record), so the bar and the tune never disagree; a moment that was not saved is left out of the sentence, never guessed. **"המקור נכשל" is heard when the source cannot be read**, not at `lc_end` after the RAM views are released (`source_failed_beep`; `lc_end` skips its own tune once). **The console's switch is named for what it governs**: "צלילי המשכפל ומחשב הבנייה" (was "צליל בסיום סבב שיכפול"; the USB stick's own switch keeps its label). Still open on #2067: a network cut during a restore on the build machine (no state loop there), and the metal check by ear (cloner 2, HP-BUILD-2).
- **The check after the write is seen: green fills the drawer's blue bar** (#2046, mockup 11, Nadav 24/10). `fanout --readback -p <file> <base> <total>` keeps a one-line counter (`"<done> <total>"`, at most every 250 ms, and once more at the end - also after a failure, where it holds the byte the check reached); the agent gives each partition the bytes of the ones before it and the disk's whole (`rbprog.sh`, `targets/<dev>/rb_prog`), the kiosk carries it as `drawer_rbp=` (cloner) / `lc_rbp=` (local clone) with the verdict and the check's own rate, and `rb_mode=`. The cloner's round screen and the local clone's progress screen draw the blue write bar whole with the green over it from the start side and the check's percent; the title is "בודק את הדיסקים — X מתוך Y אומתו" ("נבדקו" in a sample), the big number is the mean, "קצב בדיקה" is the sum of the rates. A check that stopped keeps its green where it stopped, with a red tick and "הבדיקה נכשלה ב-N%"; "אומת" is said only for a disk whose every chunk was read back (a sample stays "הושלם · נבדק"). Display only: no verdict reads the counter; a file that cannot be written, a half line or a disk with no list gives no bar - never a made-up 0% or 100%. In sample mode chunks nobody drew are passed, not read, so the bar runs fast through them; in a local clone the total is an estimate (used_bytes) and the bar is clamped to it. Not measured here: whether the check really runs on all disks at once on metal (the code starts every disk's read in the background together; `readback: N disk(s) in Ns` in the log is the timing).
- **The server's own failure screens are on the GUI** (#1741, refs #2517). A failed first boot (S3), the live installer's hold with a framebuffer (S9) and the server rebooting or powering off (S7, `imagesrv-shutdown-screen@.service`) now draw the one failure screen, display-only (`--no-input`), with the reason in Hebrew and the log's English line under it (`installer/lib/failgui.sh`). The header says "שרת ImageSrv" / "התקנת שרת" instead of a station's machine, server and agent. Without a framebuffer, a GUI binary or a drawn frame, the text stays the screen. #2517: the live installer copies its GUI binary to the target's `/usr/bin` (an ISO's `/opt/imagesrv-src` had the sources only, and the installer GUI failed with 203/EXEC), the unit is `Type=exec`, and firstboot says the installer GUI is on tty1 only once it drew a frame (`IMAGESRV_GUI_BEAT`); otherwise `installer-gui-failed`.
- **מסך אתחול לשרת** (#1569, נדב 17/10: "אין מסך שחור ואין מסך שאינו גואי"). מתחילת האתחול ועד שה-DCUI עולה, מסך השרת מציג את סמל ImageSrv ו"מתאתחל…" — אותה תמונה שמחשבי השיכפול מציגים — במקום מסוף שחור עם סמן. באתחול הראשון אחרי ההתקנה, שורות ההתקדמות באנגלית של firstboot ויומן הבקשות של האשף כבר לא נכתבים מעליו. שגיאה עדיין מוצגת: הודעת `[FAILED]` של systemd, שגיאת קרנל חמורה וכישלון firstboot מצוירים מעל התמונה.
- **משכפל שמחכה ל"כבה" מוצג "דלוק — מחכה ללחיצה: יש דיסק עם בעיה", וכפתור "כבה" בקונסולה** (#2031, הכרעת נדב 22/10). אחרי #2024 משכפל עם דיסק בעייתי נשאר דלוק בלי hello (בכוונה — כדי שלא ייראה פנוי לגל), והקונסולה הציגה אותו "לא מחובר". עכשיו הוא שולח כל 15 שניות דיווח קל בנתיב ה-progress (`state: held`, עם הדיסקים הבעייתיים והסיבה), והקונסולה מציגה אותו דלוק — בדף המחשבים, בכרטיס המשכפל ובחדר — עם "דיסק N — הסיבה" וכפתור "כבה" (‏`POST /machines/{mac}/poweroff`, רק למשכפל מוחזק), שהכיבוי שלו מגיע בתשובת הדיווח הבא ועובר דרך הסוכן (‏WoL נדרך קודם). הוא עדיין **לא פנוי לסבבים**: אינו מצטרף לגל, ובגל שממתין לו הוא מופיע "חסר — מחכה ללחיצה" עם "כבה אותו", וגל שלא חזר אליו נכשל בשמו עם הסיבה האמיתית ("מחכה ללחיצה על 'כבה'") ולא "לבדוק חשמל ו-WoL". הכול ירוק — כמו קודם, 20 שניות וכיבוי, בלי דיווח.
- **מקור שעה ניתן להגדרה, מצב סנכרון גלוי ושרת NTP לכל כרטיס** (#1773). ‏chrony מחליף את timesyncd: בהגדרות ← כללי בוחרים בברירת המחדל של Debian או עד ארבעה שרתי ארגון ורואים שרת/סטייה; בשירותי הכרטיסים מדליקים UDP 123 רק ברשתות הרצויות, עם `allow` וכלל nft תואם. כבוי פירושו `port 0` — שעון השרת ממשיך להתעדכן אך אינו נותן שעה לתחנות.
- **זמן אתחול לכל מכונה ולכל שלב — שלב שהתארך, ולפני/אחרי עדכון** (#1848). כל מעבר בשביל הפירורים נמדד
  בשעון השרת (`boot_step_times`). שלב שהתארך פי 2 מהבסיס של המכונה (ולפחות 3ש') — יומן `boot_step_slow` ושורה
  כתומה במסך הבריאות, בשם השלב; ושורה "זמן אתחול לפני/אחרי <גרסה>" שמשווה כל שלב לגרסה הקודמת.
- **מכונה שלא מתעוררת מ-WoL — זיהוי, שליחה חוזרת מוקדמת והתראה** (#1847). כל הערת WoL למכונה כבויה
  נמדדת עד הסימן הראשון שהיא חיה (פירור האתחול או hello). לכל מכונה: שיעור הצלחה וזמן התעוררות טיפוסי;
  אחרי פי 2 מהזמן הטיפוסי — שליחה חוזרת אחת; 3 הערות ברצף בלי תשובה — "לא מתעורר מ-WoL — BIOS/כבל" ביומן
  ובמסך הבריאות.
- **אבדן חבילות ברשת ההפצה מול הבסיס שלה** (#1846). בסוף כל גל השרת משווה את השידורים החוזרים של
  udp-sender לחציון הגלים הקודמים **על אותו כרטיס, באותו מספר מגירות ובאותו קצב**. פי 3 ומעל 0.1% — יומן
  `net_loss_jump` ושורה כתומה במסך הבריאות: "האבדן ברשת ההפצה קפץ — סוויץ'/כבל/IGMP". פחות מ-3 גלים כאלה —
  "לא נבדק". לא חוסם דבר.
- **"איטי מהרגיל לדגם" — מהירות לכל דגם דיסק** (#1845). השרת שומר את ה-MB/s של בדיקת הכתיבה שלפני הזרם
  לכל דיסק בכל גל (`model_speeds`), ומשווה כל דיסק לחציון של **דיסקים אחרים** מאותו דגם: מתחת ל-70% — כתום,
  עם המספרים. בלי בסיס לדגם (פחות מ-3 מדידות או מ-2 דיסקים) — רק הסף המוחלט, שלא השתנה. המלצה, לא חסימה.
- **"כנראה כבל/מחבר" מול "הדיסק עצמו" — לפי ההיסטוריה של כל חיבור SATA** (#1844). בסוף כל גל השרת
  רושם לכל חיבור של כל משכפל את עליית ה-CRC, את מהירות הקישור וכשל כתיבה בסיבת כבל (`port_history`).
  אותו חיבור בעייתי עם ≥2 דיסקים שונים — "כנראה כבל/מחבר, לא הדיסק"; אותו דיסק בעייתי ב-≥2 חיבורים —
  "הדיסק עצמו". כתום באזהרות שלפני "התחל" וב-tooltip של המגירה — המלצה, לא חסימה.
- **זמן סיום צפוי לפי היסטוריה — לגל, למשיכה ולקליטה** (#1843; נדב 19/10: "שילמד את המחשבי שיכפול ובניה").
  לגל: לכל משכפל, מהגלים הקודמים שלו **עם אותו מספר מגירות** — חציון ה-goodput והשלבים הקבועים שנמדדו
  (‏`server/learn_eta.py`); לגל פתוח "לפי היסטוריה: כ-X", לגל רץ "צפוי להסתיים ב-HH:MM", והקצב שנמדד עכשיו גובר.
  משיכה וקליטה — מהקודמות של אותה מכונה. בלי היסטוריה: "אין עדיין הערכת סיום", לא מספר. לא חוסם דבר.
- **אימות קריאה-חוזרת מהדיסק אחרי הכתיבה, ומתג "אימות מלא" בהגדרות** (#1805, #1864; נדב 19–20/10; CLR-01/02/03).
  עד כאן מגירה הייתה "נכתב" לפי ראיה מה**זרם** — ואיש לא קרא את הדיסק. עכשיו, אחרי שכל המחיצות נכתבו ולפני ההרחבה,
  כל דיסק: fsync + `blockdev --flushbufs` לדיסק ולכל מחיצה (קוד יציאה נבדק), ואז `partclone -c` נותן את מפת הבלוקים
  של מערכת הקבצים **שנכתבה** ו-`fanout --readback -x` (חדש, C) קורא אותם ב-`O_DIRECT`, ‏XXH64 לכל 4MiB של זרם הנתונים —
  מול הרשימה שהשרת מחשב מהאימג' (`server/readbackhash.py`, ‏`<file>.readback` ליד קובץ המחיצה). **ברירת המחדל: מדגם** של
  כ-5% (התחלה, אמצע, סוף ואקראי לפי זרע שנרשם ביומן) — "נבדק במדגם", לעולם לא "אומת"; **"אימות מלא אחרי הכתיבה"**
  בהגדרות (‏`readback_full`, נבדק בשרת) — כל החתיכות, "מוסיף כ-5 דק' לסבב של 4 מגירות" (נמדד: sha256 של הכול היה ~8 דק'
  על משכפל 2). כל המגירות במקביל, בכל המסלולים (סבב/משיכה, תחנה ו"שחזור לדיסק הזה", הפצה ישירה, שיכפול מקומי מול
  המקור). כשל — המגירה נכשלת בשמה: "האימות אחרי הכתיבה נכשל — הדיסק לא שמר את מה שנכתב"; בדיקה שלא רצה — גם נכשלת.
  אימג' בלי רשימה — נכתב ואומר **"לא אומת אחרי הכתיבה"**. הגיבוב בשרת מפנה את הדרך לעבודה (ברזל 20/10: ‏`nice`/`ionice -c3`,
  נעצר בזמן שידור, קליטה, העברה או סבב של אימג' אחר, ואימג' שנפתח לו סבב — ראשון).
- **בדיקת הכתיבה תופסת דיסק עם קיבולת מזויפת** (#1805, CLR-02): סמן של 4KiB בכל חזקה של 2 MiB ובסוף, כולם נכתבים
  ואז נקראים — דיסק שמחזיר כתובות מעבר לסופו האמיתי נכשל לפני טבלת המחיצות.

### שונה
- (#3871; owner 21/11 "הפורטים לשנות", college release): every product port moves to 77xx by VLAN, at once: console 443, inter-server 7700, monitor 7710, agent and /boot 7712, Trident 7713 (data) and 7714 (control and feedback), P2P neighbours 7717-7718, a direct send's frame servers 7720-7729 (one TCP port a partition in the order they are sent; the server hands the build machine the map, `task.direct.chunk.serve_ports`, and more than 10 to send is refused by name), classrooms (v2) reserved 7730-7739, group 239.84.82.1. One source, `server/core/ports.py` (and `agent/lib/core/ports.sh`); the firewall opens Trident as its one multicast range. A server upgraded from before: a ruleset without the ports mark is rewritten at start and `server-upgrade.sh` rolls back unless the mark is there; the deploy address kept in the unit or in `deploy:url` is served on the port the agent listens on, and the GRUB bootstrap on the TFTP root follows it. The update button of a server from before 77xx runs the old tag's script, which looks for the console on the old port and rolls back: such a server is upgraded by running the new tag's `tools/server-upgrade.sh`, or reinstalled from the ISO; paired servers pair again. `tests/test_ports_3871.py` fails on any old port outside history.
- (#3173, part; owner 21/11 "כן, שההתקנה תיכשל"): with no other engine, a server without `chunkcast` cannot clone, so its build is no longer a warning. `tools/iso/firstboot.sh` stops on a new failure screen, `chunkcast-failed` ("מנוע השידור לא נבנה": what failed, that the server cannot clone, restart to retry, the journal), and the DCUI is not started; `tools/server-upgrade.sh` rolls back to the previous tag with the script's own reason in the status. `tools/server-tools-build.sh` also requires the new binary to answer `--version` the way the server asks before every wave (`binary_problem`). Before this, both callers logged the failure and went on. Not run on an ISO install or on metal.
- (#3887, #3967, #3968; minor): the console's "פורטים" page is now "שירותים" (approved mockup m3887-services, owner 20/11): one row per service (console, HTTP, TFTP, DHCP, NTP, monitor, inter-server, UPS) with the measured state, "בעלייה" as text, the port as information, a switch and a settings gear. The console switch is locked; stopping HTTP, TFTP or inter-server is a red confirm with the consequences and no typed word (the server word is read from `/ports` at send time, #1780). "לא ידוע" is never painted "כבוי" and has only "בדיקה חוזרת". SSH, proxy DHCP, multicast and the firewall table are not on the page. The page sits under "רשת" in the tree (not a network tab); "שירותים לפי כרטיס" is back on "חיבורים פיזיים"; the services card left the health page. The bottom status bar (API/PXE/Multicast dots and the TLS fingerprint) is gone (#3967). "שאלות המוח" gets a brain icon (#3968). Sunday-check fixes: `/ports` says `not_applicable` for TFTP/DHCP before the deploy network is set (as `/health` does), and the storage attention line no longer says "כמעט מלא" at 14% when it is the system reserve that is near. Static includes `?v=14.27`.
- (#3173, part; minor): the chunk engine is the default distribution engine (owner 21/11, college release). `chunksend.engine_of` returns `chunk` when `stream_engine` is unset or holds an unknown value, and `udpcast` only when the setting is exactly `udpcast`; udpcast is not removed and stays an explicit choice in the settings. The console shows `chunk` for a server that never chose. The e2e simulation (`--sender-simulate`, no chunk sender simulator) chooses `udpcast` explicitly. Not measured on metal in this change.
- (#2529): before every destructive step the agent also compares the disk's WWN with the one kept when it was chosen (`targets/<dev>/wwn`, `targetwwn.sh`): another WWN fails the disk by name, unwritten. Stricter only (owner 15/11, option B) -- twins with one serial stay refused, and a side with no WWN is written on serial, size and slot as before, with a log line saying the WWN was not compared. Each bind writes one `target_bound {...}` JSON line of what was approved to the agent log. Merge fixes (r44d): `target_bind` guards `target_wwn_bind` with an explicit `if` (no bare negated guard, #231); the kiosk-loader assertion is not a literal `. <lib>.sh` line (#2272); `_lc_gpt_why` skips the WWN's "not compared" note so the table error keeps its cause (#2834).
- (#3821): `MAX_SAY_MS`, `VETO_RECHECK_S` and `HELD_FRESH_S` in `server/rounds/chunksend.py` are classified (all three are mechanism, not a brain decision) and recorded in `server/brain/catalog.toml` with their source (`unknown`), and leave the #3818 frozen list. No value or behaviour changes.
- **`post-merge-verify.sh`: a run that failed and then passed in a later rerun is `QUALIFIED`, not a GAP** (#3798, Changed; patch: lab tool). A failed `bt`/`focus` run is qualified when every test file in its `FAILED`/`ERROR` summary lines is in the args of a later `rr` run of the same tag where it did not fail; the original failure and the rerun id are printed. A file with no green rerun, a rerun that failed again, a rerun of another file, or a run with no summary lines (timeout) stays a GAP. Exit codes unchanged: 0 green or qualified, 1 gap, 2 could not check.
- **A single GUI restore and a station pull go through the chunk engine when the server's switch is `chunk` (one write pipeline in v1)** (#3171, Changed; patch: no new screen). `POST /api/v1/agent/pulls` names the engine (`engine`); the agent's `run_restore` hands each partition of a format-2 image to `single_partition` (new `chunksingle.sh`): the index and the BLAKE3 list (#3332) are checked first, the partition is fetched as one HTTP Range into one `chunkcast apply`, and done is chunkcast's own state line holding every chunk. A failure never falls back to the legacy writer; swap and a format-1 image keep it (said in the log). Old server, or `udpcast`: unchanged. Rebased on `lab/vm-1114f` from #3230 (base `lab/vm-1114a`); untested on metal.
- **The brain decides what to answer a cloner that reported a pass (S14: receive / fetch / done / wait); the engine builds the answer** (#3659, Changed; patch: the same answers, compared with a verbatim copy of the old `_answer` over a grid). Part of `K-REPAIR`: every non-wait answer is a `brain_decisions` row once per (wave, machine, answer, pass); no decision = wait. S17 (the carousel) was already the brain's (`brain.carousel`, `brain_carousel` off) and is only mapped in the catalog.
- **The brain decides the repair routing (S10), the cap (S11) and "slow, not failed" (S12); `repair.py` only cuts ranges and `chunksend` hands the plan over** (#3659, Changed; patch: the same 2 / 5 and the same formula). New `brain/repairrule.py`, rule `K-REPAIR` (shadow): every repair plan (partition x round) is a `brain_decisions` row with its evidence. `THRESHOLD` and `MAX_REPAIRS` are removed from the code, not aliased; a disk still missing after the cap still fails (principle 5). `brain_peer_mode` and `brain_carousel` stay off.
- **The brain decides what the automatic learning writes to the settings (S37); `tuning.py` only gathers the evidence and executes** (#3655, Changed; patch: the same numbers 2 / 0.5 / 1.5 / 3, still only upward). New `brain/learnset.py`, rule `K-LEARN` (shadow): every decision is a `brain_decisions` row BEFORE the write and its outcome (`written: learning_changes#N`) after it; no decision = no setting changes. `FLOOR_OF_MEDIAN`, `MAX_STEP` and `MODEL_OUTLIER` are removed from `tuning.py`, not aliased.
- **The brain decides the write floor of a disk and an HDD's expectation (S34); `writefloor.py` and `hdd_policy.py` only gather the facts and execute** (#3655, Changed; patch: the same numbers 50 / 20 / 0.5 / 10). New `brain/floorrule.py`, rule `K-FLOOR` (shadow; every per-disk decision is a `brain_decisions` row). The constants moved there and were removed from the two files, not aliased. No decision = the solid-disk floor.
- **The brain decides `--write-kbps` (S3) and the feedback's bounds (S4); the engine only gathers the facts and writes the flags** (#3655, Changed; patch: the same numbers). New `brain/writerate.py`, rules `K-WRITE` and `K-RATE-BOUNDS` (shadow, every decision a `brain_decisions` row with its evidence). `chunksend.WRITE_MARGIN` / `FEEDBACK_MAX_FACTOR` and the second copy `chunk_rate.WRITE_MARGIN` are removed, not aliased. No decision = the floor, and the feedback pinned to the rate asked.
- **The brain decides whether to run the live cable test (A10) and whether the cloner draws the "slow link" banner (G2); the agent and the GUI only execute and show** (#3663, Changed; patch: the same thresholds, 1000 for the cable test and 100 / below the card's maximum for the banner). New `server/brain/linkverdict.py` (rules `K-CABLE`, `K-NICBANNER`, shadow, recorded in `brain_decisions` when a machine's verdict changes). The hello's `nic_link` now carries the facts (`carrier_changes`, `carrier_first`, `cable_tested`) and the answer carries `link_verdict`. `cablelive.sh` lost its threshold and its counter comparison and runs only on `RUN`; `screens_standby.c` lost its `<= 100` and draws only the flag (`nic_link=` field 4). No verdict = no cable test and no banner. One safe addition: no cable test while ANY room round is live on the server, not only when this cloner's own answer carries one.
- **The brain decides the limits of a completion (K-FILL, A27); the agent's constants are only "no decision", and it says when it used one** (#3659, Changed; patch: nothing the operator sees -- the values are the ones the agent already had). `NF_BAD_MAX` (3), `PF_SPEED_BPS`/`PF_SPEED_S` (1MiB/s, 30 s) and `FILL_WORD_S` (6 s) now come from `fill.limits` (`server/brain/fill.py`): one `K-FILL`/`FILL_LIMITS` row per (wave, drawer, partition) in `brain_decisions` (shadow by default), and in `enforce` `fill[serial]` carries `bad_max` and `word_s`, `peer_fill[serial]` carries `speed_kibs` and `speed_s`. No decision (shadow, an older server, a plan that is `PASS`/`NONE`, a word that is not a whole number in range) = the agent's own constant, and the agent log names it ("no word from the brain for: ...", "no decision: neighbours first, then HTTP"). `NF_CAP_MAX_MIBS` (100MiB/s) no longer clips a word: it applies only when there is none, and the ceiling over a word is the brain's `CEILING_BPS`. `word_s` takes effect from the next measure. Refs #3659 (does not close it: S10-S14, S17 and S16 are other PRs; the metal run is `needs:metal`).
- **The GUI takes a disk's verdict and no longer works it out; a machine with no server gets it from the agent, from the same table** (#3666, Changed; patch: the same colours and words). `native-gui/src/disk_rule.c` lost its table, its sentences and `DiskFacts`: it takes a delivered verdict (colour, source, target, reason, sentence). The room takes the server's (`room_drawer_rule=` field 7 is the sentence); the local clone (no server, no brain) and the cloner's waiting screen take `lc_rule=` / `cdisk_rule=` from `agent/lib/smart/diskrule.sh`, which applies `disk-rule.tsv` (packed into the initramfs) to the facts the machine holds. No verdict = "not checked" (grey), never green, even if the SMART field says ok. Refs #3666.
- **The brain decides the ceilings of the waiting-screen write check (A15); the agent applies them** (#3672, Changed; patch: the same values, 300 / 60 / 10 seconds). New `server/brain/idleceil.py` (rule `K-IDLE`, shadow, one `brain_decisions` row per machine and per change): the hello answer of a cloner carries `idle_ceilings` (`busy_wait_s`, `upload_s`, `kill_wait_s`). `idlecheck.sh` / `idlegate.sh` / `idlerecover.sh` read them through `idle_ceilings_refresh` (a whole number 1..3600, else the value of today: no decision = what the agent loaded). Not touched: a busy disk is still never written and a round under test is never cut -- the ceilings say how long to wait before refusing a disk by name.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.13 -> 14.14. Refs #3666.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.14 -> 14.16. Refs #3666.
- **The console shows the brain's disk colour and no longer works it out** (#3666, Changed; patch: the same colours and words). `console.js` lost its copy of the table (`DISK_RULE_*`, `diskRule`, `diskFacts`); `slotRule()` returns the `rule` the server sent and every card, line and title shows it. A disk with no `rule` did not pass through the brain: "not checked" (grey), never green, even if its own `smart` says ok. `rule.reasons` (all the reasons that held) keeps the write-slow sentence in the title next to a SMART red. `?v=` 14.17 -> 14.18. Refs #3666.
- **The brain classifies a disk's colour (K3/DISK_COLOR), from one table** (#3666, Changed; patch: nothing the operator sees -- the colours and the words are the ones approved). The colour of a disk was decided in four places (`disk_rule.py`, the console, the GUI and the agent). The table is now one file, `agent/lib/data/disk-rule.tsv` (group (c) of #3653: a fixed policy and hard safety -- a red disk is not written; not weakened), and `server/brain/diskcolor.py` applies it, records the classification as a decision on the disk in `brain_decisions` (RED / YELLOW / ORANGE / GREEN / NOT_CHECKED, the reason in Hebrew, the evidence -- a fact not read is `null`, not `false`) only when it changes, and hands the colour, the source/target permissions and the reason (the sentence too) out ready: the room's `drawer_list[].rule`, the refusal to open a round and `GET /api/console/machines` (`disks[].rule`, new). The record depends on `brain_veto_mode`; the classification does not (`off`: a red disk is still red and not a target). Not moved yet, still sensors that feed it: the agent's SMART verdict (A7), F1 marks (A9, S39), failure escalation (S35), "learned" and heat (S36). Refs #3666 (epic #3653), which stays open.
- **The brain classifies a disk's colour (K3/DISK_COLOR), from one table** (#3666, Changed; patch: nothing the operator sees -- the colours and the words are the ones approved). The colour of a disk was decided in four places (`disk_rule.py`, the console, the GUI and the agent). The table is now one file, `agent/lib/data/disk-rule.tsv` (group (c) of #3653: a fixed policy and hard safety -- a red disk is not written; not weakened), and `server/brain/diskcolor.py` applies it, records the classification as a decision on the disk in `brain_decisions` (DISK_RED / DISK_YELLOW / DISK_ORANGE / DISK_GREEN / DISK_NOT_CHECKED, the reason in Hebrew, the evidence -- a fact not read is `null`, not `false`) only when it changes, and hands the colour, the source/target permissions and the reason (the sentence too) out ready: the room's `drawer_list[].rule`, the refusal to open a round and `GET /api/console/machines` (`disks[].rule`, new). The record depends on `brain_veto_mode`; the classification does not (`off`: a red disk is still red and not a target). Not moved yet, still sensors that feed it: the agent's SMART verdict (A7), F1 marks (A9, S39), failure escalation (S35), "learned" and heat (S36). Refs #3666 (epic #3653), which stays open.
- **The server sends a library file with the sender's own reader thread by default** (#3535, Changed; patch: a default, nothing the operator sees). `chunklog.run_process` starts every `chunkcast send --file` with `CHUNKCAST_READER=thread` in its environment, unless the server's environment already has `CHUNKCAST_READER` (the operator's value wins, `inline` to go back) or `CHUNKCAST_AHEAD` (`thread` refuses it), and never for `--stdin` or `--device` (the build machine, a repair). `chunkcast` itself still defaults to `inline`. Metal 16/11 (LabRoot, cloner 2, `img_3fa17f`, partition 3, 17.8GB; `lab/metal-1116-r16/results.md`, `lab/metal-1116-r18/results.md`): p3 317/318/318/321 s with the thread, 326/328/328/330 s inline (n=4 each, -9.5 s, 2.9%, ranges do not overlap; one cloner, one disk model, one image). A forbidden combination the operator made (`READER=thread` with `AHEAD`) is a visible failed wave (the sender exits 2), not a silent fall to `inline`. `docs/architecture/interfaces.md` (`CHUNKCAST_READER`). Test: `tests/test_chunk_reader_default_3535.py`.
- **The server sends chunk waves in the mixed order by default** (#3522, Changed; patch: a default, nothing the operator sees). `ChunkEngine` now passes `--order mixed` to every `chunkcast send` it starts, completion passes included, with nothing set; until here it passed `--order` only when `IMAGESRV_CHUNK_ORDER` existed, so every ordinary wave went out in file order. Metal r14 (16/11): file order 464/469 s, `mixed` 388/390 s, udpcast 429 s. The order comes from the environment (`IMAGESRV_CHUNK_ORDER`, as it is: a wrong value is refused by the sender and the wave fails by it), else the setting `chunk_order` (`mixed` or `seq`, not on the settings screen; any other value is the default and a log line), else `mixed`. A build machine's direct send is unchanged (its own `chunkcast send --stdin` / `--device` commands carry no `--order`). Tested: a drawer that joins in the middle of a mixed pass is completed whole by a second mixed pass and over HTTP, scattered lacks are filled from neighbours (`neighborfill`, `peerfill`), and a whole wave with a real server, `chunkcast` and agent sends `--order mixed` in every pass.
- **lab/vm-1114d: the lab branch lab/vm-1114c joins the verified PRs of 14/11** (Changed). #3252 (the base back to green) first, then #3240, #3238, #3244, #3249, #3242, #3243, #3237, #3236, #3235, #3248, #3239, #3241, #3251, and #3223 with #3245, #3246 and #3247 (security, base main). Not merged: #3233 (per the release brief), #3216, #3234, #3250 (not verified). One static `?v=` for every include: 13.42 (13.41 in #3248, 13.40 in #3241, 13.33 in #3239).
- **Chunk images: `image_format` 2, and old images must be captured again** (#2533, #2528 stage 2, Changed; Nadav 12/11: no backward compatibility, no conversion). A partition file is no longer one zstd stream: it is independent zstd frames -- the head (partclone's header and bit map), then one frame for every 4MiB of the data stream -- cut by a new agent tool, `chunkcut` (C, linked to the system's `libzstd.so.1` by its file name, so no new package on a server that rebuilds its boot image offline). `zstd -dc` of the file is still partclone's stream byte for byte, so the pipe of today (udpcast -> `zstd -dc` -> `partclone -r`) restores it unchanged; measured on a real Windows image (43.4GB of data): +0.42% in size. The agent signs the index of its frames in the manifest (`index_xxh64`); the server derives the same index from the file by itself and writes it beside the file (`<file>.idx`) only when the two meet -- it replaces the `.readback` list, and is what "send me only the chunk I missed" (stage 3) and "go on from where it stopped" (stage 4) will stand on. **An image captured before this version is labelled "פורמט ישן — יש לקלוט מחדש", is not offered to a machine, and every way of distributing it is refused by name**; a capture from an agent that was not rebuilt is refused at its manifest. New: `GET /api/v1/images/<id>/index/<n>`, `format_problem`/`format_reason` in the console's image list, the `durable` field of a progress report and the server's write ledger (`chunk_ledger`, schema 19) -- on the server only, and a chunk is named durable only after an fsync that came back 0. Nothing fills the ledger yet: partclone is a closed box, and the stage 3 receiver is its first writer.
- **lab/vm-1114c: the lab branch (the chunk receiver and the brain, lab/vm-1114b) joins main v0.96 (release/v0.96.0-batch)** (Changed). `SCHEMA_VERSION` 21 is above both sides: main used 17 (`boot_marks`) and 18 (`users.view`), the lab used 18-20 for `write_ledger`/`round_interrupts`/`net_devices.boot_id`, `chunk_ledger` and `brain_decisions`/`brain_memory`; every table and column is created when missing, so a server on main's 18 or the lab's 20 reaches 21 with all of them (`tests/test_schema_version_1894.py`). One static `?v=` for every include: 13.31 (13.30 in lab/vm-1114b, 13.25 in main). In `verdict.sh` the lab's `drawer_dead_mark` and per-host SATA power hint (#3107) keep main's rules (#2987: never beside a pull, with an em dash; #2988: `drawer_stall_tick`); in `wipe_written_gpt` main's warning on a disk that is not provably the one written (B-DSK-06) and the lab's capped wipe (#3098) both stay.
- **release/v0.94.0: one static `?v=` for every include** (Changed). PRs of this release moved `?v=13.08` to `13.09` (#2975, #2983, #2997), `13.10` (#3005, #3011), `13.11` (#3019), `13.12` (#3018), `13.13` (#3012), `13.15` (#3033) and `13.21` (#3045); the release sets every include in `index.html` and `monitor.html`, and every pin in `tests/test_console_static.py` and `tests/test_usb_stick_static_1920.py`, to `13.24`.
- **Schema 17 and 18 in one release** (Changed). #2983 (`boot_marks`, #2830) and #3033 (`users.view`, #3025) each took `SCHEMA_VERSION = 17`; the release keeps 17 = `boot_marks` and makes 18 = `users.view`, with the fingerprint of each in `tests/test_schema_version_1894.py`. The two touch different tables (a new table; a column added through `ADDED_COLUMNS`).
- **udp-receiver asks for a 16 MiB receive buffer, and the round report says what the socket got** (#2994, #2555, Changed). udpcast's receiver sets no SO_RCVBUF on Linux without `--rcvbuf`, so its socket had rmem_default (212992 bytes). On 12/11 cloner 2 dropped 3.94-3.96% of every wave in its own kernel (RcvbufErrors, #2028) and the learned rate stayed at 600m. Every multicast stream now passes `--rcvbuf 16777216`; rmem_max is raised to it once per boot (never lowered) and read back before every stream; a cut is a WARNING in the agent log and `udp_drops.rcvbuf_bytes` in the report (null = not read). **Not measured on the metal yet** -- whether it removes the drops is #2994's measurement.
- **No bidirectional control characters in any `.py` file, and the lint gate holds it** (#199, Changed; no behaviour change). 14,434 RLM/LRM marks in comments and docstrings across 836 files are removed (counted on origin/main b605ee54, 12/11; the first count, 13,909 in 772 files, was on f4104495, 07/11); the 379 inside real string literals (SQL in `server/db.py`, UI text, test data) are spelled as `‏`-style escapes, so every string keeps its value. Checked per file: the AST is identical (docstrings compared with the marks stripped) and the file still parses. `.github/workflows/lint.yml` gains a blocking `ruff --select PLE2502` step over the whole repo including `tests/` (ruff 0.16.6 on origin/main f4104495: 10,663 findings on f4104495, 0 after on the rebased branch -- not re-measured on b605ee54: ruff is not installed on this workstation); `tests/test_lint_workflow_315.py` fails on a raw mark in any `.py`. Nadav's decision, triage of 07/09: remove the characters and turn ruff on.
- **release/v0.93.0: one static `?v=` for every include** (Changed). #2947 moved the includes to `13.07`, while #2789, #2823 and #2878 changed static files on `13.05`, and #2823 added `console-core.js` on `13.05`; the release branch sets one new value, `13.08`, in `index.html`, `monitor.html` and the tests that lock it (`test_console_static.py`, `test_usb_stick_static_1920.py`). `monitor.js` keeps its own `3.42`.
- **release/v0.92.0: one static `?v=` for every include** (Changed). PRs of this release moved `?v=13.00` to `13.01` (#2873, #2865, #2866) or `13.03` (#2843), with different content behind the same value, and the #2848 branches that did not enter hold `13.02`/`13.04`; the release branch sets one new value, `13.05`, in `index.html`, `monitor.html` and the tests that lock it (`test_console_static.py`, `test_usb_stick_static_1920.py`). `monitor.js` keeps its own `3.42`.
- **release/v0.91.11: one static `?v=` for every include** (Changed). Several PRs of this release each moved `?v=12.98` to `12.99`; the release branch sets one new value, `13.00`, in `index.html`, `monitor.html` and the tests that lock it (`test_console_static.py`, `test_usb_stick_static_1920.py`). `monitor.js` keeps its own `3.42`.
- **`lab-run-tests.sh` and `lab-work-checkout.sh` have no default lab** (#2637, Changed). `--host` is required, and `lab-work-checkout.sh` also requires `--source` (the repo on the lab). The old defaults, `root@10.10.10.8` and `/root/ImageCtl`, no longer exist and a wrong target looked like a connection problem. Without them: exit 2, a message, and no `ssh` call.
- **The result of a local clone -- on the stick, the cloner and the build machine -- is the list of drawers** (#2131, refs, mockup 03 section 1, approved 24/10). `lc_draw_done` (`native-gui/src/screens_lcrun.c`) drew a summary card per target and the source's sentence loose under them. It now draws one list, "יעדים ומקור" with "N מתוך M יעדים הצליחו", a row for every drawer in the machine's order, the source among them as "דיסק 3 · מקור", each row in its own 3px green/orange/red frame (mockup 07) and the drawer's number big at its start, like the rows of the round. Every line the cards said (#2009, #2017, #2196, #1487) is still in its row; a source the inventory has no record of keeps its sentence under the list and gets no invented row. The stick keeps its "הפעל מחדש". New `--png` card `lcdone-usb`. The rest of #2131 part 3 is in flight elsewhere (mockup 09: #2628, mockup 11: #2618). No agent change.
- **The machine disks tab and the machines table follow the 13/10 decision** (#1375, Changed). The "SMART" column in the drawer disks tab shows a chip only when there is something to say -- a warning, a failed drive, a failed previous cloning, read-only, an incomplete write; a healthy drive (`smart: ok`) is an empty cell instead of a constant "תקין". A drive with no SMART reading still says "לא נבדק" (principle 5: not read is not healthy). In the machines table the "דיסקים" column (a count) became "נפח": the marketed size of each drive, identical drives grouped ("2 × 500GB"), a drive with no size reported as "גודל לא ידוע"; the zero-disks findings of #402 are unchanged. The "באתחול הבא" column (#2550) is untouched. Renaming stays in the connections map (#1485, #2001). `static` bumped to `?v=12.79`.
- **`tools/lab/reset-test-server.py` removed** (#1693, Changed). It no longer worked: seeding the admin user failed on the password policy (`הסיסמה חייבת להכיל אותיות`, rc=1, run against a temp data-dir on the testrunner), its default `--data-dir` was the production `/var/lib/imagesrv`, and nothing referenced it. Owner's decision 07/11.
- **An answer the boot menu or the agent does not understand ends on the failure screen, not in a silent local boot** (#2666, Changed; owner 07/11, from the #2578 trust-model review). An unsupported `schema` used to turn the GRUB file into a silent `chain_local`, and the agent showed "no work for this machine". Now, when the menu request arrived on a card the server distributes images on (`hello.serves_images` -- today the deploy card only; a distributing classroom card in v2 joins there, for both screens), the server adds `answer_failure_screen` and the menu serves the normal agent entry (`# decision: answer-failure-screen`, clean kernel line, principle 2). The agent's `decide` returns `bad_answer` for any schema other than 1 (an unparsed answer too), and `die_local` shows the reason in Hebrew with "אתחל עכשיו"; nothing is written to a disk. Loop guard: the #75 budget (`bootguard.ATTEMPT_LIMIT`, three servings) counted in `boot_attempts` as `answer-failure` (`server/agent/answer_failure.py`), time-bounded by a 10-minute sliding window; after it, the local disk. Unchanged: a network the server does not distribute on, any doubt, an unverified identity (#2411), the server's own probe, and a server that is off all boot the local disk with no screen. A boot-path change: BIOS and UEFI on metal before a release (#1663).
- **A BitLocker volume is captured and restored sector by sector, like FOG, Clonezilla and Ghost** (#1840, Changed; Nadav 07/11). Until now a partition carrying `-FVE-FS-` refused the whole capture (#671, #1806). It is now read with `partclone.dd` -- the path every partition without a filesystem we know already takes -- and recorded as `fs: "BitLocker"` (also when busybox's blkid says `unknown`): never shrunk, never grown (`_mark_expandable` skips it), never mounted (`used_bytes: null`), role `data`, and its stream carries a sha256 that the restore checks like any other. A target smaller than the layout is refused by check 2.7 before a byte is written, and the refusal now says the volume is encrypted and copied as it is. The key stays in the source's TPM, so on another computer the copy asks for the recovery key -- and the operator is told: before the first byte the capture's target carries "מוצפן ב-BitLocker: יועתק כמו שהוא, בלי כיווץ; במחשב אחר יידרש מפתח שחזור" (orange to its done, also in a direct send's second pass); the console shows a "BitLocker" tag in the library and the drawer, an "הצפנה" row, and the same sentence in the round window's orange line (`bitlocker` in `GET /api/console/images`); a restore's done is orange with the same words in past tense. The hostname (`code: "bitlocker"`) and the drivers (`skipped`/`bitlocker`) never touch the volume and say they skipped it because of the encryption; the UEFI boot entry (#433) is still written, it sits on the ESP. A BitLocker check that could not run still refuses before a byte. Static assets `?v=12.79`. Not verified on metal with a real BitLocker disk.
- **Static assets on one `?v=12.90` in round/1107c** (#1858, #2670, #1781, #1857, #1840, #404, #1920, #2684, #2682, Changed). The nine console PRs of the round bumped the includes on their own branches to 12.82, 12.84, 12.83, 12.85, 12.79, 12.86, 12.87, 12.91 and 12.92; every include in `index.html` and `monitor.html` is now on one value, 12.90. None of these branches was released, so the number only has to differ from main's 12.81 and be the same everywhere. `monitor.js` stays `?v=3.42`.
- **The database backup is daily at the hour the operator chooses, and right after an image is uploaded or deleted** (#1956, Changed). It was hourly and kept 30 days. The timer now ticks every minute and `backup_job` decides: the chosen hour (`backup_time`, default 02:00), an image event from the journal, or a destination not backed up to yet. Image events inside 15 minutes of the last attempt are one backup. A running round makes it wait, and no day is skipped. Backups keep to a reserved size (`backup_reserve_gb`, default 5 GB, at most 20% of the drive): the oldest goes first, never an image, and the new backup, the last good one and one from each of the last three days are always kept. If those do not fit, nothing is written, nothing is deleted, and the health row is orange with the reason. "Stale" on the health page moved from two hours to 26. New: `POST /api/console/backup-policy`, the console row "מדיניות גיבוי המסד", and step 6 "גיבוי" in the native installer (nine steps) with `backup_time` and `backup_reserve_gb` in the answers file.
- **The console drops ten of Impeccable's 14 "generated UI" tells** (#2061, refs). Toasts, the mapping note and the VM-update note keep a full hairline border instead of a thick one-sided stripe; KPI tiles and disk tiles carry their state colour on the whole border instead of a rounded-card top bar; the LED dots lose their coloured glow; the task-panel header, status bar and monitor bar get 3-6px of vertical inset. `tests/impeccable_baseline.json` shrinks from 14 to 4 entries (the gate fails on a stale one). Left open, needing a mockup or a decision: the navigation selection stripe, the indeterminate progress bar (marquee + stripes). `?v=` 12.78.
- **The first hello no longer waits for the full hardware probe** (owner 19/10). MAC and the disk list remain synchronous for the server's first decision; the bounded background probe is sent in a later hello. Its marker expires, and a probe that exceeds 35 seconds is killed and logged rather than silently treated as complete.
- **SMART health probes no longer wake sleeping disks** (owner 19/10). Agent health checks pass `-n standby`; smartctl's standby exit is stored and shown as `not checked (standby)`, never as healthy.
- **Initramfs uses zstd only when the target kernel explicitly supports it** (owner 19/10). Builds targeting a kernel with `CONFIG_RD_ZSTD=y` use reproducible `zstd -19 -T0`; an unreadable or non-enabling kernel config visibly falls back to gzip. ISO inspection now selects gzip/zstd from magic bytes and rejects unknown input instead of guessing.
- **DHCP answers are accepted on one-second retry boundaries during boot** (owner 19/10). Both udhcpc calls (the #2040 server-identity probe and the #1949 bind) now make 12 one-second attempts instead of four three-second attempts each: the same 12-second no-answer ceiling, while a lease available on the second attempt is used about two seconds sooner.
- **הקצב הלומד מגיע לשיא בפחות גלים ומתחיל מכונה חדשה מראיית הצי** (#1758, ברזל 19/10, משכפל 2). שיא נקי במיוחד — פחות מ-0.5% שידורים חוזרים, פחות מפקיעה אחת ל-GB, בלי ניתוק, ועם שיפור goodput מעל הרעש — מטפס 300m במקום 100m, בלי לעבור גג או קצב שנזכר כלא-בטוח. מכונה שלא נראתה כלל מתחילה צעד אחד מתחת לקצב הגבוה ביותר שמכונה אחרת הוכיחה בבטחה באותו עומס; בלי ראיית צי נשארת הפתיחה הקודמת; מכונה מוכרת במספר מגירות חדש נשארת ב-×0.75 לכל הכפלה (#1842). ספי העצירה, הירידה, הניתוק והמצב "לא נמדד" לא השתנו.
- **משכפל לא נכבה לבד כשיש דיסק עם בעיה — רק בלחיצה על "כבה"** (#2024, הכרעת נדב 22/10). בסוף סבב, "שחזור אימג׳ מהשרת", שיכפול מקומי ו-USB: יעד אדום או כתום — נכשל, דולג, בוטל, הושלם עם הערה, אימות אחרי הכתיבה שלא אישר (‏`unverified` או שלא נרשם), בדיקת כתיבה איטית, דרייברים שלא הונחו או דרייבר אחסון שלא הוגדר — או יעד שהתוצאה שלו לא נקראה, משאיר את התוצאות על המסך **בלי ספירה ובלי תקרה**, עם "המחשב נשאר דלוק כי יש דיסק עם בעיה — לחצו 'כבה' כשסיימתם". כל מגירה/יעד בעייתי מודגש (רקע ומסגרת אדומים או כתומים) והשורה שלו היא הסיבה. הכול ירוק — כמו קודם, 20 שניות וכיבוי. התקרה של 300 שניות (‏`END_HOLD_S`) בוטלה. המחיר, שנדב קיבל: משכפל שנשאר דלוק לא מצטרף לבד לסבב הבא.
- **דיסק יעד כתום נכתב בלי שאלה — שאלה אחת לא עוצרת יותר גל שלם** (#2042, נדב 23/10). בסבב חדר, במשיכה מהשרת, בהפצה ישירה ובשחזור תחנה, שער ה-SMART (`smart_gate`) כותב דיסק כתום (אזהרת SMART או "נכשל בשיכפול הקודם") בלי לשאול; עד היום שאלה על WD אחד (‏187=1682) עצרה את הגל 113 שניות עד תשובה מהקונסולה. מגירה כתומה שהסתיימה מקבלת הערה כתומה עם הסיבה — "SMART: שגיאות שלא תוקנו (187)" — במסך המשכפל ("הושלם — …") ובשורה מתחת למגירה בעמוד החדר בקונסולה. ב-`disk_event` שלה `decision: null` (איש לא הכריע). אדום וירוק — ללא שינוי. מנגנון השאלה נשאר בקוד ואינו נקרא (#2044).
- **מסך המשכפל בלי פס שאלת ה-SMART** (#2347, הצד של C ב-#2044). הפס "החלף דיסק / דלג על הדיסק / כתוב בכל זאת…", המקשים R/S/Enter שלו והשורה "ממתין להכרעת SMART" יצאו מהגואי. הסוכן לא שואל מאז #2044, ולכן הפס לא יכול היה להופיע. שורת `smart_prompt=` מסוכן ישן נרשמת כמפתח לא מוכר ואינה מציירת דבר. חלון אזהרת ה-SMART נשאר בשחזור לדיסק של מחשב הבנייה, בקליטה ובשיכפול המקומי.
- **מחשב שיכפול עם שתי מגירות ומעלה מפענח את הזרם פעם אחת, לא פעם לכל מגירה** (#1746). נמדד על המשכפל ב-18/10: מגירה אחת ב-450m, שתיים ב-264–370m, והמעבד (‏i5-650, שתי ליבות) הוא שהגביל — כל מגירה הריצה `zstd -dc` משלה על אותם בייטים. עכשיו `zstd` אחד מזין את כל המגירות דרך `fanout` שני, והבידוד לא זז: מגירה שמתה נפסלת לבדה. ‏`zstd` שנכשל מכשיל את כל המגירות שהזין בשם הזרם ("פענוח הזרם נכשל"), בלי לרשום כשל על דיסק תקין. המונה של כל מגירה נשאר בבייטים דחוסים (`fanout -U`). עם מגירה אחת — כמו קודם. מתגי ניסוי לברזל ב-`/run/imagectl/tune`: ‏`IMAGECTL_DRAWER_DECODE`, ‏`IMAGECTL_DRAWER_NICE`, ‏`IMAGECTL_DRAWER_DIRECTIO`. הקצב על ברזל עוד לא נמדד.
- **השרת מתקין בלי Recommends** (#1987). ‏`--no-install-recommends` במתקין (`setup-boot-server.sh`, גם חומת האש), בהכנת מארח ה-VM (`vmupdate-host.sh`, שגם כפתור העדכון מריץ) ובהוראת הקרנל של `verify-boot-payload.sh`. המתקין החי של ה-ISO, עדכוני המערכת ובניית ה-initramfs כבר התקינו כך. על Debian 13 נקי (‏debootstrap, ‏testrunner, ‏22/10) הסגירה של המתקין ירדה מ-626 ל-288 חבילות (338 נשמטו), ובין הנשמטות `python3-python-multipart`, ‏`python3-h2` ו-`qemu-system-gui` (‏#1975). שתי חבילות שהשרת משתמש בהן הגיעו עד היום רק דרך Recommends, ולכן נוספו במפורש: `dbus` (‏hostnamectl/timedatectl) ו-`linux-image-amd64` (‏#904, ומכשיר ה-guestfs). טסט סורק את כל הסקריפטים ונכשל על התקנה בלי הדגל.

### הוסר
- (#3173): ‏udpcast הוסר מהמוצר, ומנוע החתיכות הוא מנוע השידור היחיד (נדב 21/11). ‏`udp-sender` ו-`udp-receiver` יצאו מה-initramfs (`tools/build_initramfs.sh`), והחבילה `udpcast` יצאה מה-ISO (`tools/iso/packages.txt`) ומרשימת הרישיונות. חומת האש סוגרת את 9000–9001/udp ופותחת רק את 9002–9003/udp (הנתונים ומשוב הקצב של מנוע החתיכות, `portbase`+2 ו-`portbase`+3), ועדיין רק למחשבים רשומים. סבב כיתה נכשל בגלוי ("סבב כיתה יגיע בגרסה 2") עד גרסה 2, כי לתחנות אין נתיב חתיכות. ‏`stream_engine` יצא מההגדרות; ערך ישן שנשמר נרשם ביומן פעם אחת ואינו נקרא. ‏`tests/test_no_udpcast_3173.py` שומר שקוד הייצור (`server/`, `agent/`, `boot/`, `tools/`, `installer/`, `deploy/`) לא יחזיר אותו.
- **Two dead-code removals** (refs #1691, refs #1693, Removed). `openWizard` (`server/static/console.js`) had no caller in production, only its own tests; it is gone with them. `tools/lab/ci-host/codeql-measure.sh` had no reference anywhere; it is gone (the owner's decision of 04/11; `reset-test-server.py` of #1693 is still open). No behaviour change. Static assets `?v=12.80`. The other dead items listed in #1691 are still open.
- **SMB and NFS are no longer backup destinations** (#1956, refs #1965, Removed). Backups go to `<data_dir>/backups` on the server's drive, or to a mounted folder; there is no "not chosen" any more. A server that saved a share backs up to its own drive at once. The saved setting, the fstab line, the credentials file and the share stay as they are, with an orange notice, until the operator chooses a destination. Nothing is deleted from the share.

### אבטחה
- **Security fixes (entered in v0.94.0, first public here).** Nine PRs, summarised without reproduction detail. The public Security Advisory of this release has the severity of each.
  - The first wave of a round writes only the disks the console showed when they were chosen. A drawer swapped between the choice and the next hello fails by name instead of being written (#3017).
  - The secondary-server port caps the request head, the read time and the number of connections before authentication. Several agent-side endpoints are tightened: a source gate, no name taken from the request body, response caps and journal caps per source (#3023).
  - Console and authentication. The MFA login body has the same cap as login. A disabled or deleted user's session cookie does not come back to life. Non-finite numbers in a request are a 400 instead of a server error. The VM viewer re-checks admin rights. Every console response carries security headers (CSP frame-ancestors, nosniff, referrer policy) (#3005).
  - Raw exception text (paths, library errors, command output) no longer reaches the operator in any channel. It goes to the server log, and the operator sees our own sentence (#3006).
  - Agent hardening when reading and writing inside an image: regular files only, `nodev,nosuid` mounts, a strict argument for the ESP repair, and twin-disk and identity checks on capture and cancel (#3013).
  - The DHCP client line gets the hostname only when it is a valid name. The TFTP bootstrap menu is rewritten on every start, so a changed boot-menu password takes effect (#3014).
  - No partition name or partition GUID of a source disk leaves the machine in logs or reports (#3015).
  - The admin guide and the console's deploy-network page warn that deploy-network isolation, port security and DHCP snooping are part of the security model (#3018).
  - iSCSI discovery says openly that CHAP applies to the login only. Before, it took the CHAP secret and dropped it in silence (#3019).
- **A manual install no longer falls back to admin/admin** (#2593, Security). `deploy/setup-boot-server.sh` called `users.ensure_admin(conn)` when no `--admin-pass`/`--admin-pass-fd` was given, so a manual install had a known password until the forced change. It now stops (exit 1, before touching anything) when there is no password and no admin in `<data>/imagesrv.db`; when the DB exists but cannot be checked it also stops rather than assuming. A re-run (`--force`) on a server that already has an admin continues without a password and does not touch that admin. The ISO path is unchanged (`answers.sh` already rejects an empty password). `ensure_admin` itself stays for server start on an empty DB (tests, simulation): an existing admin/admin server stays reachable and keeps the forced-change 403. Docs: `server-install.md`, `interfaces.md` accounts section, the Haifa runbook command.
- **New passwords use 600,000 PBKDF2 iterations, and an older record is upgraded on a successful login** (#2591, Security). `users._ITERATIONS` 200,000 -> 600,000 (OWASP, PBKDF2-HMAC-SHA256); measured on the testrunner (i7-10700, 07/11/2026): 82 ms -> 252 ms per hash. `users.verify` re-hashes a record with fewer iterations after the password matched, with `UPDATE ... WHERE pw_hash = <old>` so a concurrently changed password is not overwritten; `auth_epoch` and `must_change_password` are untouched, a higher stored count is never lowered, a wrong password changes nothing, and a failed write is logged and does not fail the login. No user is locked out: `verify` already read the parameters from the record.
- **Nothing is written to a disk before the server confirms the job is open for this machine, and an image is served only inside such a job** (refs #2657, Security). A hello answer that says "restore" was acted on as it stood: the write check, TRIM and the partition table ran before any evidence that the round was still open, and a round that had ended was noticed only at the stream, with the disk already wiped. Now the station (`do_restore`) and the cloning room (`do_restore_drawers`, the receivers of a direct send included) send the job's first progress report synchronously and go on only on `ok:true` carrying the same `session_id` back (`agent/lib/core/opengate.sh`); anything else -- `not_open`, `not_member`, a member that already ended, an error, no answer, a body that is not JSON -- boots the local disk with nothing written, before the SMART/RAID gates. The server returns `session_id` only for a report it recorded for an active member. `GET /api/v1/images/<id>/manifest|files|readback` now also requires the machine leased on the source address to be a member of an open round or pull of that image (403 `image_fetch_refused`, journaled and throttled like the identity refusals); the GUI restore's console session opens the manifest alone, before its pull. The GUI restore no longer goes on when its pull did not open (it used to erase the disk and fail at the stream), and passes the same gate on its pull id before the disk. With `identity_check` off the image check does not run, as before. Server and initrd are deployed together. Not the channel itself: that is #1076.
- **iSCSI discovery no longer writes records in a name the target chose, and the CHAP secret is off `argv`** (#1983, security, Low). `iscsiadm -m discovery` without an op writes a record as root for every name SendTargets returns; measured on Debian 13's open-iscsi 2.1.11 against a loopback stub, a `../` name landed outside the DB (CVE-2026-44943, open in trixie). Discovery now runs with `-o nonpersistent`. The node record is created in `iscsi_login` (`-o new`, only when none exists), after the IQN and the portal pass the same check as the console's input, and a step that fails stops the login instead of being ignored. A name that is not an IQN is dropped and counted: a warning in the wizard and in the test, and a named failure when none is left. The CHAP secret goes straight into the record file, because `-v` is iscsiadm's only channel and `ps` shows it to every local user. Not yet run against a real target or a real login (#2559). `static` bumped to `?v=12.80` (after #1375's 12.79), and to `?v=12.81` with #1691 in round/1107b.
- **The lab gate reads the whole initrd, and the stations' boot payload goes through it** (#1630, security, Low). `tools/iso/initrd-lab-gate.sh` listed the initrd with `cpio -t`, which stops at the first archive's `TRAILER!!!`; the kernel unpacks every archive after it, so lab access in an appended archive (one gzip member, a second gzip member or a second zstd frame) passed. The new `tools/iso/initrd-list.py` reads newc entries to the end of the stream as the kernel does, and a stream it cannot read to the end is a failed inspection, never a clean one. `tools/boot-payload-build.sh` (firstboot, the update button, the ISO's prebuilt payload) now runs the gate on every built `.new` before it replaces anything: lab access without `--lab` stops the build, the previous payload stays as it was, and no `.new` is left in the HTTP root. Only `build-iso.sh --lab` passes `--lab` on.
- **The console (:8081) refuses requests from other pages** (#1633). Every console response carries `X-Frame-Options: DENY`. A POST/PUT/PATCH/DELETE whose `Sec-Fetch-Site` is present and not `same-origin`/`none` gets 403 (`cross_site`). Without `Sec-Fetch-Site` (an older browser), an `Origin` that is not exactly the request's scheme, host and port, or `Origin: null`, gets 403 (`cross_origin`). A state-changing request must carry `application/json` (or `application/x-tar` for the image and driver uploads), or no body at all; otherwise 415 (`body_type`). A request with neither header passes: agents, curl and the interserver channel are not browsers and do not carry an administrator's cookie. The agent port (:8080) is unchanged. CSP stays in #2493.
- **ממצאי CodeQL שאומתו (#2160).** (1) משני שהותקן עם `--primary-url` בשם מארח: השרת השאיר `primary_ip` ריק בשקט, וכל חילול של חומת האש מהקונסולה (הדלקת הפצה, שירותי כרטיס) פתח את 8443 מכל הכרטיס, בלי `saddr`. עכשיו השם נפתר ל-IPv4 בעלייה כמו במתקין, ושם שלא נפתר מסרב לחולל את חומת האש בשם, במקום לפתוח אותה. (2) גיבוי `/etc/network/interfaces` של המתקין וסמן ההחזרה של שינוי רשת נכתבים 0600 ולא 0644. (3) ‏`/api/v1/agent/log` מחזיר "not gzip" קבוע; הפירוט של zlib נשאר ביומן השרת.

### תוקן
- (#3756; patch): a typed `reboot` or `poweroff` on a cloner (ssh, the lab) works. PID 1 is `/bin/sh /init`, so busybox `reboot`/`poweroff` without `-f` signalled a PID 1 that drops the signal and exited 0 (metal 21/11, cloner 2: same boot_id and uptime 220 s three minutes after). `/bin/reboot` and `/bin/poweroff` of the initramfs are now `agent/imagesrv-power`: `reboot` = sync + `reboot -f`; `poweroff` = the agent's own `safe_poweroff` (Wake-on-LAN armed first, nothing powered off when it cannot be); an explicit `-f` (every call the agent makes) goes straight to busybox; a return is a failure (rc 1). Not changed: `halt`. Not run on metal -- the evidence is a changed boot_id or no answer, never rc 0.
- (#3124, part 3, B-NET-18; patch): the sender's send buffer is no longer a tenth of the ask. The server raises `net.core.wmem_max` to 4194304 (`deploy/91-imagesrv-net-buffers.conf`, the ask of `chunkcast send`) in `setup-boot-server.sh` and in `tools/server-upgrade.sh` (step 3d), with the value read back (`sysctl -n`); a ceiling that did not take is a warning in the upgrade status, not a rollback. Not run on metal: the check is `sndbuf 4194304 <granted>` in the next wave's send log, with granted >= 4194304.
- (#2750, part B slice 3): console `POST /net`, `PUT /net/{mac}`, `POST /machines/{mac}/learning` and `PUT /tools/selection` do their sqlite work in `run_in_threadpool`, not on the event loop; the #2750 scan covers `net.py`, `learning.py` and `tools.py`, and a behaviour test holds the write lock while `/me` is requested.
- (#3104, part): behaviour tests for the failure branches of `capture._verify` that mutmut found unlocked (unreadable staged manifest, manifest failing at verification after passing the PUT, target outside the library root, image id already present): each ends `failed` with its own reason, not the "crashed" catch-all. Tests only; no production change.
- (#3942): a direct send to a drawer smaller than the source layout shrinks to the smallest drawer chosen, or refuses before the first byte is read, by that drawer's name. The server hands the build machine `task.direct.target_bytes`/`target_name` (`direct.target_floor`); pass 1 ends its layout 64MiB before that drawer (the tail of #1202/#1171, on the RAM view, after the same "כווץ ושלח"), and the fifth gate of `capture.sh` names the drawer when the layout still does not fit. A chosen drawer with no reported size is `null` and said by name in the open's journal and the agent log -- not "no limit". Not verified on metal (500GB to 256GB, metal 20/11 `room_13e6b4ec`).
- (#3124, part 2, B-NET-18): `chunkcast send` reads back `SO_SNDBUF` and prints `sndbuf <asked> <granted>` once at the start (`-1` = not read, never the ask), the sender's half of the receiver's `rcvbuf` line; `chunklog` counts the line as progress, not as the reason a send failed. Not done: A-NET-05, B-DSK-53 and the rest of the 14 rows.
- (#3124, part): chunk-engine touch points that were swallowed or unmeasured. `chunkformat.decode_frame` stops a `zstd -dc` that does not return in 60 s and says `Underived` (it waited forever); the chunk-list temp file of a send pass that cannot be removed is named in the log (`chunksend._drop_chunks_file`); an unreadable `disks_json` in `ledger._inventory` and `chunkledger._hello_disks` still reads as no disks but is logged with the MAC. Not done here: A-NET-05, B-NET-17/18, B-DSK-53 and the rest of the 14 rows (agent C and shell code; not measured on metal).
- (#3056, part): the operator's toolbox choice now reaches the station in the hello answer. The build machine's hello carries `tools_selection` (the saved "build" ids; `[]` = none chosen) while `capabilities.TOOLS` is on, and `tools_selection_ids` (`agent/lib/tools/toolbins.sh`) reads it before the `/etc/imagesrv/tools-selection.json` file that no build path packs. Not done: the initrd still does not pack the binaries of the chosen tools (no build path passes `--tools-selection`; the size of packing every catalog tool is not measured), so a chosen tool whose binary is absent is still not runnable. `capabilities.TOOLS` stays off.
- (#2750, part B slice 2): console `backup-target`, `backup-policy`, ISO folder create/upload and driver upload/delete do their sqlite work in `run_in_threadpool`, not on the event loop; the #2750 scan covers `backup_target.py`, `drivers.py` and `isos.py`, and a behaviour test holds the write lock while `/me` is requested.
- (#3686): the VM-disk capture (`server/vm/vmdisk.py`) takes its zstd level from the brain's rule (`ingest.compression()`, B3669a) for both the chunk compressor and the manifest's `compression` field; the parallel `CAPTURE_LEVEL` constant is gone. The level stays 3. A test moves the brain's level and checks both follow.
- (#2160, part): `tls13_only_context` switches the old protocols off with one `set_options` call per `OP_NO_*` flag, not one OR'd call. The context is the same (TLS 1.3 only); CodeQL's py/insecure-protocol does not read the OR'd form as a restriction, so #652/#653 on `storage_client.py:222,583` stayed open after e9c4b2ba5. A test pins the call shape and the result.
- (#3906): "שחזור לדיסק הזה" on a build machine writes this machine's name (metal 20/11: an ext4 restore came up as `lnxsrc-ext4`, with no hostname line in the log). `single_restore_run` now calls `sr_name_machine` before the drivers: the name the server holds (`name` of `/agent/state`, read by the bridge before the write) through the same `write_hostname` -- Linux in `/etc/hostname`, Windows in the hive (a hive not synced is written, with a note, #3167). No name, an answer that did not read, or a failed write leaves the restore done with "שם המחשב לא נכתב: <why>" in the target's error, the log and the success card. Not yet run on metal.
- (#3907): a restore refused before any write because "תמיכה ב-HDD" is off no longer says "הכתיבה נעצרה, הדיסק במצב לא תקין": `hdd_target_gate` leaves `refused_before_write` (positive evidence -- it runs before the first write) and the failure screen says nothing was written, the disk is unchanged, and the reason. A real write failure keeps its words.
- (#3771): the network-change confirm window expires on `CLOCK_MONOTONIC` (`deadline_mono` in `pending.json`, shared by the console and the rollback unit within one boot), so a wall-clock jump forward no longer rolls the change back before the operator confirms; a marker without it, or from another boot, keeps the wall-clock rule and the #3752 fence.
- (#3788): the cloner waiting screen's write-check reason (`IdleDisk.wtext`, field 19 of `cdisk=`) holds 320 bytes instead of 160, and a reason that is still longer ends in "…" on a character boundary, instead of stopping as if it were whole.
- (#3739): `tools/server-upgrade.sh` draws the server's boot-screen picture (`/usr/share/imagesrv/splash-640x240.raw`, by the GUI binary's `--splash-raw`) after the payload build, so a server that was set up before its first payload build (the lab server) no longer fails `imagesrv-boot-splash` with "no prebuilt screen" on every boot. A failed draw or a short file is a named warning, never a picture the service would pick up; an installer's copy survives a failed draw. Not verified: the real GUI binary and a cold boot (LabRoot was read only).
- (#3864): `test_a_finished_wave_teaches_the_next_one` moves `first_moved_mono` back together with `first_moved_at`, so the wave it simulates is 1000 s long on both clocks after #3769. Test only; no production change.
- (#3867): `test_the_restore_shows_its_progress_on_one_gui` expects the U+2066/U+2069 isolates (#3053) around the rate, written as escapes. Tests only; the rate and the time left are still required on the card.
- (#3523): the chunkcast sender's default read-ahead (`posix_fadvise`, `CC_AHEAD`) now asks for the chunks AFTER the current one on a first pass; with no chunk list it advised the current chunk four times. Not yet measured on metal.
- (#3721): `disk_failures_refresh` and `disk_f1_refresh` build the new file under a name of their own (`mktemp`) instead of a fixed `.next`, so the kiosk and the agent refreshing together no longer make one of them report "not read". A failed `mktemp` or `mv` still returns 1; a test runs two overlapping refreshes.
- (#2750, part B slice 1): the console disk-set routes (`create`, `assign`, `replace`, F1 mark) run their sqlite work in `run_in_threadpool`, not on the event loop; the #2750 scan test now covers `server/console/disk_sets.py`.
- (#2061): console toasts mark errors as urgent alerts and ordinary messages as polite status updates for screen readers.
- (#3008): a pulled disk (`cause=removed`) does not raise a drawer's `cable_fail` in the learned port history; a test pins it.
- (#3819): B5 `UNMEASURED` now says why in `w_ms_from`: `none:no_counters` (the drawer's counters were not read) or `none:no_writes` (read, but no write completed). The verdict and the 250/1000 ms thresholds are unchanged.
- (#1793): a drawer with a server-recorded `disk_failure`
  is excluded from the goodput denominator and holds the learned rate. Stream
  losses still count as zero; an unclassified failure is `unmeasured`.
- **`_lc_gpt_why` strips the log stamp (`[HH:MM:SS]` or `[HH:MM:SS rtc]`) from the lines it puts in a local clone's partition-table error, and the beep-log test expects the `rtc` stamp** (#3866, Fixed; patch: the stamp of #3850 spent 4 of the 240 characters on each of 3 lines, so the cause was cut before its `<guid>`; no screen). `tests/test_beep_log_3106.py` accepts `( rtc)?` in its stamp regex; the played-line is still required, by name. Nothing in production parses the stamp.
- **`never_woke` and `timeforecast` read `wol_wakes` on the clock it is written in, so a wall-clock jump no longer fakes or hides a "did not wake" note** (#3826, Fixed; patch; follows #3768, built on #3806). `never_woke.waiting` and `timeforecast.started` defaulted `now` to `time.time()` and compared it with `sent_epoch` (steady clock since #3768); they now default to `steadyclock.now()`.
- **Agent log lines written before the clock is set from the server are stamped `[HH:MM:SS rtc]`** (#3850, Fixed; patch: the format of a log line, no screen). They carry the RTC, which on the J1 cloners ran 835 s and 7273 s off, and read as mid-round events. `log()` marks them until `clock_from_server` writes `$RUN_DIR/clock.ok` (clock set, or already within 2 s); the `clock: set from the server` line says how many lines before it are stamped rtc. Nothing is rewritten; the log stays append-only.
- **`test_the_diag_keeps_no_identifier_from_the_disks` no longer depends on the tmp path** (#3052, Fixed; patch: a test only, no behaviour change). The diag prints the sysroot's path, and `usb_scrub` (fail-closed, by design) drops every line with a `XXXX-XXXX`; a testrunner tmp dir like `.../1112-205126-2062-2443/` made the count 10 instead of 8. The test now counts 8 plus what the same paths lose in a control diag with nothing in the log, and runs from four dirs (plain, `2062-2443`, with a space, 16 hex). `USB_ID_RE` and the `== 8` are untouched.
- **A test that a drawer completed in the background does not write the round's `udp_drops.json`** (#3293, Fixed; patch: the guard `[ -n "${CHUNK_TELL:-}${CHUNK_BG:-}" ]` in `chunkrecv.sh` came with #3288 without a test). `tests/test_chunk_bg_udp_drops_3293.py`: the round's report stays byte for byte its own, and a receiver without `CHUNK_BG` does rewrite it.
- **Capture and direct distribution reject manifests containing non-finite numbers** (#3090, Fixed). The server returns HTTP 400 before storing the manifest. Library scans report affected files and exclude those images from console details and agent downloads. Image archives (upload and server-to-server transfer) with such a manifest are refused before anything is written.
- **Linux post-deploy refuses linked directories before writing the hostname, resetting clone identity, or reading OS metadata** (#3083, Fixed). Debian and Ubuntu images can still use their standard `/etc/os-release` and `/lib` links.
- **Both restore screens show when the image list is loading or could not be read** (#2656, Fixed). The empty-library message appears only after a successful read with zero images.
- **A WoL cancels a poweroff/reboot request that was still waiting for the machine** (#3504, Fixed; patch). Before: "power the room off" and at once "open a round" -> the WoL woke the cloner, and its first hello took the old request and shut it down in the middle of the new round's boot (metal 15/11, cloner 2). Now `wol.wake_machine` / `wake_group` delete the pending `power_requests` row of every machine they sent a packet to, journaled as `power_cancelled` (the newer intent wins, by name). Without a wake the request is delivered as before; the TTL is unchanged. The missing `room_rewake` in two of the metal runs is NOT explained by this change (hypothesis `joined` in `session_members` stays unproven; see the PR).
- **A reinstall keeps the per-NIC services the operator saved** (#3489, Fixed; patch). `install_firewall` built its generator arguments from the two roles only, so a reinstall rewrote the default ruleset and re-opened a NIC the operator had closed (console off, netboot off). It now reads `NicServices.firewall_services()` (new `installer_firewall_services`, not a copy of `defaults()`/`effective()`) and passes `--per-nic --service`, exactly as the console's `regenerate_firewall` does. An unreadable record, or saved services with no visible NIC, stops the install instead of writing the default ruleset (principle 5). A server nobody edited is unchanged.
- **K5 `FILL_SOURCE` is recorded once per (wave, drawer, partition) and again only when the decision changes** (#3837, Fixed; patch). `Brain._record` wrote a `brain_decisions` row on every progress report (15 rows in 59 seconds with 2 distinct contents, LabRoot 19/11). It now keeps the last (verdict, source, neighbours) per key, like `_told` of `_limits`; `missing` and the `sanity`/`away_s` text no longer make a row. Test: `tests/test_fill_source_dedup_3837.py`.
- **K7 (HTTP budget) no longer takes card noise for a broadcast, and no longer says CLAMP when the budget did not drop** (#3838, Fixed; patch). A card measurement below one budget step (`STEP_BPS`, an existing constant, no new setting) keeps the asked rate and the evidence says what the card measured against what was asked; `CLAMP` needs a drop of at least one step (900 -> 899.8 is not one). Direct distribution (sender = build machine) stays open as policy.
- **K7 (HTTP budget) does not decide in a direct send: no CLAMP, no rate change, and the decision says `n/a: direct — השולח הוא מחשב הבנייה`** (#3838 item ג, Fixed; patch). K7 budgets the server's card, and in a direct send (`direct.is_direct_wave`, the build machine is the sender) the stream is not on it. The reading carries `direct` (positive evidence only: a wave that is `sending`/`repairing` and direct; unread = not direct, K7 as before); the step returns the new verdict `NOT_APPLICABLE` with the budget unchanged, recorded once when it starts with that `outcome` (#3750: not empty). Budgeting the sender's own card is a separate rule, not built. Test: `tests/test_brain_budget_direct_3838.py`.
- **A direct-send wave that fails now stops the chunk engine's sender at once, so the next wave is not refused for ~3 minutes** (#3842, Fixed; patch). `SessionStore.fail` does not call `on_closed`; `direct.task_block` (no live targets left) and `direct.fail_round_of_task` now call it after a successful `fail` (it is limited to the wave's id, and a second stop is harmless). Before: the sender held the only slot until "no machine showed up" (180 s) and every new wave was refused with "the engine is still transmitting".
- **GUI bidi: "114.7 MB/s" and "/dev/sda" stay one LTR run inside a Hebrew line** (#3053, Fixed; patch). `sr_pace_text` (`srgui.sh`) wraps the rate in U+2066/U+2069 (the method of #3388), and the capture picker (`screens_capture.c`) draws the device through `bidi_isolate`: the restore line no longer reads "MB/s 114.7" and the picker no longer reads "dev/sda/".
- **A direct send that ended closes everything it owns: the source task, the wave and the round** (#2985, Fixed; patch). A source that reported `failed` left the wave `open`/`running` and the round `active`; a source that vanished after the round closed left its task `running`; a round failed by the index-preparation gate (#3137) left the task `pending`. New `rounds/direct_settle.py`, called from `room.tick`: a failed/cancelled source fails the round by name (the source's own error when it gave one; not when a receiver already finished writing), a failed round cancels its source task, and a closed round whose source stayed silent for 120 s fails its task with the reason. #2885 (per-drawer result, stuck source bar, duplicate round row) is not part of this.
- **The installer's RAID summary row and the cloner hero line no longer truncate; the `-Wno-error=format-truncation` exception is gone from the native-gui test build** (#3496, Fixed; patch: buffers sized to the longest value they can hold -- `INSTALL_MAX_DISKS` members whole -- and a test that draws a 16-drive array)
- **The background jobs of `attended_start`, `held_beat_start`, `_monitor_waiter` and `event_beep` no longer hold a `$( )` capture open; one helper, `bg_detach_fds` (`bgfds.sh`), replaces the two copies in netcache/probe_bg** (#3548, Fixed; patch: the same mechanism as #3524 -- a job started inside `$( )` after a redirected call inherits the capture's pipe on fd 10+, and the capture waits for the job. The fds are pointed at /dev/null, not closed; `event_beep` also redirects 1-2.)
- **WoL learning measures durations on the steady clock, so a wall-clock jump mid-wake no longer fakes `wol_no_wake` or poisons `typical_s`** (#3768, Fixed; patch; follows #3752, built on #3777). `learn/wol.py` takes `steadyclock.now` for `sent_epoch`, the wake's age, `seconds` and the sweep; `sent_at`/`answered_at` and `net_devices.last_seen` stay wall-clock. A sample whose gap falls outside [0, `ANSWER_S`] (a jump between process restarts) closes the wake with no `seconds`, so it never enters the median.
- **K16's time forecast learns only from waves with the same number of cloners** (#3572, Fixed; patch). `learn/eta.py: _wave_samples` kept a past wave when the machine had the same number of drawers in it, whatever the number of cloners: two 6-cloner waves (184 and 276 Mb/s) in the median made a 1-cloner forecast 969 / 887 / 592 s against 389 s real (+149% / +128% / +52%, metal 16/11, r18). A wave counts now only when `len(delivered)` equals the number of cloners of the wave being forecast; none -> `no_history`, as before. K3 already takes the rate only from a wave on the same drives (#3640). The window, the thresholds and the calibration are untouched. Test: `tests/test_learn_eta_wave_size_3572.py`. Not verified here: the metal series (`needs:metal`).
- **A wall-clock jump between a drive's `first_moved_at` and `moved_at` no longer poisons the learned drive rate** (#3769, Fixed; patch; continues #3752). `reports.stamp_movement` now writes a monotonic value and a process id next to each stamp (`first_moved_mono`/`first_moved_boot`, `moved_mono`/`moved_boot`, server-only, same process = valid), and `drive_rates.record_wave` measures the seconds with them when both stamps come from the same server process. An old report without them, or a server restart between the stamps, stays on the wall clock with the same negative-value guard. Based on #3777 (`steadyclock`). `docs/architecture/interfaces.md` (`targets_json`). Test: `tests/test_drive_rate_mono_3769.py`.
- **K5's sanity check says WHICH input is missing, and keeps the last stream rate** (#3814, Fixed; patch). `sanity=unmeasured` is now `unmeasured:away` / `:stream` / `:away+stream`; `sending_bps()` is 0 once the wave stops sending, so the last rate sent is held per wave (19/11 LabRoot: 159 of 562 rows were that; 403 had no `away_s`). No new report field.
- **K1 no longer declares a wave member that reported `done` LOST / SUSPECT / STALLED when it goes quiet** (#3836, Fixed; patch). `decide.liveness` now returns the new final verdict `FINISHED` ("סיים") for `state == done`, whatever the age of the evidence; `failed` and `lost` are judged as before. `FINISHED` is not in `BLOCKING` (Zeus's decision): a member that finished is no reason to hold, so an all-done wave with nobody ready still parks at once, as before. K6's START reason lists a finished member as "סיים", not as "continuing alone over HTTP". The say-table gets the label (add-only).
- **The cloner's 100 Mb/s banner gets its record on a real cloner: the kiosk now has `IFACE`, and a record that cannot be written is a log line** (#3644, Fixed; patch; Refs #3612 #3277). `imagesrv-agent` gets `IFACE` by sourcing `net.conf` (a plain assignment) and `gui_parent` started `imagesrv-kiosk`, a process of its own, with `export SERVER MAC IP RUN_DIR LIB_DIR GUI_SCREEN` -- no `IFACE`. In the kiosk `nic_link_record` took its `_nl_iface_ok || return 0` and printed nothing, so `gui/state` never had `nic_link=` (100 and 1000 alike) while the hello, built in the agent, did carry the link and the server journalled `nic_link_low`/`nic_link_back` (cloner 1, LabRoot `472c2cf37`, 18/11). `IFACE` is now in the export line; `nic_link_record` returns 1 when it has no usable interface, and `cloner_nic_link` (`clonergui.sh`) replaces the `|| :` with a log line once per reason (`nic_link_record is not defined in this process`, or `no usable IFACE in this process`), still never freezing the drawers. The tests of #3277 ran the function in one shell with `IFACE` exported by the test, which is why they passed: the new `tests/test_nic_link_kiosk_3644.py` runs the agent process, the export line parsed out of `guiparent.sh`, and the kiosk wrapper parsed out of `build_initramfs.sh`. Not verified here: a cloner at 100 Mb/s showing the banner (`needs:metal`).
- **Uploading an ISO from the console works again: the console guard lets that one path carry `application/octet-stream`** (#404, Fixed; patch; Refs #404, which stays open for booting a machine from an ISO over the network). `iso.js` sends the ISO as the raw body with `Content-Type: application/octet-stream`; `fetch_guard` (#1633/#3005) allowed only `application/json` and `application/x-tar` on the console port (8081), so every upload from the browser got `415 body_type` before it reached `/isos/upload` (VM lab 17/11, `lab/vm-1114f` `890c1e3e2` and `origin/main` alike; with an `x-tar` header the rest of the path worked: 6GB with a matching sha256, a non-ISO and a wrong sha256 refused). The tests of the ISO tab missed it because they call the combined app, which has no guard. The exception is one entry of `PATH_BODY_TYPES`, keyed by exact `(POST, /api/console/isos/upload)`: no other path, not even the same one with a trailing slash, accepts `octet-stream`, and the Fetch Metadata/`Origin` checks apply to it as before. `docs/architecture/interfaces.md` (#1633 guard). Tests: `tests/test_iso_upload_guard_404.py` (reads the header out of `iso.js` and runs it through the real console app).
- **K3 learns the slow drive of a chunk wave also when its serial has spaces** (#3574, Fixed; patch). `ChunkEngine` journaled `chunk_write_behind` with the serial as a bare word and `waveeta._BEHIND` read it with `(\S+)`: the APS of cloner 2 (`t10.ATA     APS-SL3N-512 ... SICSD40302WL`) did not match, was never learned, the fast Samsung took its place, and the wave's ETA came out 54-55% under the real time (metal 17/11, RD2-2 and IN2-1). The serial is now a quoted JSON string in the line (`<wave> "<serial>" check=<N>MB/s wrote=<N>MB/s in=<wave> <state>`), so no character of a serial can end a field, and a line K3 cannot read is a WARNING with the event's name instead of a silence. A wave where one drive has a write history and another has none is marked `confidence=low` with `no_history=<serial>` in the evidence (RD2-1: the APS had no history, so K3 predicted the first pass as a normal ETA). `wrote=49` against the 42-43MB/s it sustains stays #3295.
- **An installed system without `/etc/imagesrv/answers` shows one message on the server's screen** (#2763, Fixed; Nadav 15/11: the only install is the ISO or the USB, no network install and no browser wizard). First boot used to start the browser wizard and the installer screen; the screen defaulted to the wizard's bridge, called `inventory` on it and drew a disk list with "פעולת הגשר נכשלה: inventory". Now `firstboot.sh` checks the answers file first, before stage A, and stops by name (`answers-missing`) with the failure screen "חסר קובץ ההגדרה מההתקנה - יש להתקין מחדש מה-ISO או מה-USB". Nothing is started: no wizard, no installer screen, no temporary DHCP. `imagesrv-station-gui --screen install` without `--install-cmd` now exits 2 instead of calling a bridge it was not given. The wizard's own code stays until its deletion issue.
- **idea-refine fails an Issue opened without a milestone** (#3779, Fixed). The metadata read-back was split on spaces, so an empty milestone collapsed and `$2` became the board-item count; the check could never fail. The fields are now `|`-separated, with the milestone last. Private workflow, not run (private CI is off).
- **Touch map wave 1: failures that were swallowed now leave a line** (#3134, Fixed; closes #3121, refs #3122). The agent's DHCP hook (`udhcpc.script`) wrote nothing when `ip`/`ifconfig`/`route` failed; every failure is now a line in `agent.log` with the exit code and output, and a new address is one line. The hook still exits 0. 38 other swallowed results get a log line or a comment that says why swallowing is right, and `server/core/cleanup.py` (`remove_tree`) reads back what a tree removal left. Three changes of behaviour: `setup-boot-server.sh` keeps an existing machine id instead of writing a random one on every run; **`build_initramfs.sh` stops the build when `dpkg-query -S` fails** (exit 1, "no owner", is still an answer; any other code stops the build by name, so a build that passed with a broken dpkg-query now stops); the attended-power beat writes one line when the answer stops and one when it comes back. Not run on the metal.
- **The installer hides its own install medium from the disk list, and the screen keyboard opens only from F5 or its button** (#2973, Fixed; closes #2968, #2969). The medium the installer booted from (`iso=1`) is not offered as an install target; when no other disk is left the screen says so instead of an empty table. A click on a field only moves the focus; the on-screen keyboard opens from F5 or from a new "מקלדת מסך" button in the footer, on the screens that have a field. v0.94.0 took this fix out because its own tests did not build on its head; the test drivers are fixed and the fix is back.
- **The GRUB stay-on screen probes `sleep` once instead of on every round** (#2977, Fixed; closes #1734). When the `sleep` module did not load, the loop of the stay-on screen tried to load it from TFTP again on every round, without end. `boot/grub_menu.py` and the copy in `deploy/setup-boot-server.sh` now run `sleep 0` once; on failure the screen says `GRUB could not load its sleep command. This screen is held without it.` and holds without loading anything. With `sleep` loaded nothing changes. The cause on the cloner was inferred from the code, not measured.
- **The public CI installs xorriso** (Fixed). `tests/test_iso_sbom_2999.py` (#2999, in v0.94.0) builds a small real ISO with xorriso, and `.github/workflows/tests.yml` did not install it. The lab runs, where xorriso is installed, were green. The public CI of v0.94.2 runs with `IMAGESRV_REQUIRE_NATIVE=1`, so the missing tool was 4 setup errors, not skips, in shards 1/4 and 4/4. That is the guard doing its job. `xorriso` is now in the workflow's `apt-get install` line. No product file changed.
- **The Debian security pool of the release is rebuilt and carries smbclient** (Fixed). `tools/iso/packages.txt` gained `smbclient` in v0.94.0 (#3011, #2382), but `deploy/security-pool.json` still named the pool of 2026-11-04, built before it. `publish-to-public.sh` refused the release by name (`missing packages required by tools/iso/packages.txt: smbclient`). Had it gone out, the update button would have failed on every server and returned it to the previous tag. The new pool is `imagesrv-security-pool-2026-11-13.tar` (1019 packages, 125 of them from trixie-security). `make-pool.sh --security` built it from the v0.94.1 tree, and `deploy/security-pool.json` names it. No other file changed.
- **THIRD_PARTY_NOTICES.md is verified, not a draft, and the publish tool refuses an unfinished document** (#3074, Fixed). The draft block at the top of the file survived #2950. The licences were checked against the package pool of v0.94.0 (`pool_debs` in `imagesrv-iso.json`), and the block is now one line naming the version and the date of that check. `tools/git/placeholder-check.sh` stops `publish-to-public.sh` when a file to be published still carries an unfinished-document marker (the list is in the script). Negative control in the PR.
- **A disk failed as slow by the write check is now in the journal** (#2956, Fixed). On 11/11 at work one disk (96 MB/s against 209 for the others) was failed before the stream and got 0 bytes, but the verdict existed only in `session_members.targets_json`; the journal had the CRC warning alone, so the operator could not see why the drawer was not written. `reports.ingest` now writes one `disk_write_slow` line per disk, on the transition (the report repeats every 2 s), in red, and the console reads it in Hebrew: the drawer (the number the cloner's screen shows, from the same `drawer_slots` mapping -- not the ATA port, #2945; "דיסק" with no number when there is no mapping), the model and serial, the measured speed, the agent's own words for the floor or the ratio to the other disks of its kind, and the speeds of the others measured in the wave. Only `slow` is journaled here (`failed` already goes to `disk_failure`). The floor and the ratio are the agent's verdict, not recomputed by the server. No agent or wire change. Metal verification not run.
- **console: every button that waits for the server is disabled with a spinner, and a second click is swallowed** (Fixed, #2868, #2840). `withBusy`/`guarded` in `console-core.js` give `openModalContent`'s ok button (add machine, rename, move, mapping, open round), `vmuAct` and 24 direct `onclick` actions the mechanism `sheet()` has had since #2860: disabled + `aria-busy` + the existing `.btn.busy` spinner, released in `finally`. A double click on "add machine" was two `POST /machines`, on "duplicate rule" two copies, on "verify library" two full sha256 passes. `DEPLOY.busy` stays (the footer sync reads it). No server change. `?v=13.21`.
- **A toolbox id that no station module runs is no longer packed into the initrd** (#1104, Fixed). Eight catalog ids -- `testdisk`, `photorec`, `scalpel`, `foremost`, `extundelete`, `magicrescue`, `ddrescue-image`, `safecopy` -- have no runner yet (they need a wizard or a recovery destination, `docs/tools/catalog-runners.md`), so the station never offered them, but `tools_bins_plan` still packed their binaries when the console selection named them. `tools_has_runner` in `agent/lib/tools/toolbins.sh` now keeps them out of the plan, and the builder names them on stderr (`tools: not packed -- no station module runs them yet (#1104): ...`); the selection stays valid (rc 0). `tests/test_tools_packing.py` checks the list against what the real modules show. Implementing or removing the eight is still open.
- **On a direct send the build machine shows the cloners' drawers: the cloner's own card** (#2849, Fixed). At work Nadav stood at the build machine. Its screen showed only the overall read progress: not which drawer, how far each one got, or that drawer 3 failed ("איטי"). Nadav's decision (11/11): the two screens are the same, with the same data. While a `direct_send` runs, the build machine's kiosk reads `GET /room` and writes the cloners' drawers as the cloner's own `drawer=` records, one `cloner_group=` per cloner. The screen is the cloner's card: a bar, percent, speed and "נכתב עד כה" per drawer, a failed drawer in red with its reason, and speed and received bytes at the top. The title says "הפצה ישירה · משדר מהדיסק sda", there is one cage per cloner, and there is no "בטל…" (the build machine cancels none of a cloner's drawers). A room that was not read is said on the screen, never as "no disks". A direct send with no drawer records keeps the progress card as before.
- **The cloner's drawers fit a small screen** (#2849, Fixed). The work's cloner sat behind a KVM switch, which passes no EDID, so it ran at a fallback mode: at 800x600 each drawer lost its "נכתב עד כה" line, and at 640x480 the third drawer was drawn under the status bar. Under 700px of height the cloner's round screen, the local clone's progress and the standby screen now drop the summary tiles (and the partition strip), keep the speed in the label and tighten the spacing. A row under 72px shows "נכתב עד כה" in place of the size and model line, and a row under 48px (more than three drawers) keeps the name, the percent and the bar. 768px and up are unchanged. The hello's probe now carries `display`: the size of fb0 and, for each DRM connector, its status, how many EDID bytes it gave (0 = none) and its first mode.
- **A DHCP save whose `restart` failed is shown as diverged, not "serving"** (#2913, Fixed). `_apply_checked` restores the old file when `systemctl restart dnsmasq` fails, but the DB keeps the new record, and `dhcp_diverged` only compared "is the card in the file" -- so a changed range, gateway, lease or `server_ip` looked fine while clients got the old values. The card's block in the active file is now compared with the block the DB renders (`dhcp.interface_block`); a render that cannot run is `dhcp_live.content_checked=false`, not "no divergence". The DB record is not rolled back: the failure text cannot tell a restored file from a failed proxy or deploy step, and the console already shows the "does not match" pill. The proxy file is not compared.
- **"Keep the change" before the deferred apply no longer cancels it** (#2914, Fixed). A risky per-NIC services change (console off on the card the operator is on) writes the DB and the pending marker, and applies one second later so the answer leaves first. `confirm` inside that second deleted the marker, `_apply_later` found none and did not run: the DB said "console off" while the socket kept listening, and the next start dropped it with no 60 s window. The marker now carries `applied_at` once enforcement succeeded; `confirm` before that is `409 not_applied` ("ההחלה עוד לא רצה -- נסו שוב בעוד רגע") and leaves the marker, so the apply still runs. A marker that survives a restart inside the window is marked applied (listeners bind from the DB then). The 1 s delay is unchanged.
- **תוקן: מסך הכשל של מחשב הבנייה נשאר כשהשרת לא עונה** (#2912, תוקן). `gui_state` הוסיף את `fail.state` לקובץ המצב רק אחרי שהצליח לשאול את השרת; כשהשרת נפל או שהרשת נותקה באמצע קליטה, ה-snapshot החלופי של `gui_state_loop` נשא `message=` בלבד, הגואי עבר ל"לא ניתן לאמת את מצב התחנה", והכפתורים אתחל/כבה נעלמו בזמן שהסוכן המתין ל-`fail.action`. עכשיו `gui_fail_local` (`agent/lib/gui/guistate.sh`) מוסיף לאותו snapshot את רשומות הכשל, את גיל ה-hello ותשובתו (שורת המצב אומרת "אין קשר עם השרת") ושורה אחת שאומרת שמצב התחנה לא אומת; `message=` נשאר. לולאת המצב של המשכפל לא שונתה. לא נבדק על ברזל.
- **שיכפול ישיר אינו מופיע עוד בדף האימג'ים כאילו אימג' עולה לשרת** (#2845, תוקן). `GET /api/console/tasks` מחזיר כל סוג משימה, והקונסולה לא סיננה לפי `type`: משימת `direct_send` (`image_id=live_…`, שום דבר לא נשמר בשרת) הוצגה כשורת קליטה בטבלת הספרייה, בלשונית "קליטות" ובמספר שלה, כאזהרת קליטה, ובפעילות בדף הבית כ"קליטת אימג'". עכשיו כל אלה מציגים `type == "capture"` בלבד (`capturesOnly`); שיכפול ישיר נשאר סבב. אין שינוי ב-API. Static `?v=` 12.98 -> 12.99. נבדק רק ב-vm של node, לא בדפדפן.
- **A cloner question names the disk by its drawer, as the cards do** (#2677, Fixed). The split window ("חלוקת המקום"), and the RAID and bad-sector titles, built "דיסק N" from the wire port; on cloner 2 (`drawer_slots` sata:1,2,3,5) port 5 is drawer 4, so the window asked about "דיסק 5" while the card and the title behind it said 4. The row now takes the card's name (`cloner_slot_label` of the drawer of that port, or a local clone's `lc_disk_label`); a port that is no drawer keeps "דיסק <port>".
- **תוקן: העלאת אימג' מהגואי של מחשב הבנייה בשם בעברית נחסמה בשקט** (#2842, תוקן). `build_name_ok` בסוכן (`agent/lib/gui/buildmenu.sh`) דחה כל תו שאינו ASCII לפי הכרעת 30/08, בזמן שהשרת מתיר עברית מאז #327 (`validate_display_name`) — ו-`gui_capture` החזיר 1 בלי הודעה, ולכן לא נוצרה משימה ולא נראתה סיבה. הבדיקה בסוכן נמחקה (השרת הוא הפוסק, לשם אימג' ולשם תיקייה), וסירוב של השרת (400/409) מגיע עכשיו לשורת השגיאה של המסך במילותיו (`detail`). לא נבדק על מסך אמיתי.
- **One deploy-network save = one apply** (#2840, Fixed). On the work server one save became 18 `PUT /net/config/enp2s0/deploy` from the browser and 15 dnsmasq restarts in four seconds. The console window now sends one request per submit (the button is disabled while it runs); the server refuses a deploy save while another one is running (409) and while an earlier network change still awaits confirmation (409, as `/second` already did) — before, the address of the first save was already stored, so later saves skipped that guard and turned the DHCP on over an address the rollback removed a minute later. A failed `ifup` now carries what ifup itself wrote (from the unit's journal), not just "code 1". While a save runs the window says so ("שומר ומחיל…", and after 5 s what the server is doing), and the server keeps answering: the DHCP check, the install completion and ifdown/ifup run off the event loop (`asyncio.to_thread`) — on the work server they froze the whole console, which is why the clicks queued. `?v=` 12.98 → 12.99.
- **A network rollback of a card that had no file goes back to unmanaged, without ifup** (#2855, Fixed). On the work server the #56 rollback of `enp2s0` (the deploy card, no file in `interfaces.d` after an ISO install) deleted the file and then ran `ifup enp2s0` on a card ifupdown no longer knew: "ifup: unknown interface", a failure every time, and the address was not necessarily removed. Now `ifdown` runs while the stanza still exists, the file is deleted, the card's `imagesrv-ifup-` unit is stopped and `ip -4 addr flush` takes the address off, with no `ifup`. Success only from a readback that ran and shows no IPv4 address on the card; one that did not run, or an address that stayed, is a rollback error by name. A card defined in `/etc/network/interfaces` itself (or a main file that could not be read) keeps the old `ifup` path.
- **The first deploy-network save after an ISO install no longer fails with 409 on a disabled card** (#2805, Fixed). `PUT /net/config/{nic}/deploy` ran "who already answers DHCP" (#53) before the code that runs `ip link set up`, so on an admin-down card the probe said `link_down` and the save was refused, while `GET /net/interfaces` promised the save would raise the card. Now, on the deploy path only, a card that was `admin_up: false` is raised (link only, no address) inside that gate, after `confirm` and trunk; the server waits up to 10 s for carrier and probes again on the live link. A failed `ip link`, no carrier, an unchecked probe or a server that answers is a 409 as before, and every refusal before the address is applied sets the card back down. `PUT /net/interfaces/{nic}` is unchanged.
- **A display hotplug right after the headless GUI said `READY` is no longer lost until the 30 s fallback** (#2802, Fixed; follow-up of #2768). `dcui.c` opened the kernel's uevent socket after `READY` and after it had looked for a display, so a hotplug in between waited for the fallback look -- and the public CI of v0.91.8 went red on it (a test sends the hotplug at once after `READY`). The socket is now opened before the display is looked at, and so before `READY`; it is closed at once when a display is there. The test helper that sent the event no longer passes over a send nobody takes (`ConnectionRefusedError` -> the test fails and says the socket is not open). A new test holds the netlink back in the stub and checks that nothing is on stdout while it is held -- decided by the order of two writes, not by load.
- **שרת שעלה בלי מסך מחובר מציג את הגואי במסך הראשון שמחברים, בלי אתחול** (#2768, תוקן). בלי מסך באתחול נוצר `/dev/dri/card0` אבל לא `/dev/fb0` (הגדרת ה-fbdev של DRM ממתינה למחבר; נמדד ב-QEMU עם virtio-gpu ו-`video=Virtual-1:d`), וה-GUI נכשל — עם הסיבה של fbdev בלבד — ומסך הטקסט לא בדק שוב. עכשיו, כשיש כרטיס KMS ואף מחבר אינו מחובר, ה-GUI עולה בזיכרון (`backend` מסוג `none`, בלי לצייר) וממתין לאירוע DRM hotplug מהקרנל (netlink, בלי udev); רק על אירוע הוא קורא את סטטוס המחברים בלי probe (`drmModeGetConnectorCurrent`), וכגיבוי — כל 30 שניות (נדב 09/11: לא כל 2 שניות). המסך הראשון שמחובר מקבל את הפריים באותו תהליך (QEMU: ‏0.32 שנייה מאירוע, 27.5 שניות בגיבוי בלי אירוע; קריאה ‏≈21 מיקרו-שניות CPU). בלי מה לחכות לו, `FAIL` נושא את הסיבה של DRM ושל fbdev יחד, ו-`FAIL` אחרי `READY` הוא הסיבה שמסך הטקסט מציג. גיבוי: מסך הטקסט של אתחול רגיל חוזר לגואי כשחומרת התצוגה משתנה (כרטיס, fb0, סטטוס מחבר) — נבדק על uevent ו-כל 30 שניות; בלי שינוי הוא נשאר. ב-Hyper-V וב-ESXi המחבר הווירטואלי מחובר תמיד והמסלול לא משתנה. ברזל (i915) לא נבדק. ‏round/1108j: הסיבה שהגואי כותב (`FAIL ...`) רגע לפני שהוא יוצא כבר לא אובדת. לפני כן, כשהשורה הגיעה יחד עם סוף הצינור, או כשהפריים הבא נכתב לצינור סגור, מסך הטקסט הציג "graphic screen stopped (exit 1)" במקום הסיבה (`gui._gone`).
- **A capture ordered after a failed one is no longer asked under the old failure screen** (#2743, #2783, Fixed). The hold that yielded to the next task (#1575) left `fail.state`, so the build GUI kept "הקליטה נכשלה" with the shrink question drawn over it, and the failure screen took that question's click and `1` (measured on the real GUI: no `shrink-continue`; Enter left `fail.action=retry` for the next hold). The yield now removes `fail.state` and `fail.action`, a question over the failure screen takes the input first, and the capture banner and the hold's FAILED lines are not written to the console while a screen of ours is up (owner 17/10). The text the physical screen showed on 09/11 is not explained by this: see #2783.
- **A finished write-check of a disk whose hello has no `model` (or no `serial`) is journaled instead of dropped silently** (#2532, Fixed). `learn_models.record_wave` skipped such a disk (`model_speeds.model`/`serial` are NOT NULL) with no trace, so the next round's pre-check showed "not measured" for a disk that had been measured. It now writes `model_speed_dropped` to the journal (machine, round, `dev serial=... N MB/s: no model|no serial`; orange, with a Hebrew label) and still returns only the rows it stored. It does not store an empty model: that would be one "model" for all anonymous disks and would pollute `judge` and the learning round's `_model_base`. A failing journal write no longer undoes the rows already stored.
- **Dead failure reason `bitlocker` removed from the VM-save failure list in `vmupdate.js`** (#2713, Fixed; refs #2713, follow-up of #2712). Nothing in the server or agent sends it as a VM-save reason any more (`DiskError` reasons in `server/vm/` have no `bitlocker`). Static `?v=12.93` -> `12.94`.
- **BitLocker follow-ups for local clone and VM save** (#2690, Fixed; refs #1840). Local clone carries the full recovery-key warning in its raw manifest reason and orange done-note. VM save copies matching BitLocker volumes raw, without mounting, shrinking or growing them, and reports the warning per partition. Filesystem changes and unreadable checks still refuse. Removed the obsolete `source_bitlocker` failure-screen mapping; old persisted codes use the generic fallback.
- **A RAID server boots without its first disk; the health row and the upgrade marker tell the truth** (#2622, #2624, Fixed; #2623 refs). `/boot/efi` carries `nofail` on a RAID install (single-disk unchanged), so the array no longer stops in emergency mode when the first member's ESP is gone; a missing drive during resync/reshape/repair is red, only `recovery` stays orange; the upgrade recovery marker and the DB snapshot fsync their directory after `os.replace`.
- **"Watch screen" on the monitor page shows the machine again** (#2642, Fixed). #1633 sent `X-Frame-Options: DENY` on every console response, which also blocked the console's own iframe (`monitor.html` inside `console.js`, `iframe.mon-frame`), so the card showed a broken file; "open in a separate window" was unaffected. `server/console/fetch_guard.py` now sends `X-Frame-Options: SAMEORIGIN`: the same-origin iframe loads, a page on another origin is still refused. The console has no other iframe, and its source is a relative path (also for a secondary server's machine, which goes through `monitor.html?node=`). `tests/test_console_csrf_1633.py` pins the header value and the iframe source.
- **A console certificate the server generated before v0.75 is replaced once, with the console address in its SAN** (#1380, Fixed; owner decision 07/11, option A). A server updated from before v0.75 has no `generated.sha256`, so its own certificate counted as the operator's and every start printed "upload a matching certificate". Now a self-signed certificate with CN `imagesrv-console` or `imagectl-console` and no marker of any kind is regenerated when the console address is not in its SAN (never for loopback). A certificate the operator uploaded is never touched: `install_upload` now writes `uploaded.sha256` next to it, and a stale `generated.sha256` also means "not ours". The browser fingerprint changes once (confirm the new certificate); `/me` `tls` shows the new one and the journal row `console_tls_regenerated` carries `old_sha256`, `new_sha256` and `legacy_migration=1`; the old pair stays as `console.crt.prev`/`console.key.prev`. The interserver identity (the SPKI a secondary pins, #740) is a separate identity in `interserver/` and is not touched. If the new certificate cannot be made or written, the old pair is restored, it keeps being served, and the server prints `error: ... still serving the old one` on every start. See `docs/architecture/interfaces.md`.
- **A capture with shrink no longer fails on a 16GB build machine** (#2354, Fixed). When the plan's relocations do not fit the RAM view (metal 03/11, HP-BUILD-2: 27,706 MB to move, 30,860 MB needed, 15,156 MB there), the capture shrinks as far as the memory goes instead of stopping, and the image comes out somewhat larger (owner 04/11, option A; no word in the confirm dialog). `_snap_partial` halves what the plan gives up, measuring each size with `ntfsresize -n` on the view, to within 1GiB, and keeps going down to 1MiB while nothing fits, so a machine with little RAM shrinks a little instead of being refused. The limit follows the machine's own RAM (owner 07/11), nothing is fixed at 16GB: each view's store is (`MemAvailable` - 1GiB reserved for the copy) / views, and a size fits when its relocations M satisfy M + M/10 + 256MB (+128MB if hibernated) <= the store. The same disk shrinks partly at 4, 8 and 16GB and fully at 32 and 64GB (tests). A `MemAvailable` that cannot be read still refuses by name, never assumes a value. A measure that fails, or no memory even for the view's own writes, still refuses by name. The local clone stays refused: its size is what the target holds.
- **The orange "before start" warning shows while a selected cloner is still waiting to join** (#447, Fixed, refs #447). On metal 07/11 (`room_e35abf2c`, v0.88.0) a round with a single target (drawer 1, the APPLE HDD rejected the night before as "slow -- 8 MB/s") showed `round.precheck = []` until the wave left: `room_precheck.warnings()` skipped machines that had not joined, and the wave starts by itself on the very heartbeat the machine joins (`ready >= remaining`), so with one target there was never a moment with the wave open and the machine joined. The warning existed only in the journal (`room_precheck_warned ... learned=slow_write`). In a round with a selection it is now computed from the moment of selection for the selected drawers of a machine that has not joined yet, from its last hello. A machine that was not selected gets nothing; an old round without a selection still waits for the join. The automatic start is unchanged (#432: a warning, not a block). The learning itself was not lost in the update: a v0.86.1 database opened by v0.88.0 keeps its `model_speeds` rows; `model_speed` (median of other disks of the same model) is `null` for a model with one disk by design, and the slow-write verdict lives in `last_write_check`. No console change: the note already shows whenever the wave is open and `precheck` is not empty. Metal verification still open.
- **The USB clone stick proposes drawer 3 (SATA 2) as the source, or none** (#1874, Fixed). Owner 07/11: the stick chooses the source like the cloner, by the drawer mapping -- SATA 2 is drawer 3 when SATA 0 is drawer 1, and the operator's "מיפוי חיבורים" in the stick's settings (#1959/#2001) moves it. With no disk in drawer 3, or one that is not a source (no table, no system, #1798's cut write), nothing is proposed ("בחרו מקור") and "המשך" cannot start -- no longer "the first disk with a system". `native-gui/src/lc_state.c` (`default_roles`). And, owner 07/11, a stick with no saved mapping now numbers the drawers by the real SATA number, as the cloner (`usbmap.sh` `usb_map_live`, and the window's default in `usbmapwin.sh`): SATA 0 = drawer 1, SATA 1 = 2, SATA 2 = 3 -- an empty SATA between two disks is a drawer too, and the NVMe follow the last SATA with a disk -- instead of numbering the disks it sees in a row (disks on SATA 0 and SATA 2 were drawers 1 and 2, so SATA 2 was never the source). A saved mapping still wins; the settings' default text now says "SATA 0 = דיסק 1".
- **A build machine that loses the network mid-restore waits it out like a cloner** (#2644, refs, Fixed). The single restore ("שחזור לדיסק הזה") streamed over HTTP with curl's own stall ceiling, `HTTP_STALL_TIMEOUT` (120 s, a constant the console never moved), while the cloner's udp-receiver waits `UDPCAST_STALL_TIMEOUT` (300 s, or the console's lost wait + 120, timing.sh). Now the restore's stream takes the cloner's ceiling (`http_get_stream` has an optional ceiling argument; other downloads keep 120): within it the TCP connection carries the stream on from the byte it stopped at, the same request, sha-verified; past it, a visible failure as on the cloner. The restore keeps its stream counter and source rc where the cloner's stream keeps them (`$RUN_DIR/bytes.raw`, `$RUN_DIR/source.rc`), its card's writer (`sr_gui_state`) calls the cloner kiosk's `stream_beep_tick`/`stream_net_record`, and the progress card draws the cloner screen's own red/green bar (`net_bar`, #2067) -- the same tunes, the same bars, the same texts. Not verified on metal (HP-BUILD-2); TCP's retransmission back-off can delay the resume after a long cut (see the PR).
- **The room's pre-start note names the kind of warning** (#2670, Fixed). Its title was always "drawers in the wave with a suspect link" even when the warning was `learned=slow_write` (#447), so the operator looked for a cable while the disk was slow. It is now "with a suspect link", "with slow writing" or "with a suspect link or slow writing", derived from the warnings (`write_slow` only → writing; any link/CRC sign → link; both → both). `static` bumped to `?v=12.84`. Also (#2662, docs only): the `server/interserver/auth.py` docstring no longer says the interserver TLS is pending; it describes the implemented mTLS 1.3 + SPKI pin + channel binding.
- **"באתחול הבא" shows the failure screen a machine will get, not "local disk"** (#2682, Fixed; depends on #2681 / #2666). After #2666 a machine whose answer has an unsupported schema, on a distributing card and within the #75 budget, boots the agent's failure screen; the #2550 preview ran `decide()` on the raw answer and said "דיסק מקומי". `boot_preview` now takes the same branch as `hello.make_resolver` (`answer_failure.failed` before `known`/`bootguard`) and asks `answer_failure.peek` -- the read-only twin of `offer` that shares its window (`_cutoff`) and budget (`_within_budget`) and never writes; an unreadable count is `decided: false`. New `kind: failure` and a console case for it (warning, "מסך כישלון"); after the budget the preview says `local`, like the boot. Console `?v=` 12.78 -> 12.92.
- **The console draws an end time only when the server's clock is proven synchronized** (#2684, Fixed; depends on #2683 / #1843). `round.forecast`, `/overview.pulls[].forecast` and `/tasks[].forecast` now carry `clock` -- the same evidence the cloner's hello carries (`ctx.clock_trust`, one `ClockTrust`: chrony `synchronized is True`, cached 60 s; a failed or missing reading is `false`). `forecastText` shows "צפוי להסתיים ב-HH:MM" only for `clock === true`; otherwise "לפי היסטוריה: כ-N דק'" (or "כ-N דק' נותרו" from the measured rate). `seconds` and `ends_at` are unchanged. Console `?v=` 12.78 -> 12.91.
- **"Every machine of the model" in the connections map works on a machine whose DMI `product_name` is empty or generic** (#2001, Fixed). `server/disks/model_slots.py` took the model from `product_name` alone, so the HP i5-4590 of 22/10 (name not read) could only save "this machine". Without a usable `product_name` the model is now `"<sys_vendor> (board <board_name>)"`, only when both are usable; those two fields are already in the hello's `dmi`, so no field is added. `product_family` and the PCI subsystem id are not collected, so they are not a source. A generic value (`To Be Filled By O.E.M.`, `Default string`, `System Product Name`, ...) is never a key, in `product_name` too: it merged different machines into one model, and a wrong drawer map writes to the wrong disk. With no usable source there is no model ("the machine reported no model", save for this machine only). A map stored earlier under a generic name no longer applies to any machine. The USB stick's `usbmap.sh` still keys by `product_name` only.
- **A round member the server gave up on is shown as an error, not as progress** (#2603). `roomCardState`/`clonerState` (cloner card, room page), `machineState`, the session member row and the group's "needs care" count handled only `failed`, so a member with `state: "lost"` (`room._mark_lost`, #450; `machines[].state` in `GET /room` and the session members) showed "connected 63%". It now shows "אבד הקשר בסבב — לא ידוע אם נכתב" in red (principle 5). The native GUI was not changed. Static assets `?v=12.78`.
- **"Every machine of the model" in the connections map works on a machine whose DMI `product_name` is empty or generic** (#2001, Fixed). `server/disks/model_slots.py` took the model from `product_name` alone, so the HP i5-4590 of 22/10 (name not read) could only save "this machine". Without a usable `product_name` the model is now `"<sys_vendor> (board <board_name>)"`, only when both are usable; those two fields are already in the hello's `dmi`, so no field is added. `product_family` and the PCI subsystem id are not collected, so they are not a source. A generic value (`To Be Filled By O.E.M.`, `Default string`, `System Product Name`, ...) is never a key, in `product_name` too: it merged different machines into one model, and a wrong drawer map writes to the wrong disk. With no usable source there is no model ("the machine reported no model", save for this machine only). A map stored earlier under a generic name no longer applies to any machine. The USB stick follows the same rule (#2602).
- **The clone stick keys its connections map by the same model as the server** (#2602, Fixed). `usb_model` in `agent/lib/usb/usbmap.sh` took the DMI `product_name` as it was, so on boards that left it unfilled (`To Be Filled By O.E.M.`, `Default string`, ...) every such machine shared one key and a drawer map saved on one was put on another, and a machine with no `product_name` (the HP i5-4590 of 22/10) kept no per-model map. It now applies `model_key` of #2001: a generic value is never a key; without a usable `product_name` the key is `"<sys_vendor> (board <board_name>)"`, only when both are usable; otherwise there is no model and nothing is saved ("לא זוהה דגם המחשב"). A map already saved under a real `product_name` keeps its key, byte for byte. The generic list is one list on both sides, and `tests/test_usb_model_key_2602.py` runs the stick's shell (busybox ash) and the server's function on the same inputs. No field is added: `settings.json` still holds `{model: [...]}`. A map an older stick saved under a generic name no longer applies.
- **Relative times and countdowns use the Hebrew singular** (#1503, refs #1503). The cloner's waiting screen printed "השרת ענה hello 200 · לפני 1 שניות"; it now says "לפני שנייה" (and "לפני 2 שניות", "לפני דקה", "לפני שעה"). The words come from one new dependency-free file, `native-gui/src/he_time.c`, used by the waiting screen, the build machine's server pill (which used the cut-off "שנ'"), and the power-off/reboot countdowns ("בעוד שנייה", "דקה בלי פעילות"). The console's `ago`/`sinceSeconds`/`probeSkewText` and the update screen no longer print "לפני 1 ימים"/"1 שעות". Console static version 12.78. Not verified on metal: the other screens listed in #1503.
- **The cloner screen no longer says "checked" over a drawer the agent did not check** (#2613, principle 5). A finished drawer whose read-back verdict is `unverified` (the image has no check list yet) read "הושלם · נבדק"; it now reads "הושלם · לא אומת" in orange, a `sampled` one "הושלם · נבדק במדגם", and one with no verdict at all just "הושלם" - no claim about a check. `list_not_fetched` (#1907) keeps its own words and `verified` keeps the green "אומת" (#2046). The screen's closing sentences follow the rows: "כל היעדים נכתבו ונבדקו" / "N דיסקים נכתבו ונבדקו" only when every finished drawer was `verified` or `sampled`; with an `unverified` one the hero says "כל היעדים נכתבו — אבל לא כולם נבדקו מול האימג׳.". Screen-side only - the verdict already reaches the screen in `drawer_rbp=` (#2046), so this builds on that branch. The console already said "לא אומת" in orange (`readbackLine`).
- **A checkpoint can no longer overlap a commit** (#1831). Debian 13's SQLite 3.46.1 carries the WAL-reset bug (sqlite.org/wal.html section 11) with no backport. Writers no longer checkpoint on their own (`wal_autocheckpoint = 0`); `db.checkpoint` is the only checkpoint, it runs every 200 commits, and it holds SQLite's write lock for its whole duration.
- **The server ISO installs again** (#2520). From v0.82.0 to v0.84.1 the pool carried apt 3.0.4 (trixie-security) next to the netinst's apt-utils 3.0.3 (`Depends: apt (= 3.0.3)`). debootstrap installed both, and the engine stopped at 45% (`apt-install`). `make-pool.sh` now downloads debootstrap's base (Priority required + important) at the same snapshot, in both ISO and `--security` mode. `build-iso.sh` stops when a versioned dependency in the merged index cannot be met (`tools/iso/check-pool.py`). With `--netinst` (the same ISO build-iso uses), `make-pool.sh` also downloads the newer version of every netinst package that pins a sibling it lifted (vim 2:9.1.1230-2 pinned vim-common, lifted to +deb13u1 by the base). The release check is now a full install to `state=done` (`tools/iso/install-test.py`, CONTRIBUTING "גרסאות"), not the first screen.
- **dnsmasq's late-NIC retry (#1816) reaches every server, not only a fresh install** (#2174). `imagesrv-server` reconciles `dnsmasq.service.d/imagesrv-restart.conf` with the tree's copy on every start (Linux only): equal and listed in systemd's `DropInPaths` = nothing; missing, different or not loaded = atomic write + `daemon-reload` (not a dnsmasq restart), checked again in `DropInPaths`. A server updated by an old tag's `server-upgrade.sh` (#2350) now gets it at its first start. A failure is a journal line (`dnsmasq_dropin_failed`) with the reason; the server still starts. The firewall is untouched by design (#1074).
- **`iscsi_login` ממתין לקישור ה-by-path ולא מחזיר `ok` עם נתיב ריק** (#2649). ‏`iscsiadm -l` חוזר 40-100ms לפני שה-udev יוצר את הקישור של ה-LUN, ובמדידה על testrunner 15 מתוך 15 התחברויות החזירו `device_by_path: ""` והשלב הבא באשף קיבל 409. עכשיו `udevadm settle` ואז polling עד 5 שניות; אחרי התקרה — כישלון בשם ("ההתחברות הצליחה אבל ההתקן לא הופיע"). ‏`valid_iscsi_device` לא הוקל. מבוסס על #2610.
- **אימות מלא להגדרות השרת לפני שמירה** (#1794). ‏`POST /api/console/settings` דוחה ערך מסוג או מטווח שגויים בעברית, בלי לשנות אף ערך; מתגים מקבלים רק `"true"`/`"false"`, והמתנת סבב קצרה מ־30 שניות נדחית במקום להכשיל פתיחת סבב מאוחר יותר.
- **מגירת ההתראות אינה אומרת "הכול תקין" כשבדיקת הבריאות לא נקראה** (#2060). ‏/health שנכשל (שגיאה, timeout) הוצג כ"אין התראות" עם pill ירוק; עכשיו שורה "בדיקת הבריאות לא נקראה: <סיבה>" ו-pill "לא נבדק" בצבע אזהרה.
- **מכונה בסבב ארוך מ-12 שעות כבר אינה נזרקת כשחכירת ה-DHCP שלה פגה** (#1949, ‏R2 22/10). הסוכן הריץ `udhcpc -q` — חכירה אחת ויציאה — ואיש לא חידש אותה; ‏dnsmasq מחק אותה כשפגה, שומר הזהות סירב לכל דיווח, והמכונה סומנה `client_lost`. עכשיו `udhcpc` נשאר ברקע ומחדש ב-T1, וה-hook אינו מוריד כתובת שכבר על הכרטיס (חידוש באמצע שחזור אינו `flush`; חכירה שאבדה משאירה את הכתובת). שומר הזהות לא השתנה. ‏**ויומן:** סירוב זהות זהה (אותו MAC/כתובת ואותה סיבה) נרשם פעם אחת ב-5 דקות, והשורה הבאה אומרת כמה נבלעו — עד כאן 346 שורות ב-10 דקות. הסירוב עצמו (403) לא השתנה.
- **מחשב שסומן "אבד" ועדיין מקבל את הזרם כבר אינו מתחיל מחיצה בלי החבר החי** (#1950, ‏R2 22/10, ‏0/2). ‏#1430 מוציא `lost` מ-`--min-receivers`; ‏VCLONE-2 האבוד הגיע ראשון למחיצה 4, השולח יצא לדרך, ומשכפל 2 הצטרף 4 שניות אחריו וקיבל זרם ריק. עכשיו חבר `lost` שקיבל את המחיצה הקודמת עד סופה (לפי הלוג של udp-sender: התחבר, לא נזרק) נספר שוב, ביומן `send_counts_lost`; חבר שהשולח זרק — לא, כמו ב-#1430.
- **שם מחשב או שרת בעברית נרשם בלי אזהרה — שרת המשנה "חיפה", "מחשב בנייה"** (#1997, נדב 22/10). שם של מחשב בנייה, משכפל, השרת עצמו ושרת משנה הוא ה-hostname: אותיות אנגליות, ספרות ומקף, עד 15 תווים, לא מתחיל ולא נגמר במקף. כלל אחד בשרת (`server/hostname_rule.py`), זהה לסוכן ולמתקין (טסט משווה). נאכף בהוספה, בהדבקה ובעריכה של מכונה, בשינוי שם השרת (עד כאן RFC 1123 — 253 תווים ונקודות), באשף ובמתקין (עד כאן 63), ברישום שרת משנה (לפני ה-pairing) ובעריכתו; כל סירוב אומר את השם ואת הכלל. שם קיים שאינו חוקי אינו משתנה לבד ואינו חוסם: הוא מוצג כמו שהוא, ומופיע ב"דורש טיפול" בסקירה עם "שינוי שם". עברית נשארת מותרת בשם אימג', תיקייה ודיסק. בקונסולה "שם חופשי לבנייה ולשיכפול" הוחלף ב"שם מחשב — באנגלית, עד 15 תווים".
- **אימג' Windows שעבר sysprep קיבל שם אקראי בעלייה הראשונה** (#1976). שלב ה-specialize קובע את השם מקובץ התשובות, ו-`ComputerName` = `*` (או בלעדיו) דרס את מה שנכתב לרג'יסטרי. כשמצב האימג' (`Setup\State\ImageState`) הוא GENERALIZE_RESEAL, השם נכתב גם לקובץ התשובות ש-Setup יקרא (`Panther\Unattend`, ‏`Panther`, ‏`System32\Sysprep`), נוסף לשלב ה-specialize כשחסר, ונוצר `Panther\unattend.xml` כשאין קובץ. אימג' בלי sysprep — אין שינוי. מצב שלא נקרא, או קובץ ב-UTF-16 — כשל גלוי (`unattend_failed`).
- **סירוב לשם מחשב שאינו חוקי ב-Windows לא אמר מה השם ומה הכלל** (#1977). הסוכן כבר סירב לשם כזה לפני הכתיבה, אבל ההודעה על היעד הייתה "שם המחשב אינו תקין". עכשיו היא נוקבת בשם ובכלל (אותיות אנגליות, ספרות ומקף; עד 15 תווים). הכלל בשרת — #1997.
- **שחזור לינוקס: אותו machine-id ואותם מפתחות SSH בכל המשוכפלים** (#1979). בכל מגירה, סבב ושיכפול מקומי `/etc/machine-id` מתרוקן (systemd יוצר חדש), ‏`ssh_host_*` נמחקים, ויחידה חד-פעמית מריצה `ssh-keygen -A` לפני sshd. בלי systemd המפתחות נשארים — ונאמר על היעד. ‏#1978: נבדק שכל גישה בסוכן היא דרך צומת המגירה ולא UUID/LABEL, ונוסף שומר.
- **שרת קיים עובר מ-systemd-timesyncd ל-chrony בכפתור העדכון, וחוזר בגלוי אם זה נכשל** (#1773, #1814).
  עד כה chrony נכנסה לקריאת ה-apt הכללית, ‏`--no-remove` סירב להסיר את timesyncd, וכל עדכון של שרת קיים
  חזר לתג הקודם. עכשיו `install/timesync-swap.sh` מחליף את הזוג בשלב משלו, מהמאגר החתום, עם שרת הזמן
  שהיה מוגדר ב-timesyncd, ומחכה ל-`chronyc tracking` מסונכרן. כשל מחזיר את systemd-timesyncd מאותו מאגר
  (‏`make-pool.sh --security` אורז אותה כדרך חזרה). ‏`makestep 1.0 -1` בהגדרה של chrony — שעון שקפץ (VM
  אחרי suspend) חוזר בעדכון הבא ולא נועל את ה-MFA. שורת הבריאות "שעון": מקור, מסונכרן או לא, וסטייה עם
  כיוון; מ-30 ש' — אדום.
- **`wol_arm_failed` נרשם פעם אחת לכל אתחול** (#1847) — עד כאן כל hello, כל 5 דקות, הוסיף שורה ליומן.
- **דיסק שהכתיבה אליו נקטעה (אתחול, נפילת חשמל) אומר זאת על הדיסק עצמו, ולעולם אינו מקור** (#1798, נדב 19/10). על ברזל, שיכפול מקומי שנקטע ב-`reboot -f` השאיר יעד עם GPT מלא וחצי מהנתונים: "SMART תקין" במסך ההמתנה, "Windows · 4 מחיצות" בשיכפול המקומי, ואפשר היה לבחור אותו כמקור. עכשיו כל מחיצה בטבלה שהסוכן כותב נקראת `imagectl-incomplete`, באותה קריאת sgdisk שכותבת את הטבלה, והשמות המקוריים חוזרים רק אחרי הכתיבה האחרונה (האימג' כולו וההרחבה), ונקראים בחזרה. דיסק מסומן מוצג בכתום "כתיבה לא הושלמה — לא שמיש" במסך ההמתנה, במסך המשיכה מהשרת, בשיכפול המקומי ובקונסולה. הוא **אסור כמקור** (שיכפול מקומי, קליטה, הפצה ישירה — הסוכן מסרב בשם) ו**מותר כיעד**. המקור עצמו אינו מסומן ואינו נפגע. סימן שלא ניתן לקרוא — "לא נבדק", לא "תקין".
- **קצב של 2 מגירות אינו מוחל כמות שהוא על 4** (‏#1842, ברזל 19/10, משכפל 2). הזיכרון נבחר לפי (מחשב שיכפול, מספר מגירות) כבר מ-17/10, אבל כשלמכונה אין גל עם מספר המגירות הנוכחי והקרוב הוא עם **פחות** מגירות, הקצב עבר "לכל היותר כמו שהוכח" — ולכן סבב של 4 מגירות יצא ב-432m של סבב 2 מגירות: ‏963k שידורים חוזרים, ‏623 פקיעות, ‏10:27 (הבא, ב-324m: ‏9:18). מעכשיו (הכרעת נדב 20/10) הקצב שהוכח יורד ×0.75 לכל הכפלה של מספר המגירות (‏432m → 324m — הקצב שהברזל הוכיח ל-4 מגירות), והחיפוש ממשיך מהזיכרון של 4. קצב שרשום כלא-בטוח למכונה עם מספר המגירות הזה או פחות עדיין קיר. מגל עם **יותר** מגירות — כמות שהוא. מסך החדר: "נגזר מגל עם פחות מגירות — הקצב הוקטן לפי מספר המגירות"; היומן: `basis=drawers(...)`. ‏`?v=` ‏11.83.
- **אימג' עם מחיצת NTFS קטנה לפני C: נדחה בכל דיסק** (‏#1875, ‏Vm / img_5790e4: ‏3GB לפני C: של 223GB — "יישארו רק 2.0 GB פנויים ב-C:" גם על 500GB). בדיקת המקום הפנוי (סוכן ושרת) בחרה את מחיצת ה-`windows` הראשונה על הפלטה, וההרחבה את האחרונה. עכשיו כלל אחד בסוכן (`diskfit.sh:system_part`) ובשרת (`minfree.py:system_partition`): המחיצה שהקליטה מצאה בה את כוורת `Windows/System32/config/SYSTEM` (נרשם במניפסט כ-`"system": true`), ובמניפסט ישן — ה-`windows` הגדולה ביותר; שתיים בגודל העליון = "לא נבדק", לא "לא נכנס" שגוי. כתיבת השם מעגנת את מחיצת המערכת ראשונה, ולא את מחיצת ה-OEM.
- **מסך המשכפל דחה אימג' שנכנס לדיסק, בזמן שהקונסולה אישרה אותו** (#1863, הכרעת נדב 20/10). אם אימג' מתאים לדיסק מכריע עכשיו רק הגודל האמיתי (הפריסה ועוד המינימום הפנוי) מול הדיסק שנבחר — אותה הכרעה בקונסולה, במסך המשכפל, במחשב הבנייה וברשימת האימג'ים שהמכונה מציגה. "משפחה" 256/500 נשארת תווית תצוגה. אימג' שלא נכנס לאף מגירה לא מוצע; אימג' שנכנס לחלק מהן מוצע, ומגירה קטנה מדי נדחית לפני כתיבה במשפט של הקונסולה ("דיסק 3 במחשב 1 הוא 43GB, האימג' צריך 61GB", קוד `fit`) במקום "האימג' הזה אינו מותר למחשב הזה". אימג' שאין דיסק שבו יישאר בו המינימום הפנוי נדחה עכשיו גם בקונסולה, ולא נפתח סבב שייכשל בכל מגירה.
- **כפתור העדכון מתקין חבילות שנוספו ל-`packages.txt`** (‏#1803). עד כה הוא שידרג רק חבילות מותקנות, ולכן שרת שעודכן מ-v0.59.2 לא קיבל את ifenslave (‏#1264) — "כרטיס שני" החזיר 409. עכשיו כל שם ב-`tools/iso/packages.txt` של התג החדש שחסר בשרת מותקן מהמאגר החתום של הגרסה, עם קריאה חוזרת כראיה; חבילה שאינה במאגר מפילה את העדכון בשמה וחוזרת לתג הקודם. ‏`make-pool.sh --security` אורז עכשיו את כל הסגירה של הרשימה, ולא רק עדכוני אבטחה — **המאגר צריך להיבנות מחדש**. מול #1773 (‏chrony מתנגש ב-systemd-timesyncd) — ראו `docs/lab/release-signing.md`.
- **The brain decides whether the server sends an IGMP query (S49); the `Querier` collects the facts and sends** (#3663, Changed; patch: the same decision over the same inputs). New `server/brain/igmpquery.py` (rule `K-QUERIER`, shadow, recorded in `brain_decisions` when the state changes): the lowest address wins (RFC 2236), a querier heard within `OTHER_PRESENT` is present, one query per `QUERY_INTERVAL`, and the setting / gate refusal. `igmp_querier.py` lost `ipaddress`, the comparisons and the interval test; the two protocol constants stay there as inputs. A rule that raised = no query and a red health row.

### תיעוד
- **The hardware measurements (`docs/measurements/README.md`, `distribution.csv`) are no longer in the public export** (#2161, Documentation; patch: the publish manifest and a doc page, no behaviour change). Owner 15/11: no hardware numbers are published for now. Both files move to `[private]` in `tools/git/public-manifest.list`, `docs/README.md` no longer links them, and `test_the_hardware_measurements_are_not_exported` keeps it so.
- **README: the ports table lists the chunk engine's ports (9002/udp data, 9003/udp rate feedback, 9003+partition/tcp direct-distribution frame servers) next to udpcast's 9000-9001, which stays the default engine; the performance section no longer carries hardware numbers; "the brain" and its questions page are named** (#2161, Documentation; patch: a document only, no behaviour change).
- **Docs: the only way to install a server is the ISO or the USB stick** (Documentation; Nadav 15/11: the network install on an existing Debian, with the browser wizard on 8081, is a leftover from before the ISO). `docs/guides/server-install.md` no longer describes `sudo ./deploy/setup-boot-server.sh` as an install path or the manual kernel/initrd steps, and the wizard section became "a system without the installer's answers file": reinstall from the ISO or the USB. `README.md`, `docs/architecture/{server,imagesrv-spec,interfaces}.md`, `deploy/README.md` and `tools/iso/README.md` say the same. `setup-boot-server.sh` stays: the ISO's first boot runs it. Deleting the wizard code is a separate issue.
- **The remote-mode phone mockup, approved** (#3069, docs). `docs/design/mockups-1113/remote-phone.html`, private.
- Not in this release, from #3095: #3085 (merge the gate PR on publish), #3082 (`dependabot.yml` private only), #3087 (pin the existing actions) and #3076 have no PR yet.
- Merged in this release without a line of their own here: #2880, #2892, #2894 (mockups and skills, no product code), #2950, #2975, #2997, #3005, #3006, #3009, #3010, #3011, #3012, #3013, #3014, #3015, #3016, #3017, #3018, #3019, #3022, #3023, #3024, #3027, #3033 -- see each PR.
- **The update buttons are named as the console shows them** (#2637, docs only). README, `docs/guides/server-install.md` and `docs/lab/release-signing.md` said "בדוק עדכון", which the console does not have; the buttons are "בדוק עכשיו" and "החל עדכון" under Settings, "עדכונים ותחזוקה".
- **The trust model of boot and task is written down** (#2578, refs #2657, Documentation). New `docs/architecture/security-model.md`: what is cryptographically verified today (UEFI Secure Boot up to the kernel, the inter-server mTLS channel, signed release tags, the monitor's challenge-response) and what is not (the initrd and `grub.cfg`, the agent channel on 8080, machine identity, the multicast stream), the network it assumes (four VLANs behind a firewall, the deployment VLAN not routed), what happens when a check fails, and where each gap is handled. README and `docs/architecture/agent.md` no longer say the initramfs "does not require a signature" as if that were a protection. `tests/test_replay_2657.py` pins what the server does today with a replayed agent request: refused once the task or round is closed, accepted inside an open task.
- **The ISO README no longer reads as if the BIOS menu waits for Enter** (#2097 item 7, docs only). `tools/iso/README.md` keeps its 19/09 measurement ("no timer") but now says it predates #1190: GRUB boots at `timeout=0` and isolinux at `timeout 1`, straight into the installer, and the disk is erased only after "אני מבין" and "החל התקנה". No code or ISO change; the other open items of #2097 wait on Nadav's decisions (see the issue).

### בדיקות
- (#3104, part): `tests/test_capture_verify_crash_3104.py` pins `capture.run_verification`'s crash branch (mutmut `run_verification` 7-22): a verification that raises ends the task `failed` with "the verification on the server crashed", clears the staging area, journals `capture_failed` and drops its `_VERIFYING` entry. Tests only; no production change.
- (#3802, part): `tests/test_bg_scan_3802.py` scans `agent/` for background subshells (`( ... ) &`): each must start with `bg_detach_fds` or be in an exact baseline of the 22 files / 34 sites that do not, so a new one without the helper fails. The baseline is NOT a verdict that those sites are safe: which of them are reached from inside a `$( )` is not yet proven. No production change.
- (#3104, part): `tests/test_guard_gaps_3104.py` pins guard branches mutmut found unlocked: a swap partition that is not last no longer skips the checks after it, the two-expandable limit, `family` 256/500, and `bootguard.repeats` budget boundary.
- (#3724): the nightly `report` job is also run, against a fake `gh` that fails on a missing label like the public repo; the existing test only read the YAML.
- **Tests: the 10-second threshold of `peerfill_try` is now guarded on both sides** (#3782, Tests; patch: no production change). An instruction with 5 seconds left is not used (the neighbour is not asked and not blamed, result `none`); one with 15 seconds left is. Before, only an instruction that ended 80 seconds earlier was tested, so the mutation `-lt 10` -> `-lt 0` passed.
- **`test_the_stream_rate_is_the_bytes_moved_over_the_time_they_moved` no longer depends on the wall clock** (#2689, test only). It slept 0.3/0.5/0.2 s and asserted `0.3 <= stream_s <= 1.5`; in full run 4 of round/1107b (load 35 on 14 cores) the sampler woke late and `stream_s` was 2.6. `time.monotonic` in `server/rounds/sender.py` is now a table keyed by the counter the sampler just read (waiting-for-receivers sample 4.0 s, 1 MB at 10.0 s, 6 MB at 10.5 s), so the test asserts exactly `stream_s == 0.5` and `stream_bps == 10_000_000`; it also waits until the sampler consumed each counter before writing the next. No production change.
- **`test_room_pace` no longer fails when its two reports straddle a second boundary** (#2637, test only). `_ago(12)` then `_ago(0)` read the wall clock twice and `isoformat(timespec="seconds")` truncates, so a boundary between the calls made the gap 13 s, not 12: 900 MB / 13 s = 69230769 instead of 75 000 000 (nightly 07/11, run 42348661231). The test now reads one clock.

### הערות מהתגים הפנימיים

- **v0.95.0 (14/11):** v0.94.3 plus nine PRs (a minor release: #2973 adds a button the operator sees, "מקלדת מסך" in the installer): free scanners and bots for the public repository, local scans for the private one, lab analysis tools and wave 1 of the touch map (#3095), and three fixes (#2973, #2977, #3069). Every new public workflow runs only in the public repository (a `github.repository` guard on each job), and none of them has run on GitHub yet; they run for the first time with this release.
- **v0.94.3 (13/11):** v0.94.2 plus one line in the test workflow. The product is the same as v0.94.2. v0.94.2 reached the public repository, but its CI was red, so v0.94.3 is the first public release with a green CI.
- **v0.94.2 (13/11):** v0.94.1 plus one file. v0.94.1 stayed internal: its publish was refused before any push, and that refusal is what this version fixes.
- **v0.94.1 (13/11):** v0.94.0 plus two PRs (#3081, #3089). v0.94.0 was not published to the public repository, so v0.94.1 is the first public release with the v0.94.0 changes below, the security fixes among them.

## [v0.75.1] - 2026-10-19

> גרסת בדיקה לפני v1 (נדב 19/10): נועדה לעדכון שרת המשנה (חיפה) מהלשונית שלו ולבדיקות בין-שרתיות. ‏v0.76.0 שמור ל-v1.

### שונה
- **בלי מידע על דיסקים ב"דורש טיפול" של הסקירה** (נדב 18/10). כשלי כתיבה (אדום/כתום, ‏#1580/#1742), SMART של NVMe ו"נקה אחרי החלפה" יצאו מהסקירה. הם נשארים בדף "מחשבים" (לשונית "דיסקים אדומים", עם "נקה"), בחלון המכונה ("נקה אחרי החלפה"), בכרטיסי המגירות ובמסכי המשכפל. דף "דיסקים" ייבנה ב-#1765. הפעמון לא ספר דיסקים גם קודם.
- **דף "סבב הפצה" אחד-לאחד לפי המוקאפ המאושר** (`docs/design/apple-mockups/console-full.html`, נדב 18/10: "לא לפי המוקאפ"). כותרת "סבב הפצה" עם תגית ("פעיל" / "פנוי") ושורת משנה "גל N · אימג' · N מחשבים"; פעולה אחת בכותרת — "עצירת הסבב…" (או "התחל סבב"); שלושה אריחים — התקדמות כוללת, קצב זרם, בלוקים ששודרו שוב (‏null = "—" ו"לא נמדד", לא 0); כרטיס "חדר המשכפלים" ("כשל במחשב אחד לא עוצר את השאר", "כיבוי כל המשכפלים…") עם כרטיס לכל משכפל — שם, תגית מצב, IP, ושורה לכל דיסק "דיסק N · פס · אחוז"; לא מחובר מקווקו ("לא הצטרף לסבב"), דיסק אדום ברקע אדום עם הסבר. בלי סבב — מצב ריק עם "התחל סבב". מה שאינו במוקאפ ואינו דורש פעולה (הגל והיעד, הזמן, הקצב שנבחר) — שורות שקטות בתחתית הכרטיס; מה שדורש פעולה נשאר בהערות. "תצוגה גדולה", "הער משכפלים (WoL)" ו"רענון" ירדו מהכותרת (אינם במוקאפ); WoL למשכפל כבוי ו"בטל…" לדיסק — בריחוף/פוקוס. בורר "מצב לדוגמה" ומתג "הצג מה השתנה" הם כלי המוקאפ ואינם במוצר. ‏`?v=` ‏11.76.
- **נקודת מצב אחת לכל שרת בעץ — TA וכל שרת משנה** (נדב 18/10). היא נגזרת מבדיקות `/health` של אותו שרת, כמו "דורש טיפול" בסקירה שלו: ירוק = מחובר וכל הבדיקות תקינות; כתום = מחובר ויש אזהרה (למשל רשת הפצה שלא הוגדרה); אדום = תקלה, או שלא ענה; אפור = לא נמדד. קודם הנקודה של שרת משנה אמרה רק "מחובר", ולכן חיפה בלי רשת הפצה הייתה ירוקה בעץ וכתומה בסקירה. ה-title אומר את הסיבה. הקופסה בתחתית העץ ("מחובר / כל השירותים פעילים") יצאה. הנתון הוא מה שכבר נטען לשרת המוצג; לשאר השרתים — קריאה אחת ל-`/health` לכל היותר פעם ב-45 שניות.
- **אחרי כל כניסה — "סקירה כללית" והעץ ההתחלתי** (נדב 18/10, TA על b951c1fd). עץ השרתים חוזר למצב של טעינת הדף: TA פתוח, מלאי/תשתית/ניהול מקופלים, כל שרת משנה מקופל. קודם ה-DOM נשאר בין יציאה (או ניתוק בחוסר פעילות) לכניסה הבאה, ומה שנפתח לפני היציאה נשאר פתוח. רענון (F5) בתוך session קיים אינו מאפס.
- **"איפוס אימות דו-שלבי" למשתמש אחר, ו"דרוש אימות דו-שלבי" למשתמש** (נדב 18/10). בתפריט ⋯ של משתמש (admin בלבד, כפתור אדום בלי הקלדת מילה): הסוד וקודי הגיבוי נמחקים וההפעלות שלו מנותקות; יומן — מי איפס למי. על עצמך — מ"החשבון שלי". תיבה "דרוש אימות דו-שלבי" בהוספת משתמש ובעריכה: מנהל מסומן נרשם ל-MFA בכניסה גם כשהחיוב הכללי כבוי, ואינו יכול לבטל אותו בעצמו.
- **"שרת משנה" גם ביחיד** (נדב 18/10: שם אחד לדבר אחד). "שרת משני", "השרת המשני", "המשני" ו"משניים" — "שרת משנה" / "שרת המשנה" / "שרתי משנה" בכל טקסט מוצג: הקונסולה, מסך השרת, הגואי הנייטיבי, והודעות השרת (כולל "רישום שרת משנה"). "DNS משני" אינו שרת ונשאר.
- **"שרתי משנה" במקום "סניפים" בכל הממשק, ובלי כרטיס בסקירה** (נדב 18/10). תפריט, כותרות, לשוניות, כפתורים, הודעות, חלון הרישום, היומן, מסך השרת והגואי — "שרתי משנה" / "שרת משנה" (המזהים בקוד לא השתנו). כרטיס "שרתי משנה" יצא מהסקירה הכללית ("יש בשביל זה את הלשוניות"); משני שלא מגיב, ורשימה שלא נקראה, נשארים ב"דורש טיפול".
- **ניתוק אוטומטי בחוסר פעילות: מתג, ו"אחרי N דקות"** (נדב 18/10). דקות (1–1440) בממשק ובשום מקום לא שניות; כבוי = אין ניתוק בחוסר פעילות (`console_idle_seconds=0`). ברירת המחדל נשארת פעילה, 10 דקות; ערך שמור אינו משתנה בעדכון. השרת מסרב לכל ערך אחר בעברית.
- **חיוב אימות דו-שלבי למנהלים הוא מתג, כבוי כברירת מחדל** (נדב 18/10: "תכלס לא צריך לזה MFA. אם בנוי, אפשר להפעיל או לא"). הגדרות ← אבטחה ← "חיוב אימות דו-שלבי למנהלים" (`mfa_required_for_admins`). כבוי: אין רישום כפוי בכניסה ובהחלפת סיסמה; מי שהפעיל MFA ממשיך להתבקש לקוד; ב"החשבון שלי" אפשר להפעיל, ולבטל עם קוד (`POST /me/mfa/disable`). דלוק: בדיוק מה שהיה. בשדרוג החיוב כבוי, ושורת יומן אומרת את זה.
- **דיסק אדום (SMART נכשל) לעולם אינו יעד, בשום מסלול** (#1732, הכרעת נדב 18/10 אחרי התייעצות עם איש מקצוע; מחליף את "כתוב בכל זאת" של #1580). סבב חדר, משיכה מהשרת, הפצה ישירה, סבב כיתה, "שחזור לדיסק הזה" ושיכפול מקומי — אף אחד לא כותב עליו. בסבב המגירה האדומה מדולגת בגלוי, בלי שאלה ובלי המתנה של 30 דקות, עם ההודעה "SMART נכשל — לא כותבים על הדיסק הזה; אפשר להעתיק ממנו או לחלץ לשרת". מותר רק כמקור: העתקה ממנו בשיכפול מקומי, קליטה/העלאה לשרת וחילוץ. בגואי: "יעד" אפור בשיכפול מקומי, מגירה אדומה אינה נבחרת במסך החדר ובמסך המשיכה, וחלון ה-SMART על כתיבה לדיסק אדום הוא סירוב עם כפתור "סגור" בלבד. בקונסולה אין "כתוב בכל זאת" לאדום. השרת דוחה פתיחת סבב/הפצה ישירה/סבב ממסך משכפל על מגירה שדווחה אדומה, ודוחה "כתוב" על שאלה אדומה גם עם אישור; הסוכן מדלג עליה גם אם הבקשה עברה בכל זאת. כתום (נכשל בשיכפול הקודם, SMART תקין) נשאר כמו שהוא, עם "נסה שוב".
- **משכפל שהוער ב-WoL מתחיל לכתוב מה-hello הראשון שלו** (#1703). ה-hello שמשלים את הגל — כל הנבחרים הצטרפו ומגירותיהם מכסות את היתרה — מוציא אותו באותה תשובה, במקום להשאיר אותו `open` עד הדופק הבא. על ברזל (17/10) זה היה 22–23 ש' בין ה-hello הראשון ל-`GET manifest` בכל גל קר: הסוכן עבר בינתיים SMART, הרמת גואי, מסך הבחירה ו-`poll_sleep` לפני שלמד שהגל יצא. בגל שממתין עוד למשכפל — מסך הבחירה יוצא מיד על ה-`open` של ה-hello הראשי, בלי לחכות לדופק שיגיד אותו שוב. חבר שעוד בדרך אינו מוחמץ: התנאי ליציאה לא השתנה.
- **מסך ההפצה במחשב הבנייה ומסך "שיכפול במקביל" במחשב השיכפול בעיצוב מסך השיכפול המקומי** (נדב 17/10, "גרסה ב׳"; המוקאפ ב-#1578). שורה לכל דיסק — מספר מגירה, שם וגודל, תג מצב, מה קורה עכשיו, אחוז ופס — במצבים כותב / ממתין להכרעת SMART / דולג / נכשל / הושלם, ומעליה כותרת עם אחוז גדול ושלושה מדדים. במחשב הבנייה — כלוב לכל מחשב שיכפול בסבב, שניים זה לצד זה. השורה היא רכיב אחד (`lcbay.c`) לשלושת המסכים, כולל השיכפול המקומי.
### נוסף
- **עדכון שרת משנה מהקונסולה של הראשי** (#1776, נדב 19/10: "אני מתל אביב רוצה לעדכן את חיפה"). בעץ, תחת שרת המשנה, הגדרות ← "עדכונים ותחזוקה" היא אותה קבוצה של הראשי, על המשני: גרסה מותקנת, "בדוק עכשיו", הגרסה הזמינה עם החתימה, "החל עדכון", ומסך העדכון עם השלבים והשגיאה. הערוץ הבין-שרתי המאומת מעביר עכשיו `POST /update/check` ו-`POST /update/apply` (admin בראשי בלבד; deploy — 403). המשני מחיל במסלול החתום שלו: תג שאינו חתום נדחה בשלב "בודק חתימה", והסיבה מגיעה למסך דרך `GET /update/status`. כל פעולה נרשמת ביומן של שני השרתים (`peer_write`; במשני גם `update_apply_started` בשם `primary:<user>`). "חזור לגרסה הקודמת" אינו עובר בערוץ. ‏`?v=` ‏11.80.
- **מסך כישלון אחיד בגואי הנייטיב** (#1569, מוקאפ #1550 — נדב 17/10: "אין מסך לא-גרפי ואין מסך שחור"). כל עצירה של הסוכן (`ui_error_hold`: קליטה, שליחה ישירה, שחזור, מגירות שדולגו או נכשלו, ו"השרת לא אישר") וכל יציאת חירום (`die_local`, למשל סירוב לפני כתיבה ב"שחזור לדיסק הזה") מוצגות במסך אחד בעברית: כותרת, "מה קרה" עם הסיבה של היעד, "מה עושים עכשיו", ופרטים טכניים מתקפלים (‏Enter). שורת המצב אומרת אם השרת עדיין שומע את ההמתנה — מה-hello האחרון, לא מהנחה. על קיוסק חי המסך מופיע בו; בלעדיו עולה גואי לתצוגה בלבד. "מכונה לא מוכרת" ממתינה להכרעה (#1550).
### אבטחה
- **גישת משתמש ה-VM לאזור העבודה של עדכון ה-VM ניתנת בשמו (ACL), לא דרך הקבוצה** (#1610). ‏CodeQL מסמן כל ביט שאינו של הבעלים (`py/overly-permissive-file`, גם 0o710), והערת `codeql[...]` אינה סוגרת התראה בשער הציבורי (נמדד: #341 נשארה פתוחה). עכשיו תיקיות העבודה וה-ESP נפתחות ל-uid של משתמש ה-VM למעבר בלבד, וקובצי האתחול לקריאה בלבד; הקבוצה ו"אחרים" — אפס; ‏root נשאר הבעלים. חבר אחר בקבוצה של משתמש ה-VM כבר אינו עובר. מערכת קבצים בלי ACL נכשלת בגלוי, לא נופלת להרשאה רחבה.
### אבטחה
- **עדכוני האבטחה של Debian מגיעים לשרת בתוך כל גרסה חתומה** (#1411, הכרעת נדב 15/10). `make-pool.sh --security` אורז את חבילות trixie-security של מה שהשרת מתקין (ונכשל בלי trixie-security במקורות של המארח הבונה); `publish` מסרב לפרסם בלי המאגר ומצמיד אותו ל-Release של התג; כפתור העדכון מוריד אותו, דוחה מאגר שאינו תואם לגיבוב שבתג החתום, ומתקין ממנו בלבד, בשמן, את החבילות המפגרות (`apt-get install --no-remove`) — בתקרת זמן, עם חזרה לגרסה הקודמת בכשל. מסך השרת מציג "עדכוני מערכת מתאריך …".

### תוקן
- **מגירה תקועה לא מפילה עוד את המגירה הבריאה שלצדה** (#1796, ברזל 19/10, משכפל 2). ‏zstd של מגירה אחת נעצר; ‏fanout הוציא אותה רק אחרי 150 שניות, ובכל הזמן הזה לא קרא את הזרם — ‏udp-receiver לא ענה, ‏udp-sender ניתק את המכונה כ-40 שניות אחר כך, ושתי המגירות נכשלו ב"פג הזמן -- הזרם לא הגיע". עכשיו יש ל-fanout שעון נוסף, על הזמן שבו קריאת הזרם עצמה חסומה (`FANOUT_BLOCK_EVICT_MS`, ‏45 שניות): מגירה שעדיין מלאה אחריהם, בזמן שלמגירה אחרת יש מקום, מוצאת בשמה ("הדיסק לא עמד בקצב — הוא עיכב את הזרם והוצא מהסבב"), והאחרות ממשיכות. זה תופס גם מגירה שמטפטפת בייטים בודדים, שהשעון של 150 השניות לא תפס לעולם. הסף האפקטיבי הוא ‏~23KB/s (‏1MiB ב-45 שניות) — כונן איטי אך תקין אינו מוצא. מגירה יחידה (תחנה, קליטה) אינה מוצאת בשעון הזה, כי אין מי שירוויח מכך; ב-directsend השעון מוזז מעבר לתקרת המעטפת, כמו שעון ה-150. ‏`?v=` ‏11.83.
- **ספירת 20 השניות במסך הבחירה של מחשב השיכפול מתחילה כשהמסך מוצג** (ברזל 18/10, ‏rc6, משכפל 2: "עד שעלתה לי תצוגה כבר עברו 20 השניות, והוא המשיך מהשרת"). הסוכן הכריז "on screen" והתחיל לספור לפני שהגואי פתח את התצוגה. עכשיו הגואי כותב חותמת (`lcboot.shown`) אחרי שהציג את הפריים הראשון של המסך, והסוכן סופר ממנה. גואי שלא הציג אחרי 60 שניות — הספירה מתחילה בלעדיו, בשורה ביומן, והמחשב ממשיך מהשרת כמו קודם.
- **מגירה שדולגה כאדומה סוגרת את המקום שלה בסבב** (#1760, ברזל D6b 18/10). לא פותחת גל ולא מעירה את המשכפל (`skipped_serials`, ‏`skipped_drives`); הסבב נסגר `written=1/2 skipped_red=1`. דילוג אדום על דיסק לקריאה בלבד נזכר בשרת (`disk_failures`, ‏`cause=readonly`, לפי סידורי) כדי שאחרי אתחול הדיסק יהיה אדום ולא כתום, ורשומה ישנה `unclassified` עם ראיית EPERM נקראת `readonly`. ספירת הסיום של המשכפל כוללת את המגירה שדולגה — "1 מתוך 2 דיסקים נכתבו" ולא "הדיסקים נכתבו".
- **דיסק במצב קריאה בלבד אדום, ומוצג אדום לפני השיכפול** (#1742, נדב 18/10; D6 על משכפל 2). `/sys/block/<d>/ro` נקרא בכל hello ובכל מסך שמציג יעדים, גם אחרי ה-probe של ההמתנה — `ro`=1 הוא האדום של SMART (`fail`, הסיבה `readonly`, אותו מנגנון כמו #1732), והמסכים אומרים "הדיסק במצב קריאה בלבד". `ro` שלא נקרא הוא "לא נבדק", לעולם לא "תקין". כתיבה שנדחתה ב-EPERM/EROFS נרשמת `cause=readonly` ולא `unclassified`, והדיסק הזה (לפי סידורי) אדום עד "נקה".
- **השרת לא מתמלא: רזרבה למערכת ותקרה לכל מה שאינו אימג'** (#1737, נדב 18/10: "שעוד חצי שנה הוא לא יפסיק לעבוד"). האימג'ים, ה-DB והיומנים יושבים על אותה מחיצה (נמדד על TA), וקליטה יכלה למלא אותה עד אפס. עכשיו: (1) **10GiB נשמרים למערכת** — קליטה, העלאה מהקונסולה, קליטה במשני, משיכה מהמשני ועדכון ב-VM (פתיחה ושמירה) מסרבים לכל כתיבה שתשאיר פחות, לפני הבייט הראשון ובזרמים בלי אורך מוצהר גם תוך כדי — בעברית ובמספרים; (2) **ניקוי יומי אוטומטי** מתוך שעון החדר: יומן האירועים — שנה, טבלאות המדידה והמצב החי — 90 יום, תמיד בלי לגעת בשורה שהקוד קורא כ"מצב נוכחי" (הדגימה האחרונה של כל מכונה, בסיס ה-CRC, חלון הקצב של כל כונן, זיכרון הגלים, כשלי דיסק פתוחים), וכל מחיקה נרשמת ביומן במספרים; (3) **אזורי עבודה נטושים** — קליטה בלי משימה, ייבוא, העלאה ומשיכה שנכשלה — נמחקים אחרי יממה בלי כתיבה, ומשימה פתוחה לעולם לא; (4) **תקרה ל-journald** (1G, ‏90 יום) — בהתקנה ובעדכון הגרסה; (5) **התראה בסקירה** כשהמקום הפנוי מתקרב לרזרבה, גם כשהאחוז נראה תקין. אימג'ים לעולם לא נמחקים אוטומטית.
- **גל שנפתח בזמן שמחשב השיכפול עוד סופר לכיבוי כבר אינו נתקע** (#1721, ברזל rc5 18/10). גל שכתב חלק מהמגירות פתח את הגל הבא ושלח WoL באותה שנייה — למשכפל שעוד היה דלוק בספירת 20 השניות, והחבילה נבלעה; המשכפל כבה והסבב נשאר `active` בלי שאיש יעיר אותו. עכשיו, כל עוד הגל פתוח ומחשב שיכפול שנבחר ושנשארה לו מגירה לכתוב לא נראה מאז הפתיחה, השרת שולח לו WoL חוזר כל 60 שניות, עד 6 פעמים (יומן `room_rewake`). מכונה שלא חזרה גם אחרי זה ו-3 דקות לאתחול — הסבב נכשל בגלוי, בשמה (`room_wake_failed`), והחריץ משתחרר. רק מי שנבחר מוער (#1580).
- **שיכפול מקומי: אחרי עצירה מסך הבחירה כבר לא מציע את היעד הריק כמקור** (#1722, ברזל R3 18/10). המסך הציע את מגירה 3 כמקור כשנפתח, והחזיק בתפקיד הזה לאורך ההעתקה ואחריה — גם כשהדיסק כבר בלי טבלת מחיצות ("מדיסק 3 אל דיסק 2": אישור היה דורס את המקור). עכשיו, בכל חזרה למסך אחרי שיכפול — עצירה, "שכפול נוסף", כשל, חזרה וכניסה — אין בחירה מוכנה מראש; אחרי עצירה חוזרת רק הבחירה שהמפעיל עשה בעצמו, בדיוק (אותם דיסקים ומספרים סידוריים). מקור שהמגירות כבר לא מאפשרות יורד, וההצעה הראשונה רק לדיסק שיש עליו מערכת.
- **גואי שקרס באמצע משיכה חוזר תוך שניות, במקום מסך קפוא** (#1726, ברזל rc5 18/10). אחרי `kill -9` לגואי באמצע משיכה ל-2 מגירות המסך נשאר על הפריים האחרון — 17% — עד הכיבוי: ההפעלה מחדש של #1569 רצה רק בין hello ל-hello, והסוכן היה עסוק בכתיבה. עכשיו לגואי יש שומר משלו שמחזיר אותו לאותו מסך בכל מסלול (משיכה, סבב חדר, שיכפול מקומי, סיום, "שחזור לדיסק הזה"), מזהה גם תהליך שנעלם, ואחרי 3 ניסיונות מציג את המסך הסטטי. שאלה שהייתה פתוחה כשהגואי קרס (SMART, כיווץ) נגמרת מיד בברירת המחדל של "אין תשובה", כמו קודם.
- **מגירה שנשלפה באמצע הכתיבה אינה צובעת את הדיסק כתום** (נדב 17/10). כשהכונן נעלם באמצע הכתיבה ולא החזיר שגיאה משלו (‏`device offline error` בלי טיפול שגיאות של ATA, ‏`/sys/block` שנעלם, או `DevExch`), השרת מסווג את הכשל `removed` — והדיסק ירוק בהפצה הבאה, כמו אחרי זרם שנקטע. שגיאת כתיבה אמיתית (סימן קו או דיסק) נשארת כתומה. רשומות ישנות שנרשמו "לא סווג" ונושאות ראיה לשליפה מפסיקות לצבוע בלי "נקה".
- **הטקסט של שני כרטיסי ההפצה אומר מה שנמדד** (#1264, מעבדת netns 17/10). בלשונית "רשת הפצה" ובחלון הכרטיס השני נכתב "התעבורה מתחלקת ביניהם" ו"השני ממשיך בלי הפסקה". נמדד: סבב שיכפול (מולטיקאסט) יוצא בכרטיס אחד בכל רגע, וניתוק כרטיס באמצע סבב עוצר אותו ל-0.5–3 שניות — והסבב מסתיים, עם sha זהה בכל המקבלים. עכשיו כתוב שתעבורה למחשבים שונים מתחלקת, שסבב יוצא בכרטיס אחד, ושסבב שרץ נעצר לשניות ספורות ומסתיים כרגיל. המדידה ב-`docs/architecture/interfaces.md`.
- **הפצה ישירה ממחשב הבנייה נכשלה תמיד במחיצה 1** (#1574, ברזל 17/10): "הבייטים שנשלחו שונים מהמניפסט". מאז #1472 הקריאה הראשונה (המניפסט) הריצה partclone עם `-a0 -z 524288` והשנייה (השידור) בלי — שני זרמים שונים. עכשיו שני המעברים לוקחים את הדגלים ממקום אחד (`capture_pcl_flags`); דיסק שבאמת השתנה בין המעברים עדיין נכשל בשמו. נמדד על דיסק loop עם ESP אמיתי: העיגון של boot_ca (‏ro) לא משנה בייט.
- **משכפל שאותחל באמצע הזרם כבר אינו מצטרף לאמצע אותו גל, ושני דיסקים תקינים אינם נצבעים כתום** (#1728, ברזל rc5 18/10). `reboot -f` באמצע מחיצה 3: המשכפל חזר תוך 27 שניות, קיבל את הגל הרץ, ניסה לכתוב את מחיצה 1 מזרם שכבר היה במחיצה 3 (`fanout: empty stream`), שתי המגירות נרשמו `disk_failure` והסבב נכשל 0/2. עכשיו hello מצטרף של חבר שכבר נכנס לזרם מקבל "אין סבב", החבר מסומן `lost` (יומן `room_rejoin`), וגל שלא כתב דבר אבל המשכפל שלו חזר וחי — פותח את הגל הבא במקום להכשיל את הסבב. זרם ריק/קצר/ארוך הוא כשל של הזרם: הסוכן אינו אוסף עליו ראיית דיסק, והשרת אינו רושם עליו `disk_failure` (גם מסוכן ישן), ורשומות כאלה שכבר נרשמו אינן צובעות.
- **מחשב בנייה אחרי כשל קליטה/הפצה ישירה לא לקח את המשימה הבאה** (#1575): "קליטה נוספת" מהגואי נשארה "ממתין לסוכן" עד אתחול. מסך הכשל נשאר, אבל משימה חדשה מהשרת מסיימת אותו ונלקחת מיד.
- **משימה שהוזמנה מהגואי של מחשב הבנייה רצה לבד אחרי אתחול** (#1576, הכרעת נדב 17/10): משימת גואי שלא התחילה מבוטלת כשהמכונה מאתחלת ("בוטלה: המכונה אותחלה לפני תחילת המשימה"), והמסך חוזר להתחברות; בהפצה ישירה נסגרים גם הסבב והגל. משימה מהקונסולה ממשיכה לחכות לאתחול כמו קודם. השרת קובע מאיפה הוזמנה המשימה לפי הערוץ (פורט הסוכן מול הקונסולה), לא לפי מה שהבקשה מצהירה.
- **צבעי הדיסק בשיכפול לפי הכרעת נדב 17/10** (#1580, מחליף את כלל #872; האדום הוחלף ב-#1732, למעלה). **אדום** = SMART אומר שהדיסק תקול: אזהרה חזקה ולא חסימה, כמו Clonezilla — "כתוב בכל זאת" רק דרך חלון עם הסיבה, המשפט "הדיסק תקול לפי SMART — הכתיבה עלולה להיכשל או להשחית נתונים" והכפתור האדום (גם מהקונסולה), ובלי תשובה מדלגים. עד היום "תקלת SMART" הייתה כתומה ונכתבה בלי תשובה. **כתום** = נכשל בשיכפול הקודם ו-SMART תקין: "נסה שוב" כותב, ובלי תשובה כותב. עד היום זה היה אדום שאי אפשר לכתוב עליו. **ירוק** = הכשל הקודם היה עצירה באמצע (הסבב נעצר, המכונה כובתה, הזרם לא הגיע): לא צובע בכלל.
- **השידור נכשל אחרי 180 שניות בזמן שמחשב שיכפול חיכה לתשובה על דיסק (SMART)** (ממצא ברזל 17/10). הגל יצא לדרך, המכונה עצרה על חלון ה-SMART, והשעון של השולח רץ מתחת לשאלה — התשובה הגיעה אחרי כמעט שלוש דקות, והשולח יצא עשר שניות אחריה. עכשיו השולח לא מתחיל כל עוד מכונה בגל ממתינה לאדם, והיומן אומר "השידור ממתין לתשובה על דיסק". מכונה שנעלמה באמצע השאלה לא מעכבת את השידור יותר מדקה, ושאלה שאיש לא עונה עליה נסגרת אחרי חצי שעה בברירת המחדל של הצבע (כתום כותב, אדום מדלג); אם המכונה בכל זאת לא ממשיכה, השרת משחרר 35 דקות אחרי תחילת הגל רק אותה מהגל — גם אם היא שואלת שאלה אחרי שאלה — והשאר משודרים.
- **מחשב שיכפול המשיך לכתוב אחרי שהשרת סגר את הסבב** (ממצא ברזל 17/10). הסוכן ראה שהסבב נסגר ועצר רק את הדיווח; הכתיבה המשיכה מול שולח שכבר יצא, המכונה נשארה "כותבת" והדיסק חצי-מוכן. עכשיו סגירת הסבב עוצרת את הכתיבה — לפני הטבלה, בין מחיצות ובאמצע ההמתנה לזרם — וכל מגירה מסומנת "נכשל" עם הסיבה "השרת סגר את הסבב".
- **"כתוב בכל זאת" על דיסק אדום (נכשל בשיכפול הקודם) הונמך בשקט ל"דלג"** (ממצא ברזל 17/10, מחשב שיכפול 2). המפעיל ענה על מגירה 2 "כתוב בכל זאת", היומן רשם את התשובה — וההכרעה על הדיסק יצאה "דלג", אף מגירה לא הצטרפה, והשליחה נכשלה אחרי 180 שניות. הסוכן מבצע עכשיו תשובה מפורשת כמות שהיא; בלי תשובה דיסק אדום עדיין מדלג.
- **מחשב הבנייה נכבה באמצע סבב שהוא פתח** (#1560, ברזל 17/10, פעמיים). המסך הראה 91% וגל משדר, ואז "אין פעילות — המחשב יכבה" — שעון ה-idle ספר רק מקלדת ועכבר. עכשיו סבב שנפתח מהמחשב הזה ועדיין פעיל, או סבב/שיעור פעיל שהמסך מציג, אינו "אין פעילות". בסוף סבב שנפתח מכאן, וגם בסוף שליחה ישירה, המחשב שואל "כבה" / "חזרה לתפריט", כמו בסוף קליטה (עד היום: 20 שניות וכיבוי בלי שאלה).
- **אחרי קליטה מחשב הבנייה נכבה לבד אחרי 20 שניות** (#1560, ברזל 17/10). השאלה "כבה / חזרה לתפריט" הייתה עם תקרה של 20 שניות, ו"20" הוצג כטקסט קבוע. עכשיו הדיאלוג סופר בפועל (20, 19, 18…), ובסופו — כיבוי (הכרעת נדב). וכל ספירה על המסך — גם אזהרת ה-idle והספירה של המשכפל — יורדת בכל שנייה (עד היום: כל 2 שניות).
- **מחשב שיכפול נשאר דלוק ולא הצטרף לסבב הבא** (#1560, ברזל 17/10). אחרי "שחזור מהשרת" שנכשל הוא נשאר חצי שעה על המסך, וסבב שנפתח עבורו התחיל בלעדיו — WoL לא מעיר מכונה דלוקה. עכשיו בסוף כל משימה של משכפל — סבב, שחזור מהשרת או שיכפול מקומי, **גם כשנכשלו** — ספירה של 20 שניות על המסך וכיבוי — גם כשהגיעה משליחה ישירה, וגם כשכל המגירות דולגו — (עם WoL דרוך), או מיד ב"כבה עכשיו"; כשחלק מהמגירות נכשלו המסך אומר כמה נכתבו, ואפשר לעצור את הספירה כדי לקרוא את התוצאות (הכיבוי אז בעוד 5 דקות, עם אותו כפתור); "עצור" ידני בשיכפול מקומי חוזר לבחירה; והמסך הראשי, השיכפול המקומי בלי עבודה רצה ומסך השחזור יוצאים מעצמם כשנפתח סבב עבור המחשב.
- **הפצה ישירה שכל המגירות שלה נכתבו סומנה "נכשלה"** (#1613, רגרסיה של #1547). מאז #1432 השרת מכשיל גל ישיר כשלא נשאר בו מקבל חי — אבל "חי" לא הבחין בין מקבל שנפל לבין מקבל ש**סיים**. בחלון שבין דיווח הסיום של מחשבי השיכפול לבין הדופק שסוגר את הגל, hello של מחשב הבנייה (למשל הדופק של מסך ההמתנה אחרי דיווח סופי שלא נשמע) הפך סבב שנכתב 2/2 לסבב שנכשל, "0 נכתבו", ודיווח ה"הצלחה" של המקור נדחה. עכשיו הגל נכשל רק כשאף מקבל לא חי **ואף אחד לא סיים**. זה גם מה שהפיל את סימולציית הקצה-לקצה בשלב 9ב ואת השער הציבורי.
### תוקן
- **אתחול חוזר מהיר נתקע עד 18 שניות נוספות על חיבורי ה-HTTP של GRUB** (#1423, נמדד על מחשב שיכפול 2, 17/10). ‏GRUB יוצא מאותם פורטי מקור בכל אתחול ואינו עונה ב-RST, ולכן כל socket שנשאר אצל השרת מהאתחול הקודם עלה 40 SYN ב-15.6 שניות. שני מקורות: TIME_WAIT, כי ‎/boot שלח `Connection: close` והשרת סגר ראשון, ו-LAST-ACK על החיבור האחרון, ש-GRUB סוגר עם חלון אפס ולא מאשר. עכשיו ‎/boot לא שולח `close`, ו-GRUB שסוגר חיבור ‎/boot מקבל RST. אתחול חוזר מיד אחרי הקודם ירד מחציון 36 שניות ל-24, עם אפס התנגשויות ב-10 אתחולים.
- **טסטים השאירו תהליכים חיים ב-Testrunner** (#1736). ~100 תהליכים בני עד 23 שעות (`bash -c`, `sleep 300`, stub של fanout) מילאו את הדיסק עד 92%. השורש בכלי הבדיקה: `subprocess.run` מחכה לתהליך הישיר ולא לצאצאיו (לולאת ה-beat של `attended_start` נשארה אחרי `lc_pull_session`; קוד הייצור עוצר אותה ב-`local_clone_offer`). עכשיו `hygiene.run_group` הופך את התהליך לראש session ו-`killpg` בסוף, ו-`tests/orphan_guard.py` הוא שומר אוטומטי: טסט שמשאיר תהליך שמזכיר את ה-tmp_path שלו נכשל בשמו.
- **דיסק עם טבלת מחיצות פגומה נדחה בשחזור** (#1545, ממצא ברזל 17/10). דיסק שסבב קודם נקטע עליו (GPT ראשי עם CRC שגוי, הגיבוי תקין) נכשל ב"sgdisk דחה את תוכנית השחזור — הדיסק לא שונה" — בדיוק הדיסק שהכי צריך שחזור. ‏sgdisk שלא מצליח לטעון את הטבלה הישנה מתעלם מהמחיצות החדשות ויוצא 2, גם עם `--clear`. עכשיו בדיקת התוכנית רצה על קובץ דליל בגודל הדיסק — נבדקת התוכנית החדשה, לא הטבלה הישנה — ותוכנית לא חוקית עדיין נדחית בשמה לפני שהדיסק שונה. ומאותה סיבה `--zap-all` על דיסק כזה מוחק ויוצא 2: הוא רץ פעם שנייה, ורק יציאה 0 של השנייה מתירה להמשיך. תקף לתחנה/מחשב הבנייה, למגירות ולשיכפול המקומי.
- **סבב חדר שנכשל חטף את מסך "שיכפול מהשרת" במחשב הבנייה** (#1568, ברזל 17/10). מסך הבחירה הופיע לשנייה וקפץ למסך ההפצה של הסבב הכושל, ולא היה אפשר לבחור אימג' עד שהסבב נעצר ידנית. סבב `failed` אינו מוצג עוד כסבב חי: מסך הבחירה נשאר, עם שורה אדומה "הסבב הקודם נכשל: <סיבה>"; הסיבה נשארת ביומן ובהיסטוריה, והשרת כבר פותח סבב חדש מעל סבב `failed`.
- **מסך הסבב הציג את כל מחשבי השיכפול** — עכשיו רק אלה שהסבב כותב אליהם (‏`target_slots`), בגואי ובקונסולה.
- **ההתקדמות של המכונה צוירה על כל המגירות שלה** — נבחרה ונכתבה רק מגירה 3, והמסך הראה 16% גם על מגירה 2. כל מגירה מציגה עכשיו את היעד שלה בגל; מגירה שאינה בגל — "לא נבחרה", בלי פס.
- **גל שנכשל נראה כמשדר** — הכותרת אמרה "משדר" והפס "הגל משדר". רק גל רץ אומר זאת; גל שנכשל מוצג באדום, וגל שהסתיים — "הגל הסתיים".
- **הקצב במסך ההפצה היה ממוצע מאז שהגל יצא** (המסך הראה "32.8 MB/שנ׳" בזמן שהמחשב קלט 75MB/s). הקצב הוא עכשיו הבייטים שהמגירה כתבה ב-10 השניות האחרונות לפחות, מחותמות השרת על הדיווחים, וזמן הסיום נגזר ממנו.
- **"הער את מחשבי השיכפול" במסך הבחירה לא עשה כלום, וכשהעיר — העיר את כל החדר** (ברזל 17/10). הכפתור היה אפור מאז 16/10 ולא שלח בקשה; ופתיחת סבב העירה את כל מחשבי השיכפול (`wol_sent grp_CLONERS count=3`), גם כשנבחרו מגירות של מחשב אחד. עכשיו בוחרים במסך מחשב שיכפול שלם — גם כבוי, לפני שדיווח מגירות — או את כל החדר ("בחר / נקה הכל"), ו"העֵר את המחשבים שנבחרו" מעיר רק אותם; אחרי שהמחשב עולה בוחרים את המגירות. גם פתיחת סבב מעירה רק את המחשבים שנבחרו בו. `POST /api/console/room/wake` מקבל `macs` (בלעדיו — כל החדר, כמו בקונסולה).
- **בדשבורד של הקונסולה, סבב שיכפול חי הופיע פעמיים** (17/10, ‏room_855f6a13): פעם כסבב שיכפול ("0% · 1 מחשבים") ופעם כסבב הפצה ("19% · 1/3 מחשבים"). עכשיו שורה אחת, עם אחוז אחד (הבייטים של הגל בזמן שהוא משדר), מספר המחשבים של הסבב והקצב של 10 השניות האחרונות.
- **מסך הכישלון של "שחזור לדיסק הזה" היה טקסט באנגלית על מסך שחור** (#1545). הגואי חוזר עכשיו כמסך הודעה בעברית — "השחזור נכשל — השאירו את המחשב דלוק ופנו ל-IT" — עם הסיבה של היעד עצמו.
- **"שחזור לדיסק הזה" מוצג עכשיו בגואי מתחילתו ועד סופו, ומסתיים בכיבוי** (#1561, ממצא ברזל 17/10). עד כאן הגואי נסגר ברגע שהכתיבה התחילה, וכל השחזור היה שורות באנגלית על מסוף שחור. עכשיו הגואי חוזר מיד אחרי לחיצת "שחזר", כתהליך אחד שמחזיק את המסך עד הסוף, ומציג את מסך ההתקדמות הקיים (`--screen progress`): שם האימג׳, הדיסק לפי המיפוי, "מחיצה N מתוך M", אחוז, קצב וזמן שנותר. כל הנתונים נלקחים מהקבצים שהכתיבה כבר מנהלת, ואין בו ערך משוער לפני שנמדד. בהצלחה מוצג "השחזור הושלם" ו"המחשב יכבה בעוד N שניות", והמחשב **נכבה** אחרי 20 שניות או מיד ב"כבה עכשיו" — לא עוד ריסט (הכרעת נדב, 17/10). כיבוי שלא תפס (Wake-on-LAN לא נדרך, או שפקודת הכיבוי חזרה) נאמר על המסך. במסך ההתקדמות יש עכשיו **"ביטול השחזור"** (הכרעת נדב, 17/10): אחרי אישור בכפתור האדום הכתיבה נעצרת בצורה נקייה, טבלת המחיצות נמחקת — הראשית וגם הגיבוי — כדי שהדיסק ייראה ריק ולא חצי-תקין (עיקרון 4), ואחריו "השחזור בוטל — הדיסק ריק" וספירה של 20 שניות לכיבוי. ביטול אינו נרשם כתקלת דיסק. אם מחיקת הטבלה נכשלה, זה נאמר על המסך והמחשב נשאר דלוק. כישלון מוצג על אותו גואי (ההודעה של #1545). סירוב אחרי לחיצת "שחזר" ולפני הכתיבה (מזהה פגום, סשן שפג, אימג׳ שכבר אינו מותר, מניפסט שלא נקרא, אין דיסק) מוצג בעברית ("השחזור לא התחיל — לא נכתב דבר"), ורק אחריו הריסט. ברגע מסירת התצוגה באפר המסוף מתאפס עוד לפני שהגואי הקודם משחרר אותו, ולכן טקסט ישן לא מבזיק. בלי גואי, המסוף ממשיך להציג את השורות כמו קודם.
- **מסך שחור או טקסט כשהגואי מת** (הכרעת נדב 17/10). גואי שקרס או יצא מופעל מחדש — עד 3 פעמים באתחול — במקום להיעלם עד האתחול הבא. כשגם זה נכשל (או שהספריות שלו לא נטענות), נצבע ישר על המסך מסך סטטי בעיצוב שלנו — סמל ImageSrv ו"ImageSrv — מתאתחל…" — שהגואי עצמו מרנדר בזמן הבנייה, ומונח במרכז בכל רזולוציה; הקונסולה הטקסטואלית מנותקת ממנו כדי שלא תצייר עליו. וכל עוד הגואי (או המסך הסטטי) על המסך, שורות היומן של הסוכן אינן נכתבות עוד לקונסולה שמתחתיו — הן ממשיכות ליומן ולשרת — ולכן גם לא נחשפות כשהגואי נסגר.

## [v0.75.0] - 2026-10-16

### נוסף
- **מחשב השיכפול: "שחזור אימג' מהשרת" — אפשרות שלישית במסך הבחירה** (הכרעת נדב 16/10). מסך השחזור של מחשב הבנייה (תיקיות, אימג'ים, אזהרה, חלון אישור עם כפתור אדום), והיעד — מגירות המחשב עצמו, לפי מספר הדיסק ועם צבע SMART, אף אחת לא מסומנת מעצמה; עובד גם בעכבר וגם במקלדת בלבד (Tab למגירות, ← → ביניהן, רווח מסמן, A — כל התקינות). האישור פותח בשרת סבב חדר של מכונה אחת על המגירות שסומנו (`POST /api/v1/agent/cloner-round`), והמחשב ממשיך מהשרת כמו בכל סבב חדר: שער SMART, מולטיקאסט, התקדמות לכל מגירה, כיבוי בסוף. בלי שם משתמש וסיסמה — והנתיב נכשל סגור: זהות MAC↔חכירה חובה, אסימון מסך חד-פעמי, ניסיון אחד ל-10 שניות, מגירות ואימג'ים מנתוני השרת בלבד, וכל ניסיון ביומן. מחשב עם דיסק אחד מקבל עכשיו את מסך הבחירה (20 שניות, ברירת מחדל "מהשרת"), עם כרטיס השיכפול המקומי כבוי.

### שונה
- **דיסק עם אזהרת SMART: כתיבה וקריאה רק אחרי חלון אזהרה** (הכרעת נדב 16/10). החלון מציג את הדיסק לפי המיפוי, את הצבע (כתום/אדום), את הסיבה (למשל סקטורים ממתינים), את הדגם ואת המספר הסידורי. יש בו שני כפתורים: "דלג" (ברירת המחדל, הפוקוס עליו, Esc) ו"כתוב בכל זאת" באדום, בלי הקלדת מילה. רק הכפתור האדום מבצע. החלון מופיע במחשב השיכפול, כש-Enter או קליק על "כתוב בכל זאת…" בשאלת ה-SMART כבר לא כותב מיד. הוא מופיע גם בשיכפול מקומי: דיסק עם אזהרה הופך ליעד רק דרכו, ומקור עם אזהרה עובר דרכו ב"המשך לאישור". במחשב הבנייה הוא מופיע בשחזור לדיסק של המחשב (אחרי "מחק ושחזר") ובקליטה מדיסק עם אזהרה. לשם כך מחשב הבנייה קורא SMART לדיסקים שלו במסכי הקליטה והשחזור (`dsmart=`), פעם אחת לכל דיסק. "שחזור אימג' מהשרת" כותב דרך שער ה-SMART של הסבב, ולכן עובר דרך אותו חלון.
- **מסך החדר במחשב הבנייה: W ו-N לא שולחים כלום כשאין סבב** (הכרעת נדב 16/10). בשורת המקשים הם מוצגים באפור, והכפתור "העֵר את מחשבי השיכפול" אפור ולא לחיץ. כשיש סבב — כמו קודם.

### תוקן
- **כיווץ על עותק בזיכרון: היעד הקטן סירב לאימג'** (#1466, נמצא ב-Testrunner 16/10). ‏ntfsresize מקטין את מערכת הקבצים בתוך העותק, אבל ההתקן נשאר באורך המחיצה הישן, ו-partclone רושם את גודל ההתקן. לכן partclone -r על מחיצת יעד בגודל החדש נכשל: "Target partition size is smaller than source". מעכשיו partclone קורא חיתוך של העותק באורך החדש בדיוק (dm `linear`). האורך נבדק בטבלה וב-`blockdev --getsize64`, והחיתוך משוחרר לפני העותק. בנוסף, הודעת הכשל במסך היא בעברית, והשורה הגולמית של הכלי הולכת ליומן.
- **העברת אימג' לסניף (push): המשני מחלץ ומאמת תוך כדי הזרם** (#1457). עד עכשיו המשני כתב את כל ה-tar לקובץ זמני, העתיק אותו בחילוץ וקרא כל מחיצה שוב ל-sha256 — כ-3× קלט/פלט אחרי הבייט האחרון, בזמן שהראשי ממתין בתקרה קבועה (20MiB/s, לא נמדד). על דיסק איטי הראשי היה יכול לדווח "נכשל" בזמן שהאימג' נכנס לספריית המשני. עכשיו כל קובץ נכתב ישר לאזור הביניים עם sha256 על אותם בייטים, ואחרי הבייט האחרון נשארת רק ההשוואה והכניסה לספרייה. **המקום הפנוי שנדרש במשני ירד מ-`2×` ל-`1×` גודל ה-tar** (+256MiB). אותם שומרים: sha256 לכל מחיצה לפני הכניסה, קטיעה בשמה עם המספרים, ודחייה בשמה של פריט שאינו קובץ רגיל — **כולל sparse/contiguous**, שנפרשים מעבר למה שנשלח — עם תקרה לסך הבייטים שנכתבים. המתנת הראשי לא שונתה (נשארת למשני בגרסה ישנה). נמדד בתחנת הפיתוח (ווינדוס, 512MiB, 16/10): חילוץ+sha256 ב-260MB/s; **לא נמדד** על דביאן ולא בין האתרים.
- **משיכת אימג' מהשרת המשני נכשלה בכל "נסה שוב" אם הניתוק היה אחרי הקובץ הראשון** (#1456). על קובץ שכבר הורד במלואו המשני עונה 416 וסוגר את החיבור, והראשי המשיך על החיבור הסגור. עכשיו הראשי פותח חיבור חדש וממשיך. הוא מקבל 416 כ"כבר שלם" רק כשהמשני מדווח גודל קובץ שווה לגודל שכבר ירד (`Content-Range: bytes */N`). בכל מקרה אחר זה כשל עם שני המספרים.
- **משיכת אימג' לא בדקה אם יש מקום בשרת הראשי** (#1458). עכשיו הבדיקה רצה לפני הבייט הראשון: היא מסרבת עם "נדרשים N בייטים, פנויים M" ולא נתקעת על דיסק מלא באמצע ההעברה. בחידוש נדרש רק מה שנשאר להוריד. אם הגודל לא דווח או שהמקום הפנוי לא נקרא, זה כשל ולא "נכנס".
- **השרת קפא לכל משך אימות הקליטה** (#1461). הגיבוב רץ על לולאת האירועים שמשותפת לסוכנים ולקונסולה, ולכן אף hello, דיווח או מסך קונסולה לא נענו עד סופו. עכשיו הוא רץ בתהליכון ברקע. טסט מריץ hello על אותה לולאה בזמן אימות שמוחזק, ונופל על הקוד הישן.
- **גם ההעלאה של קליטה חסמה את השרת** (#1488). כל chunk נכתב וגובב על אותה לולאה, ודיסק שרת איטי עיכב את כל השאר. עכשיו הכתיבה והגיבוב רצים בתהליכון, באצוות של 1MiB, וכל אצווה ממתינה לדיסק לפני שנקרא עוד מהזרם. ה-sha256 מזמן הקבלה (#1470) והטיפול בדיסק מלא (#411) לא השתנו.
- **השעון בפינת הגואי של מחשבי השיכפול והבנייה הציג UTC** (#1447) — 3 שעות פיגור, נמדד על ברזל 16/10. השרת שולח עכשיו את אזור הזמן שלו (ברירת מחדל `Asia/Jerusalem`) בתשובת ה-hello וב-`/state`, והגואי מציג לפיו שעה מקומית. בלי אזור זמן מהשרת השעון מוצג עם המילה `UTC` לידו. שרת חדש מותקן עם `Asia/Jerusalem` במקום UTC של דביאן.
- **שעון המכונה עצמו זחל** (#1447) — משכפל 2 רץ 13 דקות קדימה מהשרת. תשובת ה-hello נושאת את שעון השרת, והסוכן מכוון לפיו את שעון המערכת כשהפער גדול משתי שניות, ורושם ביומן בכמה תיקן. לא תלוי בסוללת ה-BIOS, וה-RTC אינו נכתב.
- **אימג' ישן בלי `used_bytes` נכשל בסבב חדר בכל מגירה** (#1494, ממצא ברזל 16/10). אימג' שנקלט לפני #1368 נושא `used_bytes: null` על מחיצות ה-NTFS, וכלל המקום הפנוי (#1354) "לא נבדק" — הסוכן מסרב לו בכל מגירה, בצדק. שני תיקונים:
  - **השלמה מכותרת partclone.** בעליית השרת, ברקע ופעם אחת, כל מחיצה עם `used_bytes: null` נקראת מראש הזרם שלה (‏`zstd -dc`, ‏110 הבייטים של כותרת v2 בלבד), ו-`used_bytes = usedblocks × block_size` נכתב ל-`manifest.json` אטומית עם `"used_bytes_source": "partclone_header"`. כותרת שלא עברה magic/גרסה/endianess/CRC, או ערך גדול מהמחיצה — נשאר `null`, ושורת יומן אומרת למה. הרצה יבשה לאימות: `python -m server.usedbackfill <תיקיית-אימג'>`.
  - **אימג' שהכלל אינו ניתן לבדיקה עליו אינו נפתח לסבב.** חלון "סבב חדר חדש" מציג אותו מושבת עם סיבת הסוכן (במקום "גודל נדרש לא ידוע"), ו-`POST /room` מסרב לו ב-409 — גם כשגודל המגירות אינו ידוע.
- **כל מחרוזת שמגיעה למסך המפעיל היא עברית (#1503).** ברזל 16/10: כרטיס
  "State could not be verified" בגואי של מכונת הבנייה. הביקורת
  (`docs/design/hebrew-audit-1016.md`) מצאה 205 אתרים; תוקנו 203 — כרטיסי
  הגואי וטוסטים (`guistate.sh`, `guibridge.sh`), שדה error של יעד ושל
  דרייברים/אתחול, שגיאות שדה באשף ההתקנה (קוד כשל → עברית, האנגלית ללוג),
  פירוט יומן הקונסולה (תרגום בקריאה, גם שורות ישנות), DCUI גרפי ושגיאות
  HTTP של הקונסולה. פלט גולמי של כלי יוצא מהכותרת אל הלוג. נשארו מחוץ
  לתיקון בכוונה: סירובי Fast Startup/chkdsk (#1502) ומסכי טקסט/GRUB
  שאינם מרנדרים עברית. שומר חדש: `tests/test_hebrew_screen_strings.py`.

- **שידור ישיר ממחשב הבנייה: מחיצה 2 ואילך יכלה להיהרג כ"תקועה" בזמן שהשולח עוד ממתין למגירות** (#1497). מונה הבייטים זז ברגע שחוצצי הצינור התמלאו, לפני ש-`udp-sender` קרא בייט, ו-`wait_progress` החליף את תקרת ההתחלה (900ש') בתקרת השקט (300ש') — בעוד שהשרת מרשה לשולח להמתין עד 780ש'. עכשיו שעון השקט מתחיל רק משורת `Starting transfer:` ביומן של `udp-sender` (המקבלים הצטרפו); עד אז חלה תקרת ההתחלה. תקרת השקט עצמה לא השתנתה: זרם שנעצר באמצע עדיין נגמר בדיווח. לפי קוד, לא נצפה במעבדה.
- **שיכפול מקומי ליעד קטן דרש שהשרת יענה** (#1478). מסך המקור סימן יעד קטן כ"לא נבדק" כשהשרת לא ענה, כי כיווץ במקום דרש רשומה של הפריסה המקורית בשרת (#926). מאז #1466 הכיווץ רץ על עותק בזיכרון והמקור לא נכתב, ולכן אין מה לרשום: המדידה כבר לא שואלת את השרת, ושיכפול מקומי לא תלוי בו כלל. כשאין עותק (אין device-mapper, אין מספיק זיכרון) היעד הקטן עדיין מסורב בשמו לפני שנכתב אליו בייט.
- **מסכי השיכפול המקומי אמרו שהמקור מכווץ ויוחזר, אחרי שהוא כבר לא נכתב** (#1477). מאז #1466 יעד קטן מקבל עותק מכווץ בזיכרון, אבל שלב הכיווץ עוד אמר "מכווץ זמנית את המקור… המחיצות יוחזרו לגודלן", וחלון האישור "יכווצו במקומן… ויוחזרו". עכשיו: "מכין עותק מכווץ בזיכרון… המקור נקרא בלבד ולא נכתב", בחלון האישור "נקרא בלבד — יכווץ עותק בזיכרון", ובמסך הסיום "נקרא בלבד ולא שונה — הכיווץ נעשה על עותק בזיכרון". שורת `lc_run=` נושאת את המסלול (`shrink_path`, שדה אחרון) כדי שהמסך לא ינחש אותו.
### נוסף
- **קצב, זמן משוער וזמן אימות בהעברה בין אתרים** (#1462). בשלב "שולח" — MB/s מהפרש בין שתי דגימות של השרת (`bytes_sent`, `updated_at`) וזמן שנותר; לפני שתי דגימות "מודד קצב…" (לא 0), ובלי עדכון 30 שניות — "אין התקדמות N". בשלב "מאמת" — פס נע וזמן שעבר מ-`seconds_since_update` החדש (שעון השרת). ב-pull התווית היא "הראשי מאמת". `?v=11.43` (אחרי האיחוד ב-integration/v0743-speed; ‏monitor.js ‏3.32).
- **הגבלת קצב להעברות בין אתרים** (#1473, הכרעת נדב 16/10). אופציונלי, **ברירת מחדל ללא הגבלה**. במסך הסניפים, מעל טבלת ההעברות ובדף כל משני: "הגבלת קצב בין אתרים: ללא הגבלה / עד 200 Mb/s (25 MB/s) לכל העברה", ו"שינוי" למנהל (Mb/s, ‏0 = ללא הגבלה, נרשם ביומן). חל על העברה לסניף ועל העברה מסניף לראשי, לכל העברה בנפרד; שינוי תופס גם העברה שכבר רצה (תוך 2 שניות). הראשי אוכף בשני הכיוונים — ב-pull הוא קורא בקצב התקרה, וה-TCP מאט את המשני ששולח, כך שגם משני בגרסה קודמת מוגבל.
- **מחשב הבנייה משתחרר מיד אחרי ההעלאה, והשרת מאמת את האימג' ברקע** (#1470, הכרעת נדב 16/10; עיקרון 6 נשאר). המניפסט מקבל תשובה מיד אחרי הבדיקות הזולות, והקריאה החוזרת של כל קובץ מהדיסק רצה בשרת. בזמן הזה הקליטה במצב חדש, **"מאמת"**, עם אחוז, בספרייה, בלשונית הקליטות ובסקירה. האימג' **אינו** בספרייה עד שהאימות עובר. כישלון נרשם בשם ביומן ובקונסולה, והאימג' נשאר בחוץ. שרת שעלה מחדש באמצע מריץ את האימות שוב מההתחלה, ולעולם אינו מכניס בלי אימות. בנוסף, ה-sha256 שהשרת חישב בזמן הקבלה (עד עכשיו חושב ונזרק) מושווה למניפסט כבדיקה נוספת. על 17/09 האימות היה 17.5 מתוך 45 דקות של קליטה, והמחשב חיכה לכולן. **לא נמדד עדיין:** קליטה כזו על שרת ה-ESXi או על ברזל.
- **ל-VM לעדכון זהות רשת משלו** (#1468, הכרעת נדב 16/10). בהגדרות הרשת › כרטיסי רשת יש "כרטיס לעדכוני VM": ה-VM מחובר אליו ב-macvtap, עם MAC שהשרת ייצר פעם אחת ומציג ליד הבחירה — ל"כתובת שמורה" ב-DHCP של המכללה — וחומת האש של המכללה רואה אותו בכתובת משלו, לא בכתובת של השרת. כרטיס ההפצה מסורב בשמו; כרטיס הניהול מותר. מסך ה-VM מציג את הכתובת שה-VM קיבל, ובלי כתובת תוך 5 דק' ה-VM נכבה עם הסיבה ומה צריך בפלטפורמה (ESXi / Hyper-V / ברזל). השרת עצמו אינו נגיש לאורח ברשת של הכרטיס (macvtap, וכלל לפי MAC ב-IPv4 וב-IPv6); מה שעובר דרך הנתב של הוילן — חומת האש של המכללה.
- **‏`dmsetup` ומודולי `dm-mod`, ‏`dm-snapshot`, ‏`dm-bufio`, ‏`brd` ב-initramfs** (#1466). הם מוצהרים ב-`REQUIRED_MODULES`, ולכן קרנל שחסר בו אחד מהם עוצר את הבנייה (#78). הם נטענים רק כשצריך, ולא באתחול.
- **קוד צימוד במסך השרת של המשני — F4, בלי סיסמה** (הכרעת נדב 16/10, מוקאפ #1525 וריאנט א'). במשני לא מצומד, F4 מציג קוד חד-פעמי גדול, ספירה לאחור של 10 דקות, "זהות השרת" (16 התווים הראשונים של ה-SPKI, שהם גם סיומת המזהה), ה-SPKI המלא, והכתובת שהראשי מקליד. כשהראשי משתמש בקוד המסך עובר ל"✓ השרת מצומד"; קוד שפג — "קוד חדש" ב-Enter; Esc מבטל את הקוד. במשני מצומד F4 הוא "ניתוק מהשרת הראשי", מאחורי כפתור אדום בלי הקלדה. בראשי אין F4. הנוכחות ליד השרת היא ההרשאה; אין לזה כתובת ברשת, וה-API המקומי (loopback + מנהל) לא השתנה.
- **"הכתובת שהראשי רואה"** — פריט חדש ב-F2 של מסך השרת: הכתובת שבה הראשי מגיע למשני (מאחורי NAT — החיצונית), נשמרת ומוצגת במסך הקוד. כשלא הוגדרה — אזהרה צהובה במקום כתובת משוערת.
- **קונסולת הראשי, רישום משני שלב 2: טביעה בקבוצות ושמונה תיבות לקוד** (מוקאפ #1525, ג׳1–ג׳3). ארבע הקבוצות שהמשני מציג כ"זהות השרת" מודגשות; הכפתור "רשום שרת משני" כבוי עד שכל שמונה התיבות מלאות בתו חוקי; קוד שנדחה מסמן את התיבות ומפנה ל-F5 במשני. ‏`?v=11.46`.
- **דף "סניפים" מוצג גם לפני המשני הראשון** (ממצא ביקורת הקונסולה 16/10). עד עכשיו הדף — והכפתור "+ רישום שרת משני" שבו — הופיע רק כשכבר היה משני פעיל, ולכן לא הייתה דרך בממשק לרשום את הראשון. עכשיו ראשי/עצמאי רואה את הדף תמיד: בלי משני — מצב ריק "אין עדיין שרת משני" עם כפתור רישום בולט; העברות וקבוצות מופיעות רק כשיש משני.

### שונה
- **קוד הצימוד הוא 8 תווים (`XXXX-XXXX`) במקום 9 (`XXX-XXX-XXX`)**, גם מה-API המקומי, כדי שיתאים לשמונה התיבות בראשי; אותו אלפבית בלי 0/O/1/I/L, ו-5 ניסיונות לחלון. התקרה של חלון הצימוד עלתה מ-5 ל-10 דקות (מסך השרת פותח 10; ה-API נשאר על 3). הסתרת הקוד ביומן מכירה את שתי הצורות.
- **קצב הגל נזכר לפי מחשב השיכפול, לא לפי הכוננים** (#1471, הכרעת נדב 16/10). עד עכשיו הגל עלה רק מגל קודם שכל הכוננים שלו היו בו — ובחדר מחליפים מגירות בכל גל, ולכן כמעט כל גל יצא ב-600m והגג לא הושג. מעכשיו: לכל מחשב שיכפול בגל — הגל האחרון שלו, והקצב שהגל ההוא מוריש (‏+100m על גל נקי, ×0.75 על שידורים חוזרים, אחרת כמות שהוא); הגל יוצא מ**המינימום** על המכונות, עדיין חסום בגג הכרטיסים. מחשב שיכפול שלא נראה (חדש, או שהוחלף) — כל הגל בפתיחה, והוא נזכר לפעם הבאה. ההגנות לכל כונן לא השתנו (כונן איטי מוכר מוריד, בדיקת הכתיבה). מסך החדר: "קצב פתיחה — מחשב שיכפול בלי גל קודם"; היומן `wave_rate` מוסיף `mac=` של המכונה שקבעה.
- **הקליטה מריצה partclone עם `-a0 -z 524288`, כמו השיכפול המקומי** (#1472, הכרעת נדב 16/10). בלי ה-checksum של partclone עצמו ועם חוצץ של 512KB — על מחשב שיכפול 2 (i5-650, 15/10) זה נמדד 108 → 157MB/s ו-160 → 170MB/s בצד הקריאה. בטוח כי `fanout -S` מגבב את כל הזרם הדחוס והשרת מאמת אותו לפני שהאימג' נכנס לספרייה. ‏`partclone.dd` אינו מקבל את הדגלים. **לא נמדד עדיין:** קליטה עם הדגלים על ברזל, ושחזור (מולטיקאסט ויוניקאסט) של אימג' כזה.
- **שיכפול מקומי ליעד קטן לא כותב יותר לדיסק המקור** (#1466, הכרעת נדב 16/10). עד עכשיו מחיצת ה-NTFS של המקור כווצה במקום (`ntfsresize -s`, ‏`sgdisk` על הטבלה, ‏`ntfsfix`), הועתקה, והוגדלה חזרה. מעכשיו הכיווץ רץ על **עותק copy-on-write בזיכרון**: snapshot של device-mapper מעל המחיצה, והמאגר ב-RAM disk ‏(brd). ‏partclone קורא מהעותק, והמקור נקרא בלבד. בסוף העותק משוחרר, ונבדק שהוא אכן נעלם. לפני כתיבה נמדד התקציב: `ntfsresize -n` על העותק אומר כמה MB יזוזו, ומשווים לזיכרון הפנוי פחות 1GB שנשמר להעתקה. **כשאין מקום או אין device-mapper**, היעד הקטן מסורב לפני שנכתב אליו דבר, והמסך אומר למה ועם המספרים (למשל "להזזת 8000 MB נדרשים 9056 MB זיכרון, ויש 7168 MB"). הכרעת נדב: המקור לא נכתב לעולם, ולכן אין יותר כיווץ במקום בשיכפול המקומי. יעד שנכנס בלי כיווץ מועתק כרגיל. אם שחרור העותק נכשל, המסך אומר זאת באדום: "המקור לא נכתב, אבל העותק בזיכרון לא שוחרר — אתחלו את המחשב".
- **‏`--info` אחד במקום שניים** (#1466). התוכנית שנמדדה במסך המקור משמשת שוב בשיכפול, אם זה אותו דיסק (סידורי) ואותה טבלה. אחרת מודדים מחדש.
- **זמני שלבים בדיווח השיכפול המקומי** (#1466). שורת היומן בשרת מוסיפה: מדידה, כיווץ, כמה MB הועברו, העתקה, אימות וסיום, וגם באיזה מסלול רץ הכיווץ. ערך שלא נמדד לא מודפס, ולא מוצג כ-0.
- **גם הקליטה לא כותבת יותר לדיסק המקור** (#1466, הכרעת נדב 16/10). הכיווץ בקליטה רץ על אותו עותק בזיכרון, ו-partclone קורא ממנו. אין `ntfsresize`, ‏`ntfsfix` או `sgdisk` על המקור, ואין רשומת כיווץ בשרת (#926), כי אין מה להחזיר. **כשאין עותק**, הקליטה נעצרת לפני הזרם, והמסך אומר למה ועם המספרים. לאימג' בגודל מלא קולטים שוב ובוחרים "בלי כיווץ", שאינו כותב דבר. דיסקים שכווצו במקום לפני השינוי עדיין מוצעים להחזרה באתחול.

<!-- v0.74.3 לא תויג; התוכן שלו יצא ב-v0.75.0 -->

### תוקן
- **מסך השיכפול המקומי** (#1437, ‏#1440). שלושה תיקונים, שנמצאו על ברזל ב-15/10:
  - **מחיצה שלא נמדד בה כמה בשימוש** מוצגת כ"לא נמדד", ולא בגודל שלה עם התווית "בשימוש". הסך והזמן שנותר אומרים במפורש שאינם ידועים, ובאיזו מחיצה.
  - **הזמן שנותר** מחושב מהדקה האחרונה, לא מהממוצע מההתחלה (444 → 33 דקות על אותו מצב). בדקה הראשונה כתוב "מחשב…".
  - **אחוזים מתחת ל-10%** מוצגים עם ספרה אחרי הנקודה. **בלי שרת** מוצגים ה-MAC ו"שרת: לא מחובר (שיכפול מקומי)".
- **מחשבים ישנים, לפני 2011, רצו בלי דרייבר תדר** (#1441). המודול `acpi-cpufreq` נארז, והסוכן מעלה את המעבד למצב ביצועים ורושם ביומן את המצב שנקרא בחזרה. אם הקובץ חסר, האתחול לא נעצר (עיקרון 1).

### נוסף
- **‏SHA-256 בתוך `fanout`** (`-S`, ‏`--sha256`), למסלולים שבהם ה-sha256 הוא חלק מהמניפסט. על i5-650 הוא נותן 149MB/s, מול 108 של busybox. אומת מול hashlib ומול sha256sum על 1GB אקראי.

### שונה
- **סבב חדר השיכפולים והקליטה מגבבים ומונים בתוך `fanout`** (#1438). ‏`pv | tee | sha256sum` הוחלף ב-`fanout -S <sha> -P <מונה>`: ה-`tee` של busybox מעתיק 1KiB לקריאה (בשיכפול המקומי ההחלפה נתנה 195→246MB/s על מחשב שיכפול 2). אותם בייטים מגובבים (הזרם הדחוס), וה-sha256 במניפסט זהה. ‏`-S` נכתב רק בסוף זרם שנקרא כולו, ולכן קליטה בלי ערך sha נכשלת בשמה ואינה שולחת `"sha256":""`. דורש את `fanout -S` (ענף נפרד).
- **הקצב לפי כרטיס ההפצה** (הכרעת נדב 15/10: "הכי מהר שאפשר, והשרת מגביל לפי כרטיס הרשת שלו"). עד עכשיו הגל הראשון יצא ב-600m והגג היה 900m — גם כשכרטיס ההפצה 10G. מעכשיו השרת קורא את מהירות הקישור (`/sys/class/net/<if>/speed`): הגג 90% ממנה והפתיחה 60%. על 1GbE זה בדיוק 900m/600m — שום דבר לא זז; על 2.5G ‏2250m/1500m; על 10G ‏9000m/6000m. מהירות שלא נקראה (‏-1, קישור למטה, קובץ חסר, כרטיס וירטואלי) — 600m/900m של היום, והסיבה נאמרת. הרצפה נשארת 150m. שורת החדר: "כרטיס ההפצה: 10Gb/s · תקרת שידור: 1.1GB/s"; היומן `wave_rate` מוסיף את הכרטיס והגג.
- **גם מחשבי השיכפול מגבילים את הגל** (הכרעת נדב 15/10). הגג = הנמוך מבין כרטיס השרת לבין הכרטיס האיטי מבין מחשבי השיכפול בגל. המהירות של כל מחשב: ידנית (שדה חדש במגירת המכונה, "מהירות כרטיס רשת": אוטומטי / 1Gb/s / 2.5Gb/s / 10Gb/s, מנהל בלבד, נרשם ביומן), ואחרת מה שהמחשב מדווח בבדיקת המכונה. מחשב שמהירותו לא ידועה **מונח 1Gb/s** — וזה נאמר כהנחה: "כרטיס רשת: לא ידוע — הונח 1Gb/s", ובשורת החדר "תקרה לפי מחשב 2: 1Gb/s (הנחה — המהירות לא ידועה)". 1GbE בכל מקום = בדיוק המספרים של היום. ⚠️ `IMAGECTL_MAX_BITRATE` מעל 900m כבר אינו מגביה את הגג כשיש בגל מחשב ב-1G.

## [v0.74.2] - 2026-10-15

### תוקן
- **שיכפול מקומי איטי** (#1438). מדידה על ברזל, מחשב שיכפול 2 (‏i5-650): השיכפול רץ ב-33MB/s. dd על אותה מכונה כותב 265MB/s, אבל מעתיק את כל הדיסק. אצלנו הצוואר היה המעבד: sha256 של busybox חושב פעמיים, partclone חישב checksum משלו, וכל בייט עבר שבעה תהליכים בצינורות של 64KB. התיקון:
  - **הגיבוב (xxh64), ספירת ההתקדמות וצינורות של 1MB עברו לתוך `fanout`** (תוכנית ה-C שלנו). בצד המקור כבר אין pv, ‏tee ו-md5sum.
  - **בכל יעד** `fanout -H` מגבב ומעביר ל-partclone (‏`tee` של busybox העתיק 1KB בכל קריאה). נשארת אותה השוואה בין מה שנקרא למה שכל יעד קיבל.
  - **partclone רץ בלי checksum פנימי** (`-a0`) ועם חוצץ קריאה של 512KB.
  - **התוצאה בחלון יציב, לפי מוני הדיסק:** ‏33 → 138 (md5) → 195 (fanout) → **‏246MB/s** (ממסר fanout במקום tee). partclone לבדו נותן 263, ו-dd ‏265. בדיסק של 500GB עם 203GB בשימוש זה כ-14 דקות, מול כ-40 של dd. בדיסק מלא כמעט: כ-34 דקות, מול כ-31 של dd.
- הגיבוב אומת מול ה-checksum של zstd, שהוא XXH64 הרשמי.

## [v0.74.1] - 2026-10-15

### תוקן
- **ה-CI הציבורי אדום מאז v0.73.2:** טסט האינטגרציה של עדכון ה-VM הוא opt-in (qemu, ‏root), ודילוג עליו תחת `REQUIRE_NATIVE=1` נחשב כישלון. עכשיו יש לו marker משלו (`vm_it`), וה-CI מסיר אותו במפורש, כמו את `uinput`. בנוסף תוקנה אזהרת ציטוט (SC2046) בבניית ה-ISO.

## [v0.74.0] - 2026-10-15

### תוקן
- **אתחול GRUB נתקע כל עוד עדכון אימג' ב-VM טעון** (#1422, ‏#1405): חומת האש של ה-VM החריגה "כל מי שאינו משתמש ה-VM" — וחבילה של חיבור שהשרת כבר סגר (כל הורדת kernel/initrd) אינה שייכת לאף משתמש, ולכן נזרקה. עכשיו רק מה ששייך **בוודאות** למשתמש ה-VM נבדק; כל השאר עובר.
- **מכונה שנכשלה לא מעכבת את שאר החדר** (#1430): המחיצה הבאה ממתינה רק למכונות שעוד חיות. גם הסוכן כבר לא מוותר אחרי כ-6 דקות על מחיצה שנייה שמתעכבת: מונה הזרם מתאפס בין מחיצות. **מגבלה ידועה:** מכונה שמתה בשקט נספרת עד שהיא מוכרזת אבודה, כ-3 דקות.
- **שעון החדר ומתזמן הריסטרט רצו פעמיים** (#1431). הקונסולה מוגשת על שתי כתובות, וכל אחת הפעילה אותם. עכשיו הם רצים פעם אחת לכל שרת.
- **שחזור שנכשל מוחק את ה-GPT רק ביעד שבאמת נכתב** (#1409): ראיית כתיבה לכל יעד, ומגירה שלא נכתבה לא נמחקת.
- **מניפסט נבדק לפני שחזור** (#1407), וקריאת קבצי מחיצה מאימג' מוגנת מנתיבים חורגים (#1408).
- **WoL נדרך לפני כל כיבוי של הסוכן** (#1378), ו-`wol_armed` מדווח לשרת.
- **GRUB מנסה שוב טעינת kernel/initrd** ותיקון גבולות פקודות הניסיון החוזר; רשומת שחזור ב-GRUB של המתקין.
- **udp-sender לא משאיר ילדים יתומים**; דוחות למשימה סגורה לא נשלחים שוב; בקשת כיבוי/אתחול נענית גם בהמתנה לאדם.
- **שעון השרת**: סנכרון זמן מופעל ומנוטר (#1389).
- **תעודת TLS שהמפעיל העלה נשמרת** בעדכון, ו-SAN ישנים מתחדשים.
- **הגדרות הקונסולה נשמרות אטומית** — הגדרה לא תקינה נדחית בשמה ולא נשמרת חלקית.
- **קליטה: `used_bytes` של מחיצות NTFS נמדד** (#1368): המדידה עיגנה ב-`mount -t ntfs`, ובקרנל של הסוכן אין סוג כזה — כל מחיצת NTFS יצאה `null`. עכשיו דרך `ntfs-3g` לקריאה בלבד, ובניית ה-initramfs עוצרת אם FUSE אינו בקרנל.
- **קליטה: רק מחיצת המערכת מסומנת `windows`** (#1369): מחיצת OEM/נתונים עם אותו GUID סומנה גם היא, וכתיבת שם המחשב פנתה אליה ונכשלה. התפקיד נקבע לפי `Windows\System32` במחיצה; אימג'ים ישנים עם שתי מחיצות `windows` מקבלים את השם במחיצה הנכונה. בדיסק C:+D: ‏D: היא עכשיו `data`, ולכן C: היא שמורחבת בשחזור (עד כאן D: נמתחה ו-C: נשארה מכווצת).
- **משימת קליטה שהסתיימה מציגה סך בייטים** (#1370): `bytes_total` מתמלא מהמניפסט כשהקליטה נסגרת.
- **מסך ה-VM בקונסולה: שחור בחיבור הראשון, ובלי מקלדת ועכבר** (#1392): noVNC 1.6 עונה ל-QEMU בהודעת לוח מורחבת שאורכה שלילי, והגשר קרא אותה כ-4GB — ומאז בלע כל בקשת עדכון, עכבר ומקש בלי לסגור את החיבור. מקש של noVNC מול QEMU (הודעה 255) גם הוא לא היה מוכר לגשר. עכשיו ההודעה המורחבת נזרקת, המקש עובר (רק לשולט), והודעה ענקית נסגרת בשם במקום להמתין.
### נוסף
- **ריסטרט אוטומטי לשרת בשעה שנקבעת בהגדרות** (#1406): בזמן סבב, קליטה, עדכון או שיכפול מקומי הוא ממתין, ואם השרת לא התפנה — מדלג למועד הבא ונרשם ביומן.
- **חלון "התחל סבב" לפי המוקאפ המאושר** (#1275): מגירות בשורות, "בחר הכול" בוחר רק ירוקות, ופתיחת סבב כבויה עד שנבחרה מגירה; השרת דורש בחירה מפורשת של מגירות (#1410).
- **מכונות בנייה ושיכפול ככרטיסים**, נפחי דיסק בגודל השיווקי, ומצב קישור של כרטיס הרשת.
- **כיבוי מעל שיכפול מקומי** (#1367): במחשב הבנייה ובשיכפול — אזהרה ואישור לפני כיבוי.
- **מינימום מקום פנוי אחרי שחזור** (#1354, הכרעת נדב 13/10): יעד שאחרי השחזור יישארו בו פחות מ-20GB פנויים ב-C: (או במחיצת הלינוקס הראשית) **לא נכנס** — בסבב חדר, בשחזור במחשב הבנייה ובשיכפול מקומי, לפני שנגעו בדיסק: "לא נכנס — יישארו רק X GB פנויים ב-C:, המינימום 20GB". המינימום הוא **הגדרה** בהגדרות ← כללי ("מינימום מקום פנוי אחרי שחזור (GB)", ‏0–500, ‏0 = כבוי), ומשתנה בלי עדכון גרסה. "נכנס לדיסק מ-X GB" כולל אותו, וחדר השיכפולים מסרב לאימג' כזה לפני שנפתח גל. אימג' שלא נמדד כמה תפוס ב-C: — "לא נבדק", ולא נכתב.
- **בדיקת כתיבה לפני הגל** (#1366): לכל דיסק שנבחר לסבב — 4MiB בהתחלה, באמצע ובסוף, כתיבה ישירה עם fsync, קריאה חוזרת והשוואה. דיסק שלא מקבל כתיבה נכשל בשמו **לפני** הזרם ("הדיסק לא מקבל כתיבה — …"), והשאר ממשיכים; בדיקה שלא יכלה לרוץ = "לא נבדק" וממשיכים. מגירה שלא נבחרה לא נכתבת (#1275).
- **מהירות הכתיבה לפני הגל** (#1366): MB/s מכל דיסק; מתחת ל-50 MB/s, או מתחת לחצי מהחציון של שאר המגירות במכונה — אדום, "איטי — N MB/s", ולא נכתב.
- **סף CRC מוחלט** (#1366): הגדרה בקונסולה, `crc_warn_threshold` — **כבויה כברירת מחדל** (0; המונים לא עלו בגל של 13/10, כלומר היסטוריים). כשמדליקים, מגירה עם יותר מהסף — כתומה: "כבל או מגירה חשודים — N שגיאות", במסך ההמתנה, בגואי, בקונסולה ובשאלת "התחל בכל זאת".

### שונה
- **SMART שעוצר BIOS על F1 — כתום** (#1366, נדב 13/10): גם 197/198 מעל 0 (לא רק שורת בריאות FAILED) הם `fail`, והקונסולה מציגה אותו כתום ולא אדום: "ה-BIOS יעצור ב-F1 — SMART: …". בלי תשובה — נכתב.

### אבטחה
- **initramfs עם שכבת מעבדה נכנס ל-ISO רק בדגל מפורש** (#1412) — בלי הדגל הבנייה עוצרת.
- **צפייה ב-VM נסגרת כשהסשן מבוטל**, ואינה מתחברת מחדש אחרי אובדן הרשאה.

## [v0.73.2] - 2026-10-13

### תוקן
- **הציבורי אדום ב-v0.73.1** (#1359): אזהרת shellcheck בסקריפט העדכון, ומגבלת זמן של 35 דקות שהסוויטה כבר לא נכנסת בה (60).

## [v0.73.1] - 2026-10-13

### תוקן
- **מסך השרת: Backspace מוחק בכל השדות** (#1258): בסיסמת F2/F12, בטופס הרשת ובכתובת לפני ההתקנה — tty1 שולח את המקש כתו ולא כקוד, והקוד ציפה רק לאחד מהם.
- **הפעימה של מחשב עם אדם לידו** (#1333): ערך לא שלם בהגדרת הפעימה הפך אותה לסערת hello, וערך כזה בפעימת שאלת ה-SMART הרג אותה בשקט; עכשיו ערך לא תקין נרשם ונלקחת ברירת המחדל.
- **הציבורי אדום ב-v0.73.0** (#1356): אזהרת shellcheck בבדיקת רשות האישורים, וכלי השיכפול המקומי חסרו במכונת ה-CI.

## [v0.73.0] - 2026-10-13

**עדכון אימג' בתוך VM על השרת** (#1334): פותחים גרסה של אימג' כמכונה וירטואלית ישר מהקונסולה, מעדכנים (Windows Update, תוכנות), ושומרים כגרסה חדשה בספרייה — בלי מחשב בנייה. **שיכפול מקומי** במחשב השיכפול (#1322): דיסק לדיסקים, בלי שרת. **מסך עדכון** שמראה את שלבי העדכון עד שהשרת חוזר (#1301), **שירותים לכל כרטיס רשת** שהשרת אוכף (#705), ובדיקת **מהירות קישור** ו**מחשב חסר** לפני גל (#432, #65). מחשבי השיכפול והבנייה עובדים **בגואי בלבד** (#1289).

### נוסף
- **עדכון אימג' ב-VM** (#1334, מוקאפ מאושר 13/10): "פתח ב-VM" על גרסה בלשונית הגרסאות → השרת בונה דיסק מהאימג' (אותן פונקציות שחזור של הסוכן), מדליק VM (QEMU, UEFI, Secure Boot לפי האימג') ומציג אותו בדפדפן. "שמור כגרסה חדשה" מכווץ, קולט ומאמת sha256 כמו קליטה רגילה; הגרסה הקודמת נשארת, ואפשר לקבוע איזו גרסה היא ברירת המחדל. צופה שני רואה בלבד; בקשת שליטה באישור מי ששולט. מנהל בלבד. ה-VM מבודד ברשת: יוצא רק לאינטרנט דרך כרטיס הניהול, לא לשרת עצמו ולא לרשתות הפנימיות. העדכון מהכפתור מתקין את החבילות הדרושות; אם ההתקנה נכשלת, השרת מתעדכן ומציג "עדכון ב-VM לא זמין" עם הסיבה.
- **שיכפול מקומי במחשב השיכפול** (#1322, מוקאפ מאושר): בעלייה, 20 שניות לבחירה "מהשרת" / "שיכפול מקומי" (בלי מגע — מהשרת, כמו היום). דיסק מקור אחד לכמה יעדים במקביל, רק בלוקים בשימוש, ואימות sha256 לכל יעד. לפני ההעתקה כל יעד מקבל "נכנס / נכנס עם כיווץ / לא נכנס"; יעד גדול — המחיצה האחרונה גדלה; יעד קטן — המקור מכווץ זמנית ומוחזר לגודלו.
- **מסך העדכון** (#1301, מוקאפ מאושר): אחרי "החל" — הורדה, אימות חתימה, התקנה, הפעלה מחדש, ו"עודכן ✓" רק כשהשרת חזר ואומת. כשל בשם (חתימה נדחתה, הורדה נכשלה, הוחזר לגרסה הקודמת). החיבור לקונסולה שורד את ההפעלה מחדש.
- **שירותים לכל כרטיס רשת, והשרת אוכף אותם** (#705, מוקאפ מאושר 13/10): ברשת ← חיבורים פיזיים עמודת "שירותים" — קונסולה, מוניטור, שידור, אתחול מהרשת ובין-שרתים. כבוי = השרת באמת לא מאזין ולא משדר על הכרטיס. ברירות המחדל הן ההתנהגות של היום. הקונסולה נעולה בכרטיס האחרון; כיבוי שלה בכרטיס שדרכו אתה מחובר — 60 שניות לאישור מהכתובת החדשה, אחרת חוזר לבד.
- **מהירות קישור ו-CRC לכל מגירה** (#432): מחשב השיכפול מדווח את מהירות ה-SATA בפועל ואת התקרה של הפורט; מגירה איטית או עם עליית CRC מסומנת בכתום בקונסולה, בגואי ובמסך ההמתנה, ו"התחל" שואל לפני גל עם אזהרה (אזהרה, לא חסימה).
- **מחשב חסר בגל** (#65): הגל הפתוח מראה מי לא הצטרף ולמה (כבוי / לא הצטרף / חסרות מגירות), עם "כבה אותו" למחשב בודד ו"התחל בכל זאת".
- **בדיקת רשות האישורים של Secure Boot לפני שחזור** (#672): אם ה-db של המכונה קריא ואין בו את הרשות שחתמה על האימג' — השחזור נעצר לפני שנוגעים בדיסק, עם הודעה בשם. db שלא נקרא = "לא נבדק" ומדווח, לא "תקין".

### שונה
- **גואי בלבד במחשבי השיכפול והבנייה** (#1289): מסכי הטקסט הוסרו; אם הגואי לא עולה — הודעה, אירוע `gui_failed` בשרת ועלייה מהדיסק.
- **הגרסה המוצגת היא התג החתום** (#1297): השרת מציג את התג החתום הגבוה ביותר על הקוד שרץ; בלי תג חתום — מה ש-git מוצא, עם "לא מאומת" לידו.

### תוקן
- **הציבורי היה אדום מאז v0.72.0** (#1341): תיקיית הלוגו סווגה פרטית ולא פורסמה.
- **השרת לא קורס בקונסולת ווינדוס cp1252** (#1278).
- **טסט פעימת ה-SMART דטרמיניסטי** (#994).

## [v0.72.0] - 2026-10-13

**הגרסה הראשונה שחתומה דיגיטלית** (#1277): מכאן השרת מתעדכן רק לגרסה חתומה. הקונסולה בנויה מחדש לפי המוקאפ המאושר (#1300): סקירה כללית, אימג'ים, מגירות, בריאות, הגדרות, משתמשים, רשת, אחסון, מוניטור, דרייברים, עץ צד ופס אייקונים. השם והלוגו החדשים — **ImageSrv** (#1302) — בקונסולה, בגואי, במתקין ובמסך השרת; לוגו מוסד הוסר. מסך השרת בעברית גרפית (#1203), מסך המתנה חדש במחשבי השיכפול (#1304), שרת משני מה-ISO מאזין ב-8443 (#1313), ובדיקת חיבור לראשי במתקין שחייבת לצאת ירוקה (#1310).

### אבטחה
- **אין עוד מעטפת ניפוי בסוכן** (#1303). `imagectl.debug=1` בשורת ה-GRUB פתח מעטפת root על tty2 ועל הטורית לכל מי שעמד ליד מחשב. הדגל נמחק, והסוכן מתייחס אליו כפרמטר לא מוכר. השרת ממשיך להסיר אותו מ-`--extra-cmdline`, בשביל initramfs ישן.
- **ארגז הכלים נחסם גם במחשב עצמו** (#1303): רשומת `tool-run` שמגיעה לגשר במהדורה בלי ארגז הכלים נדחית, ולא רק הכפתור מוסתר.
- **‏PXE proxy לא נדלק מרשומה ישנה** (#1303): בלי כיתות, החלת DHCP אינה מפעילה את `imagectl-proxy` גם כשב-DB שמורה רשומת proxy מלפני הגידור, ו-`GET /net/proxy-support` עונה 404.

### שונה
- **הוסרה האפשרות להחליף לוגו** (#1302, נדב 12/10): `server/branding.py`, ‏`GET/POST/DELETE /api/console/branding/logo`, ‏`GET /api/v1/agent/branding/logo` וכרטיס "מיתוג" בהגדרות — הסרה מהקוד, לא הסתרה. לוגו שהועלה בעבר נשאר בתיקיית הנתונים אך אינו נקרא ואינו נכנס לגיבוי.
- **הוסרו מהמוצר** (#1303): `server/agentctl/` (תשתית צי הסוכנים, שייכת ל-otogit), החסימה לפי כתובת מקור של הקונסולה (#151, הדגל `--console-allow-from`; ההפרדה היא בחומת האש), ושני נתיבים בלי קורא: `GET /api/console/net/dnsmasq` ו-`GET /api/console/storage-nodes/{id}/transfers` (הקונסולה משתמשת ב-`/storage-transfers`).

### נוסף
- **לוגו ImageSrv בקונסולה** (#1302 שלב ב'): הסמל החדש בסרגל העליון, הלוגו המלא במסך הכניסה (בהיר/כהה לפי ערכת הנושא), favicon בקונסולה, במוניטור ובאשף ההתקנה, והשם ImageSrv בכותרות הדפדפן, בתפריט האתחול (`menuentry "ImageSrv"`, ה-id נשאר `imagectl`), בכותרת מסכי הסוכן ובאפליקציית האימות (issuer).
- **מסך השרת בעברית, גרפי** (#1203): המסך שרואים כשמחברים מסך לשרת מצויר עכשיו כמו שאר המסכים — מצב כללי (ירוק / דורש טיפול עם מה קרה, מה ההשלכה ומה לעשות / ממתין לחיבור מהראשי), ארבעה אריחים, שורת מצב ומקשים; F2 (הגדרות), F9 (איפוס סיסמה) ו-F12 (אתחול/כיבוי) בחלונות בעברית. שדות הסיסמה באנגלית בלבד (המקלדת ננעלת על אנגלית, Caps Lock מוצג). ב-F12 המיקוד מתחיל על "ביטול" — Enter אקראי לא מאתחל, Tab ואז Enter מבצע (גם במסך הטקסט). מסך הטקסט באנגלית נשאר רק לשרת בלי מסך גרפי (בלי DRM/fbdev), והוא אומר למה.

### תוקן
- **מתקין, שרת משני — "בדוק חיבור" יכול להיות ירוק, ו"הבא" מחכה לו** (#1310, הכרעת נדב 12/10): השדה "כתובת השרת הראשי" מקבל IP או שם בלבד (גם `https://HOST:8443` עובד), ומתחתיו "כתובת ה-IP של השרת הראשי, כפי שהיא נראית מאתר זה". ירוק מציג את שם הראשי, הגרסה וטביעת האצבע של המפתח שלו; אדום אומר מה נכשל (timeout, נדחה, אין נתיב, TLS, "זה אינו שרת ImageSrv ראשי"). "הבא" מושבת עד ירוק, שינוי בכתובת מחזיר ל"לא נבדק", והמנוע מסרב להתקין משני בלי בדיקה ירוקה. עד היום הבדיקה שאלה נתיב שלא היה קיים, ונכשלה תמיד.
- **הראשי עונה "אתה שם?" על 8443:** מאזין נפרד על כרטיס השרתים של הראשי, נתיב אחד (`GET /api/interserver/v1/alive`) שמחזיר רק שם, גרסה וטביעת אצבע — בלי כניסה, בלי פעולות ובלי הקונסולה. חומת האש של הראשי פותחת 8443 על כרטיס השרתים; בין האתרים זה החריג היחיד לכלל "הראשי תמיד יוזם" (חומות האש של המעבדה עודכנו, `tools/lab/fw-ta`, `tools/lab/fw-haifa`).

## [v0.71.0] - 2026-10-11

### שונה
- **קצב השידור נקבע לבד:** פתיחה ב-600m (גם בשרת שהותקן מה-ISO, שעד היום שידר בלי הגבלה), עלייה של 100m רק אחרי גל נקי לגמרי (אפס שידורים חוזרים, כל כונן עמד בקצב, והזרם עצמו הגיע ל-80% מהיעד לפחות דקה), ירידה ברבע על שידורים חוזרים או לפי כונן איטי מוכר; תקרה 900m, רצפה 150m. אותו חדר בסבב חדש פותח מהקצב שעבד. שורת החדר אומרת למה ("עלה — הגל הקודם נקי"). הפצה ישירה ממחשב בנייה פותחת ב-600m ויורדת לפי כונן איטי.

### תוקן
- **עדכון שחזר לגרסה הקודמת מחזיר גם את קובצי האתחול** (#1287).
- **משני שנתקע לא תוקע את הראשי** (#1286): תקרת זמן לכל בקשה, ולזרם — לכל מנה (זרם איטי שמתקדם לא נחתך).

## [v0.70.0] - 2026-10-11

### נוסף
- **התקדמות סבב על פני גלים** (#989): "גל N · נכתבו X מתוך Y · נשארו Z · משוער: עוד K גלים" בקונסולה ובגואי; בסוף גל כשנשאר מה לכתוב — "החליפו דיסקים והעירו את מחשבי השיכפול" עם כפתור השכמה. מחשב שחזר עם דיסקים חדשים מצטרף לאותו סבב.

### אבטחה
- **SSH ופורט 22 יצאו מהמוצר** (#1266): בלי מתג SSH, בלי dropbear ב-initramfs וב-ISO, בלי כלל 22 בחומת האש, בלי טביעת מפתח במגירת מחשב. הקוד נמחק, וטסט שומר נכשל אם משהו מזה חוזר. כלי הטכנאי של המעבדה עבר ל-overlay מחוץ לריפו.

## [v0.69.0] - 2026-10-11

### נוסף
- **שרת משני מהראשי, כל הדפים והלשוניות** (#1179): בחירת שרת בעץ — אותם דפים, לשוניות וצמתים כמו בראשי (אותו קוד, הנתונים דרך הממסר החתום). שינוי משתמשים, הגדרות ורשת במשני מהראשי, עם יומן בשני השרתים; כשל = "לא נשלחה" או "לא ידוע אם בוצע". מחשבי המשני במוניטור של הראשי (#1008).
- **חיפוש גלובלי** (#554): תוצאות מקובצות (אימג'ים, מחשבים, משתמשים, שרתים, דפים), מקלדת, ו"סנן בעמוד הנוכחי".
- **זרימת הפצה מלאה בקונסולה:** בחירת אימג' לפי תיקיות, יעד נגזר מהסימון, שורה חיה של הגל, תוצאת דרייברים לכל דיסק, ו**תשובה לשאלת SMART מהקונסולה** (#989) — הראשון שעונה קובע.
- **שמות לחריצים ולכוננים** (#704): בהגדרות מחשב השיכפול — SATA לפי חריץ, NVMe/USB לפי כונן; השם מוצג בקונסולה, בגואי וביומן.
- **קצב שידור שלומד מהכוננים** (#447): לעולם לא מעל התקרה, לא מתחת לרבע ממנה, ורק אחרי שני גלים שבהם כונן האט.
- **מחשב מהקונסולה:** אתחול מרחוק ועריכת MAC (#977); שלבי הקליטה, נפח אחרון ומצב NTFS (#980).
- **הודעה בעברית כשאין גישה ל-github.com** (#1281).

### שונה
- **כיתות ו-PXE proxy מסורבים בשרת** כל עוד הכיתות כבויות (v1), גם בנתיבי הסוכן.
- **מסך השרת:** בלי הקלדת מילה (F9/F12 — חלון אישור), ובלי "הפעלה מחדש של אשף ההתקנה".
- **ב-v1 נתמכת רק התקנה מה-ISO** (#332).

### תוקן
- **מאזין בין-שרתי בלינוקס** לא נסגר בכיבוי הפורט; קבצי mktemp לא נמחקו (#1285); TFTP נצמד ל-loopback כשאין כרטיס (#1078).


## [v0.68.0] - 2026-10-11

### נוסף
- **תעודת TLS ושם המארח בהגדרות** (#153): העלאת תעודה ומפתח עם בדיקה לפני שמירה (PEM, התאמת מפתח, תוקף, והשרת באמת עולה איתם); הזוג הקודם נשמר. שינוי hostname לפי RFC 1123, ואימות שהמכונה החזירה את השם החדש.
- **"השלם הגדרה" לכרטיס השני ברשת ההפצה** (#1274) — כשההחלפה הצליחה אבל ההשלמה נכשלה.

### שונה
- **עץ הניווט כמו במוקאפ:** "תרשים" הוא צומת משלו תחת "רשת"; תפקיד עם קבוצה אחת מציג את המחשבים ישירות (בלי "מחשב בניית אימג'ים" באמצע); קליק אחד פותח וסוגר — בלי דאבל-קליק.

### תוקן
- **כפתור העדכון: לחיצה כפולה על "החל"** (#1273) כבר לא דורסת "רץ" ב"נכשל"; השרת מסרב לעדכון שני בזמן שהראשון רץ.

### אבטחה
- **שני נתיבי בדיקת סיסמה עוקפים את הגבלת הניסיונות** (#1282): פתיחת סבב מהתחנה ו-/agent/pulls עוברים עכשיו דרך אותו מסלול כמו הכניסה; כשמתג הכיתות כבוי — סירוב לפני בדיקת הסיסמה.
- **#742:** route עם כמה מתודות נכנס לרשימת ההיתר רק אם כולן ברשימה; טריאז' code-scanning (#291).

### אבטחה
- **‏SSH יצא מהמוצר** (#1266, הכרעת נדב 10/10: "כל מה שקשור לפורט 22 אמור להיות מחוץ לקוד"). אין מתג SSH בקונסולה, אין שורת 22 בדף הפורטים, אין טביעת מפתח בכרטיס המכונה, ואין `/api/console/ssh`. חומת האש של השרת אינה פותחת 22 בשום מצב (`--ssh-if` נדחה), וה-initramfs וה-ISO אינם אורזים dropbear או מפתח טכנאי. בעלייה השרת מוחק את הגדרות המתגים הישנות ואת טבלת מפתחות ה-host. `imagectl.debug` אינו מוגש מ-PXE לעולם.

### נוסף
- **overlay של מעבדה/אתר ב-initramfs** (#1266): `IMAGECTL_EXTRA_OVERLAY=<dir>` מעתיק עץ קבצים מעל האימג' לפני האריזה, ו-`<dir>/.binaries` אורז בינאריים מהבונה. hooks ב-`/etc/imagectl/hooks.d/*.sh` רצים אחרי DHCP, בסוכן ובמתקין החי. המוצר אינו יודע מה הם עושים. גישת הטכנאי של המעבדה עברה לשם, מחוץ לריפו.

## [v0.67.1] - 2026-10-11

### תוקן
- **בטיחות — "פתח סבב" בלי דיסק מסומן נחסם גם בגואי של מחשב הבנייה** (#1275, הכרעת נדב 11/10). התיקון נכתב לפני v0.66.0 אבל הקומיט לא נכנס למיזוג; בלעדיו סבב מהספרייה בלי סימון כתב לכל המגירות. עכשיו גם הגשר מסרב לשלוח רשומה בלי בחירה.

## [v0.67.0] - 2026-10-11

### שונה
- **הקונסולה מיושרת למוקאפ המאושר, עמוד אחר עמוד:** מסך כניסה (שדות בקופסה, כללי סיסמה בשתי עמודות), כותרת עליונה ועץ ניווט, כותרות עמוד ולשוניות, סקירה (אריח "דיסק אדום"; "לא נקרא" אינו 0), אימג'ים (סדר עמודות ומונים בלשוניות), יומן, משתמשים והרשאות, מגירה צפה, דוק משימות שנפתח בתוך הדוק.
- **חלונות אישור בנוסח אחד:** שאלה קצרה, הנושא, רשימת השלכות עם אייקונים וכפתור אדום — בכל הפעולות ההרסניות.
- **מגירת אימג':** "פתח סבב עם אימג' זה" ככפתור ראשי.

### נוסף
- **"החשבון שלי" כדף בעץ הניווט.**
- **מוניטור בתוך הדף:** רשימה וכרטיס צפייה זה לצד זה; "פתח בחלון נפרד" נשאר. בלי מסך ריק — הסבר כשהמוניטור כבוי או שהמחשב לא מחובר.

## [v0.66.0] - 2026-10-11

### נוסף
- **שני כרטיסים ברשת ההפצה** (#1264): כרטיס שני (רשות) בלשונית "רשת הפצה" — שניהם פעילים על אותה כתובת (bond0, balance-alb), חלוקת עומס ונפילה שקופה, בלי הגדרה בסוויץ'. השרת קורא בחזרה את מצב ה-bond ומחזיר את ההגדרה הקודמת אם האימות נכשל; "לא נבדק" אינו "פעיל". דורש ifenslave (נכלל ב-ISO).
- **דרייברים לפי דגם בסבב** (#1269): מתג "להוסיף דרייברים", דגם לכל הדיסקים או לכל דיסק, מתוך החבילות שבשרת — בגואי של מחשב הבנייה ובקונסולה. דגם בלי חבילה = כשל גלוי, לא דילוג בשקט. אין "אוטומטי" (יגיע עם הכיתות).
- **בחירת דיסקים לסבב בקונסולה** (#1275): גריד כמו בגואי — כרטיס לכל מחשב שיכפול, תגית לכל דיסק, "בחר / נקה הכל", "N נבחרו".
- **עברית בשדות הגואי** (#1245): Alt+Shift או לחיצה על "עב/EN"; משתמש/סיסמה/שם מחשב נשארים באנגלית.
- **דף הפורטים לפי רשת** (#1267): הפצה / ניהול / בין שרתים; חומת אש של השרת לכל פורט שבין רשתות (פתוח/חסום/לא נבדק), "בדוק עכשיו" ו"הצג פרטים". בלי מתגי פתח/סגור.
- **"שירותים" בדף הבריאות:** עצירה (חלון אישור) והפעלה של TFTP/8080/8081/8443.
- **עיצוב הקונסולה — שלב 3:** בריאות, הגדרות (עדכונים, גיבוי, מראה), יומן, משתמשים, היסטוריית סבבים, מסך מלא במוניטור, לשונית "דגמים" בדרייברים.

### שונה
- **גואי ומתקין באותם טוקנים כמו הקונסולה:** רדיוסים, כפתורים, שדות, טבעת פוקוס, תגיות וצללים; טסט שוויון נכשל אם צבע משתנה בצד אחד בלבד.
- **CLAUDE.md, עיקרון 7:** פעולה הרסנית מאחורי חלון אישור — אין הקלדת מילה בשום מקום.

### תוקן
- **בטיחות — גואי מחשב הבנייה** (#1275): בסבב מהספרייה הסימון בגריד לא נשלח והסבב כתב לכל הדיסקים. עכשיו הסימון נשלח תמיד, סימון פגום מסורב, ובלי סימון אין סבב.
- **כפתור העדכון** (#1193): כשל אחרי ההורדה (תג, יחידות systemd) מחזיר אוטומטית לגרסה הקודמת ולא משאיר קוד חדש על יחידות ישנות.

## [v0.65.0] - 2026-10-11

### נוסף
- **איפוס סיסמה למשתמש אחר** (#1268): בתפריט המשתמש "איפוס סיסמה…" — חלון אישור, סיסמה זמנית שמוצגת פעם אחת עם העתקה, והמשתמש בוחר סיסמה חדשה בכניסה הבאה. "שנה סיסמה" לעצמך עבר ל"החשבון שלי". למנהל שנוצר בהתקנה: רק איפוס סיסמה וניתוק הפעלות.
- **עמודת "מתאים לדיסק" בספריית האימג'ים:** הדיסק הקטן ביותר מהשוק (128GB עד 4TB) שהאימג' נכנס אליו, ו"נדרש לפחות X GB". בלי נתון — "—".

### שונה
- **אין הקלדת מילה לאישור בשום מקום** (#1270): מחיקת אימג', עצירת סבב, מחיקת משתמש, אחסון, מוניטור ועוד — חלון אישור עם ההשלכות וכפתור אדום. גם בגואי במכונה: שחזור, עצירת סבב וכלים. ה-API לא השתנה.
- **MFA: אין "אל תבקש קוד בדפדפן הזה"** — כל כניסה מבקשת קוד; עוגייה ישנה מתעלמים ממנה.
- **גואי במכונה:** כניסה כמו בקונסולה (תוויות מעל, שדות ממוסגרים), בוחרי אימג' לפי תיקיות (שחזור וסבב), דיסק נבחר בגריד בולט (טבעת, ✓, "N נבחרו"), "קלוט בלי כיווץ" ככפתור משני.

### תוקן
- **גואי:** שמות אימג' בלטינית בשורה עברית לא מתהפכים; גיל "עודכן" במילים; אפס אזהרות קומפילציה.

## [v0.64.0] - 2026-10-11

### נוסף
- **כרטיס רשת בשלושה מצבים** (#1263): הפצה / לקוח DHCP / סטטי עם שני DNS. ברשת ההפצה מגדירים רשת+מסכה, טווח וזמן חכירה, וכתובת השרת נגזרת (המארח הראשון). בלי gateway/DNS ובלי proxy ברשת ההפצה. בטבלת הכרטיסים "תיאור" (ניתן לעריכה) ו"תפקיד" (נגזר) הן עמודות נפרדות.
- **הקונסולה בעיצוב המוקאפ שאושר — שלבים 1 ו-2:** מסגרת חלון אחת לכל החלונות, שורת משימות+סטטוס אחת, תרשים רשת, ספריית אימג'ים לפי תיקיות עם תפריט שורה, פסי ניצול אחסון (תפוס/סך הכול ו-%), סקירה עם אריחי שירות ואימג'ים אחרונים, וכרטיסי חשבון.
- **הגואי במכונה לפי המוקאפ שאושר:** תפריט מחשב הבנייה, המתקין בעמודה אחת עם שורת מקשים, ספירת דיסקים שנמצאו בקלונר ובסבב, משוב לחיצה ותבנית אחת לפעולה הרסנית.

### שונה
- **שדות שם משתמש וסיסמה משמאל לימין** בכל מקום, "הצג" בצד ימין בתוך השדה בסגנון אחד, וכללי הסיסמה כעיגולי ✓ ירוקים.
- **מצב כהה:** כחול פעולה כהה יותר ובדיקת ניגודיות.

### אבטחה
- **המנהל שנוצר בהתקנה לא ניתן למחיקה, להשבתה או להורדה** (#1262), גם בשרת וגם בקונסולה.

### תוקן
- **הסקירה** מציגה כישלון קריאת אימג'ים ככישלון ולא כספרייה ריקה; קיבולת הספרייה סופרת רק מיקומים מחוברים; "לא נמדד" ו"הבדיקה נכשלה" הן שתי הודעות שונות.
- "1000 Mbps" לא מתהפך ב-RTL; עמודת שם האימג' שומרת רוחב קריא; אזהרת הכרטיסים היתומים חזרה לתרשים הרשת.
- הנתיב הישן של DHCP מסרב ל-DHCP/proxy גם על כרטיס הניהול.

## [v0.63.0] - 2026-10-10

### שונה
- **מחשב בנייה — חלון הכיווץ** (#928): "כווץ וקלוט" הוא התשובה הראשית היחידה; קליטה רגילה בלי כיווץ היא קישור משני עם הסבר.
- **ביקורת ממשק מלאה של הקונסולה** (528 פריטי מלאי, 341 נבדקו): כפתור ☰ מכווץ את עץ הניווט במקום מגירה בצד הנגדי; שורת הסטטוס וכותרת העץ נגזרות מ-/health ולא ירוקות קבוע; חלונות הם דיאלוג אמיתי (פוקוס פנימה, Tab כלוא, חזרה לפותח); המגירה נגמרת מעל שורת המשימות; כפתור "רענון" אחיד בכל הדפים; "+ פעולה" רק בדף שיש לו פעולות; החיפוש בסרגל מסנן גם טבלאות; שורש שביל הניווט = שם השרת; אייקון האימג'ים חוזר לתיקייה.

### תוקן
- **monitor.html** מושך את console.css ואת הטוקנים בגרסה הנוכחית — דפדפן שזכר אותם הציג את המוניטור בעיצוב ישן.
- נקודות הסטטוס הזיזו את "API" ב-6px; טבלת הפורטים יצאה מגבולות הכרטיס.

## [v0.62.0] - 2026-10-10

### נוסף
- **איפוס סיסמת admin במסך השרת, F9** (#1249). לא צריך את הסיסמה הישנה, כי הנוכחות הפיזית היא ההרשאה. מקלידים RESET, ואחריו סיסמה חדשה פעמיים לפי מדיניות הסיסמה. כל הסשנים נסגרים, ה-MFA ונעילות הכניסה מתאפסים, והאיפוס נרשם ביומן. האיפוס הישן לאדמין/אדמין בתפריט F2 הוסר.
- **בדיקת מקום בשרת לפני הכיווץ** (#1248): סירוב אם התפוס גדול מהפנוי, ואזהרה אם הוא גבולי, עם שני המספרים. כשאי אפשר לבדוק: "לא נבדק".
- **גרסת הסוכן מוטבעת ב-initrd** (#1257). הגואי מציג "סוכן vX · שרת vY", ואם הן שונות: "ה-initrd ישן מהשרת". השרת שומר את הגרסה שלו במטמון, ולא מריץ `git describe` כל 2 שניות.
- **אחוזים בזמן קליטה** (#1254): "נקלט… N% · מחיצה K מתוך M", לפי ההתקדמות שכלי ההעתקה (partclone) מדווח.

### שונה
- **ניתוק בחוסר פעילות: 10 דקות** במקום 5 (#1243). התיבה "זכור ל-7 שעות" הוסרה ממסך הכניסה, כי לא עשתה כלום. במסך ה-MFA הנוסח מדויק: "אל תבקש קוד בדפדפן הזה ל-7 שעות".
- **"דיסק מכווץ" לא מופיע ב"דורש טיפול" בזמן קליטה שרצה** (#1253), אלא ב"מה קורה עכשיו". כשאי אפשר לבדוק: "לא נבדק".
- **מסמכי הריפו** (#1246): ‏`NadavOked/ImageCtl` מתואר עכשיו בכל המסמכים כריפו הציבורי שלנו. נוסף README ל-install/ ול-installer/.

### תוקן
- **מקשי ה-DCUI על tty1:** ‏Enter ו-Esc התקבלו רק כמספרים, ולא כתווים (`get_wch`).

## [v0.61.0] - 2026-10-10

### נוסף
- **ריסטרט אוטומטי בסוף ההתקנה** (#1250): ספירה לאחור של 90 שניות במסך "ההתקנה הושלמה", עם "הפעל מחדש" מיד או "בטל". לפני הריסטרט מוציאים את המדיה, וכישלון בהוצאה לא עוצר את הריסטרט.
- **פאנל "משימות אחרונות" כמו ב-vCenter** (#1255): התחלה, משך שמתעדכן, ויוזם, במקום "-" קבוע. ‏`/tasks` מחזיר `created_by`. שם היוזם לא נחשף במסלול של הסוכן.
- **ארבעת ממצאי העיצוב שאושרו:**
  - עמודת פעולות דביקה ותפריט "⋯" בטבלאות רחבות. הפעולה ההרסנית בתחתית ובאדום.
  - הסימון בעץ עוקב אחרי הלשונית.
  - אייקונים ייחודיים בעץ. "אימג'ים" נשאר תיקייה.
  - כותרת הסקירה בשורה אחת, ו"דורש טיפול" מקופל.

### שונה
- **קליטה: תיקיית יעד חובה** (#1251). השרת מחזיר 400 על קליטה בלי תיקייה, ובגואי ובקונסולה אין יותר "ללא תיקייה". אימג'ים ישנים ממשיכים לעבוד.
- **דשבורדים:** כותרת אחידה ומספרים מיושרים בסקירה, בבריאות, באחסון, ברשת, במוניטור ובחדר ההפצה.

### תוקן
- **הגואי הציג שרת וגרסה מקודדים**, "imagectl-srv · 10.10.10.1 · v0.48.1" (#1252). עכשיו מוצגים השם, הכתובת והגרסה האמיתיים, ו"לא ידוע" כשלא ידוע.
- **כרטיס מחשב הבנייה נשבר מילה בשורה.**

## [v0.60.0] - 2026-10-10

### נוסף
- **שאלת הכיווץ בקליטה היא חלון גרפי בגואי** (#928). עד עכשיו היא נפלה למסך טקסט. כפתורים בעברית: "כווץ וקלוט" / "קלוט בלי כיווץ" / "בטל קליטה". בלי תשובה, או כשהגשר נכשל, הקליטה מבוטלת ולא מכווצים בשקט. תקרת ההמתנה היא 30 דקות.
- **עיצוב "vCenter בעיצוב אפל" בקונסולה** (ביקורת מול הסקיל apple-design):
  - משוב מיידי בלחיצה (`:active`).
  - toast ומגירה עם כניסה ויציאה.
  - טוקני תנועה, ו-reduced-motion בכל קובץ CSS.
  - `:focus-visible` גלובלי.
  - גרירה בעכבר אחרי 150ms (במגע נשאר 400ms).
  - **F06:** החלון צומח מהכפתור שפתח אותו, והמגירה מחליקה.
  - **F09:** 6 גדלי גופן ב-rem במקום 13 בפיקסלים.

### שונה
- **מחשב בנייה: "קליטת אימג' חדש" ראשון בתפריט** (#1244). אחריו שיכפול מהשרת, שיכפול ישיר ושחזור, בגואי ובמסך הטקסט.
- **הוסרו מסך התחנה בדפדפן ופורט 8082** (#1247). זה שריד מלפני הגואי הנייטיב: לא היה בשימוש, והיה עוד פורט פתוח ברשת ההפצה. ‏`kiosk.py` נשאר, כי הסוכן צורך אותו ב-8080.

### תוקן
- **החלת כתובת לכרטיס רשת מהקונסולה נכשלה בשרת מה-ISO** (#1241). ‏ifup לא יכול היה לכתוב את `/run/network` תחת `ProtectSystem=strict`.
- **מעבר ויזואלי בדפדפן אמיתי**, 40+ דפים:
  - שגיאת רשת מוצגת כ"השרת לא עונה — בדוק שהוא דלוק ונסה שוב" ולא כ-"Failed to fetch", ונבדלת משגיאה שהשרת החזיר.
  - חצי העץ ב-RTL.
  - מגירה שנחתכה.
  - כפתור מחיקה אדום.
  - הפוקוס נשמר ברענון החדר.
  - מסך הכניסה וה-MFA.

## [v0.59.3] - 2026-10-10

### תוקן
- **באתחול הראשון אחרי ההתקנה אין יותר מסך `login:` של דביאן** (#1240). נמדד על VM מה-ISO של v0.59.2: במשך דקות, עד שה-DCUI עלה, tty1 הציג login ריק. עכשיו המתקין שומר את tty1, ו-firstboot מציג בו את ההתקדמות ("preparing the server - Stage A/B"). כישלון מוצג על המסך עם המצב, ההודעה ו-"Press Alt+F2 to log in on tty2".
- **כונן בלי serial מוצג "לא ניתן לזהות" גם בגואי הנייטיב ובקונסולה** (#1235, המשך #105). ‏`guistate.sh` כותב `-1` ולא `0`, שפירושו "נכתב". הגואי מציג שורת אזהרה במסך ההכנה ובמסך הסבב החי, והקונסולה מציגה הערה לכל חריץ עם `fresh === null`.

### תיעוד
- **"ענה לאחרונה" של שרת משני** (#1237). הפער כבר נסגר ב-#1017; השורות המיושנות ב-`branches.md` סומנו, ונוסף הטסט שהיה חסר: הקונסולה מציגה את הזמן ששמר השרת גם אחרי רענון.

## [v0.59.2] - 2026-09-25

### תוקן
- **כונן בלי מספר סידורי כבר לא מוצג "נכתב"** (#105). במחשב הבנייה (מסך הטקסט והקיוסק) כונן ריק בלי serial הוצג תחת WRITTEN, וטסט אישר את זה. עכשיו יש לו מצב משלו: `fresh: null`, "לא ניתן לזהות את הכונן בחריץ N". במקביל, השרת מחזיר 400 עם הסבר כשבוחרים חריץ כזה כיעד, והיומן רושם `room_drawer_unidentified`.
- **שם המחשב בשחזור לינוקס** (#89, #107):
  - ב-btrfs, שורש המערכת נמצא לפי ה-subvolume שמכיל את `/etc`, ולא רק `@`. כשלא נמצא שורש או שנמצאו שניים, זה כשל שנקרא בשמו.
  - בדיסק dual-boot השם נכתב גם ל-Windows וגם ללינוקס, והדיווח מבחין בין "שניהם", "רק Windows", "רק לינוקס" ו"אף אחד".
- **טסט השאיר תיקייה זמנית בכל ריצה** (#1238). ב-`/tmp` של ה-Testrunner הצטברו 9,654 תיקיות, ובשער הופיע 507 מזויף.

### שונה
- **מסמכי `console-redesign` סומנו מול הקוד** (#1234). 60 שורות של "דורש API" מסומנות עכשיו "מומש ב-#N", והשאר מסומנות "פתוח: #N".

## [v0.59.1] - 2026-09-24

### תוקן
- **כפתור העדכון בונה עכשיו גם את ה-initrd של המכונות** (#1230). עד עכשיו `server-upgrade.sh` בנה אותו רק כשהקובץ `/etc/imagectl/initrd.flags` קיים, ואף רכיב לא כתב את הקובץ הזה. התוצאה הייתה שהשרת עלה לגרסה החדשה, בזמן שהמכונות המשיכו לאתחל initrd ישן.
  - סקריפט אחד, `tools/boot-payload-build.sh`, משמש עכשיו גם את ההתקנה (firstboot) וגם את העדכון. בכל ריצה הוא גוזר מחדש את הקרנל ואת ה-epoch ומעתיק את `vmlinuz`. הוא בונה לקבצי `.new` ומחליף את כולם יחד, כך שבנייה שנכשלה לא משאירה initrd קטוע.
  - קובץ הדגלים מכיל רק את מה שלא משתנה בין עדכונים.
  - בשרת ISO ישן שאין בו את הקובץ, העדכון בונה לפי ברירת המחדל של ה-ISO.
  - כשאין שום ראיה לאופן שבו השרת נבנה, העדכון חוזר לגרסה הקודמת ומדווח על כך.

## [v0.59.0] - 2026-09-24

### נוסף
- **עץ הניווט של שרת משני זהה לעץ של הראשי** (#1179, היקף חלקי). העץ כולל סקירה כללית, סבב הפצה, מלאי (אימג'ים, מחשבים, העברות) ותשתית (בריאות ושירותים, אחסון, רשת, מוניטור, דרייברים). עמוד שיש לו נתונים דרך ה-relay הקיים מציג אותם. עמוד שעוד אין לו נתיב ב-8443 מופיע בעץ עם "דורש API", ולא מוסתר. כשמשני לא עונה, הענף שלו אדום וכל עמוד כותב "‹שם› לא ענה" ואת הסיבה. "ניהול" עוד לא נכנס לעץ, ונתיבי ה-relay החדשים ממתינים להכרעה.

## [v0.58.1] - 2026-09-24

### תוקן
- **אישור הגדרת רשת כבר לא מדווח "אושר" כשסמן ההחזרה לא נמחק** (#1226). ‏`clear_pending` בלע כישלון מחיקה, והקונסולה החזירה `ok:true` ורשמה `net_confirmed`. בסוף החלון הזרוע החזירה את השינוי שלמפעיל נאמר שנשמר. עכשיו מוחזרת שגיאה 500 שאומרת שהשינוי יוחזר, בדיוק כמו שה-DCUI כבר בדק. נמצא בטריאז' של code-scanning (#291).
- **המתג של המוניטור מציג את מה שהשרת החזיר, לא את מה שביקשו** (#1227). כשהערך שחזר שונה, מוצגת שגיאה, וכשאין ערך מוצג "לא אומת".

## [v0.58.0] - 2026-09-24

### נוסף
- **מחשב הבנייה שואל בסוף קליטה: "חזור לתפריט" או "כבה"** (#409, הכרעת נדב מ-05/09). עד היום הוא כבה אוטומטית. כשאין תשובה או שאין מסך, הוא כבה אחרי 20 שניות, דרך `arm_wol`, כמו קודם. בתחנה (reboot) ובמחשב שיכפול (poweroff) לא השתנה דבר.

### תוקן
- **קליטה או סבב שהצליחו כבר לא מדווחים `failed`** כשה-WoL לא נדרך בסוף (#1222, #1224). ‏`finish_and_stop` חוזר במכוון, כדי שהמכונה תישאר דולקת (#587), ולכן הזרימה נפלה לנתיב הכישלון. השרת קיבל `done` ואחריו `failed`, ומחשב השיכפול הציג FAILED אחרי סבב שהצליח. עכשיו המכונה נשארת דולקת ומציגה "הושלם", ו"החלף דיסק" מציג הוראה לכבות ידנית.
- **המוניטור המרוחק לא מצייר יותר את סמן ברירת המחדל** (X בגודל 8x7) של LibVNCServer בפינת המסך (#1221).

## [v0.57.0] - 2026-09-24

### נוסף
- **מחשבי השיכפול בקונסולה** (#980):
  - **"כבה את כל המשכפלים":** ‏admin בלבד. דורש להקליד את שם הקבוצה, ונדחה (409) כשיש סבב פעיל. הבקשה יוצאת בתשובה ל-hello הקיים (`power_action`), בלי polling חדש. המכונה מכבה רק אחרי ש-WoL נדרך ונקרא בחזרה, ובקשה שלא נמסרה פגה אחרי 120 שניות.
  - היסטוריית סבבי החדר (`/room/history`).
  - תיקיית היעד של כל קליטה בדף מחשבי הבנייה.
  - **דורש פריסה גם של השרת וגם של ה-initrd.** סוכן ישן מתעלם מבקשת הכיבוי.

### תוקן
- **המוניטור המרוחק** (#850):
  - **הצבעים היו הפוכים.** השרת הצהיר על R@0, כשה-framebuffer הוא R@16. נמדד: על הבסיס `ServerInit shifts R@0 G@8 B@16`.
  - **נוספה בדיקת גבולות למיפוי ה-fb:** חשבון ב-64 ביט, ‏yoffset/xoffset מול `smem_len`, וגודל עד U16 כפי ש-RFB מגביל. גיאומטריה שגלשה ב-32 ביט גרמה לקריסה.
- **‏`/health/live` מדווח למה הגרסה לא נקראה** (#1159): `version_error` הוא קטגוריה קבועה, בלי נתיבים ובלי ה-stderr של git, כי ה-endpoint אינו דורש הזדהות. הסיבה המלאה נכתבת ליומן, וזמינה ל-admin ב-`/update` בשדה `current_error`.

### שונה
- **שלושה קבצי סוכן שישבו על קיר 300 השורות פוצלו** (#1217), בלי שינוי התנהגות. גופי הפונקציות זהים בית-בבית:
  - ‏`imagectl-agent` (248): הפונקציה `do_task` (קליטה ושידור ישיר) עברה ל-`lib/task.sh` (57). הלולאה הראשית ושני מסלולי השחזור נשארו.
  - ‏`lib/capture.sh` (266): נשאר `capture_disk`, שקורא את הדיסק. היעדים של התוצאה (העלאת המחיצה, המניפסט וסיבת הכשל) עברו ל-`lib/capturesink.sh` (42).
  - ‏`lib/restore.sh` (246): בדיקה 2.7 (`required_bytes`, ‏`disk_fits`) עברה ל-`lib/diskfit.sh` (60).

## [v0.56.0] - 2026-09-24

### נוסף
- **חדר המשכפלים מציג את קצב הזרם ואת מספר הבלוקים ששודרו שוב** (#989, סעיף 1). הנתונים נקראים מהלוג שה-`udp-sender` כבר כותב, בלי תעבורה חדשה ובלי polling. כשהשרת אינו המשדר, השדות ריקים ומוצגים "לא נמדד". בלוקים ששודרו שוב אינם בייטים שאבדו: הפרוטוקול שלח אותם מחדש ותיקן.
- **הרשאות ויומן** (#1008):
  - לכל משתמש מוצגת הכניסה האחרונה ומאיזו כתובת. משתמשים קיימים מוצגים "לא נרשמה" עד הכניסה הבאה.
  - אפשר לדפדף ביומן (`before=`) ולראות את הסך הכולל. כשהסינון רץ על טקסט מתורגם, הסך לא נמסר.
  - ייצוא ל-CSV (admin בלבד), עם BOM לעברית באקסל ובלי תאים שאקסל יריץ כנוסחה.

### תוקן
- ‏`tests/machines_page.test.cjs` לא נכשל עוד בין 00:00 ל-00:09 UTC (#1219).

## [v0.55.0] - 2026-09-24

### נוסף
- **מגירת האימג' מציגה את המניפסט עצמו** (#972): טבלת מחיצות (תפקיד, מערכת קבצים, גודל, בשימוש או "לא נמדד", כווץ מ-, sha256), מי קלט את האימג', ‏`boot_ca`, דחיסה, **תוצאת האימות האחרונה, שנשמרת בשרת** (`last_scrub`), ומספר הסבבים ב-30 יום (`rounds_30d`, כולל סבבי חדר ובלי ספירה כפולה של גלים). נקודת קצה חדשה: ‏`GET /api/console/images/{id}`.
- **אובייקט הרשת** (#1039):
  - מי מחובר לקונסולה ומאיזו כתובת (`GET /api/console/sessions`, ‏last_seen מתעדכן לכל היותר פעם בדקה).
  - חכירות DHCP לכל כרטיס, כולל מכונות שקיבלו כתובת ולא דיברו עם השרת, עם כפתור "רשום".
  - ההבחנה בין "טבלת הסוקטים לא נקראה" (`bind: null`) לבין "אף שירות לא מאזין".

### תוקן
- **ה-initramfs טוען את ספק ה-crc32c לפני ext4, ‏btrfs ו-xfs** (#1207): כל אתחול הדפיס "ERROR required modules did not load: btrfs xfs". המודולים היו ארוזים, אבל נכשלו בטעינה: ‏libcrc32c החזיר "unknown symbol" כשספק ה-crc32c עוד לא נטען, ו-busybox modprobe לא מכבד את ה-softdep. זה נמדד ב-QEMU בשינוי משתנה אחד.
- **ה-GUID הייחודי של כל מחיצה נבדק בלכידה ונקרא בחזרה בשחזור** (#1212): קריאה שנכשלה נבלעה ב-`2>/dev/null` ונרשמה כ-"", והשחזור נתן ל-sgdisk להמציא GUID חדש. ה-BCD של Windows מאתר את מחיצת המערכת לפי זוג ה-GUID (#26). הפטור של לינוקס נשמר.
- **אימות sha256 של אימג' במיקום אחסון נוסף** (#1215): היום הוא מחזיר 404. מיקום לא זמין מוצג "לא נבדק", ולא "sha256 לא תואם".
- **מסך החדר: מכונה ש"נעלמה" (lost) מוצגת "נעלם · לא ידוע אם נכתב" עם נורית כבויה** (#1213), ולא עם האחוז האחרון שלה.

### שונה
- **‏`agent/lib/smart.sh` פוצל לשניים לפני קיר 300 השורות** (#1211), בלי שינוי התנהגות: ‏`smart.sh` (130) נשאר הקריאה, הסיווג והמטמון — מה שה-hello והקיוסק צריכים — ו-`smartgate.sh` (177) הוא השער מול המפעיל: תפריט, ‏disk_event ומסך ההחלפה. גופי הפונקציות זהים בית-בבית.

## [v0.54.0] - 2026-09-23

### נוסף
- **המתקין הגרפי אפשר להשלים כולו מהמקלדת** (#1206): ‏↑/↓, ‏Tab ו-Shift+Tab עוברים בין כל הפקדים במסך, וכשהפוקוס נוחת על אפשרות רדיו היא נבחרת. רווח לוחץ על הכפתור שבפוקוס ומחליף DHCP/סטטי במקום, והפקד שבפוקוס מסומן בטבעת. הצורך נמדד על ESXi ב-23/09: הקונסולה של ESXi בדפדפן בולעת Tab, ובלי עכבר אי אפשר היה לשנות שום בחירה בתוך מסך.
- **כפתור "חזור" גם במסך תפקיד השרת** (#1205), כמו במסכים 3–6.

### תוקן
- **מחיקת אימג' שבשימוש בסבב פעיל נדחית (409)** (#784): ה-Issue נסגר ב-13/09, אבל התיקון לא נכנס ל-main, ומחיקה באמצע שידור הריצה `rmtree`. נמצא בביקורת ענפים.
- **יש עכבר במתקין על VM של ESXi** (#1204): ‏`psmouse` נארז ונטען ב-initramfs, ובבנייה עם GUI הוא מודול חובה.
- **השרת המותקן עולה בלי תפריט GRUB** (#1208, הכרעת נדב): ‏`GRUB_TIMEOUT_STYLE=hidden` ו-`GRUB_TIMEOUT=2`, ו-Esc מציג את התפריט.
- **‏CI ציבורי: `apt-get update` לפני התקנת חבילות** (#1210): ‏pytest על v0.53.5 לא רץ בכלל, כי האינדקס השמור ב-runner החזיר 404.

## [v0.53.5] - 2026-09-22

### תוקן
- **הדרישה מזנב הכונן היא עותק הגיבוי של ה-GPT, לא מגה-בייט מעוגל כלפי מעלה** (#1171, סעיף א', הכרעת נדב 22/09): הכלל היה "סוף הפריסה ועוד מגה, מעוגל למגה" — עד 2MiB בפועל. כונן פיזי אינו כפולה של מגה (‏`256,060,514,304 mod 1MiB = 352,256`), ולכן פריסה שנגמרה עד **1.32MB** לפני סוף היעד נפסלה למרות שהיא נכנסת; היא עברה רק דרך ההצמדה ל-`source_disk_bytes`, כלומר כל יעד קטן ולו בבייט אחד מהמקור נפסל. הדרישה עכשיו היא סוף הפריסה ועוד **256KiB** (עותק הגיבוי הוא 33 סקטורים: 16,896 בייט ב-512, ‏135,168 ב-4Kn); היישור של `sgdisk` הוא של המחיצות ואינו דרישה על גודל הכונן. **שלושת המימושים של הכלל משתנים יחד** — פייתון בשרת, ‏jq בסוכן ו-awk בקליטה — והטסט שמצליב ביניהם הוא שתפס את השלישי.

## [v0.53.4] - 2026-09-22

### תוקן
- **`tools/backup-server.sh --system-root`** (#1128): שלב קובצי המערכת קורא משורש נתון (ברירת מחדל `/`); הטסטים מצביעים על שורש מזויף ולא על `/etc` של המכונה שמריצה אותם — ב-CI הציבורי (ubuntu, לא root) `/etc/iscsi/initiatorname.iscsi` הפיל את שלושת טסטי הגיבוי.
- **"disk too small" אומר בכמה** (#1171, סעיף ב'): ההודעה מתחילה בהפרש ב-MiB ובבייטים — "קטן ב-2 MiB (1,744,896 בייטים)" — ולא בשני מספרים של 12 ספרות. הפסילה עצמה נשארת (עיקרון 4); הכיווץ במקום פסילה ממתין להכרעה.

## [v0.53.3] - 2026-09-22

### נוסף
- **גיבוי ושחזור של השרת** (#1128, עיצוב R41): **"הורד גיבוי הגדרות"** בכרטיס הגרסה בקונסולה (מנהל; `GET /api/console/update/backup`) — tar.gz של ה-DB (עותק עקבי דרך ה-backup API של sqlite, לא `cp`; ‏`integrity_check`=ok כראיה) ושאר תיקיית הנתונים, בלי אימג'ים, עם `MANIFEST.txt` ו-`SHA256SUMS` ואזהרת סודות לפני ההורדה. `tools/backup-server.sh` (DB + נתונים + קובצי המערכת של ImageCtl + אימג'ים ב-rsync בלי `--delete` ואימות מול המניפסטים; `--no-images` לשעתי; `umask 077`), `tools/verify-images.py` (sha256 לכל מחיצה; אפס אימג'ים אינו פאס), `tools/restore-drill.sh` (גיבוי → שחזור לזמני → שרת שני על loopback כ-`nobody` → `/health/live` + מספר אימג'ים + verify). סעיף "גיבוי ושחזור" ב-`docs/guides/server-install.md` (RPO, cron, סדר שחזור לשרת חדש). `rsync` נוסף לחבילות השרת; בלעדיו הכלי מעתיק ב-`cp` ואומר זאת.

### תוקן
- **`idle_touched` בלי `-nt`** (#434): ‏`-nt` אינו מוגדר ב-POSIX sh (SC3013 — ה-shellcheck הציבורי האדים על v0.53.2); ‏`find -newer` עם אותה סמנטיקה.
- **אירוע היומן של העברה בין-שרתית נכתב לפני המצב הסופי**: ה-CI הציבורי (3.13) תפס פעם אחת `failed` בלי `storage_transfer_failed` — מי שרואה מצב סופי רואה גם את האירוע.

## [v0.53.2] - 2026-09-22

### נוסף
- **כיבוי אחרי חמש דקות המתנה — לעולם לא במסך כשל** (#434; נדב 05/09): מכונה שממתינה לאיש (`poll_sleep`) בלי פעילות `IDLE_POWEROFF_S` (300; ‏0 מבטל) מקבלת ספירה לאחור של 30 שניות על המסך ("כל מקש מבטל") ונכבית דרך `arm_wol`; מקש בגואי (`touch`), תשובת hello שהשתנתה, סבב פתוח, משימה או `stay_on` מאפסים. מסך כשל אינו מגיע לשעון כלל. בלי WoL — נשארת דולקת, בשם.
- **מטריצת deploy על כל נתיב קונסולה** (#555): נמנית מהאפליקציה — deploy מקבל 403 על כל 66+ הנתיבים בקונסולה; בקיוסק בדיוק ה-allowlist, כשקליטה ותיקיות חדשות נשארות למנהל; בלי כניסה 401, לא 403.

### תוקן
- **שרת שיש בו sshd נסגר ללולאה המקומית כבר בהתקנה** (#729): ה-ISO בא בלי sshd (#1148); ‏setup-boot-server כותב את ה-drop-in של המתג ריק מכתובות ומטעין מחדש.

### תיעוד
- **`docs/imagectl-spec.md` גרסה 1.2** (#1137): v1 כפי שנמסר — היקף v1/v1.1/v1.2 בראש, ראשי/משני, 3 וילנים ורשת הפצה מהקונסולה, תפקידים לפי דלת, כניסה ו-MFA, אחסון, המתקין החי וכפתור העדכון, מה הוכח ואיפה; כיתות בנספח; חמשת המשפטים המטעים של R56 הוחלפו.

## [v0.53.1] - 2026-09-22

יום הבוקר אחרי v0.53.0: מה שהציבורי תפס, ומה שנסגר בזמן שנדב מתקין. **patch**: אין מסך חדש; הלוגו והקצב הם תיקוני תצוגה.

### תוקן
- **shellcheck בציבורי** (v0.53.0 היה אדום שם): `wait`/`! cmd`/`CDPATH=`/`n_grub` — ‏`n_grub` הפך לשומר "ערך GRUB יחיד"; ‏`build_initramfs` קורא את `find` מקובץ (גם תחת dash של הטסטים).
- **הפרסום לציבורי איבד כל `+x`** (עותק ווינדוס, `core.fileMode=false`): הקלון הציבורי v0.53.0 לא יכול היה לבנות ISO. `publish-to-public.sh` משחזר את המודים מה-ref הפרטי; טסט עם מראה מקומית.
- **הודעות קרנל מעל ה-DCUI** (#1195): `kernel.printk 3 4 1 3` בהתקנה, וכלל ה-`imagectl-drop` ב-nftables ב-`level info`.
- **סבב שנכשל הוא מצב, לא `running`** (#854, #1126): ‏`failed` + סיבה ב-sessions וב-room_rounds; `send_failed` מעביר לשם, חברים מקבלים "אין זרם" ב-hello הבא ועולים מהדיסק; החדר לא פותח גל אוטומטי אחרי כשל שולח; hello מצטרף לגל ב-CAS; מגירה שהוחלפה בין done לספירה לא נספרת (serial נקשר כשקיים; סוכן ישן ממשיך להיספר); מצב `closing` שהשעון מתעלם ממנו; הקונסולה: "נכשל: <סיבה>" + "פתח מחדש". **הסימולציה** קיבלה שולח מדומה מפורש (`--sender-simulate`, בסימולציה בלבד) — עד עכשיו היא "עברה" רק כי כשל השולח נבלע.
- **הקשחות R36/R39/R40** (#1127): logout מותר במצבי ביניים; תקרת 100 תווים לשדות טקסט; `self_probe` בלי לקוח; ‏hello: 64KB/עומק 8 → 413; ‏GRUB מסרב לתווי מטא ב-`server_base`; כתיבות סטטוס עדכון שנכשלו נרשמות; מיגרציה בטרנזאקציה אחת.
- **מצב ה-Secure Boot שהסוכן מודד נשמר** (#500): ‏`firmware`/`secure_boot` ב-net_devices, חוזרים מ-`/machines` ו-`/net`; NULL = לא דווח. העובדה החסרה ל-#61.
- **55 אירועי יומן בלי תווית עברית** (#292): כולם קיבלו תווית, וטסט מצליב כל `journal(conn, "…")` מול הטבלה.
- **הגואי: done עם אזהרה בכתום** (#943), **ולוגו המכללה בכותרת** (#1168) — נמשך פעם אחת מפורט הסוכן (`/api/v1/agent/branding/logo`), PNG בלבד, אחרת ה-brandmark.
- **קליטה בלי `used_bytes` מציגה קצב** (#408): הגואי מודד MB/s משתי קריאות מצב; אין מסך קפוא.
- **`install/firewall-rules.md` מתאר את מודל הפורטים של v1** (#999): socket לכל תפקיד, בלי סינון נתיבים, בלי כיתות; חומות האש של המעבדה הן מימוש ההתייחסות.

## [v0.53.0] - 2026-09-21

המתקין החי על מסך השרת (הכרעות נדב 21/09) — קצה-לקצה על ESXi: ISO → גואי → התקנה מהמדיה → "הסר את המדיה והפעל מחדש" → firstboot מהתשובות → DCUI → כניסה לקונסולה עם הסיסמה שנקבעה. ‏minor: יכולת שהמפעיל רואה.

### נוסף
- **מתקין חי משלנו על ה-ISO** (#1190, #1188, #1189): ה-ISO מעלה את ה-initramfs שלנו (`imagectl.mode=installer`) ומציג אשף גרפי נייטיבי (Pango/fbdev, RTL) על מסך השרת: דיסק (טבלה, "יימחק", "אני מבין", אתחול מקומי) → תפקיד → **כתובת השרת** (DHCP/סטטי לפי כרטיס) → שם השרת → חשבון ניהול (שם משתמש נבחר, "הצג" לשתי הסיסמאות) → סיכום → התקדמות → סיום עם "הסר את מדיית ההתקנה" ואז ריסטרט. אין debian-installer ואין preseed; ‏`installer/` (מנוע POSIX sh + `gui-bridge.sh`) ו-`tools/build_initramfs.sh --installer`. ‏firstboot: `tools/iso/firstboot-answers.sh` — ‏setup-boot-server מהתשובות, אימות המטען, חותמת, DCUI; בלי האשף בדפדפן. החוזים ב-`docs/architecture/interfaces.md`.
- **בריאות: מצב "לא ישים"** (#1148): בדיקות שתלויות ברשת ההפצה אפורות עד שהיא מוגדרת; שרת טרי = פריט אחד "הגדר את רשת ההפצה". שורות SSH רק כשמתג דלוק, וכלל 22 ב-nftables רק לכרטיס שהמתג שלו דלוק. הטקסט "SSH 22" ירד מהמתקין.
- **הגואי הקטן: `hello_age`/`hello_rc`/`smart_pending`** (#1154) — צד הסוכן ל-#1090.
- **ISO: build-iso מוכיח שה-pool מכסה את packages.txt** (#1162) לפי שדה `Package`; ‏verify-boot-payload בודק את `initrd.img.gui` (#1161); ‏`imagectl-wizard-rerun.service` ל-DCUI, והתנאי חזר ל-`imagectl-wizard.service` (#1163).

### תוקן
- **initrd: סגירת softdep** (#1169): `libcrc32c` בלי ספק crc32c — ext4/xfs/btrfs לא עלו על ברזל; ‏`modules.softdep` נארז, capability names נפתרים דרך `modules.alias`, ומודול שנכשל נרשם ב-`/run/imagectl/modules.failed`.
- **הסוכן: אמת בכישלון** (#1124, #1130): ‏grow.sh לא מסמן done אחרי ntfsfix/umount שנכשלו (הדגל המלוכלך נאמר), ‏hostname.sh על מניפסט שנכשל, ספירת plan מאומתת; ‏BitLocker/stage_drivers בצינור, watchdog בזמן attended, kill של wrapper בלבד, arm_wol נכשל→כיבוי, expand.sh שומר GPT attrs.
- **המתקין החי — מה שנמצא בארבע הריצות על ESXi** (#1190): busybox `sh` מריץ את ה-applets שלו בלי קשר ל-PATH (‏dpkg-deb/dpkg/tar/chroot) — ‏dash+GNU tar נארזים, המנוע ו-debootstrap רצים תחת dash; ‏grub: `--removable`+`--force-extra-removable` סותרים, efivarfs ליעד, מחיצת bios_grub; ניקוי מה ש-debootstrap השאיר מורכב; ‏umask 022 ליעד (‏`_apt` לא קרא את ה-repo המקומי); ‏`dbus`/`ca-certificates`/`systemd-timesyncd` (‏debootstrap אינו d-i standard); ‏ifup אחרי setup-boot-server; **סיסמת המנהל הייתה `admin_pass=...` מילולית** — הערך נחלץ; פוקוס הגואי עוקב אחרי המסך; ISO מעבדה (`--source`) עובר בלי `.git` לפי `source_git` במניפסט.
- **MFA: ה-otpauth URI לא מוצג; הסוד הידני מאחורי "הצג"** (#1177; נדב).
- **תרשים הרשת: משיכת תפריט מהשרת עצמו/MAC אפס לא יוצרת מכונה** (#1178; נדב); שורות MAC-אפס קיימות נמחקות בעלייה.
- **אשף ההתקנה בדפדפן** (#1191; נדב — נשאר לשרת בלי מסך): "הצג" לסיסמאות, "החל" נעלם בזמן הריצה, "מה קורה עכשיו" במקום החלון השחור, סיום גם כשה-handoff מחזיר 404.
- **הודעת הסיום של המתקין** אומרת איזה משתמש נוצר והאם הסיסמה נקבעה בהתקנה (#1160).

## [v0.52.2] - 2026-09-21

### תוקן
- **כפתור העדכון: "החל" רץ כולו מחוץ לסנדבוקס של השרת** (#1193): מבחן העדכון של נדב (שרת מ-ISO v0.52.0) מצא v0.52.1 ונפל על `git fetch` — `.git/FETCH_HEAD: Read-only file system` (‏`ProtectSystem=strict`). ‏fetch/checkout עברו ל-`server-upgrade.sh` (‏systemd-run); ‏`/opt/imagectl` נשאר לקריאה בלבד לתהליך הווב. השרת של 21/09 (0.52.0) לא יכול לעדכן את עצמו — ההתקנה הבאה מה-ISO.
- **דיאלוג העדכון בלי הקלדת שם השרת** (#1192; נדב): אישור/ביטול; ודיאלוגי המחיקה מקבלים את שם השרת האמיתי (דרשו `127.0.0.1`).
- **`imagectl-dcui.service` לא עלה על דביאן 13** (#1189): ‏`ReadWritePaths=/var/lib/dhcp` (אין — dhcpcd) → 226/NAMESPACE, 156 ניסיונות בשקט; ‏`Type=exec` כדי ש-firstboot יראה כישלון אמיתי. ‏firstboot: 169.254 = "no dhcp offer".
- **המתקין (ביניים, עד #1190): בחירת דיסק + אישור מחיקה תמיד; ISO עולה ישר להתקנה** (#1189; נדב: "לשרת מחוברים 3 כוננים").

### תיעוד
- מעבדת ה-ESXi: המעקף (DNAT 8081) ירד משתי חומות האש — הלנובו עם נתיב סטטי, כמו במכללה; ‏Testrunner: ניקוי `/tmp` לפני כל ריצה.

## [v0.52.1] - 2026-09-20

### תוקן
- `tools/iso/firstboot.sh`: משתנה לולאה לא בשימוש (shellcheck SC2034 — הציבורי v0.52.0 אדום ב-shellcheck). זה גם התג הקטן שמשמש למבחן כפתור העדכון v0.52.0 → v0.52.1 (#1185).

## [v0.52.0] - 2026-09-20

ההתקנה הראשונה מה-ISO בידי נדב — ESXi 8, UEFI + Secure Boot — ומה שהיא לימדה. כל הסעיפים מהיום, בסדר שבו נראו.

### נוסף
- **תפריט האתחול של ה-ISO הוא של ImageCtl** (#1180; Codex): שני ערכים בלבד (שרת / שרת משני), כותרת `ImageCtl <תג> installer`, צבעי הקונסולה, `timeout=-1`; ערכי דביאן (Graphical install / Install / Advanced) אינם מוצגים. התבניות ב-`tools/iso/*.cfg.in`, ו-`build-iso.sh` מאמת שנותרו בדיוק שניים.
- **ה-DCUI עולה לפני האשף, כמו ב-ESXi** (#1181; Codex): שלב ב' מדליק DHCP זמני על כל כרטיס עם קישור, ומציג על tty1 מסך טרום-התקנה — כתובת לכל כרטיס, הקישור לאשף, F2 לכתובת סטטית זמנית. עד היום שרת שה-DHCP נכשל לו בהתקנה עלה **בלי שום כתובת**, והאשף האזין למי שאינו יכול להגיע אליו.

### תוקן
- **כפתור העדכון עובד משרת שהותקן מה-ISO** (#1185): ה-ISO נושא את `.git` של ה-clone מהציבורי (עם התג), `git` מותקן תמיד ונמצא ב-pool. עד היום: "לא ידועה (אין תגית git על העץ)" ו-"No such file or directory: 'git'" — התקנת ISO לא יכלה לעדכן לעולם. כלי חסר נקרא בשמו, לא ב-Errno.
- **"החל" באשף רץ ברקע** (#1184; Codex): `POST /apply` מחזיר 202 מיד, הדפדפן רק שואל `progress` (עם backoff עד 5 דק'), ניתוק בזמן הגדרת כרטיס הניהול מוצג כ"מתחבר מחדש…" ולא כ"ההחלה נכשלה" — ההתקנה של הבוקר הצליחה בזמן שהמסך אמר Failed to fetch.
- **הודעות המתקין על המסך באנגלית** (#1182; Codex): ה-VT הציג את העברית כ-♦♦♦; הפלט המפורט של בניית ה-initramfs עבר ל-`/var/log/imagectl-firstboot-build.log`.
- **אשף: הטביעה נשברת בתוך הכרטיס; כרטיס לא-מודלק אינו "מנותק"** (#1183; Codex): "לא מודלק" / "אין קישור" / "מחובר".

### תיעוד
- מעבדת ה-ESXi: seeds של FW-TA ו-FW-Haifa (`tools/lab/fw-ta`, `fw-haifa`) — nftables לפי R42 והכרעות 18–19/09, DHCP עם reservation לשרת (#1088), `fw-update on|off` ל-443; Testrunner עם החבילות החסרות וניקוי `/tmp` לפני כל ריצה.

## [v0.51.2] - 2026-09-20

### נוסף
- **מסך ההמתנה של המשכפל מציג את הדיסקים המחוברים** (#1170; נדב, ברזל 20/09; Codex): שורה לכל פורט SATA — דגם, גודל, SMART — או "ריק"; מחשב בנייה: "דיסק פנימי"/"מגירה"; `disk_probe` → ניסוחי #402.

### תוקן
- **כפתור "הצג" בשדה הסיסמה עבר לימין** (#1167; Codex): במסך RTL הוא בתחילת השדה; הטסט מודד דיו בתוך תיבת הסיסמה (הגרסה הראשונה של הטסט עברה גם כשהכפתור היה משמאל — הוחלפה).

### תיעוד
- פנקס האימותים: מסלול ד' — שיכפול ישיר על ברזל (20/09, ◐: תוכן זהה למקור בכל 4 הדיסקים; HP1 עלה פעם לאובונטו אחרי done).

## [v0.51.1] - 2026-09-20

### אבטחה
- **ה-ISO נבנה מהריפו הציבורי, לא מהפרטי** (20/09): `build-iso.sh` משכפל את `NadavOked/ImageCtl` בתג (`--public-url`), ושומר מסרב לארוז נתיבים פרטיים (`tools/agents`, `.agents`, `logs`, `docs/research`…) גם עם `--source` מקומי. ה-ISO הראשון של v0.51.0 נשא 62 תשובות מחקר וכלי סוכנים ב-`imagectl-src/` — נבנה מחדש.

### תוקן
- `tests/health_ports_page.test.cjs`: תאריך ה-fixture של "בדיקה אחרונה" מחושב (היום UTC) — נפל ב-20/09 על 19/09 קשיח.

### תיעוד
- מסירה `docs/handoffs/handoff-2026-09-20.md`; `tools/agents/report-check.py` (Jev — פיילוט בדיקת דוחות).

## [v0.51.0] - 2026-09-20

### נוסף
- **אשף התקנת שרת ראשון (#910, חלק 1)** — שירות HTTPS זמני על 8081, שישה מסכי RTL לפי המוקאפים המאושרים, בחירת תפקיד ורשת ניהול, hostname וחשבון `admin`, החלה עם פלט חי ושער `verify-boot-payload`, טביעת TLS והעברה לקונסולה. ה-ISO מפעיל את האשף אחרי בניית ה-initrd במקום להריץ את המתקין ללא מפעיל; סיסמת המנהל עוברת ב-FD ולא ב-argv.
- **מסך השרת הפיזי DCUI על tty1 (#910, חלק 2)** — ממשק curses אנגלי 80×25, מסך מצב לקריאה, F2 מוגן בסיסמת `admin` לרשת ניהול/איפוס/שירותים/TLS/אשף, ו-F12 עם הקלדת hostname. שינויי רשת משתמשים במסלול הקונסולה ובחלון ההחזרה של 60 שניות; יחידת systemd עצמאית ממשיכה לעבוד גם כשהשרת למטה.

### תיעוד
- README: "מה מנהל הרשת מגדיר בסוויץ' ההפצה" — וילן, port security, IGMP querier, DHCP snooping, לא 802.1X (נדב 19/09: הכבל אינו של הקוד; #1079).

## [v0.50.1] - 2026-09-19

### תוקן
- **הגואי: שעון קבוע ב-`--png`** — שני רינדורים משני צדי דקה נבדלו ב-9 פיקסלים והפילו `test_class_deploy_switch` אקראית (נתפס בגייט br). על המסך האמיתי השעון רץ.

### תיעוד
- **מוקאפי אשף ההתקנה וה-DCUI (#910)** (Fable; נדב 19/09): 6 שלבים, רק רשת הניהול, "שרת ראשי"/"שרת משני", אפס SSH; 5 מסכי DCUI ב-ASCII (`docs/design/dcui/`, פרטי); `console-redesign/install.md` עם 4 שאלות לנדב.
- **README — "רשת ופורטים" בלי ההשוואה ל-FOG/Clonezilla** (נדב 19/09), מיושר ל-`ports.py`: 5900 מוניטור, SSH לתחנות ככלי טכנאי, "אין SSH על שרת הייצור" (#1148), טווח המולטיקאסט 9000–9001 גם בטבלת החסימה.

## [v0.50.0] - 2026-09-19

### נוסף
- **ISO של המתקין — דביאן 13 + ImageCtl, offline, BIOS+UEFI/Secure Boot** (#1139, לפי R25/R57–R63; Opus): `tools/iso/` — `packages.txt` (איחוד כל רשימות החבילות, נאכף ב-`test_iso_build`), `make-pool.sh`, `preseed.cfg` (מוחק את הדיסק הראשון שאינו USB, בלי שאלות), `late-command.sh`, `firstboot.sh` + יחידת systemd (בונה שני initrd ומריץ את המתקין עם `--servers-if` בלבד — רשת ההפצה מהקונסולה, #1088), `build-iso.sh`, `test-iso.sh` (QEMU/OVMF). תפריט ה-ISO: "Install ImageCtl" / "Install ImageCtl Secondary" (`imagectl.role=secondary`), בלי טיימר. **בלי `openssh-server`** — SSH אינו חלק מהמוצר (נדב 19/09). נבנה והותקן מקצה לקצה ב-QEMU עם Secure Boot במעבדה; Hyper-V/ברזל — עדיין לא. `docs/guides/server-install.md` §"התקנה מ-ISO".
- **הגואי הקטן (מחשבי בנייה/שיכפול) בשפת העיצוב של הקונסולה, על כל המסך** (#1090; Codex gpt-5.6-sol + Opus): `theme.c` קורא את טוקני `design-tokens.css` אחד-לאחד (בהיר מ-`:root`, כהה מ-`:root[data-theme="dark"]`), header 48 כמו ה-app-shell, שורת סטטוס 36 עם מקשי הקיצור, כניסה כמו הקונסולה, תפריט 3/4 עמודות, חדר 6/4 עמודות עם פס לכל דיסק, משכפל — 3 כרטיסים על כל הגובה + SMART 2×3 בעברית, שחזור עם גריד אימג'ים ואישור בשם המכונה, ו-`SCREEN_STANDBY` חדש עם חיווי hello (`hello_age=`/`hello_rc=` בקובץ ה-state — interfaces). ‏R44: שורה בלי `
` נדחית, חריגה מ-`MAX_*` מדווחת, mtime > 10 שניות = "הסוכן לא מעדכן מצב". כפתור "כלים" נשאר מאחורי `menu_tools` (v1 כבוי). `test_cloner_gui`/`test_native_gui_theme` לעיצוב החדש.

### תוקן
- **‏#1150 — מסך הגדרת ה-MFA בלי QR** (נדב 19/09, מעבדה; Opus):
  ‏`POST /me/mfa/setup` מחזיר גם `svg` — QR של ה-`otpauth_url` inline דרך
  ‏`qrcode.image.svg.SvgPathImage` (‏interfaces §MFA). ‏`python3-qrcode` (דביאן
  13: 8.2) נוסף למתקין ול-`requirements.txt`. כשהחבילה חסרה: ‏`svg: ""`, יומן
  ‏`mfa_setup` "python3-qrcode חסר בשרת", והקונסולה מציגה הודעה אדומה במקום
  QR — לא שקט ולא קריסה של הכניסה. ‏`?v=` 9.6.

## [v0.49.0] - 2026-09-19

### נוסף
- **מסך חדר השיכפול: זמן שעבר, קצב, הערכת סיום ו-"עודכן לפני N שניות"** (#410; Opus): `room.py:_pace` — `rate_bps`/`eta_s` לכל מגירה, `started_at`/`elapsed_s`/`rate_bps`/`eta_s` לסבב (`None` ≠ 0); `roomdraw.sh` (Elapsed/Rate/ETA + Updated), ‏`roomflow.sh` רענון אוטומטי (`read -t`), הגואי הנייטיבי מרענן כל שנייה. ‏interfaces §2–§3.
- **"מגירות=0" מבחין בין "לא חוברו דיסקים", "אין פורטי SATA בקושחה" ו-"לא נבדק"** (#402; Opus): עמודה `net_devices.disk_probe` מה-hello, מוחזרת ב-`/net`, `/machines`, `/room`; הקונסולה מציגה את הסיבה במקום "0 דיסקים".
- **רשומת Boot#### לווינדוס המשוחזר על UEFI** (#433; Opus): `efibootmgr` ב-initramfs, ‏`agent/lib/bootentry.sh` נטען מהסוכן ורץ מ-`stage_drivers` — יצירה בלבד (`-C`, לא מקדים את ווינדוס ב-BootOrder), קריאה חוזרת, `BootNext` פעם אחת; בלי efivars = `skipped: no_efivars`. כשל = `done` עם שגיאה, לא `failed` (אחרת לולאת שחזור, #856). ‏interfaces §5, §12.
- **מסך GRUB לדיסק המקומי מבחין "אין דיסק" מ-"אין מערכת על הדיסק"** (#416; Opus): `chain_local` עם `probe --driver (hd0)` ו-`ls` על המסך; 5 פירורי `LOCAL_STEPS` ב-`boot/trace.py` (`local-no-disk`/`local-search-empty` ב-`/api/console/net`).

### שונה
- **סבב `running` יתום בעליית השרת → `failed` בשם** (#411, הכרעת נדב 06/09; Opus): `server/reconcile.py:reconcile_on_start` — סבב מולטיקאסט בלי משדר חי: חברים לא-סופיים `failed` ("השרת עלה מחדש — המשדר אבד"), הסבב `closed`, יומן `session_orphaned`; קליטה `running` → `failed`, או `done` אם המניפסט כבר בספרייה. תחת `_write_lock`+`writing` (#54).
- **מחשב שיכפול = Legacy BIOS כדרישת רכש** (#391, #419; Opus): `docs/imagectl-spec.md`, טקסט מסך ה-Legacy ("Only the BIOS boot order keeps them from booting…") בשני העותקים, צ'קליסט התקנה ב-`docs/guides/server-install.md`.
- קונסולה `?v=` 9.5.

### תוקן
- **#1149 — המתקין נפל בכל הרצה, גם `--dry-run`: `IMAGECTL_STORAGE_ARGS: unbound variable`.** הערה בתוך heredoc לא-מצוטט (`override.conf`, מאז #734) הכילה
  `$IMAGECTL_STORAGE_ARGS` מילולית, ותחת `set -u` זה כישלון. נמצא בהתקנה
  מ-ISO (#1139) ב-QEMU. ‏`\$` מוברח, ו-`tests/test_installer_heredocs.py` בודק
  סטטית שכל משתנה שמורחב בתוך heredoc לא-מצוטט מוגדר בסקריפט.
- **`tools/build_initramfs.sh`: קובץ חסר עוצר את הבנייה, ושתי בניות = אותם
  בייטים** (#1125, סקירה R33; הדפוס של #33/#78/#84). ארבעה מקומות שבהם
  קובץ חסר נבלע ויצא 0: הלודר ו-`libnss_*` (`cp … 2>/dev/null || true`),
  `modules.order`/`modules.builtin` (`|| true`), תת-עצי `MODULE_SUBDIRS`
  (`if [ -d ]`) ו-`FIRMWARE_DIRS` (`if [ -d ]`) — כולם נאספים ונקראים בשם,
  ‏`exit 1`. אין רשימת "אופציונליים": כל 20 העצים קיימים בקרנל דביאן 13
  (נמדד). האריזה reproducible (מזין #1078): `find -print0 | LC_ALL=C sort -z
  | cpio --reproducible | gzip -9n`, וכל mtime מוצמד ל-`SOURCE_DATE_EPOCH`
  (‏`--source-date-epoch`, הסביבה, או `git log -1 --format=%ct`; בלי אף אחד
  — עצירה, לא `date`). ‏dlopen ל-GUI נמדד ולא הונח: 0 טעינות דינמיות
  ברינדור 32 מסכים ב-chroot — אין מה להוסיף. `tests/test_build_initramfs_gates.py`.
- **המשך R27/R47 — רשת ההפצה מהקונסולה, המתקין וסקריפט השדרוג** (#1121, #1131; Opus):
  `deploy_net.complete()` apply→commit (כשל = 500, שום דבר לא נרשם, ניסיון חוזר עובד);
  nftables מהקונסולה דרך candidate והחלפה אטומית; יחידת restart ייחודית; DHCP מלא רק על
  כרטיס ההפצה אחרי `source=console` (409) + נעילה; `ipv4_of` scope global/לא deprecated;
  הדוגם שורד חריגה, rebind עם אסימון דור. המתקין: חומת אש **אחרונה** עם החזרה בכשל,
  `write_file` אטומי עם גיבוי תמיד, "כבר מותקן" + `--force`, רשת הפצה מהקונסולה נשמרת
  בהרצה חוזרת, סיסמה ב-fd 3, סינון שמות כרטיסים. `server-upgrade.sh`: סבב פתוח, אימות
  אחרי restart (`is-active` + `/health/live` בגרסה + payload) ו-rollback לתג הקודם עם
  `failed` ב-DB. חדש: `GET /api/console/health/live`, `install/console-live.sh`. interfaces §19, §28.

## [v0.48.1] - 2026-09-19

### שונה
- **אזהרה אדומה לפני כיבוי של כל פורט עם מתג, לא רק 69** (נדב 19/09; Opus):
  `ports.WARNINGS_HE` + `warning_for()`, ‏`/health` נושא `warning_he` בכל שורת
  מתג (‏interfaces §16), והקונסולה מציגה אותה (`data-testid="port-warning"`)
  בשני נתיבי הכיבוי — הקלדת שם ו-API. ניסוח אחיד "כיבוי X עוצר את…".

### תוקן
- **‏#1120 (R44) — ‏MFA:** ‏`/login/mfa` מוגבל-ניסיונות, ‏challenge חד-פעמי,
  סיסמה חדשה מבטלת את כל ה-sessions, תקרת 128 לקוד.
- **‏#1122 (R45) — ערוץ בין-שרתי:** תקרת זמן ל-handshake, אימוץ תעודה
  מחודשת על אותו מפתח, סיבת סגירה למנהרה, גוף לא-תואם נדחה בשם.
- **‏#1123 (R47) — אחסון:** סיסמת SMB לקובץ credentials במקום ל-fstab,
  כתיבת fstab אטומית, validation לשמות רשת, ו-`connected` רק אחרי
  fstab→mount שהצליחו.

### אבטחה
- **‏#1129 (R43/R48) — `esc()` וגרשיים, ואישור כוח במוניטור בשרת.**
  `esc()` בקונסולה היה `textContent→innerHTML`, שממיר רק `&<>` — ו-esc()
  משמש ב-67 attributes; ערך עם `"` (שם שיתוף SMB/NFS מסריקה, IQN, LLDP)
  סגר את ה-attribute. עכשיו replace מפורש לששת התווים, ומזהי שרת בתוך
  `onclick="fn('…')"` עוברים `encodeId`+`decodeURIComponent`. ‏`?v=` 9.4.
  במוניטור: הפעלה-מחדש/כיבוי עוברים ב-`POST /monitor/{mac}/power`
  (+ דרך משני) עם `confirm` מול השם **מהטבלה** — לא `?name=` מהכתובת ולא
  ‏JS; הגשר מסרב ל-ClientCutText מהדפדפן (4403) ומעביר בגבולות הודעה;
  ‏Origin זר → 4403 לפני accept; יומן `monitor_connected`/`monitor_closed`/
  `monitor_power`; 10 דק' בלי תעבורה → 4408 ושחרור המנעול; תקרות ל-RFB
  בדפדפן (מלבן ≤32MB ובתוך המסך, ServerCutText ≤64KB, חוצץ ≤64MB).
  ‏interfaces §14.

### תיעוד
- README: 8080 בלבד גלוי (לא הקונסולה), התקנה עם `--servers-if` ובלי הפצה,
  הקונסולה על וילן השרתים (R56). 21 תשובות נוספות של הצי (R43–R63, כולל
  גל ה-ISO) ב-`docs/research/answers/` (פרטי).

## [v0.48.0] - 2026-09-19

### שונה
- **v1 יוצאת בלי ארגז הכלים** (הכרעת נדב 19/09; v1.1 = הכלים — #649, #1104,
  #928, ולכל כלי מוקאפ של החלון שלו לפני בנייה). דגל מהדורה `tools`
  ב-`server/capabilities.py` (ליד `classrooms`, #1081), `False`: הצומת
  "ארגז כלים" תחת תשתית והניתוב אליו נעלמים מהקונסולה, `GET /tools/catalog`
  ו-`PUT /tools/selection` עונים 404 בשם, ו-hello/`/state` נושאים `tools: false`
  → `guistate.sh` כותב `menu_tools=0` → הגואי הקטן אינו מצייר את כפתור
  "כלים" במחשב הבנייה. הקוד לא נמחק; `TOOLS = True` מחזיר הכול
  (‏interfaces §23).

### נוסף
- **פערי ה-API של העיצוב מחדש, חלק א'** (#968, #1000, #1017; Opus): `/me` עם `uptime_seconds` ו-`deploy_ip`;
  `severity` לכל רשומת יומן מ-`journal_he` (ההיוריסטיקה בצד הלקוח נמחקה); `folder` ב-`/tasks`;
  `POST /update/check` שומר `last_check`; `/health` נושא `X-Health-Checked-At`; `POST /storage-nodes/{id}/check`
  + `last_seen_at`/`last_error` מכל קריאה בין-שרתית — "ענתה לאחרונה" מזמן השרת. interfaces §29.
- **מתג ל-TFTP 69 בדף הפורטים** (#1013; Opus): `enable-tftp` עבר מקובץ המתקין לקובץ שהשרת מרנדר;
  אזהרה לפני הקלדת שם השרת: "כיבוי 69 (TFTP) עוצר את ה-PXE: מחשבי בנייה ושיכפול לא יעלו מהשרת".
  שרת קיים עם הקובץ הישן — "אין מתג" בשם, לא "כבוי" מזויף.

### תיעוד
- 22 סקירות ועיצובים של הצי החינמי (R21–R42) ב-`docs/research/answers/` (פרטי); 13 Issues מאומתים
  (#1120–#1128); `interfaces.md` §2 — בלוק `monitor_secret` כפול שנשאר ממיזוג #1077 הוסר.

## [v0.47.5] - 2026-09-19

### תוקן
- **הציבורי אדום על v0.47.4**: חמשת טסטי ה-evdev של #949 דורשים `/dev/uinput` (root);
  סמן pytest `uinput`, וב-`tests.yml` הם רצים בצעד נפרד תחת `sudo -E` עם אותו אינטרפרטר.
  במעבדה (root) — ריצה אחת כמו קודם.

## [v0.47.4] - 2026-09-19

### תוקן
- **מוניטור: הסמן עוקב 1:1 אחרי העכבר בדפדפן** (#949). ‏`monitor.c` יוצר
  התקן uinput **מוחלט** (‏`EV_ABS`, טווח = מידות הפריימבאפר) במקום עכבר
  יחסי, ו-`native-gui` ממפה התקן מוחלט בלי `BTN_TOUCH` ישירות לפיקסלים
  בלי להסתיר את הסמן. "העכבר קופץ" על מחשב הבנייה (17/09) — הסמן של
  הגואי הצטבר בנפרד מהמיקום שהדפדפן שלח.

## [v0.47.3] - 2026-09-18

### שונה
- **ריצה מלאה בגייט המעבדה מריצה גם את סימולציית הקצה-לקצה** (`lab-run-tests-remote.sh`),
  אחרי pytest ירוק — הפרצה שהולידה את v0.47.2 נסגרה. ריצה ממוקדת נשארת pytest בלבד.

### תוקן
- `test_port_listeners`: המתנה לעליית מאזין 15 ש' ולא 5 — runner עמוס של GitHub (3.12)
  עבר את 5 ונפל "timed out waiting"; עדיין נופל בקול על תלייה אמיתית.

## [v0.47.2] - 2026-09-18

### תוקן
- **סימולציית הקצה-לקצה** (`tools/e2e_simulation.py`, רצה רק ב-CI הציבורי) נשברה
  בשקט בשלושה מקומות מאז #1073/#1085: סיסמה שלא לפי הנוהל, admin שנדרש לרישום
  MFA, ו-deploy שנדחה בקונסולה. עכשיו היא עוברת אותם כמו דפדפן — רישום MFA
  ב-HTTP (TOTP), deploy נכנס דרך הקיוסק ונבדק כ-403 בשם בקונסולה, מטריצת
  ההרשאות לפי #1073. 132 ✓ במעבדה ובתחנה.

## [v0.47.1] - 2026-09-18

### תוקן
- **הציבורי היה אדום** (v0.46.0/v0.47.0): `nft -c` פותח netlink גם בבדיקה יבשה ודורש
  CAP_NET_ADMIN — ה-runner של GitHub אינו root; במעבדה (root) לא נראה. בלי root → `sudo -n`,
  בלי שניהם → דילוג בשם (לא "עבר"). וגם SC2120 במתקין (`list_nics` עם ארגומנט מת, #1088).

## [v0.47.0] - 2026-09-18

### נוסף
- **כרטיס וילן השרתים = לקוח DHCP, ורשת ההפצה מוגדרת מהקונסולה** (#1088; הכרעת נדב
  18/09): `--console-host` (וגם `--interserver-host`) מקבל **שם כרטיס** — השרת פותר
  את הכתובת בעלייה ו**מאזין מחדש** כשה-lease מחליף אותה (דוגם כל 10 ש', יומן
  `bind_address_changed`; בלי כתובת עדיין — loopback בלבד עד שתגיע). המתקין שואל
  קודם על כרטיס השרתים (DHCP ברירת מחדל, `hostname` באופציה 12; סטטי = בחירה),
  ועל כרטיס ההפצה — **או "לא עכשיו"** (ברירת המחדל במסירה): אז `IMAGECTL_URL` ריק,
  dnsmasq כבוי, grub.cfg לא נכתב וחומת האש פותחת רק את וילן השרתים. השרת עולה
  במצב "רשת ההפצה לא הוגדרה" (סוכן וקיוסק על 127.0.0.1; שורת בריאות + הערה בדף
  הרשת), וההדלקה הראשונה של DHCP מהקונסולה — אחרי כתובת סטטית על הכרטיס, שנאכפת
  ב-409 — **משלימה את ההתקנה**: רושמת `deploy:interface`/`deploy:url`, כותבת
  grub.cfg, מפעילה dnsmasq, מחוללת מחדש את חומת האש עם הכרטיס ומאתחלת את השרת.
  `GET /api/console/net/deploy`; שורת בריאות "כתובת השרתים: … (DHCP, פג ב-…)"
  מקובץ החכירות של dhclient. תעודת הקונסולה — SAN של הכתובת הנוכחית + שם המארח,
  ואינה מתחדשת בחילוף כתובת (תקפה לפי השם). pairing לפי FQDN — מאומת שהיה כבר
  אפשרי (הפין הוא SPKI, בלי כתובת). `docs/architecture/interfaces.md` §28.
- **ארגז הכלים נארז לפי הבחירה בקונסולה** (#1050, PR #1103; Opus): `build_initramfs.sh
  --tools-selection <קובץ>` מכניס ל-initrd רק את הבינארים של הכלים שסומנו בדף
  "ארגז כלים" (`agent/lib/toolbins.sh` — 25 מזהים → בינארים; מזהה זר עוצר את
  הבנייה). בתחנה הבחירה היא רשימת-היתר גם ל-`tools_list` וגם ל-`tools_run`;
  בלי קובץ בחירה — אין כלים (fail closed). מודולי d2/d4/d5/d6 גוזמו לקטלוג
  (‏40 כלים הוסרו, 9 נותרו); d3 (רשת) לא מוזג — אין לו כלי בקטלוג. תוקן: המסגרת
  לא העבירה את שם המחשב למודול — כל כלי rw/destroy נכשל rc 3. 16 מזהים נארזים
  אך עדיין בלי מודול הרצה — #1104.

### תוקן
- `test_cloner_gui` בנה את הגואי מרשימת מקורות קשיחה בלי `screens_tools.c`
  (9 כשלי לינקר בגייט); עכשיו `$(make -s print-gui-src)` כמו `test_headless_framebuffer`.
- טסטים שקיבעו `imagectl-agent == 300` (‏#1048/#1049/#1050) → `<= 300`; טסטי #1088
  עם סיסמה שאינה לפי נוהל #1085.

## [v0.46.0] - 2026-09-18

### נוסף
- **מסכי הכניסה החדשים** (#1085 שלב ב', PR #1098; Grok 4.6 התחיל, Opus השלים):
  חמישה מסכים לפי המוקאפ המאושר (`login-mockup-2026-09-18.html`) — כניסה בסגנון
  vSphere, החלפת סיסמה כפויה ל-`admin` הראשון, רישום MFA (URI + סוד להקלדה + 8
  קודי גיבוי), קוד אימות עם "זכור את הדפדפן 7 שעות", ושגיאות בעברית. הכניסה עברה
  לדלגציה על `#login` (רגרסיה שנתפסה ב-`branches_page.test.cjs` ותוקנה).
- **גריד הקלונרים** (#1033, PR #1097; Fable): מלבן אנכי למכונה, דיסקים מוערמים לפי
  SATA (דיסק 1 למעלה), שתי שורות לתיבה (`דיסק N` + GB) והשאר ב-tooltip; 12 מכונות
  × 3 דיסקים נכנסות ב-1440px בלי גלילה אופקית. רכיב משותף לאובייקט הקבוע ולחדר הסבב.
- **משיכת אימג' מהמשני אל הראשי (pull)** (#1071; Grok 4.6): יזום מקונסולת הראשי דרך
  8443 הקיים — המשני רק עונה `GET`; sha256 מאומת לפני הכניסה לספרייה, `id` קיים →
  409. משלים את הדחיפה ראשי→משני; **המשני לעולם אינו יוזם**.

### אבטחה
- **SSH בתחנות** (#1080/R20; Grok 4.6): dropbear נקשר ל-`$IP:22` של וילן ההפצה ולא
  ל-`0.0.0.0`; טביעת מפתח ה-host (ed25519) נשלחת ב-hello, נשמרת מגורסת ונכתבת
  ל-`<data_dir>/ssh/known_hosts` (אטומית — tmp + replace, ממצא סקירת Nemotron-3
  Ultra); כל SSH שהשרת פותח לתחנה רץ עם `StrictHostKeyChecking=yes`. בכרטיס המכונה:
  SHA256 מקוצר; שינוי באותו אתחול — כתום, מפתח חדש מאיתחול — אפור.

### תוקן
- `test_netprobe`/`test_probe` קיבעו `imagectl-agent == 300`; הקיר הוא `<= 300`
  (הנורה 280, #483).

## [v0.45.0] - 2026-09-18

### נוסף
- **כניסה כמו באלפון + MFA** (#1085 שלב א' + #1075, PR #1099; Grok 4.6): ההתקנה יוצרת
  `admin`/`admin` עם **החלפת סיסמה כפויה** במסך הראשון (כל API אחר 403 עד אז);
  נוהל סיסמאות מאלפון (≥8, אותיות, ספרות, תו מיוחד — הודעות בעברית), שם משתמש
  ייחודי ללא רגישות לאותיות; **MFA (TOTP, RFC 6238 ב-stdlib) חובה לכל admin שאינו
  המקומי** — מופעל בכניסה הראשונה (URI + סוד להקלדה, 8 קודי גיבוי), כניסה
  דו-שלבית, "זכור את הדפדפן 7 שעות"; ה-admin המקומי — בלי MFA, ניתן לשינוי
  סיסמה ולהשבתה; **הגבלת ניסיונות** (5 → השהיה, 10 → נעילה 15 דק') וביטול
  sessions; הקיוסק/מחשב הבנייה — סיסמה בלבד. המסכים החדשים — בגל הבא.
- **v1 בלי כיתות** (#1081, PR #1100; Grok 4.6): `capabilities.classrooms=false` קבוע —
  "כיתות" נעלם מהעץ, מלשונית המחשבים, מהתרשים, מטפסי הרישום ומתפריט מחשב
  הבנייה. v2 מדליק את הדגל. הקוד לא נמחק.

### אבטחה
- **המוניטור** (#1077/R20-F4, PR #1101; Grok 4.6): 5900 מקבל חיבור **רק מכתובת
  השרת**; אימות **אתגר-תגובה HMAC-SHA256** (`agent/hmac_sha256.c`) במקום שליחת
  הסוד; סוכן ישן (סוד גולמי) מסורב בקול; הסוד מתחלף אחרי כל חיבור; ברירת המחדל
  כבוי ("הדלקה חושפת 5900 על וילן ההפצה"). HMAC ב-C אומת מול וקטור פייתון על gcc.

## [v0.44.0] - 2026-09-18

### נוסף
- **דף "אחסון" תחת תשתית** (#1066 שלב ב', PR #1091; לפי המוקאפ שנדב אישר): רשימת
  מיקומים (מקומי / NFS / SMB / iSCSI) עם ארבעה מצבים — מחובר · לא נגיש · מנותק ·
  לא נבדק; "הוסף מיקום" → סוג → טופס עם "סרוק" ו-"בדוק חיבור" ("שמור ועגן" נדלק
  רק אחרי בדיקה מוצלחת); iSCSI בשני שלבים (פורטל → גילוי → IQN → התחברות; ואז "מה
  על הדיסק": עיגון בלי פירמוט / פירמוט בהקלדת ה-IQN / לא נקרא = בלי פירמוט);
  מגירת ניתוק; שורות בבריאות; אימג' על מיקום לא נגיש מסומן "לא זמין".
- **ערכת נושא לפי משתמש, נשמרת בשרת** (#1093, PR #1095; Grok 4.6): ברירת מחדל
  "לפי המערכת"; בחירה מפורשת (בהיר/כהה) נשמרת במשתמש ומוחלת בכל דפדפן שבו הוא
  נכנס; המתג בכותרת — מערכת → בהיר → כהה; לפני הכניסה — לפי המערכת.

## [v0.43.0] - 2026-09-18

### נוסף
- **מודל התפקידים ל-v1** (#1073, PR #1087): למשתמש הפצה **אין ניהול וובי** — הכניסה
  לקונסולה מסורבת ("משתמש הפצה עובד ממחשב הבנייה"), וכל נתיב ניהול חסום גם עם
  עוגייה מהקיוסק; במחשב הבנייה הפצה מקבל בדיוק שלוש פעולות — שיכפול למשכפלים
  מאימג' בשרת · שיכפול ישיר מהדיסק · **שחזור אימג' לדיסק הזה** (חדש: `selfrestore.sh`,
  אישור בהקלדת שם המכונה, רק מספריית השרת הזה) — ו-admin גם קליטה; "כיתה" מוסתר.
  #988 כללים 2/4 בוטלו. WoL למכונה/קבוצה — admin בלבד.
- **חומת אש לפי וילן במתקין** (#1074/R20-F1, PR #1084; Grok 4.6): `install/nftables-rules.sh`
  → `/etc/nftables.conf` (policy drop; הפצה: 67/69/8080/8082/מולטיקאסט; שרתים:
  8081/22; 8443 רק במשני וממקור הראשי; forward drop), `nft -c -f` לפני הפעלה,
  `--no-firewall`; הסוכן/קיוסק/TFTP קשורים לכרטיס ההפצה (0.0.0.0 רק במפורש);
  שורת "חומת אש" בפורטים ובבריאות. שדרוג של שרת קיים **אינו** מפעיל.
- **מיקומי אחסון — שלב א' (שרת)** (#1066, PR #1086; Grok 4.6): תיקייה / NFS / SMB /
  iSCSI כמיקומי ספרייה; hooks מוזרקים; יצירה רק אחרי "בדוק חיבור"; פירמוט מאחורי
  הקלדת IQN, דיסק שלא נקרא לא מפורמט; מנטר 60ש'; אימג' על מיקום לא נגיש = "לא
  זמין" וסבב מסרב; בריאות; המתקין מביא `open-iscsi nfs-common cifs-utils`. הדף — בגל הבא.

## [v0.42.1] - 2026-09-18

### שונה
- **תרשים הרשת לפי מודל האתרים** (PR #1070): הוילן "ניהול — קונסולה" → "שרתים —
  קונסולה", "בין-שרתים" → "שרתים — בין-שרתי"; השרת המשני מוצג "דרך FW · 8443
  בלבד" עם קו מקווקו — חיפה מאחורי FW משלו, הראשי יוזם.

### תיעוד
- **חוקי חומת האש בין האתרים** (`docs/architecture/interfaces.md` §18): ת"א — יוצא 8443 אל
  חיפה בלבד; חיפה — נכנס 8443 מהראשי בלבד; 8081/22 לא נפתחים בין האתרים;
  pairing מקומי. הסטייה במעבדה (FW2 מנתב פנימה) מתועדת — לתקן ב-ESXi.
- מחקרים: R19 (חיבור אחסון ב-vCenter/Proxmox/TrueNAS, #1066) ו-R20 (ביקורת
  אבטחת הפורטים, Codex GPT-6 Astra → #1074–#1080, כולם v1); מוקאפ "אחסון" אושר.

## [v0.42.0] - 2026-09-18

### נוסף
- **מתג ופורט בקיר, ובדיקת כבל — בכרטיס המכונה** (#1048, PR #1067; Grok 4.6):
  `agent/lldpsniff.c` (C יחיד, raw socket) מאזין 35ש' לפריים LLDP ומדפיס JSON
  (מתג, פורט, תיאור, TTL) — בלי `lldpd`; `agent/lib/netprobe.sh`: בדיקת כבל
  (`ethtool --cable-test`) **רק כשאין קישור**, LLDP, מטמון 15 דק' והפעם הראשונה
  ברקע. השרת שומר בתוך `machine_probe`; חיווי אדום לכבל פתוח/קצר; מתג שלא
  משדר = "לא נקלט", לא תקלה. הכרעת נדב: "זה חלק מהשרת, לא כלי לתכנאי".

### תוקן
- **תרשים הרשת — הטקסט גלש מחוץ לתיבות על הקווים** (#1064, PR #1065): `<text>`
  של SVG → `foreignObject` עם ellipsis ו-tooltip; `bind: SSH 22 · HTTP 8080/8082`;
  כתובות עד 2 + `+N`. אומת ב-1366/1100/375 ובמצב כהה.
- `lldpsniff`: בייט לא-ASCII בשם מתג מקודד `\u00xx` — אחרת ה-hello כולו נדחה.

### נוסף
- **כבל ומתג+פורט בכרטיס המכונה** (#1048): הסוכן מריץ `ethtool --cable-test`
  רק כשאין קישור (הבדיקה מנתקת), ומאזין לפריים LLDP אחד (`imagectl-lldpsniff`,
  timeout 35 שניות, ברקע כדי שה-hello הראשון לא יתעכב). מגיע ב-hello כ-
  `netprobe` ונשמר באותה שורת `machine_probe`. כבל פתוח/קצר הוא שער אדום;
  מתג שלא משדר אינו תקלה. בכרטיס: "מתג ופורט" ו"כבל", שלושת המצבים.

## [v0.41.1] - 2026-09-18

### תוקן
- **הציבורי אדום מאז v0.40.0** (PR #1062): `tests/test_tools_catalog.py` (ציבורי)
  קרא את `docs/tools/` והמחולל (פרטיים) — פעם שלישית ביום של אותו דפוס
  (המוקאפ של #828 ב-v0.39.0). הטסט פרטי, ו**שומר חדש**: כל נתיב-בריפו
  שטסט ציבורי נוקב חייב להיות ציבורי.

## [v0.41.0] - 2026-09-18

### נוסף
- **"בריאות המכונה" בכרטיס המכונה** (#1049 שלב ב', PR #1059): השרת שומר את
  ה-`probe` של הסוכן בטבלת `machine_probe` מגורסת (שורה חדשה רק כשהתוכן
  השתנה; שדות נדיפים — שעון, טמפ', מוני רשת — מעדכנים במקום), חושף ב-
  `GET /api/console/machines` (‏`probe`, `probe_seen_at`, `probe_verdicts`)
  ומציג 11 שדות בשלושה מצבים (נמדד / לא נבדק / לא הצלחנו לבדוק). **שישה
  חיוויים** — על סוללה · שעון CMOS סוטה (סוללת BIOS, מחשב 1 15/09) · NVMe
  (media errors / בלאי ≥90%) · קריסה באתחול הקודם · כפילות IP · שגיאות CRC —
  בכרטיס ובעמוד הבית. **מציגים בלבד**; עצירת סבב = הכרעה נפרדת.

### תוקן
- `machines_page.test.cjs` — "נראו ברשת היום" תלוי בשעון UTC בין 00:00–03:00
  (PR #1060; נפל במעבדה 02:35).

## [v0.40.1] - 2026-09-18

### נוסף
- **הסוכן נושא "בדיקת מכונה" (`probe`) ב-hello** (#1049 שלב א', PR #1057; Grok 4.6):
  חשמל/סוללה, סטיית RTC, מעבד+מיקרוקוד+פרצות, זיכרון (DIMMs/ECC), טמפרטורות,
  סטטיסטיקת NIC + כפילות IP, PCI בלי דרייבר, lockdown/taint, pstore, מפתח
  OEM, NVMe/SMART, הצפנה. כל שדה: נמדד · `null` (לא בדקנו) · `error`. במטמון
  `$RUN_DIR` עם `PROBE_TTL` — hello נשאר זול. השרת עדיין אינו שומר (שלב ב').

## [v0.40.0] - 2026-09-18

### נוסף
- **דף "ארגז כלים" תחת תשתית** (#649, PR #1052) — 25 כלים לאיש IT ב-3 קבוצות
  (מחיקה לפני מסירה · ווינדוס נעול · שחזור קבצים), נבחרו מ-160 מועמדים ב-11
  מקורות אחרי סיווג "מובנה מול כלי" (‏`docs/tools/`). לכל כלי ☐ למחשבי
  בנייה/שיכפול ו-☐ למחשב תלמיד, סיכון (ro/rw/destroy), גודל עם מקור, "סמן
  את המומלצים". השמירה (admin) ב-`settings` וב-`<data_dir>/tools-selection.json`;
  ‏`GET /tools/catalog`, ‏`PUT /tools/selection` (‏interfaces §23). האריזה
  לפי הבחירה — #1050.

## [v0.39.2] - 2026-09-17

### תוקן
- **הסוויטה הציבורית ביטלה את עצמה בשקט** (PR #1054): `timeout-minutes: 15` מול
  4,208 טסטים (~18 דק') — ארבע ריצות היום הסתיימו `cancelled`, שאינו אדום
  ולכן לא נתפס. התקרה 35 דק'.
- **main אדום אחרי #1045** (#1051, PR #1053): `docs/tools/` ו-`docs/research/
  tools-fleet-0917/` לא סווגו במניפסט הפרסום.

## [v0.39.1] - 2026-09-17

### תוקן
- **הציבורי אדום ב-v0.39.0**: `tests/test_native_gui_theme.py` (ציבורי) קורא את
  המוקאפ `docs/design/native-gui-mockup-2026-09-13.html` שסווג פרטי ב-v0.39.0.
  המוקאפ הוא המפרט שהטסט מאמת מולו את `theme.c` — נוסע איתו לציבורי.

## [v0.39.0] - 2026-09-17

### נוסף
- **מסכי מחשב הבנייה והמשכפל לפי המוקאפ של נדב (13/09)** (#828, PR #1035) —
  ה-GUI המקורי (`native-gui/`) מיושר לעיצוב החדש: מסכי חדר, כיתה, משכפל
  ושחזור (`screens_room/class/cloner/restore.c`), טסטים לפריסה ולערכת הצבעים.
- **דף הרשת בעיצוב החדש — גל 8 של #954** (PR #1040): תרשים, "חיבורים
  פיזיים" (כרטיס NIC מאוחד: בפועל מול מוגדר, פער, DHCP מהמצב החי) ו"רשת
  הפצה"; דרישות #761 נשמרו, הטסטים הותאמו למיקום החדש.
- **צומתי-האב בעץ (כיתות / בנייה / שיכפול) פותחים דף מחשבים ממוקד לתפקיד**
  (PR #1030) — בלי הלשונית "נראו ברשת"; כפתור המוניטור הוסר משורות/כרטיסים
  ונשאר רק בדף המוניטור (הכרעת נדב 17/09).

### תוקן
- **כיבוי מחלון המוניטור דורך Wake-on-LAN לפני `poweroff`** (#1027, PR #1031) —
  `monitor.c` קרא ל-`poweroff -f` ישירות ועקף את `arm_wol`; מכונה שכובתה
  מהמוניטור לא התעוררה.
- **ליטוש הקונסולה** (#1032, PR #1037) — שורות אינן זזות/גדלות ב-hover
  (בלי layout shift), שורת הסינון באותו מקום בכל הדפים (מחשבים, יומן),
  כפתורים כפולים הוסרו.
- **רשימת bind בדף הפורטים** (PR #1034) — שורה לכתובת, link-local ו-`[::1]`
  מקופלים ל-`+N`; טבלת TFTP לא מותחת את הדף לגלילה אופקית.
- **טסטים על מבנה ישן**: רשימת מקורות ה-GUI מ-`make print-gui-src`;
  `docs/design/native-gui-*` מסווג במניפסט הפרסום.

## [v0.38.1] - 2026-09-17

### תוקן
- **הבדיקה העצמית לא רושמת `unknown_mac` ביומן** (#1007, PR #1025) — כל כניסה
  לקונסולה רשמה "מכונה לא רשומה 00:00:00:00:00:00" מהבדיקה של השרת על עצמו;
  `record_journal=not probe` לצד `record_seen` (#976). מכונה זרה אמיתית — עדיין
  נרשמת.

### אבטחה
- **שאריות שומר הזהות** (#1012, PR #1026): `PUT /capture/<task>/files|manifest`
  ו-`GET /agent/state|drivers?mac=` מאחורי `identity_gate`; הקיוסק לא מבקש עוד
  מניפסט מלא (שדות מחיצת המערכת מ-`/api/console/images`, המניפסט נשאר סגור
  לקיוסק); `/agent/groups`, `/boot/*` והורדת דרייברים — פתוחים במודע ומתועדים
  (§21).

שניהם נכתבו ע"י Astra (Codex, Sol) ואומתו ע"י המתאם. שער המעבדה ×2 (4097).

## [v0.38.0] - 2026-09-17

מה שהמפעיל רואה: **מתג הדלקה/כיבוי לכל פורט** שבאמת סוגר את המאזין, **דף
סניפים ושרת משני** מחדש — הגל האחרון של העיצוב מחדש (#954, 7 גלים) — ו**כיווץ
של דיסק עם D: אחרי C:**. וכל נתיבי הסוכן מאחורי שומר הזהות.

### נוסף
- **מתג לכל פורט בזמן ריצה** (#996, PR #1015): `PUT /ports/{id}` סוגר/פותח
  מאזין uvicorn בפועל (נמדד: bind מבחוץ מצליח אחרי כיבוי), נשמר ב-DB ושורד
  אתחול; 8080/8081 מאחורי הקלדת שם השרת, 8081 דרך 8081 → 409 בשמו; `/ports`
  עם `enabled`/`listening`/`bind`/`toggle`/`off_means` ושורות 67/8443/SSH×כרטיס;
  "כבוי" ≠ "לא מאזין" ≠ "לא נקרא". TFTP בלי מתג בכוונה (#1013). דף הפורטים
  לחוזה (PR #1020): מקור אחד לכל שורה, `bind` כרשימה, הקלדה לפי השרת.
- **סניפים ושרת משני** (#954 גל 7, PR #1019): טבלת סניפים עם חיבור **נמדד**
  (לא "בודק חיבור…" קפוא), העברות עם "נסה שוב", קבוצות; **רישום שרת משני**
  מהקונסולה (preview SPKI → קוד צימוד → enroll); שרת משני כאובייקט (KPI,
  note אדום, העבר אימג'/בדוק חיבור/השבת). פערי API ב-#1017. ‏`?v=7.9`.
- **כיווץ כל מחיצות ה-NTFS בקליטה** (#929, PR #1018): דיסק עם D: אחרי C:
  מכווץ — כל מחיצה במקומה (ntfsresize), בלי להזיז נתונים על דיסק הבנייה;
  היעד מקבל פריסה צפופה, `min_target_bytes` = סכום; שאלה אחת למפעיל עם
  הטבלה של כולן; החזרה של כולן בסדר הפוך גם אחרי כשל; רשומת #926 אחת לדיסק.
  `shrink.sh` פוצל (`shrinkplan.sh`, `shrinkoffer.sh`) — כולם מתחת ל-300.
  על היעד נמתחת האחרונה (D:) אלא אם בוחרים אחרת בפתיחת הסבב.

### אבטחה
- **שומר הזהות על שאר נתיבי הסוכן** (#997, PR #1011): login, pulls, sessions,
  disk-event, shrink-*, direct — אותה `identity_gate` של #855. `manifest`/
  `files`: זהות הפוכה — כתובת המקור → חכירה → MAC **רשום** (בלי שינוי בסוכן).
  שאריות ב-#1012.
- **נראות ראשי/משני לפי תפקיד** (#988, PR #1016): ארבעת כללי נדב כטבלה
  קבועה (52 תאים) — השרת כבר אכף; מתועד ב-`interfaces.md` §18.

אומת בשער המעבדה פעמיים (4081) + e2e.

## [v0.37.0] - 2026-09-17

מה שהמפעיל רואה: **הקונסולה ב-HTTPS** (תעודה עצמית, אישור פעם אחת בדפדפן),
**WoL למחשב בנייה/משכפל בודד** בכפתור, וחמשת הדפים הקטנים מחדש — מוניטור,
דרייברים, הגדרות, הרשאות, יומן (גל 6 של #954).

### נוסף
- **TLS לקונסולה** (#703 tracer 5, PR #1009): 8081 מוגש **HTTPS בלבד** —
  תעודה עצמית נוצרת פעם אחת ל-`<data_dir>/console-tls/` (מפתח 0600, SAN =
  `--console-host` + hostname); HTTP על 8081 לא מוגש. `--console-tls off`
  מותר רק על loopback (פיתוח/e2e). Cookie `Secure`; טביעת SHA-256 בשורת
  הסטטוס, ב-`/me` ובסיכום המתקין — משווים פעם אחת ומאשרים. 8080/8082/8443/
  5900 לא משתנים.
- **WoL למחשב בודד — הכפתורים** (#984, PR #1010): בכרטיס מחשב בנייה, בכרטיס
  משכפל (אובייקט וחדר), במגירה ובשורת קבוצה → `POST /machines/{mac}/wake`;
  "הער את כל הבנייה" → `groups/grp_BUILD/wake`; toast "נשלח (N)" — נשלח,
  לא התעוררה. #984 נסגר.
- **חמשת הדפים הקטנים** (#954 גל 6): **מוניטור** — טבלה, "פתח מוניטור"
  רק שם (הכרעת נדב) ורק כשמחובר; **דרייברים** — טבלת חבילות + כיסוי לפי
  מכונה (בנייה/שיכפול), מחיקה בהקלדת שם; **הגדרות** — עברית, שורה לכל
  הגדרה, שמור/בטל עד שינוי, כולל מתג זהות המכונה; **הרשאות** — טבלה אחת,
  המנהל הפעיל האחרון בגלוי, מטריצת "מה כל תפקיד רואה" מהקוד; **יומן** —
  סינון בדף, "עוד" עד 1,000. פערי API ב-#1008. ‏`?v=7.7`.

### תוקן
- `test_server_api` (#880) — מתג "הפצה לכיתות" נבדק במבנה מסך ההגדרות החדש.

אומת בשער המעבדה פעמיים (3997) + e2e.

## [v0.36.0] - 2026-09-17

מה שהמפעיל רואה: **מתג בכל שורה בדף הפורטים** (SSH/מוניטור עברו לשם),
**בריאות = בדיקות + עדכון**, ו**שומר זהות מכונה** — hello מכתובת שאינה של
חכירת ה-DHCP של ה-MAC נדחה (הכרעת נדב: "מוגן כבר ב-v1").

### נוסף
- **בריאות ושירותים** (#954 גל 5, PR #1001): טבלת בדיקות אחת בחמישה מצבים
  ("לא נבדק" אפור-כתום, לעולם לא ירוק), לולאות אתחול מקובצות, כרטיס גרסה
  ועדכון (בדוק / החל בהקלדת שם השרת / חזור). המתגים יצאו מכאן.
- **רשת › פורטים** (גל 5): טבלה אחת — שירות, פורט, מי מתחבר, כרטיס, מצב
  נמדד, **מתג בכל שורה** (הכרעת נדב 17/09), "מה קורה אם מכבים". מחובר היום:
  DHCP 67 (🔒 שם הכרטיס), PXE proxy, מוניטור 5900, SSH לתחנות, SSH לשרת
  × כרטיס ("הדלת האחרונה"); לשאר — חוזה #996 (בבנייה): מתג "לא ידוע" שמסביר.
  פערים ב-#1000. ‏`?v=7.5`.
- **זהות מכונה** (#855, PR #998): `hello` ו-`progress` (סבב ומשימה) דורשים
  שכתובת המקור תואמת את חכירת ה-DHCP של ה-MAC המוצהר (`dnsmasq.leases`,
  `--dhcp-leases`); אי-התאמה → 403 `identity_refused` ביומן, בלי רישום
  ב-`net_seen`; אין חכירה/קובץ → `identity_unverifiable` (לא "תקין", עיקרון
  5). מתג `identity_check` בהגדרות (admin, נרשם מי כיבה) + שורה "זהות מכונה"
  ב-`/health`. `progress` של קליטה דורש את אסימון המשימה כמו ההעלאה.
  שאר נתיבי הסוכן — #997 (בבנייה).
- **WoL למחשב בודד — צד השרת** (#984, PR #995): `POST /machines/{mac}/wake`
  (build/cloner בלבד; כיתה → 403 "v2"), `POST /groups/grp_BUILD/wake`;
  `{sent, failed, reasons}` — `sent` ≠ התעוררה. הכפתורים — גל 6.

### תוקן
- `test_health_probe_marks_itself` — הראיה בלי `seconds`/`stalled` (שעון קיר;
  נפל 1/3978 בשער).

אומת בשער המעבדה פעמיים (3978 / 3977+1 שעון קיר) + e2e.

## [v0.35.0] - 2026-09-17

מה שהמפעיל רואה: **סבב הפצה = חדר המשכפלים** — הגריד מחשב→חריץ עם צבע לכל
דיסק, השאלה למפעיל בדף, וסבב חדש inline — גל 4 של #954 (#695). ומוניטור —
רק בדף המוניטור.

### נוסף
- **חדר המשכפלים** (#954 גל 4, PR #990): כותרת "גל N מתוך M" · אימג' ·
  יעד/נכתבו/נשארו · תג; פעולות: התחל גל, הער משכפלים, עצור (הקלדת שם), תצוגה
  גדולה 4:3; KPI ×5; **אותו גריד** של "מחשבי שיכפול" במצב סבב (`/room`);
  **השאלה למפעיל בדף** (SMART כתום = ממשיך לכתוב, אדום = מדלג — הכרעת נדב
  16/09) עם "נקה"; **סבב חדש inline** עם "נכנס לדיסק מ-X GB" (#953, סירוב
  fit בגלוי) ומקור דיסק בנייה (#715). לשוניות: חדר המשכפלים · כיתה (הקיים,
  v2) · היסטוריה (דורש API). פערי API ב-#989.

### שונה
- **מוניטור רק בדף המוניטור** (PR #993, הכרעת נדב 17/09 "במקום החדש שביקשתי
  ורק שם"): הכפתור הוסר משורת מחשב, כרטיס משכפל, כרטיס בנייה ומגירת מחשב;
  "לענות ליד המסך" בהודעת המפעיל מפנה לדף המוניטור.

אומת בשער המעבדה פעמיים (3939). ‏`?v=7.4`.

## [v0.34.0] - 2026-09-17

מה שהמפעיל רואה: **"מחשבי שיכפול" ו"מחשבי בנייה" בעץ הם אובייקטים** —
חדר עם גריד מחשב→חריץ ומסך קליטה עם המחשבים — גל 3א של #954.

### נוסף
- **מחשבי שיכפול כאובייקט** (#954 גל 3א, PR #981): כותרת עם מונים ותג סבב,
  פעולות (פתח סבב, WoL לחדר, + מחשב), KPI ×5, **גריד מחשב→חריץ** "דיסק N ·
  SATA N-1" (בלי sd*), צבע לכל דיסק (אדום > כתום > כותב > ירוק > "לא נבדק"
  אפור > ריק), "נקה" על אדום; מסלול `/room` בסבב ו-`/machines[].disks` בלעדיו;
  לשוניות סיכום · מגירות (גדול, 4:3) · סבבים.
- **מחשבי בנייה כאובייקט**: "+ קליטת אימג'", הפצה ישירה (#715), **קליטה
  בתהליך** (רשימה כשיש שתיים; ביטול בהקלדת שם), כרטיסי מחשבים עם "קלוט
  מכאן", קליטות אחרונות; לשוניות סיכום · קליטות. פערי API ב-#980.
  ‏`?v=7.2`.

### תוקן
- **הבדיקה העצמית של השרת אינה נרשמת כמכונה** (#976). ‏`/health`, ‏`/ports`
  ו-`/ssh` מושכים `GET /boot/menu?mac=<MAC רשום>` ו-`?mac=00:00:00:00:00:00`
  ונרשמו כ-GRUB: כל כניסה לקונסולה דרסה IP/נראה-לאחרונה/שביל-פירורים של
  מכונה אמיתית ל-`127.0.0.1 · 1/9`, יצרה התקן "לא רשום" `00:00:00:00:00:00`
  — **וספרה אתחול** בתקציב לולאת האתחול (#75): ארבע כניסות לקונסולה במהלך
  סבב פתוח שלחו את המכונה הרשומה הראשונה לדיסק המקומי. הבדיקה מסמנת את
  עצמה (`X-ImageCtl-Probe: 1`), והסימון מכובד רק כשהפונה הוא השרת עצמו
  (‏loopback או כתובת השרת); מבחוץ הבקשה נרשמת כמו כל GRUB.

אומת בשער המעבדה פעמיים (3937).

## [v0.33.0] - 2026-09-17

מה שהמפעיל רואה: **ספריית אימג'ים כמו datastore browser** (תיקיות ואימג'ים
בתוכן) ו**דף מחשבים בטבלה אחת מקובצת** — גלים 2–3 של העיצוב מחדש (#954).

### נוסף
- **ספריית אימג'ים מחדש** (#954 גל 2, PR #973): עץ תיקיות (כל האימג'ים / תיקיות
  עם מונים / ללא תיקייה), טבלה אחת (שם+תיאור, מערכת, "נכנס לדיסק מ-X GB"
  מ-#953, בשרת, נוצר, אימות, בשימוש), קליטה בתהליך כשורה, בחירה מרובה
  (העבר / הורדה / שינוי שם / מחיקה בהקלדת שם לכל אימג'), גרירה (אימג'→תיקייה
  = העברה, סדר תיקיות/אימג'ים), לשוניות קבצים · קליטות · אחסון (scrub).
  **מגירת אימג'**: פעולות, אימות, מאפיינים (כולל "בשימוש במקור"), מחיצות
  מ-scrub, היסטוריה מהיומן. `library.js` המת הוסר. פערי API ב-#972.
- **דף מחשבים מחדש** (#954 גל 3, PR #978): כותרת עם מונים ותגים ("N דיסקים
  אדומים", "N לא רשומים"), סינון, **טבלה אחת מקובצת** — בנייה, שיכפול, ואז
  קבוצה מתקפלת לכל כיתה עם roll-up; "דיסק N · SATA N-1" ולעולם לא sd*;
  שלושת מצבי `disks` נשמרים; "+ מחשב" (אחד / הדבקה עם `dry_run`); לשוניות
  כל המחשבים · נראו ברשת · דיסקים אדומים. **מגירת מחשב** (דיסקים לפי חריץ,
  חומרה, שלב אתחול, דיסק אדום עם "נקה"). **כיתה כאובייקט** (`groupPage`,
  ישמש למשכפלים/בנייה). `machines.js` נמחק. פערי API ב-#977; **מחשבי כיתה
  = v2** (הכרעת נדב 17/09).

### תוקן
- `test_known_macs` — האזהרה על כשל DHCP נבדקת ב-`console.js` בלבד (4 קריאות).

אומת בשער המעבדה פעמיים (3925). ‏`?v=7.1`.

## [v0.32.1] - 2026-09-17

### תוקן
- `agent/lib/hibernation.sh` — לולאה של כלי אחד שנותרה מ-#952 (SC2043) הפילה
  את `shellcheck` בציבורי על v0.31.1 ו-v0.32.0; בדיקה ישירה, בלי שינוי
  התנהגות (PR #979).

## [v0.32.0] - 2026-09-17

מה שהמפעיל רואה: **סקירה כללית חדשה** — הגל הראשון של העיצוב מחדש (#954)
שנדב אישר 17/09, ובעץ אייקון "אימג'ים" הוא תיקייה.

### נוסף
- **סקירה כללית מחדש** (#954 גל 1, PR #969) לפי `docs/design/console-redesign/home.md`,
  מה-API הקיים בלבד: KPI ×5 עם שורת משמעות · "מה קורה עכשיו" (סבב / סבב
  שיכפול / משיכות / קליטות / העברות) · "דורש טיפול" (דיסקים אדומים, מכווצים,
  לא רשומות, סניפים, בריאות) · "אירועים אחרונים" · "השרת". לשוניות: סיכום ·
  משימות · אירועים (deploy בלי אירועים — `/journal` הוא admin-only). מה
  ש"דורש API" מוצג כ"בקרוב" ומרוכז ב-#968. הדף הישן נמחק, לא הוסתר.
- **שפת העיצוב המשותפת בקוד** — `UI.*` בראש `console.js` (כותרת אובייקט,
  לשוניות, KPI, כרטיס, datagrid, פס מצב, פס התקדמות, מפתח-ערך, ציר-זמן, הודעה,
  ריק-מצב) + CSS תחת `.page` מהטוקנים בלבד; מצב כהה מאותם משתנים. אייקון
  "אימג'ים" בעץ → תיקייה (תוספת נדב).
- **`tools/drivers/build-package.py`** (#959, PR #970) — מ-driver pack של
  HP/Lenovo/Dell (CAB או תיקייה) לחבילה ש-`POST /drivers/upload` מקבל:
  פריסת CAB (`expand.exe` / `cabextract` / `7z`, ובלעדיהם סירוב בשמו), סריקת
  INF ל-`PCI\VEN&DEV` של Net/HDC/SCSIAdapter, manifest בפורמט #720 שעובר
  `validate_manifest` לפני שה-tar נכתב. הפורמט הורחב: מזהה PCI בלי class
  (`vendor:device`) וכלל `pci_any` (אחד מהמזהים מספיק, עד 512).
  ‏`expand.exe` על קובץ שאינו CAB יוצא 0 ומעתיק — הכלי משווה ומסרב (עיקרון 5).

### תוקן
- **bidi בקונסולה** — "38.4 GB" שהוצג "GB 38.4" ותאריך+שעה הפוכים (`ltr()` +
  `<bdi dir=auto>`); הרינדור כל 2 שניות איפס גלילה (`scrollTop` נשמר).

אומת בשער המעבדה פעמיים (3919, 15 דילוגים — השניים החדשים: אין extractor
ל-CAB בדביאן, skipif מוצהר). ‏`?v=6.9`.

## [v0.31.1] - 2026-09-17

### תוקן
- **המתנה ארוכה יותר למחיצות 2+ בזרם** (#957 — ממצא ההשוואה מול FOG, GH-536) —
  `udp-sender` מקבל למחיצה השנייה והלאה `--max-wait max(600, …)` ו-`--start-timeout`
  מתאים (780), והמקבל מחכה 900 (מקור udpcast: `--start-timeout` של השולח מגביל
  את כל ההמתנה, והמקבל מודד מהחיבור). הראשונה ללא שינוי. גם בהפצה ישירה (#715,
  ממשק 3). סוכן חדש מול שרת ישן מסרב בגלוי.

### תיעוד
- `docs/design/console-redesign/` — 23 מוקאפים + 18 מסמכי עמוד + README לעיצוב
  מחדש של הקונסולה (#954), **מאושרים ע"י נדב 17/09**; הבנייה מתחילה (גל 1 —
  סקירה כללית — PR #969). אומת בשער המעבדה פעמיים (3896).

## [v0.31.0] - 2026-09-17

מה שהמפעיל רואה: **"נכנס לדיסק מ-X GB" לכל אימג', ואימג' שלא נכנס למגירה
הקטנה בקבוצה מושבת עם הסיבה בפתיחת סבב** (#953 — בקשת נדב מהלילה).

### נוסף
- **התאמת אימג' לדיסקים** (#953) — הספרייה ומסך האימג' מציגים "נכנס לדיסק
  מ-X GB" (‏`min_target_bytes` הנגזר), "בשימוש" (לא ידוע ≠ 0) ו"בשרת"; בפתיחת
  סבב (`station/room.js`) `GET /room` מחזיר `disk_floor` — האימג' שלא נכנס
  מושבת עם "דיסק 2 במחשב 2 הוא 256GB, האימג' צריך 300GB"; **השרת** מסרב
  409 עם אותה מחרוזת (`room.fit_refusal`, גם עם `target_slots` #695). ‏`?v=6.8`.

### תוקן
- **`apply_gpt` מסרב כשגודל הסקטור של היעד שונה מהמניפסט** (#958 — ממצא
  ההשוואה מול FOG): `blockdev --getss` מול `sector_size`; אימג' 512n על דיסק
  4Kn = סירוב בקול לפני בייט עם שני המספרים (המרה — v2). אומת בשער המעבדה
  פעמיים (3890).

## [v0.30.0] - 2026-09-17

לילה 16→17/09 על ברזל: הכיווץ (#87) אומת קצה-לקצה על דיסק 256 (10 דק') ועל
דיסק 512 עם 203GB בשימוש (45 דק'; C: 494→223GB, הדיסק חזר לגודלו), והאימג'
המכווץ (146GB) שוכפל לדיסק 256 ב-34 דק' (850m; על 200m — 100 דק').

### נוסף
- **זיכרון הפריסה המקורית בשרת לפני הכיווץ** (#926) — הסוכן שולח `shrink-open`
  (סידורי, מחיצה, תחילה, גודל, GUID, דגלים, גודל NTFS) **לפני** `ntfsresize`;
  בלי 200 — אין כיווץ. אחרי החזרה — `shrink-close`. ב-hello של דיסק עם רשומה
  פתוחה (זהות = סידורי + השוואת תחילה/GUID מהדיסק) הסוכן מציע "[1] החזר /
  [2] השאר"; מערכת קבצים קטנה ממחיצה שכבר בגודלה → מציע מתיחה, לא סוגר
  בשקט; כשל החזרה → `shrink-note` והרשומה נשארת. כרטיס "דיסקים מכווצים"
  בקונסולה עם "נקה". סקירת Fable: תאומי-סידורי → לא נוגעים.

### תוקן
- **הכניסה במסך מחשב הבנייה — `gui_role` מתשובת ה-login** (#947 המשך) —
  `/api/console/me` הוא נתיב ניהול (רשימת אסטרה) ואינו על פורט הסוכן; התפקיד
  נקרא מתשובת ה-login. נמדד 17/09 01:49 על ברזל.
- **שער המהובר לפי `ntfs-3g.probe` בלבד** (#651 המשך) — `hiberfil.sys` קיים על
  כל ווינדוס עם hibernation מופעל, גם אחרי כיבוי מלא; המצב המהובר הוא בכותרת
  הקובץ, וזה מה ש-probe rc=14 בודק. נמדד 17/09 01:59: דיסק נקי סורב "מהובר".

### תיעוד
- `docs/design/fog-clonezilla-deep-compare-0917.md` — השוואת עומק מול הקוד של
  FOG/Clonezilla/udpcast (13 סעיפים, דרייברים, אוטומציה, המלצות v1/v2).
- `docs/design/console-screens-inventory.md` — מלאי 18 מסכי הקונסולה עם צילומים
  ועמודת "הכרעת נדב" (#954). ‏`?v=6.7`. אומת בשער המעבדה פעמיים (3875).

## [v0.29.2] - 2026-09-17

### תוקן
- **הכניסה במסך מחשב הבנייה החזירה 404 מאז #738** (#947) — נמדד על השרת החי
  17/09 01:06: `POST /api/console/login` מ-10.44.0.88 לפורט הסוכן → 404, בזמן
  שאותם פרטים מתחברים לקונסולה. ‏allowlist הקיוסק (login/folders/images/
  tasks-capture/room — בלי שום נתיב ניהול) חי עכשיו גם על פורט הסוכן; אותה
  משפחה כמו #824. `test_app_split` אף אישר את המצב השגוי — תוקן.
- **כשל בכתיבת שם המחשב אחרי שחזור נראה** (#856) — היעד מסתיים `done` עם
  `error` = "שם המחשב לא נכתב: <סיבה>" (אותו דפוס כמו grow deferred/#927),
  כתום בקונסולה בכרטיס החבר ובמגירת התחנה; השחזור עצמו לא נכשל. ‏`?v=6.6`.
  הגואי הגרפי — #943. אומת בשער המעבדה פעמיים (3826).

## [v0.29.1] - 2026-09-17

שני המשכים של #87 מסקירת Fable, ומסירת 16/09.

### תוקן
- **אזהרת "המקור לא הוחזר לגודלו" נראית בקונסולה** (#927) — קליטה שהצליחה
  אבל החזרת מחיצת המקור נכשלה הגיעה כמשימה `done` עם `error`, ו-`loadCaptures`
  סינן רק pending/running — האזהרה נעלמה. עכשיו הודעה כתומה במסך האימג'ים
  ובמגירת המחשב, עם הטקסט המלא. ‏`?v=6.5`.
- **סירוב קליטה כש-C: אינה המחיצה האחרונה — עם הסבר** (חלק מ-#929) — "מחיצה 3
  (511.1 GB) אינה האחרונה על הדיסק, והכיווץ פועל רק על המחיצה האחרונה (מחיצה 4,
  53.7 GB): מחקו/מזגו את המחיצה שאחריה ב-Windows וקלטו מחדש". ההכרעה הגדולה
  (לכווץ הכול / להזיז) פתוחה.

### תיעוד
- `docs/handoffs/handoff-2026-09-16.md` (פרטי) · ‏`bakara-shlilit`: קומיט לפני הבקרה
  השלילית. אומת בשער המעבדה פעמיים (3817).

## [v0.29.0] - 2026-09-17

מה שהמפעיל רואה: **השרתים המשניים בעץ הניווט** — כמו vCenter, צומת לכל סניף.

### נוסף
- **השרתים המשניים בעץ הניווט נבנים מה-API** (#936) — צומת לכל משני
  מ-`GET /storage-nodes` עם נקודת מצב (ירוק / אדום עם הסיבה / אפור למושבת),
  ומתחתיו סקירה · מחשבים (עם מוניטור דרך הראשי) · אימג'ים · העברות — דף
  `branch` אחד עם המשני שנבחר. "אימג'ים" של משני = ההעברות שהראשי השלים
  אליו (בערוץ אין רשימת מלאי; הדיסק של המשני הוא מקור האמת שלו). הצומת
  הסטטי "שרת משנה — חיפה / יוגדר בהמשך" נמחק. שם השרת הראשי בצומת העליון
  הוא האמיתי (`server_name` מההגדרות, אחרת hostname) ושינוי שם מהעץ נשמר
  בשרת. משתמש deploy לא רואה משניים (הנתיב admin בלבד). ‏`?v=6.4`.
  אומת בשער המעבדה פעמיים (3814).

## [v0.28.2] - 2026-09-16

### תוקן
- **סרגל הניווט: גלילה בלי פס גלילה נראה, ודאבל-קליק בלי סימון טקסט** (#931
  המשך) — `scrollbar-width:none` + `::-webkit-scrollbar{display:none}` על העץ
  (עדיין נגלל בגלגלת/מגע), `user-select:none` על שורות הצומת. ‏`?v=6.3`.

### תיעוד
- **תרשימי v1 חדשים ב-README** — ארכיטקטורה + זרימה בזמן, בהיר וכהה
  (`docs/architecture-v1*.svg`, `docs/flow-v1*.svg`), לפי הבריף של נדב;
  `architecture-current*` הוסרו. אומת בשער המעבדה פעמיים (3809).

## [v0.28.1] - 2026-09-16

### תוקן
- **סרגל הניווט בקונסולה: גלילה בגלגלת, וקליק/דאבל-קליק לפי הבקשה** (#931) —
  `.sidebar` לא היה חתוך לגובה המסך ולכן העץ גדל מעבר לגבול בלי פס
  גלילה; קליק בודד על שורה = מציג את החלון של הצומת (מחשבים, אימג'ים…),
  דאבל-קליק על השורה = פותח/סוגר פעם אחת, החץ הקטן ממשיך לפתוח/לסגור
  בקליק. שם השרת: דאבל-קליק על הטקסט = שינוי שם. ‏`?v=6.2`. אומת בשער
  המעבדה פעמיים (3809).

## [v0.28.0] - 2026-09-16

### נוסף
- **כיווץ מחיצת ה-NTFS של המקור בקליטה, והחזרתה אחריה** (#87) — דיסק בנייה
  של 512GB עם 100GB בשימוש נקלט לאימג' שנכנס ל-256GB. בקליטה: `ntfsresize
  --info` → יעד = מינימום + max(10%, 2GiB) → שאלה לאדם ליד המכונה ([1]
  כווץ / [2] קלוט בלי לכווץ / [3] בטל; מגיעה גם לקונסולה דרך `attended`) →
  `ntfsresize -s` → כניסת GPT מצומצמת → `blockdev --rereadpt` → `ntfsfix
  -d`; אחרי הזרם (וגם על כשל) המקור חוזר לגודלו. המניפסט נושא `size_bytes`
  מכווץ + `shrunk_from_bytes`; מחיצת recovery שאחרי C: מקבלת `start_sector`
  מוזז + `source_start_sector` ואינה מוזזת על המקור. שידור ישיר (#715) לא
  מכווץ. סקירת Fable על הנתיב ההרסני תיקנה חמישה ממצאים לפני המיזוג (בלי
  `ntfsfix -b` על המקור, `ntfsresize` בלי `-f` ועם y מפורש, `sgdisk -a 1`
  וקריאה חוזרת של התחילה, כשל כפול לא נבלע, דגלי מחיצה ריקים = סירוב).
  המשך: #926 #927 #928 #929. אומת בשער המעבדה פעמיים (3809); **טרם על ברזל**.

## [v0.27.0] - 2026-09-16

מה שהמפעיל רואה: הקונסולה בלי שאריות הדמו מה-HTML — גרסת השרת האמיתית
בשורת הסטטוס, פעמון התראות שמראה מה הוא סופר, ודף מחשבים שמציג את הסינון
במקום להסתיר אותו (#915, #916). מסך הכניסה של מחשב הבנייה שולח hello
(#912), המוניטור מסביר למה נסגר (#904 סעיף 4), תרשים הארכיטקטורה ב-README
לפי היקף v1 — בלי תחנות כיתה, עם שרת משני (#888), וחריג guard-bash
לענפי שער (#918). אומת בשער המעבדה פעמיים (3781 עברו).

### תוקן
- **קונסולה: שאריות דמו שהוצגו כנתונים חיים** (#915) — `v0.9` הקשיח
  הוחלף בגרסת השרת מ-`GET /api/console/me` (`version`, תג git); מעגן
  המשימות בלי `3`/`74%`/`הודעות: 2`/שורות דמו; מגירת ההתראות מציגה את
  מה שהתג בסרגל סופר (מכונות שנכשלו + בדיקות בריאות warn/bad).
- **קונסולה: "אין מחשבים רשומים" מול עץ מאויש** (#916) — נמדד: סינון
  קבוצה מהעץ שנשאר בלי חיווי. צומת "מחשבים" מאפס אותו, הסינון מוצג עם
  כפתור ביטול, והלשוניות הן שתיים חיות ("כל התחנות" / "ניהול לפי סוג")
  במקום שלוש שבהן שתיים זהות; כרטיס "כללי naming" (‏LAB1-05) הוסר.
- **מסך הכניסה (Sign in) לא שלח hello בזמן ההמתנה** (#912) — הפער
  ש-#908 השאיר בכוונה: השער מסתיים ב-`die_local` כשהכניסה נדחית.
  ‏`recovery_login` עוטף עכשיו את ההמתנה ב-`attended "signin"` — ולכן גם
  מחשב בנייה, גם אשף השחזור וגם הכניסה הנוספת לסבב כיתה מווילן ההפצה —
  והפעימה נעצרת לפני `login_failed`, בלי תהליך יתום (נבדק: אחרי
  TEST-REBOOT מספר ה-hello אינו גדל). ‏`attended.sh`: פעימה בתוך פעימה
  כבר אינה כפולה — נמדד 16/09 שקינון יצר שתי פעימות במקביל ויתומה אחת;
  הפנימית מחליפה את החיצונית, והחיצונית חוזרת כשהפנימית נענתה. הקונסולה
  מתרגמת את שתי המילים הקבועות: "ממתין למפעיל: תפריט" / "כניסה"
  (‏`?v=6.1`).
- **המוניטור נסגר עם קוד וסיבה שמגיעים לדפדפן** (#904 סעיף 4) — accept
  ואז close: "מכונה לא מוכרת" (4404), "כבר פתוח מוניטור" (4409) ושאר
  ה-44xx/45xx במקום 403 אילם. שומר כתובת המקור (#859) נשאר 403 בכוונה.

### שונה
- **guard-bash: המתאם רשאי למחוק ענפי שער `integration/gate-*`** (#918) —
  אישור נדב 16/09; כל שם אחר, תג או פקודה שנייה נשארים חסומים.

### תיעוד
- **תרשים הארכיטקטורה ב-README לפי היקף v1** — עמודת "תחנת כיתה" הוסרה
  (v2), למשכפלים ולמחשב הבנייה מסך GUI גרפי, ועמודת "שרת משני (סניף)"
  (#655) במקומה. עובר לציבורי עם הפרסום.

## [v0.26.2] - 2026-09-16

תיקון אחד, מהמדידה של הערב: תפריט מחשב הבנייה שולח hello בזמן שהוא
ממתין לבחירה (#908) — אותו דפוס כמו #906. אומת בשער המעבדה פעמיים
(3737 עברו, ריצות 1+2).

### תוקן

- **תפריט מחשב הבנייה חסם את ה-hello בזמן שהמתין לבחירה** (#908) — אותו
  דפוס כמו #906: מחשב בנייה שעמד בתפריט נראה בקונסולה "לא נראתה" אחרי
  `ONLINE_SECONDS`, והמוניטור אליו נחסם. ‏`build_menu` עטוף עכשיו
  ב-`attended "menu"` (‏`agent/lib/attended.sh`): פעימת hello עם
  `waiting_for: operator` ו-`prompt: menu` כל זמן שהתפריט והזרימות
  שמאחוריו ממתינים לאדם, ונעצרת כשהתפריט חוזר ללולאה. הגואי לא נגע: הקיוסק
  רץ ברקע והלולאה הראשית ממשיכה לשלוח hello בעצמה.

## [v0.26.1] - 2026-09-16

שני תיקונים מהמדידות של היום: הסוכן ממשיך hello בזמן שהוא ממתין למפעיל
(#906 — "ממתין למפעיל: <השאלה>" בקונסולה, המוניטור לא נחסם), ופערי ההתקנה
של סניף משני (#904 — websockets במתקין, קונסולה גם על loopback ל-pairing,
מסלול initrd לשרת cloud). וגם: מסמך המחקר למתקין הגרפי (#910).

## [v0.26.0] - 2026-09-16

מה שהמפעיל רואה: **כפתור "עדכן" בהגדרות השרת** (#748 — כבוי כברירת מחדל,
בדיקה מול הריפו הציבורי בחיבור חד-פעמי, עדכון לתג בהקלדת שם, חזרה לגרסה
הקודמת, ו"הופעל" ≠ "אומת"). ותיקון #902 (ה-preview של pairing נפל במעבדה
מול חיפה). הסניף המשני בחיפה אומת היום במעבדה: pairing, העברה, מכונות, מוניטור.

מה שהמפעיל רואה: **כפתור "עדכן" בהגדרות השרת** (#748, הכרעת נדב 16/09):
מתג `update_enabled` כבוי כברירת מחדל, "בדוק עדכון" מול הריפו הציבורי
(`git ls-remote --tags`, חיבור יוצא חד-פעמי בלבד — לא קבוע), "עדכן
ל-vX.Y.Z" מאחורי הקלדת שם השרת וחסום כשיש סבב פתוח/רץ, ו"חזור לגרסה
הקודמת". השדרוג עצמו (`tools/server-upgrade.sh`) מריץ דרך `systemd-run`
מנותק מתהליך ה-API, כי הוא מסתיים ב-restart של `imagectl-server` עצמו.
אימות אחרי השדרוג הוא ראיה חיובית — הגרסה שרצה בפועל, לא "אין שגיאה".
פירוט מלא: `docs/architecture/interfaces.md` סעיף 18.

## [v0.25.0] - 2026-09-16

שני פיצ'רי v1 (#888): **הפצה ישירה ממחשב הבנייה למחשבי השיכפול בלי לעבור
בשרת** (#715 — כרטיס חמישי, השרת מתזמר, הדיסק משדר) ו**שרתים משניים** (#655
— העברת אימג'ים ראשי→משני, מחשבי המשני ומוניטור דרך הראשי, לשונית "סניפים";
#883 נסגר). וגם: ה-CI הציבורי חזר לירוק אחרי 11 ימים (#900 — SC2115 אמיתי
ב-postdeploy).

### נוסף
- **הפצה ישירה ממחשב הבנייה למחשבי השיכפול — בלי לעבור בשרת** (#715,
  ‏v1 #888; הכרעת נדב 12/09 + 16/09). כרטיס חמישי בתפריט מחשב הבנייה,
  "הפצה מהדיסק הזה למחשבי השיכפול", בין "הפצה למחשבי שיכפול" ל"הפצה
  לכיתות" — בטקסט (`directflow.sh`) ובגואי (אותו גריד של #695, בלי
  בורר אימג'). השרת נשאר **המתזמר היחיד** (סבב חדר עם
  `source_kind=build_disk`, WoL **רק לנבחרים**, ספירת מקבלים, התחלה,
  התקדמות, קונסולה "מקור: מחשב הבנייה"); רק **המקור** משתנה: מחשב
  הבנייה מקבל משימת `direct_send` ומריץ `udp-sender` (נארז עכשיו
  ב-initrd) על הדיסק שלו, קריאה בלבד, עם **אותם דגלים** של
  `SenderEngine` (#437/#438). האימג' **לא נכתב ולא נשמר** בשרת — רק
  המניפסט עובר (`PUT /api/v1/direct/<task>/manifest`) ומוגש למקבלים
  כ-`GET /api/v1/images/live_…/manifest`, ולכן **המקבלים לא השתנו**
  (‏`restore.sh` כמות שהוא, שערי #701/#652 בעינם). הדיסק נקרא פעמיים:
  קריאה ראשונה = `capture_disk` בלי העלאה (אותם שערים: GPT, מהובר
  #651, BitLocker #671) שמייצרת את ה-sha256 שהמקבלים מאמתים מולו;
  קריאה שנייה = השידור, שמגובב על החוט ומושווה למניפסט — אי-שוויון
  הוא כשל **במקור**, בשמו. הגל אינו יוצא לפני המניפסט; **סבב יחיד**
  (הסט הנבחר קבוע, ‏`target_drives` = סכומו), נסגר עם הגל גם כשמגירה
  נכשלה; עצירה מהקונסולה (הקלדת `<מכונה>:<דיסק>`) מבטלת גם את
  המשימה. ממשקים: `docs/architecture/interfaces.md` סעיפים 3, 4 (`sending`), 7 וסבב
  החדר. סימולציה: שלב 9ב ב-`tools/e2e_simulation.py` (124 בדיקות).
  ‏`?v=5.6`. **לא אומת על ברזל ולא במעבדה** — ראו יומן המשימה.

- **שרתים משניים — העברת אימג'ים וצפייה מהראשי** (#655 v1, הכרעת נדב
  16/09; ‏Issue-גג #888). לשונית **"סניפים"** בקונסולת הראשי (רק כשיש
  משני פעיל; על משני אין לשונית — חד-כיווני): כרטיס לכל משני עם מצב
  חיבור, המכונות שלו כפי שהמשני דיווח, **"העבר אימג'"** עם התקדמות
  (בייטים/סה"כ, "המשני מאמת sha256", כשל עם הסיבה) ו**מוניטור** למכונה
  של המשני. ההעברה: הראשי דוחף את ה-tar של תיקיית האימג' בערוץ ה-mTLS
  המאומת (#740), והמשני מכניס דרך `import_tar` — ‏sha256 לכל מחיצה
  **לפני** שהאימג' נכנס לספרייה (עיקרון 6); קטוע/פגום → נמחק ומדווח.
  ניתוק באמצע = `failed` גלוי ומתחילים מחדש (v1 — אין חידוש מאמצע).
  המוניטור הוא פרוקסי-של-פרוקסי: הדפדפן ↔ הראשי ↔ מנהרה בערוץ המאומת ↔
  המשני ↔ המכונה; המשני מזדהה מול המכונה בסוד שלו (#839/#846) והראשי
  לעולם אינו רואה סוד של מכונה. ‏`docs/architecture/interfaces.md` סעיף 18; טבלת
  `storage_transfers`; ‏`?v=5.1`.

### תוקן
- **לשונית מותנית-יכולת (`[data-cap]`) נשארה נסתרת אחרי login עד רענון
  הדף** — ‏`ME` היה תשובת ה-login, שאינה נושאת `capabilities`; עכשיו נטען
  מ-`/me` אחרי ההתחברות (נתגלה כשלשונית "סניפים" לא הופיעה).

### אבטחה
- **‏`secondary_id` שהמשני הצהיר ב-JSON של pair-begin שימש כשם קובץ
  הטוקן** (`secondaries/{id}.token`) — משני מאומת-אך-עוין יכול היה לכתוב
  קובץ 0600 מחוץ לתיקייה, כמשתמש השרת (#883, פריט 3 של #860). הראשי
  גוזר את המזהה מה-SPKI שהמפעיל הצמיד; הצהרה שסותרת אותו → 400 **לפני**
  שליחת הקוד; שם הקובץ ו-`enroll_node` מאמתים `^sn_[0-9a-f]{16}$`.
  בקרה שלילית על main: `../x` → 200 ו-`<data>/x.token`.

## [v0.24.0] - 2026-09-16

מה שהמפעיל רואה: **דרייברים לפי דגם** (#720, MVP בלי DISM — הכרעת נדב
16/09): מלאי חומרה של כל מכונה ב-hello, ספריית חבילות דרייברים חתומות בקונסולה,
הנחה על ה-NTFS המשוחזר + `DevicePath`, וסטטוס "הונחו / אין התאמה / נכשל" בסבב.

### נוסף
- **דרייברים לפי חומרה — MVP בלי DISM** (‏#720, הכרעת נדב 16/09; ‏Issue-גג
  #888). ארבעה חלקים, ארבעה קומיטים, וכולם נחוצים לתמונה אחת:
  - **‏hello schema 2 נושא מלאי חומרה** (`agent/lib/inventory.sh`): ‏DMI
    (‏`sys_vendor`, ‏`product_name`, ‏`product_version`, ‏`board_name`),
    ‏PCI `vendor:device:class` של רשת (02) ואחסון (01) בלבד מ-sysfs, ו-TPM
    בשלושה מצבים (‏`null` = לא נבדק / אין / יש+גרסה). השרת שומר אותו
    **מגורסת** (`machine_inventory`, ‏`server/inventory.py`): שורה חדשה רק
    כשהמלאי השתנה, ‏`seen_at` = מתי הגרסה נראתה לראשונה; מלאי פגום או
    חסר אינו דורס גרסה קודמת. כרטיס המכונה מציג דגם/לוח/TPM/PCI.
  - **ספריית חבילות דרייברים** (`server/drivers.py`, ‏`<data-dir>/drivers/`):
    ‏`manifest.json` עם `match` (‏`{pci: [...]}` או `{vendor, model}`) ו-
    sha256 לכל קובץ. ייבוא `POST /api/console/drivers/upload` (admin, tar)
    באותו דפוס של ייבוא אימג' (#71): **כל** קובץ מאומת לפני שהחבילה מקבלת
    את שמה — sha שונה, קובץ חסר או קובץ עודף דוחים את כולה ולא משאירים
    דבר (עיקרון 6). חבילה בלתי-משתנה אחרי הכניסה; מחיקה מאחורי הקלדת שם
    (עיקרון 7). ‏`match()` טהורה ודטרמיניסטית: PCI גובר על דגם, אין
    התאמה = רשימה ריקה.
  - **staging בסוכן** (`agent/lib/postdeploy.sh`): אחרי השחזור, ההרחבה
    והשם, לפני הדיווח הסופי — רק ליעד Windows. ‏`GET /api/v1/agent/drivers?mac=`,
    הורדה + sha256 (כשל עוצר לפני שהדיסק נגוע), העתקה ל-`\ImageCtl\Drivers\<חבילה>\`
    עם קריאה-חזרה של כל קובץ מול ה-sha, והוספת `%SystemRoot%\..\ImageCtl\Drivers`
    ל-`DevicePath` — ‏Windows סורק אותה בעלייה הראשונה. **לעולם לא מפיל**
    שחזור: התוצאה (`staged` / `no_match` / `skipped` / `failed <סיבה>`)
    נוסעת בדיווח הסיום (`drivers`, ממשק 4), נשמרת ב-`session_members.drivers_json`,
    מוצגת ליד המחשב בקונסולה ונרשמת ביומן. "הושלם, דרייברים לא הונחו" הוא
    מצב, לא כשל שקט (עיקרון 5). **בקר אחסון שבלעדיו Windows לא עולה אינו
    מכוסה** — זה WinPE+DISM, v2. לינוקס — v2.
  - **דף "דרייברים" בקונסולה** (`server/static/drivers.js`): רשימה, ייבוא,
    מחיקה, ו"מתאים ל-N מכונות" לפי המלאי האחרון של המכונות הרשומות.
    ‏`?v=5.2`.
- **‏`hivewrite -x`** כותב `REG_EXPAND_SZ` (‏`agent/hivewrite.c`). ‏`DevicePath`
  הוא `%SystemRoot%\inf;…` ו-Windows מרחיב `%SystemRoot%` רק לסוג הזה;
  כתיבה כ-REG_SZ הייתה משאירה את הטקסט ומבטלת בשקט את כל הרשומות, כולל
  המקורית. הדגל מפורש, ו-`postdeploy.sh` תמיד מעביר אותו.

### שונה
- **‏`staging`** הוא מצב חדש בדיווח ההתקדמות (ממשק 4, ‏`VALID_STATES`) —
  לא סופי; ‏`stage_drivers` מחזיר ל-`done` בכל מסלול יציאה.

## [v0.23.0] - 2026-09-16

מה שהמפעיל רואה: **דף הפורטים** נטען מהשרת — כולל 5900 (מוניטור), 8082 ו-SSH
לתחנות (#822). ותיקון #874 על ברזל: ראש הכשל נשמר, והכבל של פורט 1 מסווג
ככבל (#890).

### נוסף
- **מסך "פורטים" בקונסולה קורא את הרשימה מהשרת** (#822, החלק שנשאר אחרי
  דף המוניטור ב-#825). `GET /api/console/ports` (מחובר, admin לא נדרש)
  מחזיר לכל פורט שם/מספר/פרוטוקול/יעד ומצב **שנקרא**, לא defs קבוע ב-JS
  שהיה חסר בו 5900 (מוניטור), 8082 (קיוסק) ו-SSH לתחנות — בדיוק מה
  שנדב חיפש ב-14/09 ולא מצא. מוניטור נגזר ממתג `monitor:stations`
  (‏`off`/`warn`, לא ירוק כשדלוק — הדלקתו פותחת RFB בכל תחנה), SSH
  לתחנות משתף את אותה ראיה כמו `/health` (התפריט שהשרת מגיש בפועל, לא
  ההגדרה), ו-8081/4011/8082 עדיין `off`/"לא אומת" בלי hook שקורא
  אותם — לא נצבעים ירוק בלי בדיקה (עיקרון 5). כל שורה כוללת הסבר קצר
  לפתיחה ב-FW. ‏`?v=5.3`.

### תוקן
- **כשל כתיבה על הכבל הידוע סווג "דיסק" — הראיה נחתכה** (#890, נמדד על
  ברזל 16/09, מחשב 2 פורט 1). ‏`ata_capture` שמר את 40 השורות **האחרונות**
  של הפורט, והקרנל כותב את הראיה **בראש** הרצף (`exception Emask` →
  `SError: { … 10B8B Handshk }` → הפקודות שנכשלו) ואחריה איפוס ורעש;
  מה שהגיע לשרת היה 13 שורות `ACPI cmd … filtered out` ו-`Read log 0x00
  page 0x00 failed` — והאחרון סווג כ"דיסק". עכשיו: 40 השורות **הראשונות**
  מה-`exception` הראשון (או `I/O error, dev`), בלי רעש האיפוס (‏ACPI
  filtered out / SATA link up / configured for UDMA / EH complete); ובשרת
  ‏`Read log … failed` לבדו — בלי UNC/ABRT/media error — הוא `unclassified`,
  לא `disk`. ה-dmesg האמיתי מהכשל (121 שורות) נוסף כ-fixture
  (`tests/fixtures/ata1-cable-failure-0916.txt`) ומסווג `cable`; הזנב
  כפי שנשמר ב-DB של המעבדה — `unclassified`. הרשומה השגויה ב-DB
  מנוקה ב"נקה", לא בקוד.


## [v0.22.0] - 2026-09-16

**v1 "מהדורת שיכפול"** (הכרעת נדב 16/09, #888): מה שהמפעיל רואה — מתג
"הפצה לכיתות ממחשב הבנייה" בהגדרות, כבוי כברירת מחדל; הכרטיס יורד
מתפריט מחשב הבנייה והשרת מסרב לסבב כיתה ממנו (#880).

### שונה
- **v1 "מהדורת שיכפול": "הפצה לכיתות" יורדת מתפריט מחשב הבנייה, והשרת
  מסרב לסבב כיתה ממנו** (#880, הכרעת נדב 16/09). הגדרה חדשה
  `class_deploy_enabled` — **ברירת מחדל כבוי, גם על שרת שכבר פרוס** —
  עם מתג במסך ההגדרות ("הפצה לכיתות ממחשב הבנייה"). ‏hello למחשב הבנייה
  נושא את הערך; תפריט הטקסט (`build_menu_options`) וה-GUI (`menu_class=`
  בקובץ המצב, `show[3]`) מציגים את הכרטיס רק כשהוא דלוק, ושדה חסר =
  כבוי. ההסתרה אינה האכיפה: `POST /api/v1/agent/sessions` מחזיר `409`
  `class_deploy_disabled` ורושם `class_deploy_refused` ביומן — אחרי
  הכניסה, כדי שסיסמה שגויה תישאר `401`. מסך הכיתות של הקונסולה
  (`/api/console/sessions`) אינו מושפע. קוד הכיתות לא נמחק (v2).

## [v0.21.1] - 2026-09-16

חמישה תיקונים בלי יכולת חדשה למפעיל: #859 #498 #860 (אבטחת שרת), #876 #858 (סוכן).

### תוקן
- **`hostname.json` נפתח בשורת יומן גם כשהשם נכתב בהצלחה** (#876, המשפחה
  של #875). ‏`write_hostname` נלכד ב-`$( )`, ו-`log "writing hostname …"`
  שבתוכו מודפס גם ל-stdout — כך שהקובץ היה `imagectl: writing hostname
  LAB1-05 into ControlSet001` ואז ה-JSON, וכל מי שיקרא אותו כ-JSON (#856)
  היה נופל. כל `log` בפונקציה נלכדת (‏`write_hostname` ועוזרותיה,
  ‏`_mount_*`, ‏`_control_set`, ‏`_umount_checked`, ‏`manifest_plan`,
  ‏`monitor_secret`) הולך ל-stderr; ‏`log()` עצמו לא השתנה. טסט-שומר
  חדש (‏`tests/test_captured_stdout.py`) מריץ כל אחת מהן עם זיופים
  ומשווה את **כל** ה-stdout לערך.
- **דיסק SCSI/SAS עם `SMART Health Status: FAILURE` נכתב כ-`unchecked`,
  ו-NVMe עם שגיאות שלמות נרשם 0 תמיד** (#858). שורת הבריאות מזוהה עכשיו
  ב-`FAIL`/`PASS` (תופס `FAILURE`, `FAILED!` של NVMe), ו-bit 3 של קוד
  היציאה של smartctl ("הדיסק נכשל") הוא ראיה חיובית ל-`FAILED` גם בניסוח
  זר. `Media and Data Integrity Errors:    N` של NVMe (שורה עם רווחים,
  לא טבלה) נקרא ל-`uncorrectable` — **לאחסון בלבד**, כי לפי #872 רק שורת
  הבריאות מכריעה. `smart.sh`: 294 שורות.

## [v0.21.0] - 2026-09-16

מה שהמפעיל רואה: **דיסק אדום לפני הסבב, בלי שהסוכן כותב על הדיסק** —
זיכרון כשלי כתיבה בשרת לפי מספר סידורי ומכונה+חריץ, סיווג **כבל / דיסק**
משורות ה-ATA של הקרנל, וכרטיס "דיסקים אדומים" עם "נקה" בקונסולה (#874).
הרקע: דיסק 1 במחשב 2, שנחשב "פגום" מ-12/09, נכשל בשתי מדידות באותו פורט
עם שני דיסקים שונים — `SError: { 10B8B Handshk }`, `ATA bus error` —
כלומר הכבל של SATA 0, לא הדיסק.

### תוקן
- **דיסק שהכתיבה אליו נכשלה נשאר עם GPT תקין של המקור ונראה "נכון"**
  (#845 → **הוחלף ב-#874**). הסימון על הדיסק (`IMAGECTL-FAILED`) חי
  בענף בלבד ונפסל בהכרעת נדב 16/09 לפני שיצא בתג: הסוכן אינו משנה דיסק
  מחוץ לשיכפול, ובראיה השנייה הדיסק נעלם מהקו לפני שנכתבה טבלה — לא היה
  מה לסמן. הפתרון: זיכרון בשרת (ראו "נוסף").
- **disk_event שלא נמסר הפך למילים ברשימת הדיסקים לכתיבה** (#875).
  ‏`smart_gate` לוכד את `smart_preflight` ב-`$( )`, ו-`log` של
  "not delivered" נכתב גם ל-stdout — curl כושל (שרת בעדכון) היה שולח את
  `imagectl:`, `disk_event`, `for`… כשמות דיסקים ל-`run_restore_drawers`.
  השורה הולכת ל-stderr. שאר המשפחה (‏`write_hostname` ועוד) — #876.

### נוסף
- **אדום לפני הסבב בלי לכתוב על הדיסק: זיכרון כשלי כתיבה בשרת, וסיווג
  כבל/דיסק משורות ה-ATA** (#874, הכרעת נדב 16/09). בכשל כתיבה הסוכן שולח
  בדיווח ההתקדמות את הסידורי, החריץ, ועד 40 שורות `dmesg` של הפורט של
  היעד (‏`ata<N>` / `I/O error`) — **כמות שהן**; השרת מסווג (‏`ATA bus
  error` / `10B8B` / `Handshk` / `ICRC` / `limiting SATA link speed` →
  כבל/חריץ; ‏`UNC` / `media error` / `ABRT` בלי סימן קו → הדיסק; אחרת
  לא סווג) ורושם בטבלת `disk_failures`. באתחול, hello עונה `disk_failures`
  — לפי **סידורי** (הדיסק נדד למכונה אחרת) **או** לפי **מכונה+חריץ**
  (שני דיסקים שונים נכשלו באותה חתימה על פורט 1 של מחשב 2 — הפורט אשם)
  — והמסך הממתין והשער לפני כתיבה צובעים אדום עם "כבל/חריץ SATA N" או
  "הדיסק". בקונסולה, מסך המחשבים: כרטיס "דיסקים אדומים" (סידורי,
  מכונה·דיסק, מתי, סיבה, שורות הקרנל) עם "נקה" — הדיסק הוחלף / הכבל תוקן.
  **שום דבר לא נכתב על הדיסק**, ואותיות `sd*` אינן זהות בשום מקום.

## [v0.20.0] - 2026-09-16

675 מיזוגים מאז `v0.19.0` (04/09) בלי תג, ושני תגים (v0.18.0, v0.19.0) בלי
Release בגיטהאב — "Latest" בטלפון של נדב הראה v0.17.0 מ-31/08. מהיום התג
וה-Release הם חלק משער המיזוג. מה שהמפעיל רואה בגרסה הזו: **המסכים
הנייטיביים החדשים** (מוקאפ vCenter, #828 — על ה-initrd הפרוס), **מוניטור
מאובטח** מהקונסולה גם למכונה בלי מסך (#839/#835), **SMART בשלושה צבעים**
לפי הכרעת נדב (#872), ורשימת דיסקים לפי SATA 1/2/3 (#867).

### אבטחה
- **המוניטור (‏5900) דרש אפס אימות, וכפתורי ההפעלה-מחדש/כיבוי (‏#781)
  היו נגישים לכל מכונה בוילן ההפצה** (#839). ‏5900 קשור לכתובת ההפצה,
  ו"רק ה-WebSocket של ה-admin מגיע לשם" לא היה נכון. מעכשיו לחיצת-היד
  של ה-RFB היא השער: המכונה מגרילה סוד לכל אתחול, מדווחת אותו ב-hello
  (`monitor_secret`), ומוסרת אותו ל-`imagectl-monitor` (`--secret-file`);
  המוניטור מציע רק סוג-אבטחה 2 ותשובה = 16 בייטי הסוד, והפרוקסי בשרת
  הוא היחיד שעונה — הדפדפן רואה את אותה לחיצת-יד None כמו קודם, ואף
  תשובת קונסולה אינה נושאת את הסוד. בלי הסוד: לא מסך, לא קלט, לא
  reboot. הכיוון (מכונה→שרת ולא להפך) מכוון: ‏hello אינו מאומת. המחיר
  המוצהר: הסוד נשלח כמו שהוא — מאזין פסיבי בוילן יכול לשדרו מחדש עד
  האתחול הבא (ראו `docs/architecture/interfaces.md` סעיף 14).

### תוקן
- **SMART: שלושה צבעים בלבד, ו-CRC אינו צובע** (#872, הכרעת נדב 16/09).
  🟢 אין F1 · 🟠 F1 (`overall-health: FAILED`) — שואל החלף/המשך, המשך
  כותב · 🔴 נכשל בשיכפול הקודם — שואל החלף/המשך, המשך מדלג. בלי תשובה
  = "המשך" של אותו צבע (שיכפול הוא תמיד עם אדם ליד המחשבים). המונים
  (5/197/198/199) נשמרים ב-hello כמידע ולא מכריעים; CRC נמדד **כהפרש**
  בסבב (`crc_delta`, "לבדוק כבל" במסך החדר). הרקע: אחרי #866 התברר
  ש-6/6 דיסקי הכיתה נושאים 137–55,242 שגיאות CRC — היסטוריה של כבלים,
  לא מצב הדיסק — וההכרעה הקודמת (#652) הייתה עוצרת ושואלת על כולם.
- **מאפיין SMART 199 נקרא לפי מזהה, לא לפי שם** (#866). סמסונג מדפיסה
  `CRC_Error_Count` ולא `UDMA_CRC_Error_Count`; לפי שם נקרא 0 תמיד.
- **מסך המשכפל: דיסקים לפי SATA 1/2/3 ולא לפי sdX, ודיסק שנכשל
  בשיכפול הקודם מוצג באדום** (#867). אותיות sdX מתחלפות בין אתחולים.
- **13 טסטים נתנו לסוכן `DEVROOT=/dev` — ומאז #845 כל ריצת שער סימנה
  `IMAGECTL-FAILED` על דיסק המערכת של שרת המעבדה** (#870). DEVROOT
  תמיד בתיקיית הטסט; שומר סטטי ושומר בזמן-ריצה (`hostguard.detach_host_dev`).
- **`monitor.c`: ‏`fatal()` מתוך callback של LibVNCServer, סדר ניקוי הפוך,
  מקשים שנשארים לחוצים, זומבי מ-`run_power`** (#839). אירוע uinput שנפל
  נרשם ונזרק במקום להפיל את המוניטור; ‏`rfbScreenCleanup` לפני
  ‏`UI_DEV_DESTROY`; ‏`clientGoneHook` משחרר מקשים/כפתור של לקוח שנעלם
  באמצע לחיצה; ‏`SIGCHLD=SIG_IGN` מונע זומבי כש-`exec` נכשל.
- **דיסק שהכתיבה אליו נכשלה נשאר עם GPT תקין של המקור ונראה "נכון"** (#845).
  הטבלה נכתבת לפני הזרם, ומחשב 2/sda שנפל אחרי 15.5MB הראה ב-`sgdisk -p`
  בדיוק מה ש-sdb/sdc שהצליחו הראו. עכשיו `agent/lib/failmark.sh` מסמן את
  היעד שנכשל **על הדיסק**: כל מחיצה נקראת `IMAGECTL-FAILED` וה-ESP מאבדת
  את סוג EF00 — סימון הפיך, לא מחיקה. רק היעד שעובר עכשיו ל-failed אחרי
  שהטבלה נכתבה עליו; תוצאת הסימון (או כשלו) מצטרפת לשדה `error` של היעד.

### תיעוד
- **תבנית ה-Issue ו-`SECURITY.md` הניחו שהריפו ציבורי** (#586).
  `the private repository` פרטי; Issue שם מותר. מה שאסור הוא פרסום לציבורי
  לפני תיקון. Advisory נדרש כשהחולשה נוגעת למי שאינו נדב.

### נוסף
- **בחירת המחיצה להרחבה מהקונסולה, בפתיחת סבב כיתה או סבב חדר** (#59).
  עד כה השחזור בחר לבד את מחיצת windows/linux האחרונה פיזית להרחבה
  (#58), בלי דרך לעקוף — וזה בדיוק הרגע היחיד שבו גודל היעד ידוע.
  חלון בפתיחה מציג את הבחירה האוטומטית (שם המחיצה וגודלה) ומאפשר
  לכבות את ההרחבה או לבחור מחיצה אחרת ביד; שתיהן נרשמות ביומן. סוכן
  ישן, ומשיכת יוניקאסט/התפריט הטקסטואלי שלא עודכנו, ממשיכים בבחירה
  האוטומטית בלי לדעת שהשדה קיים.
- **שלושה בוטים שתופסים מצב שסטה.** `bot-stale-baseline` מדווח כשהבסיס
  של `ic-test` חסר, יושב ב-`/tmp`, או נושא SHA שאינו `origin/main`;
  `ic-test` עצמו כותב עכשיו ל-`/srv` עם ה-SHA בשורה הראשונה.
  `bot-initrd-lag` משווה את הקומיט האחרון ב-`agent/` לזמן ה-initrd
  הפרוס (קריאה בלבד). `bot-env-drift` משווה `packages:` ב-user-data
  מול מה ש-`apt` התקין בפועל, בשני הכיוונים, ותופס גם `gcc` בלי
  `libc6-dev`. הבדיקה רצה לפני המודל; המודל מנסח.

### אבטחה
- **ניתוק על חוסר פעילות הכריז "נותקת" בלי ראיה שהסשן בוטל** (#516).
  כש-`POST /logout` נכשל (רשת, 500, שרת מתאתחל) הקונסולה עברה למסך
  כניסה עם "נותקת עקב חוסר פעילות." — העוגייה נשארה, ורענון החזיר
  מחובר. המפעיל קם בהנחה שניתק. עכשיו "נותקת" מוצגת רק אחרי תשובה
  חיובית מ-`/logout`; כשל משאיר את הסשן המקומי ומציג שהניתוק לא אושר.
- **ארבע בקשות `GET` שלחו תחנת כיתה לדיסק המקומי** (#536).
  `GET /boot/menu?mac=<MAC>` לקח את ה-MAC **מהשאילתה**, ו-`bootguard`
  ספר עליו ניסיון אתחול. ‏`ATTEMPT_LIMIT` הוא 3, ולכן ארבע בקשות בלי
  גוף ובלי עוגייה גמרו את תקציב האתחולים של תחנה חיה בסבב פתוח —
  והשומר שנועד להציל אותה מלולאה הוא זה שהוציא אותה. ‏MAC בשאילתה אינו
  זהות; מה שכן ניתן לאמת הוא על איזו מכתובות השרת הבקשה התקבלה. בקשה
  שלא התקבלה על וילן ההפצה נענית כרגיל — תחנה מחוץ לווילן ממשיכה למשוך
  תפריט לגיטימי (תרחיש 3, ‏#39) — אבל **אינה נספרת**, מאותה סיבה שהיא
  אינה נספרת כלולאה ב-#42: מחוץ לווילן ההפצה השרת אינו מגיש את שרשרת
  האתחול, ואין לו ראיה שהמכונה עברה בתפריט שלו.

### תוקן
- **התחלת סבב עם 0 חברים נדחית ב-409, בשני המסלולים** (#843). "התחל"
  לפני שמישהו הצטרף העביר את הסבב ל-`running`; ‏hello מצטרף רק לסבב
  `open`, ולכן זה היה גל שאיש אינו יכול להצטרף אליו — udp-sender המתין
  180ש', רשם `send_failed`, והסבב נשאר `running` ריק (נמדד במעבדה
  15/09). עכשיו `start_now` דורש מצטרף אחד לפחות, הסבב נשאר `open`,
  ומסך החדר מציג את הסיבה במקום לחיצה שקטה.
- **‏28 כשלי ווינדוס שהסתירה את הרגרסיה** (#312). לכל אחד הכרעה:
  תיקון בטסט (מפריד נתיב, `port_holders` ב-fixture, `as_posix`) או
  `skipif` מוצהר (`/proc/net/udp`, ‏`SO_BINDTODEVICE`, קישור סימבולי).
  שער ריק: כשל חדש בווינדוס אינו "עוד אחד מה-28" — הוא נופל בשמו.
- **`fanout` דיווח `ok` על EOF מוקדם** (#427). קלט ריק, יצרן שנהרג
  באמצע, ואימג' שלם נכנסו לאותו מסלול EOF ויצאו 0. עכשיו זרם ריק הוא
  `failed empty stream`; `FANOUT_EXPECTED_BYTES` שאינו תואם הוא
  `short`/`long stream` בשמו; `fsync` (לא-FIFO) ו-`close()` שנכשלו
  אינם `ok`. המונה נשאר בייטים שנמסרו לצינור — `done` הוא האישור.
- **מגירה סומנה `done` בלי שנכתב עליה** (#426). `run_restore_drawers`
  הריץ `manifest_plan | while` — בלי `pipefail` כשל היצרן נבלע, לולאה
  על אפס שורות נראתה כמו סיום, ו-`finish_grow` חתם `done` על דיסק
  שרק טבלת המחיצות שלו שונתה. עכשיו התוכנית מחומרנת לקובץ, נספרות
  מחיצות כתובות מול צפויות, ואי-התאמה = `failed` בכל המגירות החיות.
- **ארבעה שערי בדיקה ב-diskless-PXE הדפיסו PASS כשהסריקה לא רצה** (#304).
  `if grep ... 2>/dev/null` על נתיבים יחסיים קרא את קוד 2 של grep
  (שורש חסר, גם עם התאמה) כנקי. עכשיו 0/1/אחר נקראים בשם, PASS נושא
  כמה קבצים נסרקו, אפס הוא כישלון, ו-`ci/run.sh` קורא בנתיב מוחלט.
- **חמישה בודקים ב-diskless-PXE דיווחו תקין כשמצאו בעיה** (#307).
  `check-host`/`check-runtime-deps` יצאו 0 אחרי WARN; `wait-online`
  התעלם מה-URL; `imagectl-env` נפל ל-localhost; `detect-target` איבד
  דיסק עם MODEL דו-מילתי ו-`plan.sh` קיפל שלושה מצבים ל-NONE.
- **`diskless-pxe/rootfs/build.sh` בנה rootfs ריק והכריז הצלחה** (#385).
  רשימת החבילות הורכבה מ-`$(grep ... packages.txt | tr ...)`. קוד
  היציאה של ה-pipeline הוא של `tr`, ו-POSIX זורק את הסטטוס של `$( )`,
  אז `packages.txt` חסר או שכולו הערות — ו-`apk add` בלי ארגומנטים
  יוצא 0. עכשיו `grep` נקרא בשם (0/1/2), הנתיב נפתר מ-`$0`, והצלחה
  מדפיסה כמה חבילות הוזנו.
- **ספרייה משותפת חסרה בבניית ה-initramfs יצאה 0** (#507). `copy_libs` בלע `ldd` שנכשל (`|| true`, תיקון #12 ל-wrapper של shell), דילג על `libfoo.so => not found` ב-`[ -f ]`, ובלע `cp` שנכשל. wrapper נשאר תקין; ספרייה חסרה או `cp` שנכשל עוצרים את הבנייה.
- **`--http-root` של המתקין לא הגיע לשרת** (#395). הדגל יצר תיקייה
  והעתיק אליה את הקרנל, אבל `imagectl-server.service` הריץ את
  `server.main` בלי `--boot-dir` — ברירת המחדל הקשיחה
  `/srv/imagectl/boot`. התקנה שנראית מוצלחת, ואף תחנה אינה יכולה לעלות.
  עכשיו המתקין מזריק `--boot-dir` דרך `IMAGECTL_STORAGE_ARGS` ב-drop-in.
- **ה-uploader של `phase_capture` לא שלח `X-Imagectl-Task-Token`** (#737).
  `PUT /api/v1/capture/.../files` נעצר ב-401, וה-e2e לא בדק את נתיב
  ההעלאה מעבר לאימות. עכשיו האסימון מ-hello נשלח כמו אצל הסוכן האמיתי.
- **`disk_guid` ריק באימג' Windows עבר בקליטה בשקט, והשחזור הגיע ל-`done`**
  (#571). הסוכן גוזר את `disk_guid` מ-`sgdisk -p`, וכשל קריאה יוצא
  מחרוזת ריקה; `apply_gpt` דילג על `sgdisk -U` בלי אפילו ה-WARNING של
  #537, והמגירה הגיעה ל-`done` עם טבלה בלי GUID הדיסק — `winload.efi
  0xc000000e` על כל מחשב משוחזר (#26). `disk_guid` ריק אינו "אין צורך
  ב-GUID" אלא "לא ידענו מה ה-GUID" (עיקרון 5). ההכרעה: אימג' Windows
  אינו תקין לשחזור בלי `disk_guid`, ולכן **הקליטה מסרבת לו, לא השחזור**
  (עיקרון 6) — נתפס לפני הכניסה לספרייה. לינוקס פטור: הוא אינו קשור
  ל-`disk_guid` (GRUB מאתר לפי UUID של מערכת הקבצים), ונקלט בלעדיו כרגיל.
- **`idea-refine` דילג על כל תפקידו ויצא ירוק** (#538). התנאי
  `if: hashFiles('/tmp/thread.json') != ''` נשען על פונקציה שפועלת רק
  בתוך `GITHUB_WORKSPACE`: כל קובץ שמחוץ לעץ מסונן ("Ignore '...' since
  it is not under GITHUB_WORKSPACE") והתוצאה היא **מחרוזת ריקה תמיד** —
  נמדד מול המימוש עצמו (`@actions/glob` 0.7.0). לכן השלב שכותב `READY`,
  ואיתו שאלות ההבהרה ופתיחת ה-Issue, לא רצו מעולם. התנאי הוסר, ובמקומו
  `test -s /tmp/thread.json` שנכשל בקול. `tests/test_workflow_hashfiles_scope.py`
  נופל אם `hashFiles` תחזור לנתיב שמחוץ ל-workspace באיזשהו workflow.
- **`sgdisk -U` שיצא 0 לא הוכיח שה-GUID נכתב** (#572). `verify_table`
  כבר קרא את המחיצות בחזרה מהדיסק, אבל לא את GUID הדיסק. קוד יציאה 0
  מ-`sgdisk -U` אינו ראיה — אותה משפחה כמו `ethtool -s` (R17). Windows
  קושר את ה-BCD ל-GUID הזה; ערך שלא נכתב הוא `winload.efi 0xc000000e`
  על כל כיתה (#26). עכשיו הטבלה נקראת בחזרה, והיעד נכשל אם ה-GUID
  על הדיסק אינו מה שהוצהר במניפסט.
- **כישלון בקביעת GUID הדיסק היה WARNING, והשחזור הגיע ל-`done`** (#537).
  `sgdisk -U` הוא השורה היחידה ב-`apply_gpt` שלא הסתיימה ב-`|| return 1`.
  Windows קושר את ה-BCD ל-GUID של הדיסק; GUID אחר הוא `winload.efi 0xc000000e`
  — בדיוק #26. עכשיו היעד נכשל, כמו כל שכניו בטבלה. מגירה אחת שנכשלה
  אינה עוצרת את השאר — `return 1` מ-`apply_gpt` כבר מטופל כך בחדר השיכפולים.
- **כשל דיסק במגירה היחידה דווח כקטיעת זרם** (#440). כשהמגירה האחרונה
  מתה באמצע כתיבה, `fanout` מפסיק לקרוא ויוצא 1, המקור מקבל SIGPIPE
  (`source.rc=141`), וההודעה אמרה "הזרם נקטע — הבעיה ברשת או בשרת".
  התקלה בכבל SATA. עכשיו כל מגירה מדווחת מ-`fanout.out` ומהלוג של
  partclone, ו-141 אינו סיבת רשת.
- **כשל בהרחבת מערכת הקבצים נרשם כ-`done`** (#444). `ntfsresize` /
  `resize2fs` / `e2fsck` שיצאו בכישלון, או מערכת קבצים בלי כלי הרחבה
  אחרי שה-GPT כבר גדל, השאירו את היעד `done` — Disk Management הראה
  מחיצה גדולה עם NTFS בגודל המקורי. עכשיו היעד `failed` וההודעה נוקבת
  בהרחבה.
- **רץ הסוכנים כבר לא מציג כשל של `gh`/`git` כ"אין עבודה"** (#428).
  קוד היציאה נבדק אחרי כל קריאה; ה-SHA נקרא בחזרה לפני שהפרומפט מצהיר
  על `origin/main`; ותביעה יתומה משתחררת ב-`finally` גם כש-`grok.exe`
  נזרק. שורת `STATUS:` מבחינה בין `no-work` לכשל, ו-`LastTaskResult`
  אינו 0 על נפילה. ויתור ה-`--jq` עצמו כבר נחת ב-#423; כאן הוא עובר
  ל-`runner-lib.ps1`, שם `Convert-GhJson` הופך פלט ריק לחריגה במקום
  לרשימה ריקה.

---

## [v0.19.0] - 2026-09-04

66 מיזוגים מאז `v0.18.0` ואפס תגים — בדיוק #240 ("תג לכל תיקון הוא כלל
בלי מנגנון"). הרשומה הזו סוגרת את הפער.

### נוסף
- **שלוש שורות חדשות על מסך הבריאות והיומן — אלה השינויים שהמפעיל רואה
  בגרסה הזו, והם מה שמצדיק את קפיצת ה-minor.**
  - **סינון וחיפוש ביומן הקונסולה** (#115). עד היום היומן היה גלילה
    בלבד — כדי למצוא מתי מחשב מסוים פנה, המפעיל גלל ידנית מאות שורות.
    מהיום יש סינון לפי סוג אירוע, מכונה/MAC, חיפוש חופשי וטווח תאריכים,
    בלי טעינה מחדש. **המלכודת שנתפסה בטסט:** מה שהמפעיל מקליד אינו מה
    שכתוב בעמודת `detail` הגולמית — חיפוש "מבנה מדעים" חייב למצוא קבוצה
    ששמורה כ-`grp_9f2e`, ולכן הסינון לפי מכונה וחיפוש חופשי רץ **אחרי**
    התרגום לעברית, לא על המזהה הפנימי. החיפוש סורק את 20,000 השורות
    האחרונות בלבד; כשיש יותר, המסך מציג במפורש "החיפוש מכסה רק את
    השורות האחרונות" — כדי ש"לא סרקנו הכול" לא ייראה כמו "אין תוצאות".
  - **שורה אדומה בבריאות למחשב שפונה מרשת שאינה וילן ההפצה** (#137). עד
    היום פנייה כזו נרשמה ב-`log.info` אחד ומסך הבריאות הכריז "הכול
    תקין" — כפי שקרה בפועל כששתי מכונות פנו מ-`10.10.10.8` בעוד וילן
    ההפצה הוא `10.44.12.10`. הבדיקה יושבת במודול נפרד
    (`server/foreign_vlan.py`) ולא כהרחבה של שומר "מחשבים שנופלים
    לסוכן" הקיים, כי מכונה יכולה להיכנס לכל היותר לאחת משתי הרשימות.
  - **שורה בבריאות לסחיפת ה-shim מול העדכון שדביאן מספק** (#329).
    המתקין מעתיק את ה-shim ל-TFTP פעם אחת ואינו מתעדכן; מיקרוסופט
    דוחפת עדכוני SBAT שמבטלים גרסאות ישנות, ואז **הצי כולו** מפסיק
    לעלות ב-PXE בבת אחת בלי שנגענו בקוד. הבדיקה משווה sha256 בין
    ה-TFTP לעותק החי, ומדווחת "לא ידוע" (לא "תקין") כשאי-אפשר לקרוא
    אחד מהם — שרת בלי `shim-signed` מותקן לא היה מדווח בטעות ששרשרת
    האתחול עדכנית.
- **תעודת החתימה של מטעני האתחול נגזרת בקליטה** (#85). הלנובו קיבל
  שחזור מלא של tiny11 ואז "Secure Boot Violation": `bootmgfw.efi` חתום
  ב-Windows UEFI CA 2023 והקושחה מכירה רק תעודות 2011. עכשיו הקליטה
  קוראת את טבלת האישורים על ה-ESP וכותבת אותה למניפסט כ-**רשימה**
  (מדידה על שרת המעבדה הראתה שקובץ PE אחד נושא יותר מחתימה אחת —
  מחרוזת יחידה הייתה מסתירה בדיוק את זו שהמכונה כן מכירה). שדה חסר
  (`[]`, אין חתימה) ושדה שנכשל (`null` + `boot_ca_error`) הם שני מצבים
  שונים ונכתבים תמיד — עיקרון 5. **הסקופ הוא קליטה + מניפסט בלבד: אין
  עדיין שער שחזור שקורא את השדה**, וזה מחכה להכרעה נפרדת.
- **בחירת initrd לפי תפקיד המכונה** (#32) — `build`/`classroom` יקבלו
  `initrd.img.gui`, ‏`cloner` וכל תפקיד אחר ממשיכים ב-textual. הבחירה
  נגזרת פעם אחת ב-`decide()` **לפני** ההסתעפות, ולכן מכסה מבנית את כל
  שלושת מסלולי ה-AGENT של cloner ולא רק את אחד מהם — בדיוק המלכודת
  ש-#320 (למטה) נפל בה. ברירת המחדל הבטוחה: תפקיד לא מוכר, MAC לא רשום
  או שקובץ ה-GUI פשוט לא קיים — כולם נופלים לטקסטואלי. **הפיצ'ר עדיין
  אינו פעיל בפועל**: לא נבנה `initrd.img.gui` ולא הוגדר squashfs
  (#327); זה יתחיל לעבוד ברגע שמישהו יריץ `--with-gui` ויעתיק אותו.

### שונה
- **הריפו התפצל לארבעה** (#318, #321, #324). מעבר `ImageCtl` ← בדיוק
  אותו שם ← נתפס תוך כדי על ידי פרויקט **אחר**, ומרגע השינוי כל הפניה
  קשיחה ל-`NadavOked/ImageCtl` בריפו הזה הצביעה על קוד זר: ה-badges
  ב-README הציגו בפועל CI ירוק **של הפרויקט האחר** (200, לא 404 — סימן
  ירוק אמיתי, רק לא שלנו), וכלים כמו `agent-claim.sh` ו-`record-deploy.sh`
  היו תובעים Issues ורושמים פריסות בריפו הלא נכון בהצלחה לכאורה. תוקנו
  87 הפניות תיעוד, חמישה כלים הפכו ל-fail-closed על ריפו לא מוגדר
  (`${IMAGECTL_REPO:?...}` במקום ברירת מחדל מנחשת), וה-badges המתים
  הוסרו. `CLAUDE.md` מתעד עכשיו את המבנה הרבע: `the private repository`
  (פרטי, ריפו העבודה) / `ImageCtl` (ציבורי, פרסום נקי) / `otogit`
  ו-`otogit-lab` (תשתית סוכנים). זה שינוי מבני, לא יכולת שהמפעיל רואה,
  ולכן patch מבחינת הכלל — אבל ראוי לפסקה כי הוא משנה לאן כל הפניה
  עתידית בריפו צריכה להצביע.
- **שומר הפקודות ההרסניות (`guard-bash.py`) עבר מסע שלם בגרסה אחת: נוצר,
  הוסר בטעות, הוחזר, וחודד.** נוצר (#250) כ-hook על כל קריאת Bash
  שחוסם מחיקת דיסק, הרס בגיטהאב וגישה למעבדה. ב-04/09 הוא הוסר
  מ-`.claude/settings.json` באבחון שגוי — "הקבצים עברו ל-otogit" —
  שהתברר כתלוי בעץ עבודה שפיגר 148 קומיטים; ברגע שעודכן, הקבצים היו
  שם כל הזמן. הוחזר (#359) עם בקרה שלילית לשני הכיוונים: חוסם פקודה
  הרסנית **וגם** מעביר פקודה תמימה — כי שומר שחוסם הכול הוא ניתוק, לא
  שומר. ואז חודד (#367/#368): הכלל שהגביל גישה למעבדה חל גם על
  **המתאם** עצמו, לא רק על subagents — בזמן שהנימוק בקוד כבר אמר
  שהחריגה מיועדת רק להם. ההבחנה נגזרת ממנגנון, לא ממוסכמה: `.git` הוא
  תיקייה בעץ הראשי וקובץ בכל worktree מבודד, וזה בדיוק הגבול בין מתאם
  לסוכן מאז שכל סוכן מקביל רץ ב-`isolation: "worktree"`.
- **הצי החינמי של מודלי הסוכנים נבנה והוכח בלייב** (#277, #278, #279,
  #280, #281, #283, #284, #287, #300, #305). ‏LiteLLM עם hard $0 על
  פרוקסי מקומי, ניתוב לפי אופי המשימה (`routing.order` הפך ממסמך
  למנגנון אכוף), מונה תקציב שנבדק **לפני** ההוצאה ולא אחריה, ומודל
  Cloudflare חי שהוכיח שהצי כולו עובד קצה-לקצה. זו תשתית לעבודת
  הסוכנים על הריפו — לא קוד ImageCtl.
- **תשתית איכות ל-PR-ים ולסוכנים** (#249, #251, #253, #259, #262,
  #263, #264, #267, #268, #270, #271, #273, #274, #289, #325, #339).
  בין השאר: `tools/issue-new.sh` שמסרב **לפני** `gh issue create` אם
  חסר label/milestone (במקום Issue חצי-פתוח ש-70 מהם הצטברו); שער
  ‏shellcheck שמכשיל אם קובץ מעטפת חדש לא נרשם; דילוג מוצהר וסָפיר
  לטסטים שדורשים PowerShell שאינו על שרת המעבדה, במקום אדום קבוע
  שמנרמל את עצמו (#295); ותיקון להרנס בדיקות הקליטה שלא טען
  `manifest.sh` — ריצה "מוצלחת" הפיקה מניפסט עם `os: ""` וכל שדה ריק,
  והטסטים ספרו את זה כהצלחה (#338). כל אלה תשתית עבודה על הריפו, לא
  שינוי בהתנהגות ImageCtl.
- **חבילת `vendor/diskless-pxe` הוכנסה לגיט, ושומר הפקודות ההרסניות
  שבתוכה תוקן** (#231). ‏`! grep ...` תחת `set -eu` הוא pipeline
  שמתחיל ב-`!`, ו-`set -e` **אינו** חל עליו — דווקא כש-grep מצא פקודה
  הרסנית, השומר הדפיס אותה והכריז `PASS`. **החבילה הזו עדיין אינה
  מחוברת לאף מסלול אתחול בריפו** (לא ל-`dhcp-boot`, לא ל-`grub_menu.py`
  ולא ל-`/srv/tftp`) — החלטת האינטגרציה פתוחה ב-#230 וממתינה לנדב,
  ולכן זה תיקון בקוד ספרייה שיושב בגיט ולא עוד תכונת ImageCtl.
- `tools/lab/demo-steps.ps1` מקבל מצב `-Physical` להדגמה מול חומרה
  אמיתית ולא רק Hyper-V (#296) — התסריט נתקע ביום ראשון מול המנהל כי
  15 קריאות הלכו ל-cmdlets שלא קיימים בלי VM. כלי הדגמה בלבד, לא
  ImageCtl עצמו.

### תוקן
- **שני באגים, לא flake: תהליכון uvicorn ממוחזר השבית כתיבה לדיסק עד
  אתחול השרת** (#272). טסט מקביליות נפל בקביעות ב-CI ולא במעבדה — כי
  ‏`/tmp` במעבדה הוא tmpfs (‏`fsync` הוא no-op שם) ובכל CI זה דיסק
  אמיתי; עם השהיית כתיבה מלאכותית (`dm-delay`) הכשל חזר 3 מתוך 3
  במעבדה גם כן. שני באגים באותה שורה: **הרעבת כותב** (‏sqlite אינו
  מבטיח הוגנות בין כותבים מתחרים) ו**כתיבה שנכשלה שמרעילה את החיבור**
  — ‏pysqlite פותח `BEGIN` לפני כל DML, ובלי `rollback` החיבור נשאר
  בתוך טרנזאקציה; מכיוון שתהליכוני uvicorn ממוחזרים, **אירוע עומס
  חולף אחד השבית כתיבה לאותו תהליכון עד שהשרת עצמו אותחל מחדש** — לא
  עד שהנעילה השתחררה. התיקון: `with _write_lock, writing(conn)`
  סביב `net_seen`.
- **אותו חיבור מורעל תוקף גם את `agent_loops.note` ואת `bootguard.guard`
  — והשני חמור יותר** (#356). ‏#272 (למעלה) תיקן את התבנית ב-`net_seen`
  בלבד; שני אתרים נוספים על **אותו מסלול hello** נשאו את אותה צורה
  בדיוק. חיבור מורעל ב-`bootguard._record` מחזיר `None`, ‏`guard`
  מתרגם את זה ל-`exhausted` (נכון — עיקרון 5), והתוצאה בפועל היא
  **כיתה שלמה שנשלחת לדיסק המקומי באמצע סבב** כי שומר שקט אינו שומר.
  התיקון זהה: אותם שני מנגנונים קיימים ב-`server/db.py`, בלי הרחבה.
- **שידור בלי מקבל אחד נתקע לנצח במקום להיכשל** (#341). `server/sender.py`
  לא העביר `--start-timeout` ל-`udp-sender`, ו-`--max-wait` מתחיל
  לספור **רק מהמקבל הראשון** — כלומר מחשב שיכפול שלא הגיע (כבל, BIOS,
  ‏VLAN, MAC לא רשום) השאיר את המסך קפוא בלי הודעה, לא נכשל. עכשיו
  הפקיעה אומרת בפירוש כמה זמן חיכתה ומה לבדוק, וחלון-חסד סוגר את
  האבחון הזה משני הכיוונים כדי שכישלון ארוך-אחרי-שהתחיל לא ייוחס
  בטעות ל"אף אחד לא הצטרף".
- **סבב חדר נשאר תלוי לצמיתות על גל שנסגר מתחתיו** (#217). שני מחשבי
  שיכפול שסיימו גל **באותו רגע** — בדיוק התרחיש שחדר השיכפולים קיים
  בשבילו — יכלו להשאיר את `room_rounds` מצביע על סשן סגור, בלי אף
  מסלול חזרה: החדר נראה פתוח, אף גל לא נפתח, וה-`open_round` הבא מסרב
  "כבר יש סבב פעיל". ענף שלישי ב-`tick` מאפס את המצביע **לפני** שהוא
  פותח גל חדש, ומאמץ יורש יתום שכבר תפס את חריץ המולטיקאסט לפני שהוא
  מנסה לפתוח שני. (מתוך שלוש טענות שנבדקו כאן — רק אחת אושרה; שתיים
  הופרכו במדידה, וגם הן קיבלו טסט ששומר על ההפרכה.)
- **`record_hello` יכול להשאיר נעילת כתיבה יתומה** (#290) — הצטרפות
  לסבב פתוח היא רצף של שתי כתיבות בלי `rollback` ביניהן; כשל בשנייה
  משאיר את הנעילה תפוסה, וכל השאר ממתינים `busy_timeout` שלם ומקבלים
  "database is locked" שנראה כמו עומס. `db.writing()` — context manager
  חדש — משחרר במקום אחד. סקירת **כל** רצפי הכתיבה ב-`server/` (AST,
  שני מעברים כולל כתיבה בתוך לולאה) מצאה שלושה אתרים דומים נוספים,
  נדירים ו-admin-only — נפתחו כ-#313 ולא תוקנו "על הדרך".
- **תפריט ה-GRUB של cloner נשא דרך מלאה אל הכוננים למרות ערך תפריט
  יחיד** (#320). `decide()` החזיר את ההחלטה הנכונה מאז #17, אבל הקובץ
  שנרנדר בפועל עדיין כלל `chainloader` ו-`menuentry "Boot from local
  disk"` — לא גלויים בתפריט (`timeout=0`, `hidden`), אבל קיימים בקובץ
  על 12 נתיבי EFI. הדרישה היא **שלא תהיה דרך, לא שקשה להגיע אליה.**
  התיקון מכסה גם את שני מסלולי ה-AGENT הנוספים של cloner
  (`session-joinable`, `task-assigned`) שהכיסוי המקורי פספס.
- **הנפילה לדיסק המקומי לא הבחינה בין UEFI ל-Legacy BIOS** (#323).
  על i386-pc, `chainloader` על קובץ `.efi` אינו מעלה Windows — הוא
  קופץ לתוך PE שהקושחה אינה יודעת להריץ, וסורק את כל הכוננים במצב לא
  מוגדר. שומר על `$grub_platform` (שהמידע קיים בו לפני כל פנייה
  לשרת) עוצר את הנפילה ל-Legacy; UEFI ממשיך לקבל את ההתנהגות הקודמת
  בדיוק.
- **פריסה שגדולה מכונן היעד נכשלה בבדיקה ידנית מול כיתה, אחרי שהקליטה
  כבר רצה שעה** (#87). `capture_disk` מעולם לא שאל "לאיזה כונן האימג'
  הזה נכנס". שער חמישי חדש (`CAPTURE_TARGET_BYTES`) מסרב **לפני**
  שבייט אחד זז, ומדווח שלושה מספרים: מה צריך, מה יש, כמה לכווץ.
  `null` ברצפה פירושו "לא נבדק", לא "נבדק ונכנס" — עיקרון 5. הכיווץ
  עצמו (destructive ל-NTFS של מחשב הבנייה) לא מומש כאן; #87 נשאר פתוח
  עד שמחיצה מכווצת בפועל.
- **כישלון שידור נקב רק ב"נכשל", לא במי שמחזיק את הפורט** (#202).
  ‏`udp-sender` שנתקל בפורט תפוס דיווח כתובת+פורט בלבד; עכשיו ההודעה
  נוקבת בתהליך ובמזהה שמחזיקים אותו, כשמצליחים לזהות אותו — ומבחינה
  בין "תפוס" ל"פנוי אבל הכישלון לא ברור" ל"הבדיקה עצמה לא רצה", שלוש
  הודעות לשלושה מצבים שונים ולא אחת שקוברת אותם.
- **מסך הכשל בעליית GRUB אמר "No operating system found" גם כשמערכת
  הפעלה נמצאה ונדחתה** (#61). `chainloader` שנכשל לא מנע את הרצת
  `boot` שאחריו, ולכן ההודעה האמיתית נקברה מתחת ל"you need to load
  the kernel first". מהיום המסך אומר איזה מטען אתחול נמצא ובאיזה
  נתיב, ומזכיר Secure Boot רק כש-GRUB עצמו מייצא סימן שהוא זה שדחה
  אותו — לא ניחוש.
- **התקנה נקייה על מכונה ריקה תוקנה בחלקה — שני חוסמים נשארים פתוחים,
  בכוונה** (#166, refs ולא closes). תוקנו: הרשאת הרצה שחסרה לסקריפט
  ההתקנה (`command not found` על קובץ קיים), הודעת שגיאה שקטה בכישלון
  clone לריפו פרטי, תיעוד שהבטיח שלב שלא קיים, ו-VHDX sparse שמפיל
  ‏Hyper-V בלי הסבר. **מה שנשאר לא נבדק: `/srv/imagectl/boot` נשארת
  ריקה אחרי ההתקנה** (המתקין לא בונה initrd ולא מעתיק קרנל — כל תחנה
  עם משימה מקבלת 404), **ומסך הבריאות מדווח `ok` על שרת שלא יכול
  לשרת** — הבדיקה בוחנת רק את שורש ה-TFTP. שני אלה הם עיקרון 5 בדיוק
  במקום שהמפעיל מסתכל בו, ונשארים פתוחים ל-#166.

### תיעוד
- `docs/architecture/grub-generator.md` מתאר עכשיו את מה שהקוד עושה בפועל, ולא רק
  את הכוונה מאחוריו (#198) — אותה מחלה שהניעה את `AGENTS.md` בעבר:
  מסמך שמבטיח מה שאין.
- מסירות יומיות, יומני עבודה וסקילי-תיעוד לסוכנים (12 מיזוגים: #254,
  #260, #265, #275, #285, #288, #311, #335, #349, #357, #358, #360)
  נבלעו כאן — הם היסטוריה תפעולית, לא שינוי שראוי לדעת עליו בפורמט
  הזה, ויש להם `git log`. שלושה מיזוגים נוספים בחלון הזה הם `merge
  main into <branch>`/פתרון התנגשות בתוך ענף קיים ואינם PR-ים
  עצמאיים.

---

## [v0.18.0] - 2026-09-02

### נוסף
- **ערך ImageCtl אחד בתפריט GRUB, לפי תפקיד המכונה** (#144). מכונה
  רשומה בלי משימה קיבלה עד היום **שני** ערכי ImageCtl זה לצד זה, ואין
  על המסך דבר שמסביר את ההבדל ביניהם. נדב אתחל את הלנובו
  (`role=classroom`), בחר `ImageCtl` — **והמכונה אתחלה בלי לעשות
  דבר**, כי טבלת ההחלטה של הסוכן מחזירה `local` לתפקיד הזה כשאין
  משימה; הערך שהיה שימושי לו הוא דווקא ערך השחזור. מהיום יש ערך אחד,
  והמצב שלו נגזר מהתפקיד: `build` נכנס במצב רגיל (מסך הקליטה/ההפצה,
  #29), ו-`classroom` — וכל תפקיד לא מוכר — נכנס
  ב-`imagectl.mode=recovery`. **זה השינוי היחיד בגרסה הזו שהמפעיל
  רואה, והוא זה שמצדיק את קפיצת ה-minor.** מה שלא זז: `cloner` עדיין
  הולך ישר לסוכן בלי תפריט (#17), מכונה לא מזוהה עדיין עולה מהדיסק מיד
  (`timeout=0`, בלי ImageCtl כלל), והכרעת #140 עומדת — התפריט גלוי,
  בלי טיימר, `set default=local`. השינוי הוא **כמה ערכים**, לא **אם יש
  תפריט**. שורת הקרנל לא השתנתה (עיקרון 2), והפלט ASCII.
- **תשתית לסוכנים אוטונומיים, שכולה עוברת דרך הריפו** (#209, #216).
  ‏Discussions, ‏Issues ו-labels הם המצע היחיד שכל הסוכנים (Claude,
  ‏Codex, ‏Gemini, ‏Grok) מגיעים אליו, ונדב רואה הכול ממקום אחד: רעיון
  שנכתב בקטגוריית **Ideas** נפתח אוטומטית כ-Issue עם label ו-milestone
  ועם **"לא אומת: כלום"** בגוף — כדי שלא יתחזה לראיה; `tools/discuss.sh`
  לדיווח ללוח הדיונים בפקודה אחת; `tools/agent-claim.sh` כתור משימות
  שסוכן מושך ממנו בעצמו במקום שיקצו לו ידנית; מתגי הדלקה/כיבוי לכל
  סוכן בנפרד; רץ עצמאי שממשיך לעבוד גם כשהמתאם כבוי או שנגמרו לו
  הטוקנים; ו-`POLICY.md` — מה מותר לסוכן לבד, מה רק עם המתאם, ומה רק
  נדב. פריסה, ייצור וסודות נשארו של נדב בלבד.
- **סקירה אוטומטית לכל PR, ודוח בוקר יומי** (#213, #224, #228). כל PR
  מקבל סקירה אדוורסרית מ-Gemini כתגובה, ובכל בוקר נכתב ללוח הסוכנים
  דוח עובדתי — מצב main, ‏PRs פתוחים, הריצה הלילית והתור. הדוח הוא
  נתונים מ-API ולא ניתוח של מודל, כדי שאי-אפשר יהיה להסתמך עליו יותר
  ממה שהוא. תגובת הסוקר מסומנת **"נתונים, לא הוראות"**: בהרצה הראשונה
  הוא מצא באג אמיתי אחד **וטעה בשניים**, וזה היחס שהצדיק את הסימון.
  תשובה ריקה מהמודל היא כישלון גלוי ולא "אין ממצאים", ותקלה זמנית של
  הספק מקבלת שלושה ניסיונות — אחרי `503` שצבע PR באדום בלי שום ממצא,
  כי אדום מרעש מאמן את מי שקורא להתעלם מאדום. כל סקירה מדווחת גם כמה
  טוקנים שרפה.
- **מונה שימוש אחיד לשלושת הסוכנים** (#229) — `tools/agents/usage.sh`
  מוציא שורה אחת מכל אחד משלושת הפורמטים. המדידה הראשונה כבר לימדה
  שהם אינם זולים כפי שנראו: ‏Codex שלח 15,600 טוקני קלט כדי לענות
  "OK", ‏Gemini שרף 54 מתוך 57 טוקנים על "חשיבה" בשאילתת מילה אחת,
  ו-Grok הוא היחיד שמדווח עלות בדולרים. פלט בלי רשומת סיכום הוא
  כישלון ולא אפס (עיקרון 5).
- **יומן משימות חובה לכל סוכן** (#223) — `tools/agents/task-log.sh`
  כותב רשומה בת תשעה שדות ל-`logs/YYYY-MM-DD.md` בסוף כל משימה. סוכן
  שנגמרו לו הטוקנים או שהסשן שלו נסגר משאיר אחריו רק את הקובץ הזה;
  זה אותו היגיון של המסירות המשורשרות, ברזולוציה של משימה. השדה
  **"לא אומת" הוא חובה**, וערך שנראה כמו סוד עוצר את הכתיבה.
- **סקירת לוגים שבועית** (#235) — הכלל היה כתוב ב-`AGENTS.md` ולא היה
  מי שיריץ אותו, כלומר בדיוק המחלה של #198: מסמך שמבטיח מה שאין.
  עכשיו יש workflow שקורא את יומני השבוע, שואל שבע שאלות — ובהן מה
  חוזר בשדה "לא אומת" — ומדווח ללוח. פחות משלוש רשומות בשבוע מתריע
  ואינו מנתח: יומן ריק אינו "שבוע מושלם".
- **שני שומרי תהליך ב-`tools/git/`** (#190). השרת במעבדה פרוס לפי תג
  ולכן יושב ב-HEAD מנותק — זה מצבו התקין — אבל ה-`main` המקומי שלו
  אינו זז ב-`fetch` והיה מפגר בשמונה קומיטים, וכל קלון ממנו נולד על
  הקוד המיושן. **הקלון הנאיבי לא נכשל — הוא הצליח ונתן עץ שגוי**, וזה
  בדיוק מה שעיקרון 5 מתאר. `lab-work-checkout.sh` מאמת שה-HEAD זהה
  ל-`origin/main` שנמשך זה עתה, ו-`after-merge-check.sh` אוכף
  ש-"PR ירוק אינו main ירוק" — הכלל שהסתיר את #177.
- **בוט שמסנכרן כלים כלליים לריפו `otogit`** (#234), ואיתו
  `tools/agents/agent-health.sh` שהוא גם הקובץ הראשון שהבוט אמור
  להעביר לבד. הבוט מעביר **רק קבצים חדשים**, לפי מיפוי מפורש ולא
  glob — כלי שמכיר שרת, כונן או תיקייה ספציפיים אינו ברשימה; קובץ
  קיים אינו נדרס, כי otogit מתפתח בעצמו; והבוט **פותח PR ואינו
  ממזג**. `agent-health.sh` מפריד בין "לא מותקן" ל"מקורר" — מבחוץ
  שניהם נראים כמו סוכן שאינו עונה, אבל התגובה הנדרשת שונה.
  **הבוט עדיין לא רץ, והסוד `OTOGIT_TOKEN` אינו מוגדר** — עד שיוגדר
  הריצה נכשלת ברעש, במכוון.
- **בדיקת מקום פנוי לפני משיכת מודל Ollama מקומי** (#221) — כמעט נגמר
  המקום ב-`C:` תוך משיכת מודלים כי שום דבר לא בדק מראש.
  `tools/agents/pull-model.ps1` קורא את גודל ההורדה מהרישום ואת המקום
  הפנוי מהכונן שאליו המודלים באמת הולכים, ומסרב מראש. **שאילתת גודל
  שנכשלה היא סירוב, לא ניחוש שהמודל ייכנס**, ו-`OLLAMA_HOST` שאינו
  מקומי מסורב — כי המשיכה תלך לשרת אחר בעוד הדיסק שנבדק הוא זה שכאן.
  טסט ב-CI מחזיק את החוזה, אחרת מחיקת הבדיקה הייתה משאירה CI ירוק.
- **`server/agentctl/`** (#232) — שני מודולים בלבד מתוך חבילת בקרת
  הסוכנים, `stdlib` בלבד ובלי אף תלות חדשה: אימות כפול למשימות סיכון
  גבוה, ולוג מדדים. ההעברה גם סגרה פרצה: בדרגת סיכון `HIGH` הפונקציה
  החזירה "הבדיקה הכפולה עברה" **גם כשלא רצה שום בדיקה**. עכשיו הראיה
  נדרשת בפונקציה עצמה, ושני מאמתים בעלי אותו שם אינם שני מאמתים.
- `SECURITY.md` — לאן מדווחים על חולשה בלי לפרסם אותה, ואילו גרסאות
  נתמכות. הריפו ציבורי, ועד עכשיו לא הייתה דרך לדווח על משהו כמו #110
  בלי לפתוח Issue פומבי.
- `CHANGELOG.md` — הקובץ הזה.
- `.github/ISSUE_TEMPLATE/` — טפסי Issue (Issue Forms) לבאג וליכולת,
  שאוכפים את המבנה שנשמר עד היום מהזיכרון בלבד, כולל הסעיף
  **"מה שאסור"**.

### שונה
- **חילוץ תיאור המניפסט מ-`agent/lib/capture.sh` ל-`agent/lib/manifest.sh`**
  (#161). הקובץ עמד על 300 שורות בדיוק — התקרה. ‏refactor טהור: אותם
  שמות, אותם גופים, אפס שינוי סמנטי. **השומר שנוסף חשוב מהחילוץ
  עצמו**: אריזת ה-initramfs היא glob ולכן תופסת קובץ חדש מאליה, אבל
  הטעינה בסוכן היא רשימה מפורשת — וקובץ `lib` שאיש לא טוען הוא פונקציה
  חסרה **בשקט** על מכונה אמיתית, בדיוק הצורה של #84. הטסט החדש בודק
  את שני השערים; עד לפני ה-PR הזה שום דבר בחבילה לא תפס קובץ כזה.
- `server/requirements.txt` — `fastapi` ו-`uvicorn` **מוצמדים** לגרסה
  המדויקת שדביאן 13 מספקת (`0.115.11`, `0.32.0`), שהיא הגרסה שכל שרת
  ImageCtl מריץ בפועל: המתקין מתקין `python3-fastapi` ו-`python3-uvicorn`
  ב-apt. עד כה `fastapi>=0.110` הלא-מוצמד נפתר אחרת במעבדה ואחרת ב-CI,
  וזה היה שורש #113.
- ה-CI מריץ את חבילת הבדיקות על **Python 3.12 וגם 3.13** במטריצה. 3.13
  היא מה שדביאן 13 מריצה — כלומר הייצור והמעבדה; 3.12 היא תחנת הפיתוח.
  עד כה ה-CI בדק רק אחת מהן, וזה חלק ממה שאיפשר ל-#113 להתחבא.
- ‏Dependabot העלה את `actions/upload-artifact` מ-4 ל-7 ואת
  `actions/labeler` מ-5 ל-7 (#204, #205).

### תוקן
- **פתיחת הגל הבא בחדר השיכפולים הפילה `hello`** (#177). שני מחשבי
  שיכפול שסיימו גל באותו רגע — כלומר בדיוק מה שחדר השיכפולים קיים
  בשבילו — שלחו שני `hello` במקביל; הסגירה והפתיחה היו שתי כתיבות
  נפרדות, בין השתיים החריץ פנוי, והשני נדחה על האינדקס הייחודי. החריגה
  ברחה דרך מסלול ה-hello והמכונה קיבלה 500, כלומר "השרת מת" — שקר.
  מהיום שתיהן נענות ב-200 ונפתח **גל אחד**. הסגירה והתביעה הן
  טרנזאקציה אחת, וגם סיום הסבב נרשם ביומן פעם אחת ולא פעמיים. כישלון
  בפתיחת גל אינו נבלע — הוא נרשם ביומן המפעיל (עיקרון 5).
- **הטסטים לא נוגעים עוד בפורטי ההפצה, והשרת מסרב לשדר על פורט תפוס**
  (#156, #201). ‏`udp-sender` יתום מריצת טסטים שנקטעה שרד יום וחמש
  שעות והחזיק את פורטי הייצור של וילן ההפצה — ולמעבדה מחוברות מכונות
  פיזיות. עכשיו כל ריצת טסטים מקבלת portbase גבוה ואקראי, גם הסימולציה
  מקצה-לקצה משדרת על portbase משלה דרך דגל חדש (**ברירת המחדל בייצור
  נשארה 9000 בדיוק כפי שהייתה**), והשרת בודק לפני כל שידור ששני
  הפורטים פנויים — ונוקב במי שמחזיק אותם, במקום להיכשל בצורה שנראית
  כמו תקלת רשת. פורט שאין הרשאה לזהות את בעליו נחשב **תפוס**: "לא ידוע
  מי" אינו "אין אף אחד", ובדיקה שלא הצליחה לרוץ מסרבת לשדר ואומרת זאת.
- **`main` חזר לירוק** (#218) — שני כשלים שאף אחד מהם לא היה אדום
  ב-PR שלו; הם נוצרו מהמפגש על main, וזה בדיוק התרחיש שכלל "PR ירוק
  אינו main ירוק" קיים בשבילו. הראשון: שומר הפורטים החדש תפס שתי
  שורות **תיעוד** שמסבירות שברירת המחדל בייצור נשארה 9000, והוא סורק
  שורה-שורה. השני: טסט מקביליות שהשווה `id()` של אובייקטים — ו-CPython
  ממחזר `id` של אובייקט שנאסף, ולכן שני תהליכונים יכולים להיראות זהים
  בלי שהיו.
- **ריצת טסטים לכל קומיט מיזוג, ולא רק לאחרון** (#236). ההגדרה שדוחקת
  ריצות ישנות עבדה לפי ענף, ולכן על `main` כל מיזוג ביטל את הריצה של
  קודמו. נמדד: מתוך 120 ריצות על main בחלון של יממה, **56 בוטלו** —
  ‏13 מהן בחלון של 67 שניות. ‏PR מקבל את אותה התנהגות כמקודם: דחיפה
  חדשה עדיין מבטלת את קודמתה.

### אבטחה
- **‏CodeQL סורק גם את קוד ה-C של הסוכן** (#158). `fanout.c` מנהל
  חוצצים על נתוני רשת מזרם המולטיקאסט ו-`hivewrite.c` כותב לרישום של
  Windows, שניהם כ-root ומול דיסקים — וזו בדיוק המחלקה שסורק C חזק
  בה. הם נשארו בחוץ כי C דורש שלב בנייה מוצהר. הדגלים זהים לאלה של
  בנאי ה-initramfs במכוון: סריקה על דגלים אחרים אינה סריקה של מה
  שנארז בפועל. הבדיקה הייתה נדרשת כאן דווקא כי בניית C שלא נצפתה
  מייצרת מסד ריק, ומסד ריק מדווח "אין ממצאים" — כלומר נראה בדיוק כמו
  נקי.
- **‏gitleaks תופס את פורמט המפתחות החדש של Google** (‏`AQ.`) — ברירת
  המחדל לא תפסה אותו כלל, ובריפו ציבורי זה מפתח שיכול להגיע לקוד
  בטעות. ‏`.gitignore` הוקשח לקובצי `.env` וסוד. נבדק גם שאין דליפה
  קיימת — בעץ, בכל ההיסטוריה ובקבצי העבודה — בלי להדפיס אף ערך.

### תיעוד
- **`ISSUES.md` — התהליך המחייב לפתיחת Issue**, ותבנית "משימה". הכלל
  "כל Issue מקבל label, milestone ומקום בלוח בפתיחה" היה כתוב **ולא
  קוים**: נמצאו 70 Issues סגורים בלי milestone ושניים בלי label. הפער
  לא נוצר מהחלטה אלא מכך שכל Issue נפתח "מהר" ואיש לא חזר. בדרך תוקנה
  גם תווית שלא הודבקה בפועל — `console` תפסה רק את הקבצים הסטטיים,
  ולכן PR שנוגע ב-`server/console_*.py` לא קיבל אותה.
- **מי רשאי למזג** — המתאם כן, סוכני המשנה לא. הנוסח הקודם, "אף סוכן
  אינו ממזג", גרם לסוכן **לסרב בצדק** להוראה למזג: הוא ציטט את המסמך
  ואמר שהוא גובר על הנחיית סוכן. הוא צדק — הכלל היה גורף מדי, והמסמך
  הוא שהיה צריך לדייק. ההבחנה אינה היררכיה אלא אחריות: המתאם רואה מה
  כבר על main ומה עוד רץ, וסוכן רואה את המשימה שלו בלבד. **בגבול:
  מיזוג שמשנה את מה שהמפעיל רואה על המסך או את מה שקורה לדיסק של
  תלמיד — נדב מכריע**, ופריסה, ייצור, סודות ומחיקת תג נשארו שלו בלבד.
- **כל קומיט של סוכן נושא `Co-authored-by`**. לוח התורמים הראה שלושה
  שמות, ו-Grok, ‏Gemini ו-Codex לא הופיעו בו — לא מסיבה קוסמטית:
  ‏GitHub סופר לפי חתימת הקומיט, וכולם חותמים בטוקן של נדב. קומיט
  שנכתב במלואו על ידי Grok נרשם בהיסטוריה כקומיט של נדב, ובריפו
  ציבורי של מכללה זה עניין של יושר. ה-trailer **אינו** נותן לסוכן
  חשבון או הרשאות, והכתובות `.local` אינן אמיתיות. נוסף גם הכלל שמי
  שמאמת מוסיף את עצמו — המוצא אינו המאמת.
- מסירה לסבב הבוקר של 31/08, והמצביע אליה ב-`CLAUDE.md`.

---

## [0.15.1] — 2026-08-29

### תוקן
- **ה-CI היה אדום 12 קומיטים ואיש לא הבחין** (#113). כל אימות של אותו
  יום נעשה על מעבדת ה-VM, ושם החבילה עברה — שתי סביבות, אחת מהן לא
  נבדקה מעולם. שני שורשים, שניהם בטסטים ולא בקוד הייצור:
  - טסט שקרא את **כרטיסי הרשת של המכונה שהריצה אותו**. במקום להזריק
    hook נקודתי, `tests/hostguard.py` סורק את כל חבילת `server` ומחליף
    כל binding של `list_interfaces` בשומר שמסרב לשורש ברירת המחדל ונוקב
    בשם ה-hook שצריך להזריק. `tests/test_no_real_host.py` סורק שוב אחרי
    ההתקנה ונכשל אם נותר אתר לא מוגן — שומר שלא תפס כלום נראה בדיוק כמו
    שומר שאין לו מה לתפוס.
  - `walk_routes` הסתמך על כך ש-`include_router` משטח ניתובים אל
    `app.routes`. מגרסה מסוימת של FastAPI זה הפסיק לקרות, המסנן החזיר
    רשימה ריקה, והטסט "עבר" בלי לבדוק דבר. עכשיו הוא יורד דרך ה-wrapper
    ומאמת את קבוצת הנתיבים המדויקת, כך שסריקה שמפספסת נתיב נכשלת על
    השם החסר במקום לדווח אפס.
- שמות משתמש באנגלית בלבד, ככלל ולא כעקיפה (#111).

### תיעוד
- מטריצה בתוכנית הבדיקות: אילו טענות מוכחות בכל אחת משלוש הסביבות, ומה
  עבר טסטים אך **מעולם לא נראה עובד על חומרה**.

---

## [0.15.0] — 2026-08-29

### נוסף
- **מסך הבריאות מציג מחשבים שנופלים לסוכן בלולאה** (#112) — מכונה
  שהגיעה לסוכן בלי משימה ובלי סבב פתוח, כלומר בלי שום סיבה להגיע. זה
  התסמין של "לתלמיד לא עולה הדיסק". שורה אחת למחשב, מונה ללולאה
  הנוכחית, ירידה אחרי 10 דקות שתיקה; היומן שומר את האירועים גם אחרי
  שהשורה ירדה. שומר #75 לא ראה את המקרה הזה כי הוא סופר לפי הקשר תחום,
  ולמכונה כזו אין הקשר בכלל.
- ערכי היומן העברי ל-`agent_loop` ו-`agent_loop_unverified` (#112) —
  בלעדיהם הקונסולה הציגה את מפתח האירוע הגולמי לצד הסבר בעברית.

---

## [0.14.1] — 2026-08-29

### אבטחה
- **סוד חתימה חסר נקרא כמפתח בן בייט אחד** (#90). `server/auth.py` קרא
  את הסוד עם `... or "00"`, ולכן DB שאיבד את ההגדרה — גיבוי חלקי, עריכה
  ידנית, אתחול שלא דרך `db._initialize` — חתם ואימת כל עוגייה עם `0x00`,
  שכתוב בקוד של ריפו ציבורי. זיוף `admin` היה סקריפט בן שתי שורות.
- **החתימה הוכיחה מי, ונשאלה מה** (#91) — מנהל שהורד בדרגה נשאר מנהל
  עוד שתים-עשרה שעות, עד שהעוגייה פגה.
- ה-hash השמור נשא את הפרמטרים שלו ו-`verify` זרק אותם (#92).
- פתיחת סבב כיתה שאלה אם הסיסמה נכונה, לא **מי** שואל (#94).
- סיסמת המפעיל המתינה על tmpfs עד ש-curl יחזור (#96).
- **Path traversal בייבוא ארכיון** (#110) — מזהה אימג' מתוך קובץ
  שהמשתמש העלה שלט ביעד של `rename`, ולכן יכול היה להוציא את התיקייה
  אל מחוץ לשורש הספרייה, לכל מקום שתהליך השרת רשאי לכתוב אליו.

### תוקן
- שני שמות משתמש שהקונסולה יוצרת בשמחה ולעולם לא יוכלו להתחבר
  (#93, #111).

### תיעוד
- ההערה מעל לוגו ה-SVG תיארה אחת משתי הדרכים שבהן הוא מוגש (#97).

---

## [0.14.0] — 2026-08-29

### נוסף
- **כתובת השרת עצמו נקבעת מהקונסולה** (#55, #56, #57) ונכתבת לקובץ
  ששורד אתחול. שינוי כתובת על הכרטיס שדרכו המנהל מחובר מנתק אותו ואין
  דרך לבטל — ולכן יש החזרה אוטומטית לשינוי שלא אושר (#56), ומסלול סטטי
  ששורד אתחול במקום להיעלם בפעם הבאה שהמכונה עולה (#57).

---

## [0.13.3] — 2026-08-29

### תוקן
- **זרם שנקטע האשים את האימג'** בבדיקה שמעולם לא רצה (#73). עכשיו
  זרם קטוע אומר זאת בשמו.
- הקליטה יורדת ל-`zstd -3 -T2` (#72) — לפי מה שהמדידות הראו, לא לפי
  הערכה.

---

## [0.13.2] — 2026-08-29

### תוקן
- **השרת היה עיוור לשחזור שהוא עצמו הגיש** (#63): התחנה מודיעה לשרת
  שהיא מושכת **לפני** שהיא מתחילה למשוך.
- מרוץ בטסט: השחזור המדומה חזר מהר מדי, ו-`pull_close` הרג את המדווח
  לפני שהספיק לדבר.

---

## [0.13.1] — 2026-08-29

### תוקן
- `tests/test_boot_files.py` ייבא `fastapi` ברמת המודול, בעוד עשרים
  קבצים אחרים מגנים ב-`importorskip`. על מכונה בלי תלויות השרת הקובץ
  האחד הזה הפיל את **כל האיסוף** ב-`ModuleNotFoundError`, ולכן מפתח בלי
  `server/requirements.txt` לא יכול היה להריץ גם את בדיקות הסוכן
  והאתחול. זו אינה חזרה לדילוג שקט: מאז #52,
  ‏`IMAGECTL_REQUIRE_NATIVE` הופך כל דילוג בריצה לכישלון היכן שהתלויות
  אמורות להיות.

### תיעוד
- כלל ה-semver נוסח מחדש: **"רכיב חדש" היה עמום מספיק כדי לומר הכול,
  וזה מה שקרה.** minor רק ליכולת שהמפעיל רואה; כל השאר patch.

---

## [0.13.0] — 2026-08-29

### נוסף
- **מתג SSH בקונסולה** (#83) — שתי דלתות SSH שאיש לא ראה, ונורית
  שקוראת את המנעול במקום להצהיר עליו.

### תוקן
- **כפתור אחד בקונסולה יכול היה להקפיא dnsmasq** ושום דבר לא אמר זאת
  (#36). מצב proxy רץ מעכשיו בתהליך dnsmasq נפרד: זה אינו מתקן את הבאג
  ב-dnsmasq 2.91, אלא מוודא שהתהליך שנתקע הוא תהליך שאפשר לאבד — ולא
  זה שמחלק כתובות לכל המכללה.
- חמש קליטות מתות החזיקו בשקט 1.4GB מדיסק ההפצה (#88).

---

## [0.12.0] — 2026-08-29

### נוסף
- `tools/lab/demo.ps1` — **הדגמה שאינה יכולה לומר "עבר" על עבודה שאיש
  לא עשה** (#70).

### תוקן
- `apply_gpt` הסתיים ב-`sleep`, שבלע את קוד היציאה של `sgdisk` — ולכן
  **כל טבלת מחיצות נראתה כאילו נכתבה** (#51).
- `pv` אחד מול שלוש מגירות אינו מודד אף אחת מהן (#25, #67).

> **הערה על מספר הגרסה:** לפי הכלל שנוסח ב-v0.13.1, כלי מעבדה הוא
> **patch** ולא minor. התג לא שוכתב — הוא כבר נדחף לריפו ציבורי, ומחיקת
> תג שפורסם גרועה מגרסה גבוהה מדי.

---

## [0.11.4] — 2026-08-29

### נוסף
- **`IMAGECTL_REQUIRE_NATIVE`** (#52, #79) — מכשיר המדידה עצמו נמדד.
  כל טענת איכות בריפו נשענת על משפט אחד, "N טסטים עוברים, אפס דילוגים",
  ושלוש חבילות שלמות דילגו ברמת המודול בזמן ש-`pytest` יצא 0 — כולל
  `test_fanout.py`, שהתיעוד שלו עצמו מדרג את `fanout` כסיכון הגבוה
  ביותר. חבילת apt ששינתה שם או תמונת runner שהתעדכנה היו משאירות
  בנייה ירוקה עם אפס כיסוי לשלושת הרכיבים המסוכנים ביותר.
- רמז מקש ESC למסך ההצלה (#41) — הפתח היה על המסך כל הזמן ולא אמר דבר.

---

## [0.11.3] — 2026-08-29

### שונה
- **האשף שואל מי אתה לפני שהוא שואל מה לעשות** (#80): התפריט היה
  התשובה לשאלה שהאשף עוד לא שאל.

---

## [0.11.2] — 2026-08-29

### תוקן
- **אימג' היה בספרייה לפני שמישהו בדק אותו** (#71) — אימג' שעדיין
  באימות כבר הופיע כזמין.

### תיעוד
- מסמך ה-handoff התחיל לשקר בדיוק על הדבר שהוא הזהיר ממנו הכי חזק.

---

## [0.11.1] — 2026-08-29

### תוקן
- `min_target` היה **הכונן שממנו האימג' נלקח**, לא מה שהוא צריך (#82).
  אימג' צריך מקום למבנה שלו, לא למידות הדיסק שממנו הגיע.

---

## [0.11.0] — 2026-08-29

### נוסף
- **`server/bootguard.py` — שומר לולאת אתחול** (#75). `die_local` מממש
  את עיקרון 1 בקריאה ל-`reboot -f`, בהנחה שברירת המחדל של GRUB שולחת
  את המכונה לדיסק שלה. ההנחה נכונה רק כשאין סבב פתוח: עם סבב פתוח
  התפריט עונה `set default=imagectl` ו-`timeout=0`, והמכונה חוזרת ישר
  לסוכן שזה עתה מת — ומתה שוב. על הלנובו זה חזר כל שתי דקות ו-hello לא
  הגיע ולו פעם אחת. הספירה היא **בשרת** ולא דיווח מהסוכן, כי הסוכן
  במקרה המשוחזר כלל לא הגיע לרשת.

> **הערה על מספר הגרסה:** מודול פנימי בשרת הוא **patch** לפי הכלל
> שנוסח ב-v0.13.1. התג לא שוכתב, מאותה סיבה שב-v0.12.0.

---

## [0.10.9] — 2026-08-29

### שונה
- **הסיבה הייתה ביומן, והטכנאי הסתכל על המסך** (#74). הקונסולה אמרה
  "הועַרו 0 מחשבים" ותו לא. אפס הוא נכון ואינו מספיק: טכנאי שלא נאמר לו
  למה הולך לבדוק WoL ב-BIOS של שנים-עשר מחשבים, כשהסיבה היא כבל אחד
  מנותק בשרת. הסיבות נאספו ממילא, פעם אחת לכל סיבה — עכשיו יש להן לאן
  ללכת.

### תוקן
- שנים-עשר מנות השכמה לתוך כבל מנותק, כולן נספרו כ"נשלחו" (#74).

---

## [0.10.8] — 2026-08-29

### תוקן
- שורת מגירה שהסתירה את עצמה בדיוק היכן שהייתה נחוצה ביותר (#66) —
  נפילה לשם ההתקן כשאף מגירה לא מדווחת על פורט.

### תיעוד
- שלושה לקחים מיומיים אחרונים, במקום שבו הקורא הבא יחפש.

---

## [0.10.7] — 2026-08-29

### תוקן
- **ה-initramfs כיסה את ההייפרוויזור היחיד שעליו נבנה.** מכונה על ESXi
  עלתה בלי כרטיס רשת; על KVM ו-Xen גם בלי דיסק. `MODULE_SUBDIRS` הוא
  רשימת תיקיות שנשמרת ביד, והדרייברים הפרה-וירטואליים אינם היכן שהיא
  מסתכלת — `virtio_net` ו-`xen-netfront` הם קבצי `.ko` בודדים בלי
  תיקייה משלהם. ההצהרה היא מעכשיו **לפי שם מודול**, וההעתקה מוצאת כל
  אחד היכן שהוא יושב.

---

## [0.10.6] — 2026-08-29

### תוקן
- **עץ מודולים אחד שמעולם לא נארז, וארבעת התסמינים שלבש** (#84).
  ה-initramfs יכול היה לעגון NTFS דרך FUSE ותו לא — `kernel/fs` לא היה
  ב-`MODULE_SUBDIRS` כלל. זה נראה כמו ארבעה באגים לא קשורים: שם המחשב
  בלינוקס לא נכתב מעולם (#62), `used_bytes` היה 0 בכל מניפסט של כל
  אימג', ענף ה-btrfs ב-`expand.sh` היה נופל ביום שיידרש, ו-`secure_boot`
  דיווח `false` על מכונה שהוא דלוק בה.

---

## [0.10.5] — 2026-08-29

### תוקן
- **חיבור sqlite משותף היה טרנזאקציה אחת**, ומרוץ שהפסיד השאיר אותו
  נעול. כל תהליכון מקבל חיבור משלו (WAL מרשה), ונעילת כתיבה יתומה
  משוחררת במקום אחד ולא כשורה שצריך לזכור בכל אתר.

### נוסף
- `tools/lab/pxe4011-repro.sh` — שחזור מבודד להקפאת dnsmasq, **כדי
  שהמעבדה לא תהיה שדה הניסוי**.

### תיעוד
- השחזור הראשון על ברזל, וחצי שעון כנה לצדו.
- שמות לשאלות שמעבדה וירטואלית אינה יכולה לענות עליהן — אחרי ששלוש
  מהן נשכו.
- הדגמה 3.7 נסגרה על מתכת: שלוש סיסמאות שגויות, והמחשב עולה מהדיסק
  של עצמו.
- מסמך handoff לסוגר את הלולאה, למי שירים את זה אחר כך.

---

