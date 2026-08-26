"""
UC-0A — Complaint Classifier
classifier.py — Civic Complaint Classification Script with Strict Post-Processing Enforcement
"""

import os
import sys
import csv
import json
import logging
import argparse
from typing import Dict, Any

import google.generativeai as genai

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

# Schema Definitions & Constraints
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

ALLOWED_PRIORITIES = ["Urgent", "Standard", "Low"]

SEVERITY_KEYWORDS = [
    "injury",
    "child",
    "school",
    "hospital",
    "ambulance",
    "fire",
    "hazard",
    "fell",
    "collapse"
]

SYSTEM_PROMPT = """You are a Civic Complaint Classifier for City Operations.
Analyze the complaint details and return a strict JSON object with classification fields.

ALLOWED CATEGORIES (Must be EXACTLY one of these strings):
- Pothole
- Flooding
- Streetlight
- Waste
- Noise
- Road Damage
- Heritage Damage
- Heat Hazard
- Drain Blockage
- Other

ALLOWED PRIORITIES:
- Urgent
- Standard
- Low

SEVERITY KEYWORDS:
injury, child, school, hospital, ambulance, fire, hazard, fell, collapse
If any severity keyword appears in the description, priority MUST be Urgent.

REASON:
Must be one concise sentence citing specific words directly from the complaint description.

FLAG:
Set to "NEEDS_REVIEW" if confidence is low, category is unclear, or input is ambiguous. Otherwise "".

Output JSON format strictly:
{
  "category": "<one of allowed categories>",
  "priority": "<Urgent|Standard|Low>",
  "reason": "<sentence citing description words>",
  "flag": "<NEEDS_REVIEW or >",
  "confidence": "<high|low>"
}
"""

def init_gemini():
    """Initialize Gemini API client using GEMINI_API_KEY environment variable."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        logging.warning("GEMINI_API_KEY environment variable not set. LLM calls will fail until set.")
        return None
    genai.configure(api_key=api_key)
    # Prefer gemini-1.5-flash or gemini-2.0-flash
    for model_name in ["gemini-1.5-flash", "gemini-2.0-flash", "gemini-1.5-pro"]:
        try:
            return genai.GenerativeModel(
                model_name=model_name,
                generation_config={"response_mime_type": "application/json"}
            )
        except Exception:
            continue
    return genai.GenerativeModel("gemini-1.5-flash")

def enforce_rules(description: str, raw_output: Dict[str, Any]) -> Dict[str, str]:
    """
    Post-processing code enforcing all 5 rules programmatically:
    Rule 1: Category must be exactly one value from allowed list.
    Rule 2: Priority must be Urgent if description contains any severity keyword.
    Rule 3: Non-empty reason field citing description words.
    Rule 4: Output category: Other and flag: NEEDS_REVIEW if ambiguous / low confidence / auto-corrected.
    Rule 5: Never invent category names outside allowed list.
    """
    description = str(description or "").strip()
    raw_cat = str(raw_output.get("category", "")).strip()
    raw_pri = str(raw_output.get("priority", "")).strip()
    raw_reas = str(raw_output.get("reason", "")).strip()
    raw_flg = str(raw_output.get("flag", "")).strip()
    confidence = str(raw_output.get("confidence", "high")).strip().lower()

    auto_corrected = False

    # Handle empty/vague description inputs
    if not description or len(description) < 10:
        words_sample = description if description else "no description provided"
        return {
            "category": "Other",
            "priority": "Urgent" if any(kw in description.lower() for kw in SEVERITY_KEYWORDS) else "Standard",
            "reason": f"Input description too short or vague to classify confidently ('{words_sample}').",
            "flag": "NEEDS_REVIEW"
        }

    # Rule 1 & Rule 5: Standardize category against fixed allowed list
    matched_category = None
    for allowed in ALLOWED_CATEGORIES:
        if raw_cat.lower() == allowed.lower():
            matched_category = allowed
            break

    if matched_category:
        category = matched_category
    else:
        # Invalid or hallucinated category -> force to Other
        category = "Other"
        auto_corrected = True
        logging.info(f"Auto-correct (Rule 1/5): Invalid raw category '{raw_cat}' mapped to 'Other'")

    # Rule 2: Force priority to Urgent if severity keyword is present in description
    desc_lower = description.lower()
    has_severity_keyword = any(kw in desc_lower for kw in SEVERITY_KEYWORDS)

    if has_severity_keyword:
        if raw_pri != "Urgent":
            auto_corrected = True
            logging.info("Auto-correct (Rule 2): Severity keyword detected in description. Priority set to Urgent.")
        priority = "Urgent"
    elif raw_pri in ALLOWED_PRIORITIES:
        priority = raw_pri
    else:
        priority = "Standard"
        auto_corrected = True

    # Rule 3: Ensure non-empty reason field citing specific words
    if not raw_reas:
        words = description.split()
        snippet = " ".join(words[:6]) if words else description
        reason = f"Citing description words: '{snippet}'"
        auto_corrected = True
        logging.info("Auto-correct (Rule 3): Empty reason field generated from description text snippet.")
    else:
        reason = raw_reas

    # Rule 4: Set flag NEEDS_REVIEW if category is Other, confidence is low, or auto-correction occurred
    if category == "Other" or confidence == "low" or auto_corrected or raw_flg == "NEEDS_REVIEW":
        flag = "NEEDS_REVIEW"
    else:
        flag = ""

    return {
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag
    }

def classify_complaint(row: Dict[str, str], model: Any = None) -> Dict[str, str]:
    """
    Classify a single complaint row.
    Returns dict with category, priority, reason, flag.
    """
    description = row.get("description", "")
    location = row.get("location", "")
    ward = row.get("ward", "")
    city = row.get("city", "")

    # Default fallback response if API is unavailable or fails
    fallback_response = {
        "category": "Other",
        "priority": "Urgent" if any(kw in str(description).lower() for kw in SEVERITY_KEYWORDS) else "Standard",
        "reason": f"Fallback classification citing description: '{str(description)[:50]}'",
        "flag": "NEEDS_REVIEW",
        "confidence": "low"
    }

    if not model:
        # Enforce post-processing on fallback
        return enforce_rules(description, fallback_response)

    user_prompt = f"""Complaint Details:
