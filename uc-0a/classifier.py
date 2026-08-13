"""
UC-0A — Complaint Classifier
classifier.py

Implementation complying with R.I.C.E framework, agents.md enforcement rules, and skills.md contracts.
Classifies citizen complaints into allowed categories, assigns priorities based on severity keywords,
provides 1-sentence justifications citing description words, and flags ambiguous complaints.
"""
import argparse
import csv
import re
import sys

# Allowed Category Schema (Rule 1 & Rule 5: Strict enum enforcement)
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
    "Other"
]

# Severity keywords — must trigger Urgent priority (Rule 2)
SEVERITY_KEYWORDS = [
    "injury", "child", "school", "hospital", "ambulance",
    "fire", "hazard", "fell", "collapse"
]


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    
    Inputs:
        row (dict): Dictionary representing a CSV row with complaint details.
        
    Returns:
        dict: Updated row dictionary containing category, priority, reason, flag.
    """
    description = (row.get("description") or "").strip()
    if not description:
        output = dict(row)
        output.update({
            "category": "Other",
            "priority": "Low",
            "reason": "Complaint description is missing or empty.",
            "flag": "NEEDS_REVIEW"
        })
        return output

    desc_lower = description.lower()

    # Rule 2: Priority enforcement based on severity keywords
    matched_severity = []
    for kw in SEVERITY_KEYWORDS:
        if re.search(r'\b' + re.escape(kw), desc_lower):
            matched_severity.append(kw)

    if matched_severity:
        priority = "Urgent"
    else:
        priority = "Standard"

    # Rule 1 & 5: Category matching against allowed enum
    category = None
    reason_detail = ""
    flag = ""

    if re.search(r'\bheritage\b|\bmonument\b|\bhistorical\b', desc_lower):
        category = "Heritage Damage"
        reason_detail = "cites heritage or historical site concerns"
    elif re.search(r'\bpothole\b|\bcrater\b|\bpit\b', desc_lower):
        category = "Pothole"
        reason_detail = "cites pothole or road crater"
    elif re.search(r'\b flood|\bflooded|\bflooding|\bwaterlog|\bwaterlogged|\bunderpass flood|\bstanding water|\bsubmerged\b', desc_lower):
        category = "Flooding"
        reason_detail = "cites flooding or accumulated water"
    elif re.search(r'\bdrain\b|\bsewage\b|\bgutter\b|\bclogged drain\b|\bmanhole\b', desc_lower):
        category = "Drain Blockage"
        reason_detail = "cites drain blockage or sewage issue"
    elif re.search(r'\bstreetlight\b|\bstreet light\b|\blamp\b|\blights out\b|\bdark at night\b|\bdark street\b|\bflickering\b', desc_lower):
        category = "Streetlight"
        reason_detail = "cites streetlight illumination issue"
    elif re.search(r'\bgarbage\b|\bwaste\b|\btrash\b|\bdump|\brubbish\b|\bbins\b|\bsmell\b|\bdead animal\b|\blitter\b', desc_lower):
        category = "Waste"
        reason_detail = "cites garbage, waste dumping, or sanitation issue"
    elif re.search(r'\bnoise\b|\bmusic\b|\bloudspeaker\b|\bsound\b|\bdrilling\b|\bidling\b', desc_lower):
        category = "Noise"
        reason_detail = "cites noise disturbance or loud activity"
    elif re.search(r'\bheat\b|\bheatwave\b|\bsunstroke\b', desc_lower):
        category = "Heat Hazard"
        reason_detail = "cites heat hazard or high temperature concern"
    elif re.search(r'\broad\b|\basphalt\b|\bcracked\b|\bsinking\b|\bfootpath\b|\bpathway\b', desc_lower):
        category = "Road Damage"
        reason_detail = "cites road surface, asphalt, or footpath damage"

    # Rule 4: Ambiguity handling
    if not category or len(description) < 10:
        category = "Other"
        flag = "NEEDS_REVIEW"
        reason = f"Description '{description[:30]}...' is ambiguous or vague, flagged for human review."
    else:
        # Rule 3: Reason field citing specific words from description
        matched_words = [w for w in re.findall(r'\w+', description) if len(w) > 3][:4]
        cited_phrase = " ".join(matched_words)
        if matched_severity:
            reason = f"Description mentions '{cited_phrase}' containing severity trigger '{matched_severity[0]}' and {reason_detail}."
        else:
            reason = f"Description mentions '{cited_phrase}' which {reason_detail}."

    # Final safety check against allowed enum (Rule 1 & 5)
    if category not in ALLOWED_CATEGORIES:
        category = "Other"
        flag = "NEEDS_REVIEW"

    output_row = dict(row)
    output_row.update({
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag
    })
    return output_row


def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV with error handling."""
    processed = 0
    skipped = 0

    try:
        with open(input_path, mode="r", encoding="utf-8") as infile:
            reader = csv.DictReader(infile)
            fieldnames = list(reader.fieldnames or [])
            
            for col in ["category", "priority", "reason", "flag"]:
                if col not in fieldnames:
                    fieldnames.append(col)

            rows_to_write = []
            for idx, row in enumerate(reader, start=1):
                try:
                    classified_row = classify_complaint(row)
                    rows_to_write.append(classified_row)
                    processed += 1
                except Exception as err:
                    sys.stderr.write(f"Error processing row {idx}: {err}\n")
                    skipped += 1

        with open(output_path, mode="w", encoding="utf-8", newline="") as outfile:
            writer = csv.DictWriter(outfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows_to_write)

        print(f"Batch classification complete. Total processed: {processed}, Skipped: {skipped}, Output written to: {output_path}")

    except Exception as e:
        sys.stderr.write(f"Failed to process CSV file '{input_path}': {e}\n")
        sys.exit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True, help="Input CSV path")
    parser.add_argument("--output", required=True, help="Output CSV path")
    args = parser.parse_args()
    batch_classify(args.input, args.output)
