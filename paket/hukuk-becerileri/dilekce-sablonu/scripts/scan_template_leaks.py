import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterable
from datetime import date

CASE_RE = re.compile(r"\b((?:19|20)\d{2})[ \t]*/[ \t]*(\d{1,8})\b")
DATE_RE = re.compile(
    r"\b(?:(?:19|20)\d{2}-\d{2}-\d{2}|"
    r"\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2})\b"
)
NATIONAL_ID_RE = re.compile(r"(?<!\d)[0-9]{11}(?!\d)")
WORD = r"(?:[A-ZÇĞİÖŞÜ][a-zçğıöşü]+|[A-ZÇĞİÖŞÜ]{2,})"
NAME_RE = re.compile(rf"\b{WORD}\s+{WORD}\b")


def _normalize(value: str) -> str:
    value = " ".join(unicodedata.normalize("NFKC", value).split())
    if DATE_RE.fullmatch(value):
        first, middle, last = re.split(r"[./-]", value)
        year, month, day = (first, middle, last) if len(first) == 4 else (last, middle, first)
        try:
            return date(int(year), int(month), int(day)).isoformat()
        except ValueError:
            pass
    if match := CASE_RE.fullmatch(value):
        return f"{match[1]}/{int(match[2])}"
    return value.replace("İ", "i").replace("I", "ı").casefold()


def _mask(value: str, kind: str) -> str:
    if kind == "identity":
        return " ".join(f"{word[0]}***" for word in value.split())
    if kind == "national_id":
        return "*" * 11
    if kind in {"case_number", "date"}:
        return re.sub(r"\d", "*", value)
    return "***"


def scan_text(
    text: str, allowed_values: set[str], *, old_values: Iterable[str] = ()
) -> list[str]:
    """Return masked findings with one-based line and column numbers."""
    allowed = {_normalize(value) for value in allowed_values}
    patterns = [
        ("identity", NAME_RE),
        ("date", DATE_RE),
        ("case_number", CASE_RE),
        ("national_id", NATIONAL_ID_RE),
    ]
    for value in old_values:
        words = value.split()
        if words:
            literal = r"\s+".join(map(re.escape, words))
            patterns.append(("value", re.compile(rf"(?<!\w){literal}(?!\w)", re.IGNORECASE)))

    line_starts = [0, *(match.end() for match in re.finditer(r"\r\n|\r|\n", text))]
    reported = set()
    findings = []
    for kind, pattern in patterns:
        for match in pattern.finditer(text):
            value = match[0]
            if match.span() in reported or _normalize(value) in allowed:
                continue
            reported.add(match.span())
            line_number = bisect_right(line_starts, match.start())
            column = match.start() - line_starts[line_number - 1] + 1
            findings.append(f"possible_old_{kind}:{line_number}:{column}:{_mask(value, kind)}")
    return findings
