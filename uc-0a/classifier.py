"""
UC-0A — Complaint Classifier
classifier.py

Classifies civic complaints into a fixed schema (category, priority, reason,
flag) per uc-0a/agents.md and uc-0a/skills.md.

Run:
    python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                           --output results_pune.csv
"""
import argparse
import csv
import sys

# Enforcement rule 1: fixed category enum — no variations, no invented names.
ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# Keywords per category. A description is scored per category by counting
# how many of these substrings appear (case-insensitive). The category with
# the highest score wins; a tie between the top two scores is treated as
# genuine ambiguity (failure mode 5) rather than a forced guess.
CATEGORY_KEYWORDS = {
    "Pothole":         ["pothole"],
    "Flooding":        ["flood", "waterlogg", "water-log", "inundat", "knee-deep"],
    "Streetlight":     ["streetlight", "street light", "lights out", "light out",
                         "lamp post", "lamppost"],
    "Waste":           ["garbage", "waste", "trash", "dumped", "dead animal", "litter"],
    "Noise":           ["noise", "music", "loud"],
    "Road Damage":     ["road surface", "footpath", "manhole", "cracked", "sinking",
                         "tiles broken", "road damage"],
    "Heritage Damage":  ["heritage"],
    "Heat Hazard":     ["heat wave", "heatwave", "sunstroke", "extreme heat"],
    "Drain Blockage":  ["drain block", "drain overflow", "clogged drain", "sewage overflow"],
}

# Enforcement rule 2: severity keywords — must trigger Urgent regardless of category.
SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
]

MIN_DESCRIPTION_WORDS = 4  # below this, treat as too vague to classify confidently


def _find_matches(text_lower: str, keywords: list[str]) -> list[str]:
    return [kw for kw in keywords if kw in text_lower]


def _score_categories(description_lower: str) -> dict:
    """Return {category: [matched_keywords]} for every category with >=1 match."""
    scores = {}
    for category, keywords in CATEGORY_KEYWORDS.items():
        matches = _find_matches(description_lower, keywords)
        if matches:
            scores[category] = matches
    return scores


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = row.get("complaint_id", "").strip()
    description = (row.get("description") or "").strip()
    description_lower = description.lower()

    # Severity check runs first and independently of category (enforcement rule 2).
    severity_hits = _find_matches(description_lower, SEVERITY_KEYWORDS)
    priority = "Urgent" if severity_hits else "Standard"

    # Error handling: vague/short descriptions -> Other + NEEDS_REVIEW.
    if len(description.split()) < MIN_DESCRIPTION_WORDS:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": priority,
            "reason": "Description too short/vague to confidently match a category.",
            "flag": "NEEDS_REVIEW",
        }

    category_scores = _score_categories(description_lower)

    if not category_scores:
        category = "Other"
        flag = "NEEDS_REVIEW"
        reason = f'No category keyword matched in: "{description}" — flagged for manual review.'
    else:
        ranked = sorted(category_scores.items(), key=lambda kv: len(kv[1]), reverse=True)
        top_category, top_matches = ranked[0]
        # Tie between the top two distinct categories = genuine ambiguity (failure mode 5).
        if len(ranked) > 1 and len(ranked[1][1]) == len(top_matches):
            second_category, second_matches = ranked[1]
            category = "Other"
            flag = "NEEDS_REVIEW"
            reason = (
                f'Ambiguous between {top_category} (matched "{top_matches[0]}") and '
                f'{second_category} (matched "{second_matches[0]}") — flagged for manual review.'
            )
        else:
            category = top_category
            flag = ""
            reason = f'Classified as {category} based on "{top_matches[0]}" in the description.'

    if severity_hits:
        reason += f' Marked Urgent due to severity keyword(s): {", ".join(severity_hits)}.'

    assert category in ALLOWED_CATEGORIES  # enforcement rule 5: never invent categories

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    with open(input_path, encoding="utf-8", newline="") as infile:
        reader = csv.DictReader(infile)
        rows = list(reader)

    results = []
    for i, row in enumerate(rows, start=2):  # start=2: header is row 1
        if not row.get("complaint_id", "").strip():
            print(f"[classifier] WARNING: row {i} missing complaint_id — skipped.", file=sys.stderr)
            continue
        try:
            results.append(classify_complaint(row))
        except Exception as e:
            print(f"[classifier] WARNING: row {i} ({row.get('complaint_id')}) "
                  f"failed to classify ({e}) — skipped.", file=sys.stderr)

    with open(output_path, "w", encoding="utf-8", newline="") as outfile:
        writer = csv.DictWriter(
            outfile, fieldnames=["complaint_id", "category", "priority", "reason", "flag"]
        )
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
