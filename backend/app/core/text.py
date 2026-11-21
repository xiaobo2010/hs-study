from __future__ import annotations

import unicodedata


def normalize_text(value: str) -> str:
    return "".join(
        char
        for char in value
        if not char.isspace() and not unicodedata.category(char).startswith("P")
    )


def _pair_block(expected: list[str], actual: list[str]) -> list[dict]:
    entries: list[dict] = []
    for index in range(max(len(expected), len(actual))):
        if index < len(expected) and index < len(actual):
            entries.append(
                {"char": actual[index], "status": "wrong", "expected": expected[index]}
            )
        elif index < len(expected):
            entries.append({"char": "", "status": "missing", "expected": expected[index]})
        else:
            entries.append({"char": actual[index], "status": "extra"})
    return entries


def lcs_diff(expected: str, actual: str) -> list[dict]:
    rows, cols = len(expected), len(actual)
    table = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(rows - 1, -1, -1):
        for j in range(cols - 1, -1, -1):
            if expected[i] == actual[j]:
                table[i][j] = table[i + 1][j + 1] + 1
            else:
                table[i][j] = max(table[i + 1][j], table[i][j + 1])

    entries: list[dict] = []
    pending_expected: list[str] = []
    pending_actual: list[str] = []
    i = j = 0

    def flush() -> None:
        nonlocal pending_expected, pending_actual
        if pending_expected or pending_actual:
            entries.extend(_pair_block(pending_expected, pending_actual))
            pending_expected = []
            pending_actual = []

    while i < rows and j < cols:
        if expected[i] == actual[j]:
            flush()
            entries.append({"char": actual[j], "status": "ok"})
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            pending_expected.append(expected[i])
            i += 1
        else:
            pending_actual.append(actual[j])
            j += 1
    while i < rows:
        pending_expected.append(expected[i])
        i += 1
    while j < cols:
        pending_actual.append(actual[j])
        j += 1
    flush()
    return entries


def anomaly_count(diff: list[dict]) -> int:
    return sum(1 for entry in diff if entry["status"] != "ok")
