"""
UC-0A — Complaint Classifier
Rule-based classifier using keyword matching.
Enforces R.I.C.E rules from agents.md:
- Category from exact allowed list
- Priority Urgent on severity keywords
- Reason cites specific description words
- Other + NEEDS_REVIEW on ambiguity
"""

import argparse
import csv
import re
import sys

ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
]

SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
]

CATEGORY_PATTERNS = [
    ("Pothole",         re.compile(r"pothole|crater|dip\s+in\s+road", re.IGNORECASE)),
    ("Flooding",        re.compile(r"flood|water\s*log|submerged|knee.deep", re.IGNORECASE)),
    ("Streetlight",     re.compile(r"streetlight|street\s*light|light\s*out|flicker|spark", re.IGNORECASE)),
    ("Waste",           re.compile(r"garbage|waste|trash|overflowing\s*bins?|dump|dead\s*animal", re.IGNORECASE)),
    ("Noise",           re.compile(r"noise|loud\s*music|playing\s*music|construction\s*noise", re.IGNORECASE)),
    ("Road Damage",     re.compile(r"road\s*damage|cracked|sink(ing|hole)|manhole|footpath\s*tile|upturned", re.IGNORECASE)),
    ("Heritage Damage", re.compile(r"heritage\s*(street|building|area|damage)", re.IGNORECASE)),
    ("Heat Hazard",     re.compile(r"heat\s*(wave|hazard)|sunstroke|extreme\s*temp", re.IGNORECASE)),
    ("Drain Blockage",  re.compile(r"drain\s*block|blocked\s*drain|drainage", re.IGNORECASE)),
]


def classify_complaint(row: dict) -> dict:
    desc = (row.get("description") or "").strip()
    complaint_id = row.get("complaint_id", "").strip()

    if len(desc.split()) < 5:
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": f"Description too short to classify: '{desc[:80]}'",
            "flag": "NEEDS_REVIEW",
        }

    desc_lower = desc.lower()

    category = "Other"
    reason_parts = []
    for cat, pattern in CATEGORY_PATTERNS:
        match = pattern.search(desc_lower)
        if match:
            category = cat
            reason_parts.append(f"matched keyword '{match.group()}'")
            break

    if category == "Other":
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": f"No category confidently identified from description: '{desc[:100]}'",
            "flag": "NEEDS_REVIEW",
        }

    priority = "Urgent" if any(kw in desc_lower for kw in SEVERITY_KEYWORDS) else "Standard"

    cited_words = []
    for kw in SEVERITY_KEYWORDS:
        if kw in desc_lower:
            cited_words.append(f"'{kw}'")
    if not cited_words:
        for cat, pattern in CATEGORY_PATTERNS:
            if cat == category:
                match = pattern.search(desc_lower)
                if match:
                    cited_words.append(f"'{match.group()}'")
                break

    reason = f"Classified as {category} based on {', '.join(cited_words[:3])} in description"
    if priority == "Urgent":
        reason += "; severity keyword triggered Urgent priority"

    flag = ""
    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    rows_processed = 0
    rows_skipped = 0
    results = []

    with open(input_path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=1):
            try:
                if not row.get("description", "").strip():
                    rows_skipped += 1
                    print(f"[skip] Row {i}: empty description", file=sys.stderr)
                    continue
                result = classify_complaint(row)
                results.append(result)
                rows_processed += 1
            except Exception as e:
                rows_skipped += 1
                print(f"[skip] Row {i}: {e}", file=sys.stderr)

    if not results:
        print("No results to write.", file=sys.stderr)
        return

    fieldnames = ["complaint_id", "category", "priority", "reason", "flag"]
    with open(output_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    total = rows_processed + rows_skipped
    print(f"Processed {rows_processed}/{total} rows. {rows_skipped} skipped.")
    print(f"Results written to {output_path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
