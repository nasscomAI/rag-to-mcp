skills:
  - name: classify_complaint
    description: "Classifies a single citizen complaint description and location into a category, priority level, reason, and flag."
    input: "A dictionary representing one complaint row, containing 'description' and 'location' fields."
    output: "A dictionary with keys 'category', 'priority', 'reason', and 'flag'."
    error_handling: "If the input description is short, vague, or contains insufficient information, output category as 'Other' and flag as 'NEEDS_REVIEW'. If any severity keywords are present, set priority to 'Urgent'."

  - name: batch_classify
    description: "Processes a CSV file of complaints and saves the classifications to a new CSV file."
    input: "String paths for the input CSV file and output CSV file."
    output: "A results CSV file containing the fields: complaint_id, category, priority, reason, flag."
    error_handling: "Malformed or corrupted rows in the CSV file are logged as errors and skipped, allowing batch processing to continue."
