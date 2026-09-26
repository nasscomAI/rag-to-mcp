"""
UC-0A — Complaint Classifier
classifier.py — Implementation

Run: python3 classifier.py --input ../data/city-test-files/test_ahmedabad.csv \
                           --output results_ahmedabad.csv
"""
import argparse
import csv
import sys
import re

# ── CLASSIFICATION SCHEMA ────────────────────────────────────────────────────

ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
]

# Keyword map: category → list of matching terms (lowercase)
CATEGORY_KEYWORDS = {
    "Pothole": ["pothole", "potholes", "crater", "road hole"],
    "Flooding": ["flood", "flooded", "flooding", "waterlogging", "water logging"],
    "Streetlight": ["streetlight", "street light", "lamp", "unlit", "light not working", "dark street"],
    "Waste": ["garbage", "trash", "waste", "rubbish", "debris", "litter", "sanitation"],
    "Noise": ["noise", "loud", "sound", "disturbance", "honking", "loudspeaker", "music"],
    "Road Damage": ["road damage", "broken road", "uneven road", "road crack", "damaged road"],
    "Heritage Damage": ["heritage", "monument", "historical", "heritage site"],
    "Heat Hazard": ["heat", "heatwave", "hot", "scorching", "temperature", "melting"],
    "Drain Blockage": ["drain", "blocked drain", "drainage", "clogged", "sewer", "manhole"],
}

# ── SKILL: classify_complaint ────────────────────────────────────────────────

def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: category, priority, reason, flag
    """
    description = row.get("description", "").strip()
    desc_lower = description.lower()

    # ── Determine category via keyword scoring ──
    category_scores = {}
    matched_terms = {}

    for cat, keywords in CATEGORY_KEYWORDS.items():
        score = 0
        terms_found = []
        for kw in keywords:
            if kw in desc_lower:
                score += 1
                terms_found.append(kw)
        if score > 0:
            category_scores[cat] = score
            matched_terms[cat] = terms_found

    if category_scores:
        # Pick category with highest score; ties broken by ALLOWED_CATEGORIES order
        best_cat = max(category_scores, key=lambda c: (category_scores[c], -ALLOWED_CATEGORIES.index(c)))
        matched = matched_terms[best_cat]
        reason = f"Matched '{', '.join(matched)}' in description → {best_cat}."
        flag = ""
    else:
        best_cat = "Other"
        reason = "No category keywords found in description."
        flag = "NEEDS_REVIEW"

    # ── Determine priority ──
    priority = "Standard"
    for kw in SEVERITY_KEYWORDS:
        if kw in desc_lower:
            priority = "Urgent"
            reason += f" Severity keyword '{kw}' detected → Urgent."
            break

    # ── Vague / very short description → NEEDS_REVIEW ──
    if len(description) < 10:
        best_cat = "Other"
        reason = "Description too short to classify confidently."
        flag = "NEEDS_REVIEW"
        priority = "Standard"

    return {
        "category": best_cat,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


# ── SKILL: batch_classify ───────────────────────────────────────────────────

def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    try:
        infile = open(input_path, newline="", encoding="utf-8")
    except FileNotFoundError:
        raise FileNotFoundError(f"Input file not found: {input_path}")

    with infile:
        reader = csv.DictReader(infile)
        if "description" not in (reader.fieldnames or []):
            raise ValueError(
                f"Input CSV must have a 'description' column. Found: {reader.fieldnames}"
            )

        output_fields = list(reader.fieldnames) + ["category", "priority", "reason", "flag"]

        rows_out = []
        for i, row in enumerate(reader, start=2):  # start=2 (header is row 1)
            try:
                desc = row.get("description", "").strip()
                if not desc:
                    print(f"[SKIP] Row {i}: empty description", file=sys.stderr)
                    continue

                result = classify_complaint(row)
                merged = {**row, **result}
                rows_out.append(merged)

            except Exception as e:
                print(f"[SKIP] Row {i}: {e}", file=sys.stderr)
                continue

    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"Classified {len(rows_out)} complaints -> {output_path}")


# ── MAIN ────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
