"""
UC-0A — Complaint Classifier
classifier.py — Starter file

Build this using your AI coding tool:
1. Share agents.md, skills.md, and uc-0a/README.md
2. Ask the AI to implement this file
3. Run: python3 classifier.py --input ../data/city-test-files/test_pune.csv \
                              --output results_pune.csv
"""
import argparse
import csv
import re

CATEGORIES = (
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise", "Road Damage",
    "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
)
SEVERITY_KEYWORDS = (
    "injury", "child", "school", "hospital", "ambulance", "fire", "hazard", "fell", "collapse",
)
CATEGORY_PATTERNS = {
    "Pothole": ("pothole", "potholes", "pot hole"),
    "Flooding": ("flood", "floods", "flooded", "flooding", "waterlogged", "water logging", "inundated"),
    "Streetlight": ("streetlight", "street light", "lamp post", "lamppost", "street lamp"),
    "Waste": ("waste", "garbage", "rubbish", "trash", "litter", "overflow"),
    "Noise": ("noise", "noisy", "drilling", "loud", "honking", "idling"),
    "Road Damage": ("road collapsed", "collapsed partially", "road damage", "damaged road", "crater", "cracked road"),
    "Heritage Damage": ("heritage", "monument", "historic", "archaeological"),
    "Heat Hazard": ("heat wave", "heatwave", "extreme heat", "heat hazard", "sunstroke"),
    "Drain Blockage": ("drain blocked", "drain 100% blocked", "blocked drain", "drainage blocked", "drain blockage", "drain completely blocked", "main drain blocked", "choked drain"),
}


def _match_phrase(text: str, phrase: str):
    return re.search(r"\b" + r"\s+".join(map(re.escape, phrase.split())) + r"\b", text, re.IGNORECASE)


def _matches(description: str) -> list[tuple[str, str, int]]:
    matches = []
    for category, phrases in CATEGORY_PATTERNS.items():
        hits = [match for phrase in phrases if (match := _match_phrase(description, phrase))]
        if hits:
            first = min(hits, key=lambda match: match.start())
            matches.append((category, first.group(), first.start()))
    return sorted(matches, key=lambda match: match[2])


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = row.get("complaint_id", "UNKNOWN")
    description = (row.get("description") or "").strip()
    if not description:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "No description was provided.",
            "flag": "NEEDS_REVIEW",
        }

    matches = _matches(description)
    severity_match = next((_match_phrase(description, keyword) for keyword in SEVERITY_KEYWORDS if _match_phrase(description, keyword)), None)
    priority = "Urgent" if severity_match else "Standard"
    priority_reason = (
        f'priority is Urgent because the description contains severity keyword "{severity_match.group()}"'
        if severity_match else "priority is Standard because no severity keyword was found"
    )

    if not matches:
        category = "Other"
        flag = "NEEDS_REVIEW"
        category_reason = "category is Other because the description has no supported category indicators"
    elif len(matches) == 1:
        category, phrase, _ = matches[0]
        flag = ""
        category_reason = f'category is {category} because the description contains "{phrase}"'
    else:
        category, phrase, _ = matches[0]
        flag = "NEEDS_REVIEW"
        alternatives = ", ".join(match[0] for match in matches[1:])
        category_reason = f'category is {category} because the description contains "{phrase}", but it also indicates {alternatives}'

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": f"{category_reason}; {priority_reason}.",
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    fieldnames = ["complaint_id", "category", "priority", "reason", "flag"]
    results = []
    with open(input_path, newline="", encoding="utf-8") as source:
        for row_number, row in enumerate(csv.DictReader(source), start=2):
            try:
                results.append(classify_complaint(row))
            except Exception as error:
                print(f"Skipping malformed row {row_number}: {error}")
    with open(output_path, "w", newline="", encoding="utf-8") as destination:
        writer = csv.DictWriter(destination, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
