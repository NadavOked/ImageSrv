"""#5251: a code of unicode digits is a wrong code (None), not a TypeError out of hmac.compare_digest."""
from __future__ import annotations

import pytest

from server.console import totp

SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"   # RFC 6238 appendix B: base32 of the public test seed "12345678901234567890"  # gitleaks:allow


@pytest.mark.parametrize("code", ["٢٨٧٠٨٢", "２８７０８２", "²⁸⁷⁰⁸²", "28708٢", "٢87082"])
def test_a_code_with_a_non_ascii_digit_is_refused_and_not_a_crash(code):
    assert totp.verify_totp(SECRET, code, when=59) is None


def test_the_same_code_in_ascii_digits_still_verifies():
    assert totp.verify_totp(SECRET, "287082", when=59) == 59 // 30
    assert totp.verify_totp(SECRET, " 287082 ", when=59) == 59 // 30
