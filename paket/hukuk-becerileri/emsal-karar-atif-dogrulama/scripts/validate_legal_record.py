import re
from datetime import date, datetime
from urllib.parse import urlsplit

CITATION_FIELDS = ("court", "chamber", "decision_date", "merits_no", "decision_no")
TEXT_FIELDS = (*CITATION_FIELDS, "accessed_at", "exact_quote", "verification_state")
VERIFICATION_STATES = {"official", "secondary_two_source", "unverified"}
CASE_NUMBER = re.compile(r"[0-9]{4}/[0-9]+")
ACCESS_TIME = re.compile(
    r".+[Tt][0-9]{2}(?::?[0-9]{2}){0,2}(?:[.,][0-9]+)?"
    r"(?:Z|[+-](?:[01][0-9]|2[0-3])(?::?[0-5][0-9])?)"
)


def parse_decision_date(value: str) -> date | None:
    if re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}", value):
        day, month, year = value.split(".")
        value = f"{year}-{month}-{day}"
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def https_host(url: object) -> str:
    if not isinstance(url, str) or re.search(r"[\x00-\x20\x7f\s]", url.strip()):
        return ""
    try:
        parsed = urlsplit(url.strip())
        parsed.port  # Reject malformed or out-of-range ports.
        host = parsed.hostname or ""
    except ValueError:
        return ""
    if parsed.scheme != "https" or "\\" in parsed.netloc:
        return ""
    if ":" in host:  # urlsplit has checked the bracketed IPv6 address.
        return host
    try:
        host = host.encode("idna").decode("ascii").removesuffix(".")
    except UnicodeError:
        return ""
    if not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
               for label in host.split(".")):
        return ""
    return host.removeprefix("www.")


def _valid_access_time(value: str) -> bool:
    if not ACCESS_TIME.fullmatch(value):
        return False
    try:
        return datetime.fromisoformat(value).utcoffset() is not None
    except ValueError:
        return False


def validate_record(record: dict) -> list[str]:
    if not isinstance(record, dict):
        return ["invalid_record"]

    errors: list[str] = []
    text: dict[str, str] = {}
    for field in TEXT_FIELDS:
        value = record.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"missing_{field}")
        elif not isinstance(value, str):
            errors.append(f"invalid_{field}")
        else:
            text[field] = value.strip()

    if "decision_date" in text and parse_decision_date(text["decision_date"]) is None:
        errors.append("invalid_decision_date")
    for field in ("merits_no", "decision_no"):
        if field in text and not CASE_NUMBER.fullmatch(text[field]):
            errors.append(f"invalid_{field}")
    if "accessed_at" in text and not _valid_access_time(text["accessed_at"]):
        errors.append("invalid_accessed_at")

    state = text.get("verification_state")
    if state is not None and state not in VERIFICATION_STATES:
        errors.append("invalid_verification_state")
    if state == "unverified":
        errors.append("precedent_not_verified")

    urls = record.get("source_urls")
    valid_hosts: set[str] = set()
    if urls is None or (isinstance(urls, list) and not urls):
        errors.append("missing_source_urls")
    elif not isinstance(urls, list):
        errors.append("invalid_source_urls")
    else:
        valid_hosts = {host for url in urls if (host := https_host(url))}
        if len(valid_hosts) != len(urls):
            errors.append("invalid_source_url")
    if state == "secondary_two_source" and len(valid_hosts) < 2:
        errors.append("two_independent_sources_required")
    return errors
