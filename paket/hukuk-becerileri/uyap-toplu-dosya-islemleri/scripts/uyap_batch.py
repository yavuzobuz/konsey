import csv
import hashlib
import json
import os
import re
import tempfile
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

ALIASES = {
    "jurisdiction": {"yargı türü", "yargi turu", "yargı", "tür"},
    "unit": {"mahkeme/birim", "mahkeme", "birim", "daire", "icra dairesi", "icra dairesi tanımı", "icra dairesi tanimi"},
    "year": {"yıl", "yil", "dosya yılı"},
    "number": {"dosya no", "dosya numarası", "dosya numarasi", "numara"},
    "case_number": {"icra dosya numarası", "icra dosya numarasi", "icra dosya no"},
    "document_type": {"belge türü", "belge turu", "evrak türü"},
    "subject": {"muhatap tanımı", "muhatap tanimi", "borçlu", "borclu"},
    "operation": {"işlem", "işlem türü", "islem", "islem turu"},
}
SHA256_RE = re.compile(r"[0-9a-fA-F]{64}")
FAILED_ATTEMPTS = {"error", "not_found", "ambiguous", "attempt_failed"}


def _normalized(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).replace("İ", "i").replace("ı", "i")
    return " ".join(value.casefold().split())


def _cell(value) -> str:
    return "" if value is None else str(value).strip()


def _integer(value, field: str, errors: list[str]) -> int:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    try:
        return int(_cell(value))
    except ValueError:
        errors.append(f"invalid_{field}")
        return 0


@dataclass(frozen=True)
class BatchRow:
    source_row: int
    jurisdiction: str
    unit: str
    year: int
    number: int
    document_type: str
    row_key: str
    errors: tuple[str, ...] = ()
    subject: str = ""
    operation: str = ""

    @property
    def case_key(self) -> str:
        return f"{_normalized(self.unit)}|{self.year}|{self.number}"


@dataclass(frozen=True)
class BatchPreview:
    valid_rows: tuple[BatchRow, ...]
    invalid_rows: tuple[BatchRow, ...]
    duplicate_rows: tuple[BatchRow, ...]
    header_mapping: dict[str, str]


def _headers(headers) -> dict[str, str]:
    names = {}
    for header in headers:
        normalized = _normalized(str(header))
        if normalized and normalized in names:
            raise ValueError("duplicate_header")
        names[normalized] = header
    result = {}
    for target, aliases in ALIASES.items():
        matches = {_normalized(alias) for alias in aliases} & names.keys()
        if len(matches) > 1:
            raise ValueError(f"ambiguous_header:{target}")
        if matches:
            result[target] = names[matches.pop()]
    if "unit" not in result or ("case_number" not in result and not {"year", "number"} <= result.keys()):
        raise ValueError("missing_case_headers")
    return result


def _preview(rows, mapping) -> BatchPreview:
    valid, invalid, duplicates = [], [], []
    seen = set()
    for index, raw in rows:
        if not any(_cell(value) for value in raw.values()):
            continue
        cells = {field: raw.get(header) for field, header in mapping.items()}
        errors = []
        year_value, number_value = cells.get("year"), cells.get("number")
        combined = _cell(cells.get("case_number"))
        if combined:
            match = re.fullmatch(r"(\d{4})\s*/\s*(\d+)", combined)
            year, number = (int(match[1]), int(match[2])) if match else (0, 0)
            if not match:
                errors.append("invalid_case_number")
            for field, raw_value, expected in (("year", year_value, year), ("number", number_value, number)):
                if _cell(raw_value) and _integer(raw_value, field, errors) != expected:
                    errors.append("conflicting_case_number")
        else:
            if "case_number" in mapping and not {"year", "number"} <= mapping.keys():
                errors.append("invalid_case_number")
            year = _integer(year_value, "year", errors)
            number = _integer(number_value, "number", errors)
        unit, jurisdiction, doc, subject, operation = (
            _cell(cells.get(field)) for field in ("unit", "jurisdiction", "document_type", "subject", "operation")
        )
        if not 1900 <= year <= 2100:
            errors.append("invalid_year")
        if number < 1:
            errors.append("invalid_number")
        if not unit:
            errors.append("missing_unit")
        identity = [_normalized(field) for field in (unit, jurisdiction, doc, subject, operation)]
        key = hashlib.sha256(json.dumps([year, number, *identity]).encode("utf-8")).hexdigest()
        row = BatchRow(index, jurisdiction, unit, year, number, doc, key, tuple(dict.fromkeys(errors)),
                       subject, operation)
        if row.errors:
            invalid.append(row)
        elif key in seen:
            duplicates.append(row)
        else:
            seen.add(key)
            valid.append(row)
    return BatchPreview(tuple(valid), tuple(invalid), tuple(duplicates), mapping)


def normalize_rows(rows: list[dict], *, source_rows=None) -> BatchPreview:
    if not rows:
        return BatchPreview((), (), (), {})
    indices = range(2, len(rows) + 2) if source_rows is None else source_rows
    return _preview(zip(indices, rows, strict=True), _headers(rows[0]))


