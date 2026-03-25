from __future__ import annotations

import hashlib


PII_SAFE_DEFAULT = True


def redact_text(value: object) -> str:
    text = "" if value is None else str(value)
    if text.strip() == "":
        return ""
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    return f"redacted:{digest}"


def redact_row(row: dict[str, object]) -> dict[str, str]:
    return {key: redact_text(value) for key, value in row.items()}
