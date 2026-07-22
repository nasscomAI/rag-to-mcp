"""
UC-0A — Complaint Classifier
classifier.py

R.I.C.E-enforced complaint classifier. See agents.md for the full
role/intent/context/enforcement contract and skills.md for the skill
contracts this implementation follows.

Run:
    python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                          --output results_pune.csv
"""
import argparse
import csv

CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# Enforcement rule 2 — must trigger Urgent regardless of category.
SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
]

# Keyword sets per category. Substring match, case-insensitive.
# "Other" has no keyword set — it is the fallback when nothing else matches
# or when two categories tie (see classify_complaint).
CATEGORY_KEYWORDS = {
    "Pothole": ["pothole"],
    "Flooding": [
        "flood", "flooded", "flooding", "waterlogging", "water-logging",
        "knee-deep", "stranded", "inundat",
    ],
    "Streetlight": [
        "streetlight", "street light", "lights out", "light out",
        "flickering", "sparking",
    ],
    "Waste": [
        "garbage", "waste", "dumped", "dead animal", "trash", "litter",
        "overflowing",
    ],
    "Noise": ["music", "noise", "loud", "horn", "honking"],
    "Road Damage": [
        "road surface", "cracked", "sinking", "manhole", "footpath",
        "tiles broken", "upturned",
    ],
    "Heritage Damage": ["heritage", "monument", "historic structure"],
    "Heat Hazard": ["heatstroke", "heat wave", "extreme heat", "sunstroke"],
    "Drain Blockage": [
        "drain blocked", "drain choked", "clogged drain", "blocked drain",
        "drain overflow",
    ],
}

MIN_DESCRIPTION_LENGTH = 8


def _matches(text_lower: str, keywords: list) -> list:
    return [kw for kw in keywords if kw in text_lower]


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = (row.get("complaint_id") or "").strip()
    description = (row.get("description") or "").strip()

    if len(description) < MIN_DESCRIPTION_LENGTH:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "Description too short to classify confidently.",
            "flag": "NEEDS_REVIEW",
        }

    text_lower = description.lower()

    severity_hits = _matches(text_lower, SEVERITY_KEYWORDS)
    priority = "Urgent" if severity_hits else "Standard"

    category_hits = {
        cat: hits
        for cat, hits in (
            (cat, _matches(text_lower, kws)) for cat, kws in CATEGORY_KEYWORDS.items()
        )
        if hits
    }

    if not category_hits:
        category = "Other"
        flag = "NEEDS_REVIEW"
        reason = "No category keywords matched the description."
    else:
        max_hits = max(len(hits) for hits in category_hits.values())
        top_categories = sorted(
            cat for cat, hits in category_hits.items() if len(hits) == max_hits
        )
        if len(top_categories) > 1:
            all_matched = sorted({kw for hits in category_hits.values() for kw in hits})
            category = "Other"
            flag = "NEEDS_REVIEW"
            reason = (
                f"Ambiguous between {' and '.join(top_categories)} "
                f"(matched keyword(s): {', '.join(all_matched)})."
            )
        else:
            category = top_categories[0]
            flag = ""
            reason = f"Matched '{category}' on keyword(s): {', '.join(category_hits[category])}."

    if category not in CATEGORIES:
        # Enforcement rule 5 — never invent categories, even defensively.
        category, flag = "Other", "NEEDS_REVIEW"

    if severity_hits:
        reason += f" Marked Urgent — severity keyword(s): {', '.join(severity_hits)}."

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    fieldnames = ["complaint_id", "category", "priority", "reason", "flag"]
    total, skipped = 0, 0
    with open(input_path, newline="", encoding="utf-8") as infile, \
         open(output_path, "w", newline="", encoding="utf-8") as outfile:
        reader = csv.DictReader(infile)
        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()
        for line_num, row in enumerate(reader, start=2):  # header is line 1
            total += 1
            try:
                writer.writerow(classify_complaint(row))
            except Exception as e:
                skipped += 1
                print(f"[classifier] WARNING: skipped malformed row {line_num}: {e}")
    print(f"[classifier] Processed {total} row(s), skipped {skipped} malformed row(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
