"""
UC-0A — Complaint Classifier
classifier.py

Rule-based implementation of the R.I.C.E contract defined in agents.md and
skills.md. Enforcement rules (see agents.md) are applied deterministically
so the same description always yields the same category/priority — no LLM
call is required for this UC's schema-bound classification task.

Run:
    python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                          --output results_pune.csv
"""
import argparse
import csv
import re
import sys

# Allowed taxonomy — enforcement rule 1 / 5: never invent categories outside this list.
ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

# Enforcement rule 2 — severity keywords that force priority: Urgent.
SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
]

# Category keyword rules, checked in order. First match wins.
# Each entry maps a category to the phrases that justify it, used both for
# classification and for building the cited-evidence reason.
CATEGORY_KEYWORDS = [
    ("Drain Blockage", ["drain blocked", "drain is blocked", "blocked drain", "drainage"]),
    ("Flooding", ["flood", "flooded", "knee-deep", "water-logged", "waterlogged"]),
    ("Pothole", ["pothole", "manhole"]),
    ("Road Damage", ["road surface", "cracked and sinking", "footpath", "bridge approach", "road damage"]),
    ("Streetlight", ["streetlight", "street light", "lights out", "sparking"]),
    ("Heritage Damage", ["heritage"]),
    ("Waste", ["garbage", "waste", "dumped", "dead animal", "bins"]),
    ("Noise", ["music", "noise", "loud"]),
    ("Heat Hazard", ["heat wave", "heatwave", "heat hazard", "sunstroke"]),
]

MIN_DESCRIPTION_WORDS = 4  # below this, treat as too vague to classify confidently


def _find_keyword_hits(text: str, keywords: list[str]) -> list[str]:
    """Case-insensitive substring match. Returns the keywords found, in order."""
    lower = text.lower()
    return [kw for kw in keywords if kw.lower() in lower]


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag

    Enforcement (agents.md):
    - category restricted to ALLOWED_CATEGORIES (rules 1, 5)
    - severity keyword match forces priority: Urgent (rule 2)
    - reason must cite specific words from the description (rule 3)
    - low-confidence classification -> Other + NEEDS_REVIEW (rule 4)
    """
    description = (row.get("description") or "").strip()
    complaint_id = row.get("complaint_id", "")

    severity_hits = _find_keyword_hits(description, SEVERITY_KEYWORDS)

    # Rule 4 — too little signal to classify confidently.
    word_count = len(description.split())
    if word_count < MIN_DESCRIPTION_WORDS:
        priority = "Urgent" if severity_hits else "Standard"
        reason = (
            f"Description too short/vague to classify confidently "
            f"({word_count} word(s): '{description}')."
        )
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": priority,
            "reason": reason,
            "flag": "NEEDS_REVIEW",
        }

    # Rule 1/5 — match against the fixed taxonomy only.
    category = None
    matched_keywords: list[str] = []
    for cat, keywords in CATEGORY_KEYWORDS:
        hits = _find_keyword_hits(description, keywords)
        if hits:
            category = cat
            matched_keywords = hits
            break

    needs_review = category is None
    if category is None:
        category = "Other"

    # Rule 2 — severity keyword overrides any milder-sounding classification.
    if severity_hits:
        priority = "Urgent"
    else:
        priority = "Standard" if not needs_review else "Low"

    # Rule 3 — reason must cite specific words from the description.
    cited = severity_hits + matched_keywords
    if cited:
        quoted = ", ".join(f"'{kw}'" for kw in dict.fromkeys(cited))
        reason = f"Description contains {quoted}, indicating {category.lower()}"
        reason += " with urgent severity signal." if severity_hits else "."
    else:
        reason = (
            "No matching category keywords or severity signals found in "
            f"description: '{description[:80]}'."
        )

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": "NEEDS_REVIEW" if needs_review else "",
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    try:
        infile = open(input_path, newline="", encoding="utf-8")
    except OSError as e:
        print(f"[classifier] FATAL: could not open input file: {e}", file=sys.stderr)
        raise

    with infile:
        reader = csv.DictReader(infile)
        input_fieldnames = reader.fieldnames or []
        output_fieldnames = input_fieldnames + ["category", "priority", "reason", "flag"]

        rows_out = []
        for line_num, row in enumerate(reader, start=2):  # header is line 1
            try:
                if not row.get("description"):
                    raise ValueError("missing 'description' field")
                classification = classify_complaint(row)
            except Exception as e:
                print(f"[classifier] WARNING: row {line_num} malformed ({e}) — "
                      f"flagged for review, continuing.", file=sys.stderr)
                classification = {
                    "complaint_id": row.get("complaint_id", ""),
                    "category": "Other",
                    "priority": "Standard",
                    "reason": f"Row could not be parsed ({e}).",
                    "flag": "NEEDS_REVIEW",
                }
            merged = dict(row)
            merged.update({
                "category": classification["category"],
                "priority": classification["priority"],
                "reason": classification["reason"],
                "flag": classification["flag"],
            })
            rows_out.append(merged)

    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fieldnames)
        writer.writeheader()
        writer.writerows(rows_out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
