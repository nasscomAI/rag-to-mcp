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
import os
import re
import sys
from typing import Dict, List, Tuple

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

CATEGORY_RULES: List[Tuple[str, List[str]]] = [
    ("Pothole", ["pothole", "tyre damage", "road surface", "surface cracked"]),
    ("Flooding", ["flood", "flooded", "water", "underpass", "inundated", "drainage"]),
    ("Streetlight", ["streetlight", "street light", "lights out", "flickering", "sparking", "dark at night"]),
    ("Waste", ["garbage", "waste", "trash", "overflowing bins", "bulk waste", "dumped", "smell"]),
    ("Noise", ["noise", "music", "loud", "midnight", "playing music"]),
    ("Road Damage", ["road", "cracked", "crack", "surface", "sinking", "footpath", "tiles broken", "upturned"]),
    ("Heritage Damage", ["heritage", "monument", "historic"]),
    ("Heat Hazard", ["heat", "hot", "temperature", "sun", "warm"]),
    ("Drain Blockage", ["drain", "blocked", "blockage", "manhole", "sewer", "clog"]),
]


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _find_keyword(text: str) -> str:
    normalized = _normalize(text)
    for _, keywords in CATEGORY_RULES:
        for keyword in keywords:
            if keyword in normalized:
                return keyword
    return ""


def _build_reason(description: str, category: str) -> str:
    cleaned = (description or "").strip()
    if not cleaned:
        return "The complaint description is empty, so the category is marked as Other."

    matched_keyword = _find_keyword(cleaned)
    if matched_keyword:
        return f"The description mentions '{matched_keyword}', which supports {category}."

    # Fall back to a direct excerpt from the description.
    excerpt = cleaned[:80]
    return f"The description is too vague to classify confidently, so it uses the provided context: '{excerpt}'."


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    description = row.get("description") or row.get("Description") or ""
    complaint_id = row.get("complaint_id") or row.get("Complaint ID") or ""

    if not description or not description.strip():
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": "Standard",
            "reason": "The complaint description is empty, so the category is marked as Other.",
            "flag": "NEEDS_REVIEW",
        }

    normalized_description = _normalize(description)
    severity_hit = any(keyword in normalized_description for keyword in SEVERITY_KEYWORDS)

    matched_category = "Other"
    matched_keyword = ""
    for category, keywords in CATEGORY_RULES:
        if any(keyword in normalized_description for keyword in keywords):
            matched_category = category
            matched_keyword = next((k for k in keywords if k in normalized_description), "")
            break

    if matched_category == "Other" or not matched_keyword:
        flag = "NEEDS_REVIEW"
    else:
        flag = ""

    priority = "Urgent" if severity_hit else "Standard"
    category = matched_category if matched_category in ALLOWED_CATEGORIES else "Other"
    reason = _build_reason(description, category)

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag,
    }


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input CSV not found: {input_path}")

    output_dir = os.path.dirname(output_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    with open(input_path, "r", newline="", encoding="utf-8") as infile:
        reader = csv.DictReader(infile)
        if not reader.fieldnames:
            raise ValueError("Input CSV is empty or missing headers")

        with open(output_path, "w", newline="", encoding="utf-8") as outfile:
            writer = csv.DictWriter(outfile, fieldnames=["complaint_id", "category", "priority", "reason", "flag"])
            writer.writeheader()

            for row in reader:
                try:
                    result = classify_complaint(row)
                except Exception as exc:
                    print(f"Skipping malformed row: {exc}", file=sys.stderr)
                    continue

                writer.writerow(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
