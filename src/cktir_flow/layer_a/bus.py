"""Layer A — Unified indexed bus-bit parser preserving original net strings."""
from __future__ import annotations

import re

_BRACKET_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)\[(0|[1-9]\d*)\]$")
_ANGLE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9_]*)<(0|[1-9]\d*)>$")
_SUFFIX_RE = re.compile(r"^([A-Za-z_]+?)(0|[1-9]\d*)$")


def split_bus_bit(name: str) -> tuple[str, int, str] | None:
    """Parse an indexed bus net name into ``(stem, index, syntax)``.

    Recognizes three syntaxes without mutating the electrical net identity:
    - ``bracket``: e.g. ``EN_VSS_N[9]`` -> ``("EN_VSS_N", 9, "bracket")``
    - ``angle``: e.g. ``Q<2>`` -> ``("Q", 2, "angle")``
    - ``suffix``: e.g. ``D_7`` -> ``("D_", 7, "suffix")``

    Leading-zero indices (e.g. ``D[01]``), malformed delimiters, negative indices,
    and plain scalar names return ``None`` so they remain on the ordinary routing path.
    """
    if not name:
        return None
    m = _BRACKET_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "bracket")
    m = _ANGLE_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "angle")
    m = _SUFFIX_RE.match(name)
    if m:
        return (m.group(1), int(m.group(2)), "suffix")
    return None
