"""#4452: בהפצה ישירה השולח הוא מחשב הבנייה, לא השרת -- הוראת הגל אינה נושאת את כתובת השרת כמקור,
ואחרת המקלט זורק כל חבילה (`stray`) והגל נכשל אחרי 300 שניות. גל ספרייה ממשיך לשאת אותה (#1079/#2485)."""
from server.rounds import chunksend
import chunkcast_rig as C

SERVER = "10.55.0.1"


def _engine(tmp_path, direct_ids):
    class Lib:
        def __init__(self, root):
            self.root = root

    return chunksend.ChunkEngine(
        Lib(tmp_path), live_members=lambda sid: ["a"], lost_wait=lambda: 1, write_floor=lambda: 50,
        runner=None, max_wait=1, start_timeout=1, wave_bitrate=lambda s: "700m", ledger=C.MemLedger(),
        source=SERVER, wants=lambda sid: sid in direct_ids or sid == "S-lib",
        sender_elsewhere=lambda sid: sid in direct_ids)


def test_a_direct_wave_does_not_name_the_server_as_its_source(tmp_path):
    engine = _engine(tmp_path, {"S-direct"})
    assert "source" not in engine.session_fields("S-direct")["chunk"]
    assert engine.session_fields("S-direct")["chunk"]["group"]       # still a wave of the engine


def test_a_library_wave_still_names_the_server_as_its_source(tmp_path):
    """the guard against an over-broad fix: the receivers of a library wave keep taking packets only from the server."""
    engine = _engine(tmp_path, {"S-direct"})
    assert engine.session_fields("S-lib")["chunk"]["source"] == SERVER
