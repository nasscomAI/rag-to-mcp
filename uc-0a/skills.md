# skills.md — UC-0A Complaint Classifier
# INSTRUCTIONS: Same as agents.md — paste README into AI, ask for skills.md YAML

skills:
  - name: classify_complaint
    description: "Classifies a single complaint dict into category, priority, reason, and flag using fixed keyword rules against the allowed schema — never free-form guessing."
    input: "dict with at least a 'description' key (complaint_id, location, ward, etc. are passed through to the output where relevant)"
    output: "dict: {complaint_id, category, priority, reason, flag}"
    error_handling: "Empty, missing, or very short (<3 word) descriptions are classified as category: Other, priority: Standard, flag: NEEDS_REVIEW, with a reason stating the description was insufficient to classify."

  - name: batch_classify
    description: "Reads a city's test CSV, classifies every row with classify_complaint, and writes a results CSV in the same row order."
    input: "path to input CSV with columns: complaint_id, date_raised, city, ward, location, description, reported_by, days_open"
    output: "path to output CSV with columns: complaint_id, category, priority, reason, flag"
    error_handling: "Rows missing complaint_id or description are logged to stderr with the row number and skipped; processing continues for all remaining rows so one bad row cannot halt the batch."
