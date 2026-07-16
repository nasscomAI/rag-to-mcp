# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: Classify a single complaint row into category, priority, reason, and flag using keyword heuristics and severity triggers.
    input: dict with keys: complaint_id, date_raised, city, ward, location, description, reported_by, days_open
    output: dict with keys: complaint_id, category (one of allowed enum), priority (Urgent/Standard/Low), reason (one sentence citing description words), flag (NEEDS_REVIEW or blank)
    error_handling: If description is shorter than 5 words or too vague to classify — output category: Other and flag: NEEDS_REVIEW with reason explaining ambiguity.

  - name: batch_classify
    description: Read an input CSV of complaints, classify each row using classify_complaint, and write results to an output CSV.
    input: path to input CSV file (e.g. data/city-test-files/test_pune.csv)
    output: path to output CSV file with columns: complaint_id, category, priority, reason, flag
    error_handling: Malformed or missing rows are logged with a warning and skipped. Processing continues for remaining rows.
