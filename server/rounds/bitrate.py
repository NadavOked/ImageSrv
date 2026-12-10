"""קצב בכתיב `600m` -> ביטים לשנייה (#2531: עלה ללא ייבואים של השרת; `drive_rates.parse_bitrate` הוא אותו אובייקט)."""

from __future__ import annotations

import re

_BITRATE = re.compile(r"^(\d+(?:\.\d+)?)([kmg]?)$")
_UNIT = {"": 1, "k": 10 ** 3, "m": 10 ** 6, "g": 10 ** 9}


def parse_bitrate(raw: object) -> int | None:
    """קצב בכתיב `600m` (`IMAGESRV_MAX_BITRATE`, `decision.max_bitrate`) בביטים לשנייה; None = אינו מספר חיובי."""
    if not isinstance(raw, str):
        return None
    match = _BITRATE.match(raw.strip().lower())
    if match is None:
        return None
    bits = int(float(match.group(1)) * _UNIT[match.group(2)])
    return bits if bits > 0 else None
