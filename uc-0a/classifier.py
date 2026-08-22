"""
UC-0A — Complaint Classifier
classifier.py — Deterministic rule-based classifier

Runs against a city complaint CSV and appends category, priority, reason,
and flag columns. Mirrors the enforcement rules in agents.md exactly:
  - category must be exactly one value from the allowed enum
  - priority is Urgent if any severity keyword appears in the description
  - reason is always present and quotes words from the description
  - ambiguous rows => category Other + flag NEEDS_REVIEW
  - no invented category names

Run:
  python classifier.py --input  ../data/city-test-files/test_hyderabad.csv \
                       --output results_hyderabad.csv
"""
import argparse
import csv
import sys

ALLOWED_CATEGORIES = [
    "Pothole",
    "Flooding",
    "Streetlight",
    "Waste",
    "Noise",
    "Road Damage",
    "Heritage Damage",
    "Heat Hazard",
    "Drain Blockage",
    "Other",
]

SEVERITY_KEYWORDS = [
    "injury",
    "child",
    "school",
    "hospital",
    "ambulance",
    "fire",
    "hazard",
    "fell",
    "collapse",
]

# Trigger rules, checked in this order; first match wins.
# Tuple: (category, [trigger substrings], description to use in reason)
CATEGORY_RULES = [
    ("Drain Blockage", ["drain", "blocked"]),
    ("Flooding",       ["flood"]),
    ("Waste",          ["garbage", "waste", "litter"]),
    ("Pothole",        ["pothole"]),
    ("Noise",          ["noise", "drilling", "idling", "honk"]),
    ("Road Damage",    ["collapsed", "crater", "sinkhole"]),
    ("Heritage Damage",["heritage", "monument"]),
    ("Streetlight",    ["streetlight", "lamp", "lighting"]),
]


def _description_of(row: dict) -> str:
    """Return the description field for a row (allows 'description' key)."""
    for key in ("description", "Description"):
        if row.get(key):
            return str(row[key])
    return ""


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row (dict with at least a 'description').
    Returns the same dict with category, priority, reason, flag appended.
    """
    result = dict(row)
    description = _description_of(row)

    if not description.strip():
        result["category"] = "Other"
        result["priority"] = "Standard"
        result["reason"] = "Description is empty; cannot classify confidently."
        result["flag"] = "NEEDS_REVIEW"
        return result

    text = description.lower()

    # Priority: Urgent iff any severity keyword appears (substring match)
    used_keyword = None
    for keyword in SEVERITY_KEYWORDS:
        if keyword in text:
            used_keyword = keyword
            break
    priority = "Urgent" if used_keyword else "Standard"

    # Category: first trigger rule that matches
    category = None
    matched_trigger = None
    for name, triggers in CATEGORY_RULES:
        for trig in triggers:
            if trig in text:
                category = name
                matched_trigger = trig
                break
        if category:
            break

    if not category:
        # Ambiguous — no clear category
        result["category"] = "Other"
        result["priority"] = priority
        result["reason"] = (
            f'Description "{description.strip()}" matches no category trigger; '
            f'classified Other and flagged for review.'
        )
        result["flag"] = "NEEDS_REVIEW"
        return result

    # Build the reason quoting source words
    src = [w for w in (matched_trigger,) if w]
    reason_parts = []
    if src:
        reason_parts.append(f'says "{src[0]}"')
    if used_keyword:
        reason_parts.append(f'contains "{used_keyword}"')
    reason = (
        f'Description {", ".join(reason_parts)} — classified {category}'
        + (f" with urgency {priority}." if used_keyword else ".")
    )

    result["category"] = category
    result["priority"] = priority
    result["reason"] = reason
    result["flag"] = ""
    return result


def batch_classify(input_path: str, output_path: str) -> dict:
    """
    Read input CSV, classify each row, write results CSV.
    Malformed rows (wrong column count / empty description) are logged
    and skipped; processing continues.
    Returns a summary dict {rows_read, rows_classified, rows_skipped,
    urgent_count, flagged_count}.
    """
    summary = {
        "rows_read": 0,
        "rows_classified": 0,
        "rows_skipped": 0,
        "urgent_count": 0,
        "flagged_count": 0,
    }

    with open(input_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        original_fieldnames = reader.fieldnames or []
        out_fieldnames = original_fieldnames + [
            "category", "priority", "reason", "flag",
        ]

        with open(output_path, "w", newline="", encoding="utf-8-sig") as ofh:
            writer = csv.DictWriter(ofh, fieldnames=out_fieldnames, extrasaction="ignore")
            writer.writeheader()

            for idx, row in enumerate(reader, start=2):
                summary["rows_read"] += 1
                try:
                    classified = classify_complaint(row)
                except Exception as exc:  # noqa: BLE001 — keep pipeline alive
                    summary["rows_skipped"] += 1
                    print(f"[skip] Row {idx}: {exc}")
                    continue

                summary["rows_classified"] += 1
                if classified["priority"] == "Urgent":
                    summary["urgent_count"] += 1
                if classified["flag"] == "NEEDS_REVIEW":
                    summary["flagged_count"] += 1
                writer.writerow(classified)

    print(
        f"Processed {summary['rows_read']} rows: "
        f"{summary['rows_classified']} classified, "
        f"{summary['rows_skipped']} skipped, "
        f"{summary['urgent_count']} urgent, "
        f"{summary['flagged_count']} flagged NEEDS_REVIEW."
    )
    print(f"Results written to {output_path}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    try:
        sentinel = batch_classify(args.input, args.output)
        sys.exit(0)
    except FileNotFoundError:
        print(f"[error] Input file not found: {args.input}")
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001
        print(f"[error] {exc}")
        sys.exit(1)