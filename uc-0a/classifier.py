"""
UC-0A — Complaint Classifier
classifier.py
"""
import argparse
import csv
import os
import json
import re
import time

try:
    from dotenv import load_dotenv, find_dotenv
    load_dotenv(find_dotenv())
except ImportError:
    pass

# Print masked API key to help user debug what key is loaded
_api_key = os.environ.get("GEMINI_API_KEY", "")
if _api_key:
    if len(_api_key) > 8:
        _masked = _api_key[:6] + "..." + _api_key[-4:]
    else:
        _masked = "INVALID (TOO SHORT)"
    print(f"DEBUG: Loaded API Key = {_masked}")
else:
    print("DEBUG: No GEMINI_API_KEY found in environment or .env file.")

# Allowed categories and priority levels
ALLOWED_CATEGORIES = {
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
}

ALLOWED_PRIORITIES = {"Urgent", "Standard", "Low"}

# Severity keywords that must trigger Urgent priority
SEVERITY_KEYWORDS = {
    "injury",
    "child",
    "school",
    "hospital",
    "ambulance",
    "fire",
    "hazard",
    "fell",
    "collapse"
}

# The standard Gemini model name with higher free-tier limit (1500 req/day)
GEMINI_MODEL_NAME = "gemini-3.5-flash"

def clean_description(desc: str) -> str:
    if not desc:
        return ""
    return desc.strip()

def has_severity_keyword(desc: str) -> bool:
    """Check if the description contains any of the severity keywords as case-insensitive substrings."""
    if not desc:
        return False
    desc_lower = desc.lower()
    for word in SEVERITY_KEYWORDS:
        if word in desc_lower:
            return True
    return False

def extract_json(text: str) -> str:
    """
    Some model responses may wrap JSON in markdown fences or include
    stray whitespace/text. Strip fences and grab the outermost {...} block.
    """
    if not text:
        return text
    text = text.strip()
    # Strip ```json ... ``` or ``` ... ``` fences
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    text = text.strip()
    # Grab the first {...} block
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        return match.group(0)
    return text

def call_gemini_api(prompt: str) -> str:
    """Invokes the Gemini API using the GEMINI_API_KEY environment variable with exponential backoff retry."""
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY environment variable is not set. Please set it to run the classifier.")
    
    import google.generativeai as genai
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(GEMINI_MODEL_NAME)
    
    max_retries = 5
    base_delay = 5.0
    for attempt in range(max_retries):
        try:
            response = model.generate_content(
                prompt,
                generation_config={"response_mime_type": "application/json"}
            )
            return response.text
        except Exception as e:
            is_rate_limit = "ResourceExhausted" in type(e).__name__ or "429" in str(e) or "quota" in str(e).lower()
            if is_rate_limit and attempt < max_retries - 1:
                delay = base_delay * (2 ** attempt)
                print(f"Rate limit hit: {e}. Retrying in {delay} seconds...")
                time.sleep(delay)
            else:
                raise e


def classify_complaint(row: dict) -> dict:
    """
    Classify a single complaint row.
    Returns dict with: complaint_id, category, priority, reason, flag
    """
    complaint_id = row.get("complaint_id", "")
    desc = clean_description(row.get("description", ""))
    loc = row.get("location", "").strip()
    
    # Enforce Rule 4: If description is too short/vague or missing
    if len(desc) < 10 or not any(c.isalpha() for c in desc):
        priority = "Urgent" if has_severity_keyword(desc) else "Low"
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": priority,
            "reason": "The description is too short, vague, or missing key details to determine category.",
            "flag": "NEEDS_REVIEW"
        }
    
    # Prompt instructing the model to output a strict JSON format
    prompt = f"""
You are an expert Complaint Classifier Agent for City Operations.
Your task is to classify the citizen complaint below into one of the allowed categories.

Complaint ID: {complaint_id}
Location: {loc}
Description: {desc}

ALLOWED CATEGORIES:
{', '.join(sorted(ALLOWED_CATEGORIES))}

RULES:
1. Category must be exactly one value from the allowed list. Never invent category names outside this list.
2. Priority must be: Urgent, Standard, or Low.
3. Reason must be exactly one sentence citing specific words from the description as justification.
4. If category cannot be determined confidently, output category: "Other" and flag: "NEEDS_REVIEW".

Output the result strictly in this JSON format:
{{
  "category": "One of the allowed categories",
  "priority": "Urgent, Standard, or Low",
  "reason": "One sentence citing specific words from the description",
  "flag": "NEEDS_REVIEW" or ""
}}
"""
    
    try:
        response_text = call_gemini_api(prompt)
        extracted = extract_json(response_text)
        data = json.loads(extracted)
    except Exception as e:
        print(f"Error calling LLM or parsing response for row {complaint_id}: {e}")
        priority = "Urgent" if has_severity_keyword(desc) else "Standard"
        return {
            "complaint_id": complaint_id,
            "category": "Other",
            "priority": priority,
            "reason": f"Failed to classify using LLM: {str(e)}",
            "flag": "NEEDS_REVIEW"
        }
        
    category = data.get("category", "Other")
    priority = data.get("priority", "Standard")
    reason = data.get("reason", "")
    flag = data.get("flag", "")
    
    # ─── LOCAL ENFORCEMENT POST-PROCESSING ───
    
    # Rule 1 & 5: Category must be from the allowed list
    if category not in ALLOWED_CATEGORIES:
        category = "Other"
        flag = "NEEDS_REVIEW"
        
    # Priority must be one of the allowed values
    if priority not in ALLOWED_PRIORITIES:
        priority = "Standard"

    # Rule 2: Priority must be Urgent if description contains any severity keyword
    if has_severity_keyword(desc):
        priority = "Urgent"
        
    # Rule 3: Ensure reason is present and is a single sentence
    if not reason:
        reason = f"Classified based on description details: '{desc[:50]}...'"
        
    # Rule 4: Handle refusal/flag normalization
    if category == "Other":
        flag = "NEEDS_REVIEW"
    elif flag and flag != "NEEDS_REVIEW":
        flag = ""

    return {
        "complaint_id": complaint_id,
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag
    }

def batch_classify(input_path: str, output_path: str):
    """Read input CSV, classify each row, write results CSV."""
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"Input file not found: {input_path}")
        
    results = []
    
    with open(input_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        
        required_headers = {"complaint_id", "description", "location"}
        if not required_headers.issubset(set(reader.fieldnames or [])):
            raise ValueError(f"Input CSV is missing required headers: {required_headers - set(reader.fieldnames or [])}")
            
        for row_num, row in enumerate(reader, start=1):
            complaint_id = row.get("complaint_id", f"Row-{row_num}")
            try:
                if not row.get("description") and not row.get("location"):
                    print(f"Skipping empty or malformed row {row_num} (ID: {complaint_id})")
                    continue
                
                # Sleep to prevent hitting rate limits (15 RPM -> 4.5 seconds per request)
                if row_num > 1:
                    print("Sleeping 4.5 seconds to respect API rate limits...")
                    time.sleep(4.5)
                    
                print(f"Classifying complaint {complaint_id}...")
                result = classify_complaint(row)
                results.append(result)
            except Exception as e:
                print(f"Error processing row {row_num} (ID: {complaint_id}): {e}. Skipping row.")
                continue
                
    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir)
        
    fieldnames = ["complaint_id", "category", "priority", "reason", "flag"]
    with open(output_path, mode="w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="UC-0A Complaint Classifier")
    parser.add_argument("--input",  required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
    print(f"Done. Results written to {args.output}")