def read_csv(path: Path) -> BatchPreview:
    """Read a UTF-8 CSV with optional BOM and comma or semicolon separators."""
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header_line = next((line for line in stream if line.strip()), None)
        if header_line is None:
            return BatchPreview((), (), (), {})
        delimiter = max(",;", key=lambda sep: len(next(csv.reader([header_line], delimiter=sep))))
        stream.seek(0)
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        headers = next(row for row in reader if any(cell.strip() for cell in row))
        mapping = _headers(headers)

        def rows():
            start = reader.line_num + 1
            for values in reader:
                if len(values) > len(headers) and any(value.strip() for value in values[len(headers):]):
                    raise ValueError(f"extra_csv_columns:{start}")
                yield start, dict(zip(headers, values))
                start = reader.line_num + 1

        return _preview(rows(), mapping)


def checked_path(root: Path, path: Path) -> Path:
    """Check lexical confinement and reject links and junctions along the path."""
    root, path = root.absolute(), path.absolute()
    if not path.is_relative_to(root) or any(
        part.endswith((" ", ".")) or ":" in part for part in path.parts[1:]
    ):
        raise ValueError("path_escape")
    for component in (*reversed(path.parents), path):
        if component.is_symlink() or component.is_junction():
            raise ValueError("path_link")
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError("path_escape")
    return path


def _document_path(root: Path, relative_path: str) -> Path:
    path = Path(relative_path)
    if not relative_path.strip() or path.anchor or path == Path(".") or ":" in relative_path:
        raise ValueError("invalid_document_path")
    return checked_path(root, root / path)


class BatchLedger:
    def __init__(self, path: Path):
        self.path = checked_path(path.parent, path)
        self._lock_path = self.path.with_suffix(".lock")
        try:
            fd = os.open(self._lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise RuntimeError(f"ledger_locked: {self._lock_path.name}") from None
        self._locked = True
        try:
            os.close(fd)
            self.events = self._read()
        except BaseException:
            self.close()
            raise

    @classmethod
    def open(cls, work_dir: Path, input_hash: str):
        if not SHA256_RE.fullmatch(input_hash):
            raise ValueError("invalid_input_hash")
        work_dir = checked_path(work_dir, work_dir)
        work_dir.mkdir(parents=True, exist_ok=True)
        return cls(work_dir / f"uyap-ledger-{input_hash.lower()}.json")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self._locked:
            self._lock_path.unlink()
            self._locked = False

    def _read(self):
        if not self.path.exists():
            return []
        try:
            events = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(events, list):
                raise ValueError
            cleaned = []
            for event in events:
                if not isinstance(event, dict) or not all(
                    isinstance(event.get(field), str) and event[field].strip()
                    for field in ("row_key", "status", "timestamp")
                ):
                    raise ValueError
                attempt = event.get("attempt")
                if attempt is not None and (type(attempt) is not int or attempt < 1):
                    raise ValueError
                cleaned.append({
                    "attempt": attempt,
                    "row_key": event["row_key"],
                    "status": event["status"],
                    "timestamp": event["timestamp"],
                    "details": self._details(event["status"], event.get("details")),
                })
            return cleaned
        except ValueError:
            raise ValueError("corrupt_ledger: restore a valid ledger before resuming") from None

    @staticmethod
    def _details(status, details):
        if status != "success" or not isinstance(details, dict):
            return {}
        if "relative_path" not in details and "sha256" not in details:
            return {}
        relative_path, digest = details.get("relative_path"), details.get("sha256")
        if not isinstance(relative_path, str) or not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            raise ValueError("invalid_document_details")
        path = Path(relative_path)
        if not path.parts or path.anchor or ".." in path.parts or ":" in relative_path:
            raise ValueError("invalid_document_path")
        return {"relative_path": relative_path, "sha256": digest.lower()}

    def _verified_document(self, details) -> bool:
        path = _document_path(self.path.parent, details["relative_path"])
        return path.is_file() and file_sha256(path) == details["sha256"]

    def record(self, row_key, status, details, *, attempt: int | None = None):
        if not self._locked:
            raise RuntimeError("ledger_closed")
        if not isinstance(row_key, str) or not row_key.strip() or not isinstance(status, str) or not status.strip():
            raise ValueError("invalid_ledger_event")
        if attempt is not None and (type(attempt) is not int or attempt < 1):
            raise ValueError("invalid_attempt")
        clean_details = self._details(status, details)
        if clean_details and not self._verified_document(clean_details):
            raise ValueError("document_verification_failed")
        event = {"row_key": row_key, "status": status, "details": clean_details,
                 "timestamp": datetime.now(timezone.utc).isoformat()}
        if attempt is not None:
            event["attempt"] = attempt
        events = [*self.events, event]
        temp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.path.parent, suffix=".tmp",
                                             encoding="utf-8", delete=False) as stream:
                temp = Path(stream.name)
                json.dump(events, stream, ensure_ascii=False, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        self.events = events

    def should_skip(self, row_key, document_hash=None):
        events = [event for event in self.events if event["row_key"] == row_key]
        success = next((event for event in reversed(events) if event["status"] == "success"), None)
        if success is not None:
            details = success["details"]
            if not details:
                return document_hash is None
            digest = details["sha256"]
            if document_hash is not None and document_hash.lower() != digest:
                return False
            try:
                return self._verified_document(details)
            except (OSError, ValueError):
                return False
        failures = [event for event in events if event["status"] in FAILED_ATTEMPTS]
        identified = {event["attempt"] for event in failures if event.get("attempt") is not None}
        return len(identified) + sum(event.get("attempt") is None for event in failures) >= 2


def file_sha256(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()
