"""
UC-0A — Complaint Classifier
classifier.py

Reads a city complaint CSV and classifies each row into category, priority,
reason, and flag per the enforcement rules in agents.md.

Run:
    python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                          --output results_pune.csv
"""
import argparse
import csv
import sys

# ── Enforcement: fixed taxonomy — never invent a category outside this list ──
ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# ── Enforcement: severity keywords force Urgent regardless of category ──────
SEVERITY_KEYWORDS = [
    "injury", "injured", "child", "children", "school", "hospital",
    "ambulance", "fire", "hazard", "fell", "collapse", "collapsed",
]

# Minor/cosmetic signals that downgrade an otherwise-Standard complaint to Low.
LOW_SIGNAL_KEYWORDS = ["flickering", "minor", "cosmetic", "slightly"]

# Ordered so more specific categories are checked before broader ones.
CATEGORY_KEYWORDS = [
    ("Pothole", ["pothole"]),
    ("Flooding", ["flood", "waterlog", "knee-deep", "stranded"]),
    ("Drain Blockage", ["drain block", "drain clog", "clogged drain", "sewage overflow", "drain "]),
    ("Streetlight", ["streetlight", "street light", "street-light"]),
    ("Heritage Damage", ["heritage"]),
    ("Heat Hazard", ["heat wave", "heatwave", "heat hazard", "extreme heat"]),
    ("Waste", ["garbage", "waste", "dumped", "trash", "dead animal", "bulk waste", "overflowing"]),
    ("Noise", ["noise", "music", "loud sound", "playing music"]),
    ("Road Damage", ["road surface", "road damage", "cracked", "sinking", "manhole", "footpath", "pavement"]),
]

MIN_WORDS_FOR_CONFIDENT_CLASSIFICATION = 5


def _find_matches(text: str, keywords: list) -> list:
    """Return the keywords that appear as substrings of text (case-insensitive)."""
    lowered = text.lower()
    return [kw for kw in keywords if kw in lowered]


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = row.get("complaint_id", "")
    description = (row.get("description") or "").strip()

    if not description:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "No description provided.",
            "flag": "NEEDS_REVIEW",
        }

    severity_hits = _find_matches(description, SEVERITY_KEYWORDS)

    # Enforcement: taxonomy match runs independently of severity.
    category = "Other"
    category_hits: list = []
    if len(description.split()) >= MIN_WORDS_FOR_CONFIDENT_CLASSIFICATION:
        for cat_name, keywords in CATEGORY_KEYWORDS:
            hits = _find_matches(description, keywords)
            if hits:
                category = cat_name
                category_hits = hits
                break

    # Enforcement: severity keyword always forces Urgent, independent of category.
    if severity_hits:
        priority = "Urgent"
    elif _find_matches(description, LOW_SIGNAL_KEYWORDS):
        priority = "Low"
    else:
        priority = "Standard"

    flag = "NEEDS_REVIEW" if category == "Other" else ""

    reason_parts = []
    if category_hits:
        reason_parts.append(
            f"classified as {category} due to '{category_hits[0]}'"
        )
    else:
        reason_parts.append(
            "no taxonomy keyword matched the description confidently"
        )
    if severity_hits:
        reason_parts.append(
            f"flagged Urgent due to severity keyword(s): {', '.join(repr(h) for h in severity_hits)}"
        )
    reason = "; ".join(reason_parts).capitalize() + "."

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
        input_fieldnames = reader.fieldnames or []
        rows = list(reader)

    classified_rows = []
    for row in rows:
        cid = row.get("complaint_id", "<unknown>")
        try:
            result = classify_complaint(row)
        except Exception as exc:
            print(f"[classifier] WARNING: row {cid} malformed ({exc}) — skipped classification, "
                  f"flagged for review.", file=sys.stderr)
            result = {
                "complaint_id": cid,
                "category": "Other",
                "priority": "Standard",
                "reason": "Row could not be processed.",
                "flag": "NEEDS_REVIEW",
            }
        merged = dict(row)
        merged.update(result)
        classified_rows.append(merged)

    output_fieldnames = list(input_fieldnames)
    for field in ["category", "priority", "reason", "flag"]:
        if field not in output_fieldnames:
            output_fieldnames.append(field)

    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fieldnames)
        writer.writeheader()
        writer.writerows(classified_rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
