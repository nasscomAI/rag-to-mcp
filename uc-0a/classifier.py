"""
UC-0A — Complaint Classifier
classifier.py — Completed implementation
"""
import argparse
import csv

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

CATEGORY_KEYWORDS = [
    ("Heritage Damage", ["heritage", "historic", "monument"]),
    ("Drain Blockage", ["drain blocked", "drain", "storm drain", "sewer"]),
    ("Pothole", ["pothole", "manhole cover missing", "manhole", "hole in road"]),
    ("Flooding", ["flooded", "flood", "standing water", "knee-deep", "inaccessible"]),
    ("Streetlight", ["streetlight", "lights out", "light out", "flickering", "dark at night", "lighting"]),
    ("Waste", ["garbage", "waste", "dumped", "bins", "refuse", "dead animal", "smell affecting", "bulk waste", "overflowing"]),
    ("Noise", ["music", "noise", "loud", "playing music", "past midnight", "late night"]),
    ("Heat Hazard", ["heat hazard", "heat", "hot"]),
    ("Road Damage", ["cracked", "sinking", "road surface", "pavement", "broken tiles", "collapsed", "collapse"]),
]


def _find_category_and_reason(description: str):
    lowered = description.lower()
    for category, phrases in CATEGORY_KEYWORDS:
        for phrase in phrases:
            if phrase in lowered:
                return category, phrase
    return "Other", "no clear category keywords"


def _has_severity(description: str) -> bool:
    lowered = description.lower()
    return any(keyword in lowered for keyword in SEVERITY_KEYWORDS)


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    description = str(row.get("description", "")).strip()
    category, matched_phrase = _find_category_and_reason(description)
    priority = "Urgent" if _has_severity(description) else "Standard"

    flag = ""
    if category == "Other":
        flag = "NEEDS_REVIEW"

    if matched_phrase == "no clear category keywords":
        reason = "Description did not match a known category keyword."
    else:
        reason = f"Description mentions '{matched_phrase}'."

    return {
        "complaint_id": row.get("complaint_id", ""),
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    with open(input_path, newline="", encoding="utf-8") as infile:
        reader = csv.DictReader(infile)
        rows = list(reader)

    output_fields = ["complaint_id", "category", "priority", "reason", "flag"]
    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fields)
        writer.writeheader()
        for row in rows:
            result = classify_complaint(row)
            writer.writerow(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
