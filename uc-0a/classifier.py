"""
UC-0A — Complaint Classifier
classifier.py

Implements the enforcement rules defined in agents.md (derived from
uc-0a/README.md via the R.I.C.E framework):

  1. Category is restricted to a fixed enum — never invented.
  2. Priority is Urgent whenever a severity keyword is present, checked
     independently of category so severity can never be missed.
  3. Every row gets a non-empty reason citing the words that drove the
     decision.
  4. Descriptions that don't confidently match a category fall back to
     Other + NEEDS_REVIEW instead of a guessed label.
  5. batch_classify is resilient to malformed rows — it logs and skips
     rather than crashing the whole batch (uc-0a/skills.md).

Run:
  python3 classifier.py --input ../data/city-test-files/test_pune.csv \\
                        --output results_pune.csv
"""
import argparse
import csv
import sys

# ── SCHEMA (agents.md enforcement rule #1) ───────────────────────────────────
ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# ── SEVERITY KEYWORDS (agents.md enforcement rule #2) ────────────────────────
SEVERITY_KEYWORDS = [
    "injury", "child", "children", "school", "hospital",
    "ambulance", "fire", "hazard", "fell", "collapse",
]

# ── CATEGORY KEYWORDS ─────────────────────────────────────────────────────────
# Ordered most-specific-first so a description matching multiple categories
# (e.g. "drain blocked" + "flooded") resolves deterministically rather than
# by insertion accident. Each tuple is (category, [trigger substrings]).
CATEGORY_RULES = [
    ("Pothole",         ["pothole"]),
    ("Flooding",        ["flood", "flooded", "flooding", "floods", "waterlog", "water-log"]),
    ("Heritage Damage",  ["heritage"]),
    ("Heat Hazard",      ["heat wave", "heatwave", "heat hazard", "extreme heat"]),
    ("Streetlight",      ["streetlight", "streetlights", "street light", "street lamp"]),
    ("Drain Blockage",   ["drain blocked", "blocked drain", "drain is blocked", "drainage blocked", "drain overflow"]),
    ("Waste",            ["garbage", "waste", "dead animal", "trash", "dumped", "overflowing"]),
    ("Noise",            ["noise", "music", "loud noise", "playing music"]),
    ("Road Damage",      ["road", "footpath", "manhole", "cracked", "sinking", "bridge", "pavement"]),
]

MIN_DESCRIPTION_WORDS = 3


def _find_matches(text_lower: str, keywords: list) -> list:
    """Return the subset of keywords present in text_lower (substring match)."""
    return [kw for kw in keywords if kw in text_lower]


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = (row.get("complaint_id") or "").strip()
    description = (row.get("description") or "").strip()
    description_lower = description.lower()

    # --- Enforcement: insufficient input -> Other + NEEDS_REVIEW ---
    if len(description.split()) < MIN_DESCRIPTION_WORDS:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "Description too short/vague to classify confidently.",
            "flag": "NEEDS_REVIEW",
        }

    # --- Category detection (enforcement rule #1 + #4 + #5) ---
    category = "Other"
    matched_category_words: list = []
    for cand_category, keywords in CATEGORY_RULES:
        hits = _find_matches(description_lower, keywords)
        if hits:
            category = cand_category
            matched_category_words = hits
            break

    flag = "" if category != "Other" else "NEEDS_REVIEW"

    # --- Severity / priority detection (enforcement rule #2) ---
    # Runs independently of category so a keyword hit always forces Urgent,
    # even for complaints that also matched a category above.
    severity_hits = _find_matches(description_lower, SEVERITY_KEYWORDS)
    priority = "Urgent" if severity_hits else "Standard"

    # --- Reason (enforcement rule #3) — must cite specific words ---
    reason_parts = []
    if matched_category_words:
        reason_parts.append(
            f"matched '{matched_category_words[0]}' -> category {category}"
        )
    else:
        reason_parts.append("no category keyword matched -> defaulted to Other")

    if severity_hits:
        reason_parts.append(
            f"severity keyword(s) {severity_hits} found -> priority Urgent"
        )

    reason = "; ".join(reason_parts) + "."

    assert category in ALLOWED_CATEGORIES, f"Invalid category produced: {category}"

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
    processed = 0
    skipped = 0

    with open(input_path, newline="", encoding="utf-8") as infile, \
         open(output_path, "w", newline="", encoding="utf-8") as outfile:

        reader = csv.DictReader(infile)
        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()

        for line_num, row in enumerate(reader, start=2):  # header is line 1
            complaint_id = (row.get("complaint_id") or "").strip()
            description = (row.get("description") or "").strip()

            if not complaint_id or not description:
                print(
                    f"[classifier] WARNING: skipping malformed row at line "
                    f"{line_num} (missing complaint_id or description): {row}",
                    file=sys.stderr,
                )
                skipped += 1
                continue

            result = classify_complaint(row)
            writer.writerow(result)
            processed += 1

    print(
        f"[classifier] Processed {processed} rows, skipped {skipped} "
        f"malformed rows. Output: {output_path}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
