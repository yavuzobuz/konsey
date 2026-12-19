import re
import unicodedata

from validate_legal_record import CITATION_FIELDS, https_host, parse_decision_date

OFFICIAL_DOMAINS = (
    "yargitay.gov.tr", "danistay.gov.tr", "anayasa.gov.tr",
    "kararlarbilgibankasi.anayasa.gov.tr", "emsal.uyap.gov.tr", "bam.gov.tr",
)
TURKISH_CASE = str.maketrans({"I": "ı", "İ": "i"})
QUOTE_PART = re.compile(r"I\u0307|\s+|.", re.DOTALL)


def _fold(value: str) -> str:
    return unicodedata.normalize("NFC", value).translate(TURKISH_CASE).casefold()


def _citation(record: dict) -> tuple:
    return (
        _fold(" ".join(record["court"].split())),
        _fold(" ".join(record["chamber"].split())),
        parse_decision_date(record["decision_date"].strip()),
        re.sub(r"\s*/\s*", "/", record["merits_no"].strip()),
        re.sub(r"\s*/\s*", "/", record["decision_no"].strip()),
    )


def _source_quote(quote: str, full_text: str) -> str | None:
    parts: list[str] = []
    spans: list[tuple[int, int]] = []
    for part in QUOTE_PART.finditer(full_text):
        value = part.group()
        folded = " " if value.isspace() else _fold(value)
        parts.append(folded)
        spans.extend([part.span()] * len(folded))

    folded_text = "".join(parts)
    start = folded_text.find(quote)
    while start != -1:
        end = start + len(quote)
        # A case-fold expansion must match the whole original character.
        if (start == 0 or spans[start] != spans[start - 1]) and (
            end == len(spans) or spans[end - 1] != spans[end]
        ):
            return full_text[spans[start][0]:spans[end - 1][1]]
        start = folded_text.find(quote, start + 1)
    return None


def _required_text(record: dict, fields: tuple[str, ...], path: str) -> list[str]:
    errors = []
    for field in fields:
        value = record.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"missing_{path}.{field}")
        elif not isinstance(value, str):
            errors.append(f"invalid_{path}.{field}")
    return errors


def verify_record(candidate: dict, sources: list[dict]) -> dict:
    result = {"source_urls": [], "verification_state": "unverified"}
    if not isinstance(candidate, dict):
        return {**result, "errors": ["invalid_candidate"]}
    result = {**candidate, **result}
    result.pop("errors", None)
    errors = _required_text(candidate, (*CITATION_FIELDS, "exact_quote"), "candidate")
    if errors:
        return {**result, "errors": errors}

    citation = _citation(candidate)
    if citation[2] is None:
        return {**result, "errors": ["invalid_candidate.decision_date"]}
    quote = _fold(" ".join(candidate["exact_quote"].split()))
    if not isinstance(sources, list):
        return {**result, "errors": ["invalid_sources"]}

    official = []
    by_host = {}
    for index, source in enumerate(sources):
        path = f"sources[{index}]"
        if not isinstance(source, dict):
            errors.append(f"invalid_{path}")
            continue
        source_errors = _required_text(source, ("full_text",), path)
        metadata = source.get("metadata")
        if metadata is None:
            metadata = {}
        if isinstance(metadata, dict):
            source_errors.extend(_required_text(metadata, CITATION_FIELDS, f"{path}.metadata"))
        else:
            source_errors.append(f"invalid_{path}.metadata")
        if source_errors:
            errors.extend(source_errors)
            continue

        source_citation = _citation(metadata)
        if source_citation[2] is None:
            errors.append(f"invalid_{path}.metadata.decision_date")
            continue
        if source_citation != citation:
            continue
        host = https_host(source.get("url"))
        if not host:
            errors.append(f"invalid_{path}.url")
            continue
        excerpt = _source_quote(quote, source["full_text"])
        if excerpt is None:
            continue

        if source.get("official") is True and any(
            host == domain or host.endswith(f".{domain}") for domain in OFFICIAL_DOMAINS
        ):
            official.append((source, excerpt))
        else:
            by_host[host] = (source, excerpt)

    if official:
        used = official[:1]
        result["verification_state"] = "official"
    else:
        used = list(by_host.values())
        if len(used) >= 2:
            result["verification_state"] = "secondary_two_source"

    if used:
        result["source_urls"] = [source["url"] for source, _ in used]
        source, result["exact_quote"] = used[0]
        result.pop("accessed_at", None)
        if "accessed_at" in source:
            result["accessed_at"] = source["accessed_at"]
    if errors:
        result["errors"] = errors
    return result
