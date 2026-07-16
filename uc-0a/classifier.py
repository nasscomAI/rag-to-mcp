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


ALLOWED_CATEGORIES = {
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise",
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other",
}

SEVERITY_KEYWORDS = {
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse",
}


def _has_severity_keyword(text: str) -> bool:
    lower = text.lower()
    return any(kw in lower for kw in SEVERITY_KEYWORDS)


def _extract_evidence(text: str) -> str:
    lower = text.lower()
    matches = []
    for kw in SEVERITY_KEYWORDS:
        if kw in lower:
            matches.append(kw)
    return ", ".join(matches) if matches else ""


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    description = row.get("description", "").strip()
    complaint_id = row.get("complaint_id", "")
    location = row.get("location", "").strip()
    lower_desc = description.lower()
    combined = f"{description} {location}".lower()

    # --- Category mapping via keyword heuristics ---
    category = "Other"
    flag = ""

    if any(kw in lower_desc for kw in ["pothole", "potholes"]):
        category = "Pothole"
    elif any(kw in lower_desc for kw in ["flood", "flooded", "flooding", "knee-deep", "waterlogged"]):
        category = "Flooding"
    elif any(kw in lower_desc for kw in ["streetlight", "street light", "lights out", "flickering", "sparking", "dark at night"]):
        category = "Streetlight"
    elif any(kw in lower_desc for kw in ["garbage", "waste", "overflowing", "dead animal", "dumped"]):
        category = "Waste"
    elif any(kw in lower_desc for kw in ["noise", "music", "loud", "midnight"]):
        category = "Noise"
    elif any(kw in lower_desc for kw in ["road surface", "road cracked", "sinking", "footpath"]):
        category = "Road Damage"
    elif any(kw in lower_desc for kw in ["heritage", "old city"]):
        category = "Heritage Damage"
    elif any(kw in lower_desc for kw in ["heat", "hot", "temperature"]):
        category = "Heat Hazard"
    elif any(kw in lower_desc for kw in ["drain", "manhole", "sewerage"]):
        category = "Drain Blockage"

    # --- Priority: Urgent if any severity keyword present ---
    if _has_severity_keyword(combined):
        priority = "Urgent"
    else:
        priority = "Standard"

    # --- Ambiguity: short/vague descriptions get NEEDS_REVIEW ---
    if len(description.split()) < 5:
        category = "Other"
        flag = "NEEDS_REVIEW"
        reason = f"Description too short or vague to classify confidently: \"{description}\""
        return {
            "complaint_id": complaint_id,
            "category": category,
            "priority": priority,
            "reason": reason,
            "flag": flag,
        }

    # --- Build reason citing specific words from description ---
    evidence = _extract_evidence(combined)
    category_evidence = {
        "Pothole": "pothole",
        "Flooding": "flood/flooded/flooding",
        "Streetlight": "streetlight/light/dark",
        "Waste": "garbage/waste/dead animal/dumped",
        "Noise": "noise/music/midnight",
        "Road Damage": "road surface/cracked/sinking/footpath",
        "Heritage Damage": "heritage/old city",
        "Heat Hazard": "heat/hot/temperature",
        "Drain Blockage": "drain/manhole/sewerage",
    }

    cat_kw = category_evidence.get(category, category)
    if evidence:
        reason = f"Description mentions \"{cat_kw}\" and severity terms ({evidence})."
    else:
        reason = f"Description mentions \"{cat_kw}\" in the complaint text."

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    output_fields = ["complaint_id", "category", "priority", "reason", "flag"]

    with open(input_path, newline="", encoding="utf-8") as infile:
        reader = csv.DictReader(infile)
        results = []
        for row in reader:
            try:
                result = classify_complaint(row)
                results.append(result)
            except Exception as e:
                print(f"[WARN] Skipping malformed row {row.get('complaint_id', '?')}: {e}")

    with open(output_path, "w", newline="", encoding="utf-8") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=output_fields)
        writer.writeheader()
        writer.writerows(results)

    print(f"Classified {len(results)} complaints.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
