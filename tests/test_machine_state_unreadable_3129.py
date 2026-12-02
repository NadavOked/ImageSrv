"""#3129 B-FIL-02: מגירה שמצבה לא נקרא אינה "נכתבה" -- המחשב לא יוצא done."""
from test_cancel_drawer_1386_agent import _agent


def _state(tmp_path, script):
    return _agent(tmp_path, script + '; _machine_state "sda sdb"').stdout.split()


def test_a_drawer_whose_state_is_missing_makes_the_machine_partial_not_done(tmp_path):
    out = _state(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; rm -f "$RUN_DIR/targets/sdb/state"')
    assert out == ["partial"], out


def test_a_drawer_whose_state_is_empty_is_not_written_either(tmp_path):
    out = _state(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; : > "$RUN_DIR/targets/sdb/state"')
    assert out == ["partial"], out


def test_when_no_state_can_be_read_at_all_the_machine_is_failed(tmp_path):
    out = _state(tmp_path, 'rm -f "$RUN_DIR/targets/sda/state" "$RUN_DIR/targets/sdb/state"')
    assert out == ["failed"], out


def test_readable_states_are_judged_as_before(tmp_path):
    out = _state(tmp_path, 'echo done > "$RUN_DIR/targets/sda/state"; echo done > "$RUN_DIR/targets/sdb/state"')
    assert out == ["done"], out