- Description: {description}
- Location: {location}
- Ward: {ward}
- City: {city}
"""
    try:
        response = model.generate_content([SYSTEM_PROMPT, user_prompt])
        raw_text = response.text.strip()
        
        # Clean up markdown code blocks if returned
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
            raw_text = raw_text.strip()
            
        raw_json = json.loads(raw_text)
    except Exception as e:
        logging.warning(f"Gemini API or JSON parsing failed for complaint '{row.get('complaint_id', 'N/A')}': {e}")
        raw_json = fallback_response

    return enforce_rules(description, raw_json)

def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV with all original columns + classification."""
    if not os.path.exists(input_path):
        logging.error(f"Input file not found: {input_path}")
        sys.exit(1)

    model = init_gemini()
    results = []

    with open(input_path, mode="r", encoding="utf-8-sig") as infile:
        reader = csv.DictReader(infile)
        fieldnames = list(reader.fieldnames or [])

        # Ensure output fields are appended
        new_fields = ["category", "priority", "reason", "flag"]
        for field in new_fields:
            if field not in fieldnames:
                fieldnames.append(field)

        for row_idx, row in enumerate(reader, start=1):
            try:
                classification = classify_complaint(row, model)
                row.update(classification)
                results.append(row)
                logging.info(
                    f"Row {row_idx} ({row.get('complaint_id', 'N/A')}): "
                    f"Category={row['category']}, Priority={row['priority']}, Flag={row['flag']}"
                )
            except Exception as row_err:
                logging.warning(f"Error processing row {row_idx}: {row_err}. Defaulting row.")
                desc = row.get("description", "")
                fallback = enforce_rules(desc, {
                    "category": "Other",
                    "priority": "Standard",
                    "reason": f"Processing error encountered for row citing: {desc[:40]}",
                    "flag": "NEEDS_REVIEW"
                })
                row.update(fallback)
                results.append(row)

    # Write results CSV
    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(output_path, mode="w", encoding="utf-8", newline="") as outfile:
        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

    logging.info(f"Batch classification complete. Results saved to '{output_path}'.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input", required=True, help="Path to input complaints CSV file")
    parser.add_argument("--output", required=True, help="Path to output results CSV file")
    args = parser.parse_args()

    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
