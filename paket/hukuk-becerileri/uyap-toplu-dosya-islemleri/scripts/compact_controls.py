"""Read a local computer_use observation; never control a browser."""
import argparse
import hashlib
import json
import math
import re
from pathlib import Path

CASE_ID = re.compile(r"([0-9]{4})\s*/\s*([0-9]+)")
OPAQUE_ID = re.compile(r"[a-zA-Z0-9_.:-]{1,128}")


def _error(field: str) -> ValueError:
    return ValueError(f"invalid_observation:{field}")


def _id(value, field):
    if value is None or type(value) is int:
        return value
    if isinstance(value, str) and OPAQUE_ID.fullmatch(value):
        return value
    raise _error(field)


def _coordinate(value):
    return type(value) in (int, float) and abs(value) <= 2**31 and math.isfinite(value)


def _matcher(term: str):
    if match := CASE_ID.fullmatch(term.strip()):
        year, number = match.groups()
        return re.compile(rf"(?<![\w/]){year}\s*/\s*{number}(?![\w/])")
    return re.compile(re.escape(term), re.IGNORECASE)


def compact_controls(data, terms: list[str], *, snapshot_id: str) -> dict:
    if isinstance(data, list):
        context, elements = {}, data
    elif isinstance(data, dict) and isinstance(data.get("elements"), list):
        context, elements = data, data["elements"]
    else:
        raise _error("elements")

    window_id = _id(context.get("window_id"), "window_id")
    observation_id = _id(context.get("observation_id", snapshot_id), "observation_id")
    width, height = context.get("width", 0), context.get("height", 0)
    if not all(_coordinate(size) and size >= 0 for size in (width, height)):
        raise _error("viewport")
    patterns = [_matcher(term) for term in terms]
    matches = []
    for position, element in enumerate(elements):
        if not isinstance(element, dict) or not isinstance(element.get("label", ""), str):
            raise _error(f"elements[{position}]")
        label = element.get("label", "")
        bounds = element.get("bounds", [])
        if not isinstance(bounds, list) or (bounds and (
            len(bounds) != 4 or not all(map(_coordinate, bounds)) or bounds[2] <= 0 or bounds[3] <= 0
        )):
            raise _error(f"elements[{position}].bounds")
        index = element.get("index", position)
        if type(index) is not int:
            raise _error(f"elements[{position}].index")
        role = _id(element.get("role"), f"elements[{position}].role")
        matched = next((match for pattern in patterns if (match := pattern.search(label))), None)
        if matched is None:
            continue
        masked = "****/***" if CASE_ID.fullmatch(matched[0]) else "***"
        item = {"index": index, "role": role, "label": masked, "bounds": bounds,
                "window_id": window_id, "observation_id": observation_id}
        if bounds:
            x, y, w, h = bounds
            center = [round(x + w / 2), round(y + h / 2)]
            item["center"] = center
            item["in_viewport"] = 0 <= center[0] < width and 0 <= center[1] < height
        matches.append(item)
    return {"matches": matches[:30], "total": len(matches),
            "note": "Observation only; confirm current window before clicking."}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--contains", nargs="+", required=True)
    args = parser.parse_args()
    try:
        raw = args.snapshot.read_bytes()
        data = json.loads(raw.decode("utf-8-sig"))
        output = compact_controls(data, args.contains, snapshot_id=hashlib.sha256(raw).hexdigest())
    except (UnicodeError, json.JSONDecodeError):
        parser.error("invalid_observation:json")
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    main()
