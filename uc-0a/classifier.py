"""
UC-0A — Complaint Classifier

Deterministic, rule-based classifier that implements the R.I.C.E
enforcement rules defined in agents.md. Rules are enforced in code
(not left to LLM discretion) so the two failure modes observed in the
naive Control run cannot recur:
  - taxonomy drift  → category is restricted to CATEGORY_KEYWORDS' fixed keys
  - severity blindness → SEVERITY_KEYWORDS always overrides priority to Urgent

Run: python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                            --output results_pune.csv
"""
import argparse
import csv
import re
import sys

ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# Ordered so a leftmost-match scan is deterministic; keywords are checked
# by their position in the description, not by dict iteration order.
CATEGORY_KEYWORDS = {
    "Pothole": ["pothole", "pot hole"],
    "Flooding": ["flood", "waterlogg", "standing in water"],
    "Streetlight": ["streetlight", "street light", "street-light"],
    "Heritage Damage": ["heritage"],
    "Road Damage": [
        "road surface", "road damage", "manhole", "footpath",
        "tiles broken", "cracked", "sinking", "upturned",
    ],
    "Waste": [
        "garbage", "waste", "trash", "dumped", "dead animal",
        "overflowing bin",
    ],
    "Noise": ["music", "noise", "loud", "midnight"],
    "Heat Hazard": ["heatwave", "heat wave", "extreme heat", "sunstroke"],
    "Drain Blockage": ["drain block", "drainage block", "sewer block", "clogged drain"],
}

# Severity keywords per the UC-0A README — any match forces Urgent, overriding
# every other priority signal. Word-boundary matched so "fell" doesn't match
# "fellow", while "child" is matched with an optional "ren" suffix for "children".
SEVERITY_PATTERN = re.compile(
    r"\b(injury|child(?:ren)?|school|hospital|ambulance|fire|hazard|fell|collapse)\b",
    re.IGNORECASE,
)

REQUIRED_COLUMNS = {"complaint_id", "description"}


def _find_category(description: str) -> tuple[str, str]:
    """Leftmost keyword match across all categories wins. Returns (category, matched_keyword)."""
    best_pos, best_category, best_keyword = None, None, None
    lowered = description.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        for keyword in keywords:
            pos = lowered.find(keyword)
            if pos != -1 and (best_pos is None or pos < best_pos):
                best_pos, best_category, best_keyword = pos, category, keyword
    return (best_category, best_keyword) if best_category else (None, None)


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = row.get("complaint_id", "").strip()
    description = (row.get("description") or "").strip()

    if not description:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "No description provided — cannot classify confidently.",
            "flag": "NEEDS_REVIEW",
        }

    category, matched_keyword = _find_category(description)
    severity_match = SEVERITY_PATTERN.search(description)

    if category is None:
        category = "Other"
        flag = "NEEDS_REVIEW"
        reason = f"No matching keywords found in description: \"{description}\""
    else:
        flag = ""
        reason = f"Matched '{matched_keyword}' in description, classified as {category}."

    if severity_match:
        priority = "Urgent"
        reason += f" Severity keyword '{severity_match.group(0)}' triggers Urgent priority."
    else:
        priority = "Standard"

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    with open(input_path, newline="", encoding="utf-8") as infile:
        reader = csv.DictReader(infile)
        fieldnames = reader.fieldnames or []
        if not REQUIRED_COLUMNS.issubset(fieldnames):
            missing = REQUIRED_COLUMNS - set(fieldnames)
            raise ValueError(f"Input CSV missing required columns: {missing}")

        rows = []
        for line_num, row in enumerate(reader, start=2):  # header is line 1
            if not row.get("complaint_id") or row.get("description") is None:
                print(f"[classifier] Skipping malformed row at line {line_num}: {row}", file=sys.stderr)
                continue
            rows.append(row)

    output_fieldnames = list(rows[0].keys()) if rows else list(REQUIRED_COLUMNS)
    for extra in ["category", "priority", "reason", "flag"]:
        if extra not in output_fieldnames:
            output_fieldnames.append(extra)

    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fieldnames)
        writer.writeheader()
        for row in rows:
            classification = classify_complaint(row)
            merged = {**row, **classification}
            writer.writerow(merged)

    return output_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
