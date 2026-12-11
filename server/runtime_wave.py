"""#3003/#2594 (slice 5): the wave section of `create_runtime` -- the chunk engine and the brain's wiring around it.

Moved out of `server/app.py` as is, with no change in behaviour. The coordinator's decision (09/12): fields, not a
factory of closures. The locals that the closures shared (`conn`, `library`, `store`, `chunk`, `route_tracker`, the
pending failures) are the fields of one `RuntimeWave`, and the closures are its methods. `create_runtime` builds it
where it built them, binds `store` once the store exists (the store and the engine call each other), and keeps it
on `ServerRuntime.wave`. The log lines keep the logger `imagesrv.app`.
"""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path
from sqlite3 import OperationalError

from server.rounds import chunk_rate, drive_rates
from server.brain import carousel as brain_carousel   # #3064 (B7, B12, B47): one more full pass, in shadow; executed only behind `brain_carousel`
from server.brain import waveeta as brain_waveeta   # #3295 (ב'): the ETA of a wave whose slow drive completes, and the actual
from server.brain import capability as brain_capability   # #3041 (LR24): the capability the brain learns of each cloner, from every wave
from server.brain import wavesplit as brain_wavesplit   # #1445 (B48): one wave or waves by the cloners' capacity, shadow
from server.brain import drawerhold as brain_drawerhold   # #2023 (K3): does a slow drive's completion go on, or is it written again in the next wave -- shadow
from server.learn import netloss as learn_netloss   # #1846, #1847
from server.learn import server_io   # #1884
from server.learn import server_senses   # #3125
from server.learn import tuning as learn_tuning   # #2028
from server.agent import timing as agent_timing   # #2056
from .db import SqlConnection, get_setting, journal
from server.rounds import direct
from server.rounds import prompt_hold
from server.rounds import chunksend   # #2533: the chunk engine, behind its experimental switch
from server.brain import budget as brain_budget, cause as brain_cause, ceilings as brain_ceilings, grace as brain_grace, recording as brain_recording, served as brain_served, veto as brain_veto   # #3064: the brain's veto, network budget and failure cause (K9), shadow by default
from server.brain import wavesense as brain_wavesense   # #3064 (K9): the kernel lines of a drawer, from the wave's senses
from server.brain import route as brain_route   # #3064 (K5): HTTP or a multicast pass in the completion, shadow only
from server.rounds import directchunk   # #3161: a direct send through it -- the build machine sends
from server.disks import hdd_policy   # X16: numeric sender floor plus per-disk repair policy
from server.rounds import chunkctx
from server.rounds import chunkwaves, wave_slots   # #5024: the slot of a wave picks its engine and its port pair
from server.library.images import ImageLibrary
from server.rounds import room
from server.rounds.sessions import SessionStore
from server.runtime_helpers import _fail_wave_too

log = logging.getLogger("imagesrv.app")


