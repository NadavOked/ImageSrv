"""#3132: `can_export_keying_material` does not read a pyOpenSSL that broke as "not installed" in silence."""
import builtins
import logging

from server.interserver import auth


def _import_raising(monkeypatch, exc):
    real = builtins.__import__

    def fake(name, *a, **kw):
        if name == "OpenSSL":
            raise exc
        return real(name, *a, **kw)
    monkeypatch.setattr(builtins, "__import__", fake)


def test_a_missing_pyopenssl_is_the_normal_unavailable_and_says_nothing(monkeypatch, caplog):
    _import_raising(monkeypatch, ImportError("no OpenSSL"))
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver.auth"):
        assert auth.can_export_keying_material() is False
    assert not caplog.records


def test_a_pyopenssl_that_is_there_and_broke_is_said_not_swallowed(monkeypatch, caplog):
    _import_raising(monkeypatch, RuntimeError("cffi backend broke"))
    with caplog.at_level(logging.WARNING, logger="imagesrv.interserver.auth"):
        assert auth.can_export_keying_material() is False
    assert any("RuntimeError" in r.getMessage() and "cffi backend broke" in r.getMessage() for r in caplog.records)
