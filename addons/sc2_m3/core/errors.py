# -*- coding: utf-8 -*-
"""M3 core errors."""


class M3Error(Exception):
    """Raised when an M3 file cannot be read or written.

    Carries enough context to point at the offending section instead of
    failing with a bare struct.error.
    """

    def __init__(self, message, section=None, offset=None, expected=None, actual=None):
        self.section = section
        self.offset = offset
        self.expected = expected
        self.actual = actual

        parts = [message]
        if section is not None:
            parts.append(f"section={section}")
        if offset is not None:
            parts.append(f"offset={offset}")
        if expected is not None or actual is not None:
            parts.append(f"expected={expected} actual={actual}")

        super().__init__(" | ".join(parts))
