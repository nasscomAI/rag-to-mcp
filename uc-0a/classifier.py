import os
import csv
import argparse

ALLOWED_CATEGORIES = [
    "Pothole", "Flooding", "Streetlight", "Waste", "Noise", 
    "Road Damage", "Heritage Damage", "Heat Hazard", "Drain Blockage", "Other"
]

SEVERITY_KEYWORDS = ["injury", "child", "school", "hospital", "ambulance", "fire", "hazard", "fell", "collapse"]

def classify_complaint(row_dict):
    description = row_dict.get('description', row_dict.get('complaint', row_dict.get('text', '')))
    desc_lower = description.lower()
    
    category = "Other"
    if "pothole" in desc_lower or "crater" in desc_lower:
        category = "Pothole"
    elif "flood" in desc_lower or "waterlogging" in desc_lower or "submerged" in desc_lower:
        category = "Flooding"
    elif "light" in desc_lower or "dark" in desc_lower or "lamp" in desc_lower:
        category = "Streetlight"
    elif "waste" in desc_lower or "garbage" in desc_lower or "trash" in desc_lower or "dump" in desc_lower:
        category = "Waste"
    elif "noise" in desc_lower or "loud" in desc_lower or "sound" in desc_lower or "speaker" in desc_lower:
        category = "Noise"
    elif "road" in desc_lower or "tarmac" in desc_lower or "asphalt" in desc_lower:
        category = "Road Damage"
    elif "heritage" in desc_lower or "monument" in desc_lower or "ancient" in desc_lower:
        category = "Heritage Damage"
    elif "heat" in desc_lower or "temperature" in desc_lower or "sunstroke" in desc_lower:
        category = "Heat Hazard"
    elif "drain" in desc_lower or "sewage" in desc_lower or "gutter" in desc_lower:
        category = "Drain Blockage"

    priority = "Standard"
    matched_keyword = None
    for kw in SEVERITY_KEYWORDS:
        if kw in desc_lower:
            priority = "Urgent"
            matched_keyword = kw
            break
            
    if priority == "Urgent":
        reason = f"Flagged Urgent due to safety keyword '{matched_keyword}' in description."
    else:
        reason = f"Classified as {category} based on systemic contextual markers in complaint."

    flag = ""
    if category == "Other" or len(description.strip()) < 15:
        flag = "NEEDS_REVIEW"

    return {
        "category": category,
        "priority": priority,
        "reason": reason,
        "flag": flag
    }

def batch_classify(input_path, output_path):
    if not os.path.exists(input_path):
        print(f"Error: Input file {input_path} not found.")
        return

    with open(input_path, mode='r', encoding='utf-8') as infile:
        reader = csv.DictReader(infile)
        fieldnames = list(reader.fieldnames)
        
        for col in ['category', 'priority', 'reason', 'flag']:
            if col not in fieldnames:
                fieldnames.append(col)

        rows = []
        for line_no, row in enumerate(reader, start=1):
            try:
                res = classify_complaint(row)
                row['category'] = res['category']
                row['priority'] = res['priority']
                row['reason'] = res['reason']
                row['flag'] = res['flag']
                rows.append(row)
            except Exception as e:
                print(f"Skipping malformed row at line {line_no}: {str(e)}")
                continue

    output_dir = os.path.dirname(output_path)
    if output_dir and not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)

    with open(output_path, mode='w', newline='', encoding='utf-8') as outfile:
        writer = csv.DictWriter(outfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Success! Output generated at: {output_path}")

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--input', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    batch_classify(args.input, args.output)