class RuntimeWave:
    """The chunk engine of the server, the brain around it, and the closures `create_runtime` had for them."""

    def __init__(self, conn: SqlConnection, library: ImageLibrary, data_dir: Path, server_base: str, *,
                 interface: str | None, link_speed, identity_hooks: dict | None,
                 sender_runner, sender_simulate: bool, sender_portbase: int | None,
                 sender_max_wait: int | None, sender_start_timeout: float | None) -> None:
        self.conn = conn
        self.library = library
        # `self.store` is bound by `create_runtime` right after the store is built: the store's callbacks are the
        # engine's, so neither can be built first. Until then it does not exist, as the local `store` did not.
        self.store: SessionStore

        # #3064 (K5): HTTP מול multicast בהשלמה -- צל בלבד. המנוע ותקציב הרשת מחוברים אליו כשהם נבנים, למטה.
        route_tracker = self.route_tracker = brain_route.Tracker(conn)

        self.pending_chunk_failures: dict[str, str] = {}
        self.chunk_failure_lock = threading.Lock()

        # #3161: הפצה ישירה. `chunk_wave` (למטה) הוא של הספרייה בלבד; גל שהמקור שלו הוא מחשב בנייה נשאל כאן
        # (`live.wants`): המקור העלה אינדקס לכל מחיצה לפני המניפסט.
        live = self.live = directchunk.DirectChunks(
            conn, data_dir / "direct",
            engine_on=lambda: True,                  # #3173: המנוע היחיד
            stream_index=lambda: get_setting(conn, "direct_stream_index") == "true",   # #5006: an index in segments -- off unless set
            silence=lambda: brain_ceilings.source_silence_s(agent_timing.lost_seconds(conn)))   # #3687 (B3687): המוח מחזיק את התקרה
        chunk_library = directchunk.LiveLibrary(library, conn, live.store)

        chunk = self.chunk = chunksend.ChunkEngine(
            chunk_library,
            interface=interface,
            source=chunksend.source_of(server_base),   # #1079/#2485: מקלטים מקבלים רק ממנה, והשולח נקשר אליה
            on_event=self.on_chunk_event,
            wants=lambda session_id: self.chunk_wave(session_id) or live.wants(session_id),
            sender_elsewhere=live.wants,             # #4452: בהפצה ישירה השולח הוא מחשב הבנייה, לא השרת: אין `source`
            ledger=chunksend.DbLedger(conn, chunk_library),    # ההשלמה נשענת על `chunk_ledger`, לא על הזיכרון
            # "השולח מותקן ורץ" נשאל לפני כל גל ולפני הדלקת המתג; מי שהזריק שולח משלו (בדיקות) אינו נשאל
            binary_check=None if sender_runner or sender_simulate else chunksend.binary_problem,
            # מי שעוד יכול לקבל — אותה הגדרה של `store.live_count` (#1430).
            live_members=lambda session_id: [
                m["mac"] for m in self.store.members(session_id)
                if m["state"] not in ("done", "failed", "partial", "lost")],
            lost_wait=lambda: agent_timing.effective_lost_seconds(conn),
            write_floor=lambda: hdd_policy.RepairFloor(conn),
            wave_bitrate=self.chunk_wave_bitrate,    # הקצב נקבע כמו היום (הכרעה 9, 12/11), מהכרטיס של הגל (#3073)
            link_speed=link_speed,                   # #3173: מהירות הקישור של כרטיס ההפצה, כאן ולא בשולח הישן
            pending_prompts=lambda session_id: prompt_hold.waiting_in_wave(conn, session_id),
            # פקודה על אימג' חי היא הזמנה למחשב הבנייה, לא תהליך כאן
            runner=live.runner(sender_runner or (chunkctx.simulated_runner if sender_simulate else None)),
            portbase=sender_portbase,
            max_wait=chunkctx.DEFAULT_MAX_WAIT if sender_max_wait is None else sender_max_wait,
            start_timeout=chunkctx.DEFAULT_START_TIMEOUT if sender_start_timeout is None else sender_start_timeout,
        )
        live.engine = chunk
        chunk.slot_of = lambda session_id: wave_slots.slot_of(conn, session_id)   # #5024: a wave in slot n runs in a sibling engine (PARALLEL_ROUNDS is off: slot 0 only)
        chunk.say = lambda: chunksend.say_ms(conn)   # #3532: --lead-ms / --tail-ms of every send
        chunk.order = lambda: chunksend.chunk_order(conn)   # #3522: --order of every send (mixed unless the setting says seq)
        chunk.no_file = lambda session_id: direct.is_direct_wave(conn, session_id)
        # #3269: בסיס נלמד ישן או לא תואם מוחלף בבדיקת הכתיבה של הגל (עד התקרה), אחרי שהמגירות התייצבו. לעולם אינו זורק.
        # #3295 (ב'): אחרי שקצב ההתחלה נקבע -- המוח חוזה את ה-ETA, כולל ההשלמה של כונן שפיגר. רושם בלבד, ומחזיר את הקצב כמו שהוא
        # #3041 (LR24): what the brain learned of each cloner's capacity -- the ETA is also predicted at it (shadow: the wave itself keeps its rate)
        wave_eta = self.wave_eta = brain_waveeta.WaveEta(
            conn, library=chunk_library, chunk=chunk,
            learned_rate=lambda session_id, bits, macs: brain_capability.wave_rate(conn, session_id, bits, macs))
        # #1445 (B48): and then whether splitting the round into waves by the cloners' capacity would be shorter. Shadow only
        wave_split = brain_wavesplit.WaveSplit(conn, image=wave_eta._image, learned=lambda mac: brain_capability.learned(conn, mac))
        chunk.wave_start = lambda session_id, bits, probes: wave_split.started(session_id, wave_eta.started(
            session_id, chunk_rate.start(conn, session_id, bits, probes), probes), probes)
        # #2023 (Nadav 15/11): a slow drive's completion -- goes on, or it is written again in the next wave. The brain decides, in
        # shadow while `brain_drawer_hold` is off (the default): it records `DRAWER_HOLD` (K3) and moves nothing. On: the engine holds the drawer
        # that completes (the others go on to the next partition) or fails it, once the brain said DROP twice in a row.
        drawer_hold = self.drawer_hold = brain_drawerhold.DrawerHold(conn)
        chunk.drawer_hold = drawer_hold.evaluate
        chunk.part_gap = drawer_hold.gap
        chunk.drawer_held = drawer_hold.executed       # #2023: the engine did what the brain decided (`brain_drawer_hold` = on)
        # #3295 (Nadav 15/11): `--write-kbps` at the pace of the fast drives -- a drive that was behind in a past wave is left out
        chunk.write_history = lambda serial: chunk_rate.write_history(conn, serial)
        chunk.write_floors = lambda pairs: hdd_policy.disk_floors(conn, pairs)      # #3828: K-WRITE's base uses each drive's own floor (an HDD: its expectation)
        # #3506 (K8): `--write-kbps` as a loop between the waves -- up when the drives kept up and the cap held the sender, down when
        # one fell behind; the write check is only the start. In `enforce`, with every decision in `brain_decisions`
        chunk.write_rate = lambda session_id, part, base, serials: chunk_rate.write_rate(conn, session_id, part, base, serials)
        # #3511/#3512: the in-wave feedback's `--rate-max` is the most those drives were proven to write; none = 2 x the start
        chunk.write_ceiling = lambda serials: chunk_rate.write_ceiling(conn, serials)
        chunk.brain_conn = conn      # #3655 (S3, S4, K-WRITE, K-RATE-BOUNDS): `--write-kbps` and the feedback's room are the brain's decisions, recorded in `brain_decisions`
        # #3064 (B7, B12, B47): after each pass, one more full multicast pass weighed against the plan -- recorded in
        # `brain_decisions`; in place of the plan only when `brain_carousel` = on (off by default). Never raises
        # #3659 (K5, enforce): where the carousel did not swap the plan, `HTTP_TAIL` swaps a further multicast pass for HTTP completion (`then`)
        carousel = self.carousel = brain_carousel.Carousel(conn, then=route_tracker.enforce)
        chunk.carousel, chunk.carousel_cut = carousel.consider, carousel.cut
        chunk.veto = lambda **kw: brain_veto.check(conn, **kw).proceed   # #3064 (K2): `brain_veto_mode`, shadow
        chunk.veto_settle = lambda **kw: brain_veto.settle(conn, **kw)
        chunk.cause = lambda **kw: brain_cause.judge(conn, **kw)          # #3064 (K9): the cause of a disk it fails, recorded only
        chunk.kernel_of = lambda sid, mac, serial: brain_wavesense.kernel_lines(conn, sid, mac, serial)   # #3064 (K9): the kernel lines of the wave
        chunk.passlog.conn = conn      # #3125: the pass fields (`chunk_pass_rates`, `chunk_pass_counters`); never raises
        # #3064 (V6, שלב 2): בייטים שהשרת הגיש ב-HTTP של קובצי האימג' = ראיית חיים; ה-MAC נגזר מקובץ החכירות ברגע ההחלטה
        served_bytes = self.served_bytes = brain_served.Served()
        _leases = (identity_hooks or {}).get("leases")

        def _lease_macs(ip: str) -> tuple[str, ...] | None:
            if _leases is None:                                 # `attach` below passes this only when there are leases
                return None
            holders = _leases.holders(ip)
            return holders.macs if holders.read else None       # None = הקובץ לא נקרא: "לא ידוע", לא "אין חכירה"

        brain_grace.attach(conn, time.time())      # #3330 (KT5): 300 ש' אחרי העלייה בלי פעולה הרסנית שנשענת על שתיקה
        brain_veto.attach(conn, lambda now, window: served_bytes.attribute(
            now, window, _lease_macs if _leases is not None else None))
        # #3320 (R14): הקלטה של כל גל -- הצילום המלא שכל החלטה נשענה עליו, לסימולציה חוזרת (`recording.replay`)
        brain_recording.attach(conn, brain_recording.Recorder(data_dir / "brain" / "waves"))
        chunksend.note_retired(conn, journal)       # #3173: `stream_engine` שמור בערך של המנוע שהוסר -- שורת יומן אחת, והערך נשאר
        brain_veto.note_retired(conn)               # KT2 (נדב 14/11 בערב): סף שיצא מההגדרות וערך שמור -- מתעלמים, לא מוחקים, ורושמים ביומן
        # #3064 (K7, שלב 3): תקציב הרשת של ההגשה ב-HTTP -- מה שנשאר מהגבול העליון אחרי השידור; ב-`shadow` נרשם ולא נאכף
        self.net_budget = brain_budget.production(conn, served=served_bytes, chunk=chunk, interface=interface)
        route_tracker.chunk, route_tracker.budget = chunk, self.net_budget

        # #3125 (V2, V6-V10, R8): what the server itself sees in a wave -- at its start (`wave_bitrate`), every
        # `server_senses.WINDOW_S` (`_server_senses_clock`), and at its end (the two `on_*_event`), next to the wave in
        # `server_io`. Measurement only: nothing decides on it yet.
        def _senses_read(session_id: str) -> dict:
            state = chunkwaves.status_for(chunk, session_id)      # #5024: the engine that holds this wave
            return server_senses.reading(root=library.root, interface=chunk.interface or interface, served=served_bytes,
                                         conn=conn, session_id=session_id, engine=lambda: state)

        def _live_wave() -> str | None:
            got = chunk.status()
            return got["session_id"] if got and got.get("state") in ("starting", "sending", "repairing") else None

        self.wave_senses = server_senses.Senses(conn, _senses_read, _live_wave)

    # מנוע השידור מחובר למעברי המצב של הסבב: running מתחיל לשדר, סגירה עוצרת (`create_runtime`).
    def wave_bitrate(self, session, link=None, adjust=None):
        conn, library, chunk = self.conn, self.library, self.chunk
        if direct.is_direct_wave(conn, session["id"]):
            # #3161: גל ישיר -- מחשב הבנייה משדר, והקצב שלו נבחר כאן
            return drive_rates.decide(conn, session["id"], lambda: room.wave_drives(conn, session["id"]),
                                      chunk.max_bitrate, direct=True)
        server_io.begin(conn, "wave", session["id"], library.root)
        self.wave_senses.begin(session["id"])     # #3125: the first reading of the server's senses. Never raises.
        return drive_rates.decide(
            conn, session["id"], lambda: room.wave_drives(conn, session["id"]),
            chunk.max_bitrate, link=link or chunk.link, adjust=adjust)

    def chunk_wave_bitrate(self, session):
        conn, chunk = self.conn, self.chunk
        # #3073: the card the chunk wave goes out on (`chunk.select_interface`, chosen just before
        # this call in chunksend `_send`)
        # #3163: and the rate the last chunk waves taught, inside the network budget (`chunk_rate.adjust`)
        return self.wave_bitrate(session, link=lambda: chunk.link_of(chunk.interface),
                                 adjust=lambda chosen, wave: chunk_rate.adjust(conn, chosen, wave, session["id"]))

    def persist_chunk_failure(self, session_id: str, detail: str) -> None:
        conn = self.conn
        try:
            self.store.fail(session_id, detail, related=_fail_wave_too(conn, session_id, detail))
        except OperationalError:
            log.exception("chunksend: could not persist failure of %s: %s", session_id, detail)
            with self.chunk_failure_lock:
                self.pending_chunk_failures[session_id] = detail
        else:
            with self.chunk_failure_lock:
                self.pending_chunk_failures.pop(session_id, None)

    def retry_chunk_failures(self) -> None:
        with self.chunk_failure_lock:
            pending = list(self.pending_chunk_failures.items())
        for session_id, detail in pending:
            self.persist_chunk_failure(session_id, detail)

    def on_chunk_event(self, event: str, detail: str, session_id: str) -> None:
        conn, library, chunk = self.conn, self.library, self.chunk
        # #2533: ביומן; כישלון של המנוע הוא כישלון הסבב, בשמו. קצב הרשת שלו נלמד ב-`chunk_rate` (#3163), למטה.
        if event == "send_failed":
            self.persist_chunk_failure(session_id, detail)
        try:
            journal(conn, event, detail, round_id=session_id)
        except OperationalError:
            if event != "send_failed":
                raise
            log.exception("chunksend: could not journal failure of %s: %s", session_id, detail)
        self.route_tracker.on_event(event, detail, session_id)      # לעולם אינו זורק
        if event in ("send_done", "send_failed", "send_stopped"):
            # #3064 (G4): דיסק הספרייה בגל — `begin` כבר רץ ב-`wave_bitrate`.
            # למנוע הזה אין `wall_s`: המשך הוא השעון בין שני הצילומים. לעולם אינו זורק.
            # #3508: `server_disk` needs the sender's own evidence (`paced`) that it was not asleep for its own pacing
            outcome = chunk.rate_outcome(session_id)
            server_io.end(conn, "wave", session_id, library.root, sender=outcome, need_sender=True)
            self.wave_senses.end(session_id)      # #3125: the last window, and the whole wave as the server saw it. Never raises.
            # #3163: what the wave showed of the network's rate -- after `server_io.end`, which it reads. Never raises.
            chunk_rate.record(conn, session_id, {**outcome, "ended": event})
            # #2028: a learning run is open, and the room may have closed the wave already -- the second of the two
            # counts it (`tuning.record_wave`). After `chunk_rate.record`, which writes the sender's end. Never raises.
            learn_tuning.record_wave(conn, session_id)
        if event == "send_done":
            # #3164: אבדן הגל מול הבסיס של כרטיס ההפצה. ה-`drops` נרשם כשהחדר סוגר את הגל (`room`), וה-`send_done` נרשם
            # כאן: מי שמגיע אחרון רואה את שניהם, ושורה אחת ביומן גם כששניהם מעריכים. לעולם אינו זורק.
            learn_netloss.evaluate_chunk(conn, session_id)
        self.wave_eta.on_event(event, detail, session_id)           # #3295 (ב'): לעולם אינו זורק
        if event in ("send_done", "send_failed", "send_stopped"):
            self.carousel.forget(session_id)                         # #3064 (B7)
        self.drawer_hold.on_event(event, detail, session_id)        # #2023: סוגר את ההחלטות הפתוחות של הגל, ורושם את התקורה שלו

    def chunk_wave(self, session_id: str) -> bool:
        conn = self.conn
        # #2533/#3173: גל של חדר השיכפול שהמקור שלו הוא הספרייה. המקלט כותב למגירות (`chunkrecv.sh`); לתחנה בודדת
        # (סבב כיתה) אין מקלט, ולכן אין לה גל (`sessions.CLASS_ROUND_V2`). hello ו-`on_running` שואלים את אותה
        # שאלה, כדי שהסוכן והשולח לא יענו עליה אחרת.
        row = conn.execute("SELECT prefix FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return row is not None and row["prefix"] == "ROOM" and not direct.is_direct_wave(conn, session_id)
