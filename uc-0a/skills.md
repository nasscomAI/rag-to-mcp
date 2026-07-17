# skills.md — UC-0A Complaint Classifier
# INSTRUCTIONS: Same as agents.md — paste README into AI, ask for skills.md YAML

skills:
  - name: classify_complaint
    description: Classify one citizen complaint into a fixed category, priority, evidence-based reason, and ambiguity flag.
    input: A complaint row dict containing complaint_id and description; location fields may be present but do not determine the result.
    output: A dict containing complaint_id, category, priority, reason, and flag.
    error_handling: Missing, vague, or unsupported descriptions return category Other and flag NEEDS_REVIEW with an explanatory reason.

  - name: batch_classify
    description: Read a complaint CSV, classify every valid row, and write the required results CSV.
    input: Input CSV path and output CSV path.
    output: A CSV with complaint_id, category, priority, reason, and flag columns.
    error_handling: Logs and skips malformed rows so remaining valid rows are written to the output file.
