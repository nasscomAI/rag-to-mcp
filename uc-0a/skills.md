# skills.md — UC-0A Complaint Classifier
# INSTRUCTIONS: Same as agents.md — paste README into AI, ask for skills.md YAML

skills:
  - name: classify_complaint
    description: "Classify a single complaint row using the UC-0A taxonomy and severity rules."
    input: "One complaint row as a dict containing description and related fields."
    output: "A dict with category, priority, reason, and flag fields."
    error_handling: "For vague or unmatched descriptions, return category Other and flag NEEDS_REVIEW."

  - name: batch_classify
    description: "Read a CSV file of complaints, classify each row, and write the results to a new CSV."
    input: "Path to the source CSV file containing complaint rows."
    output: "Path to the generated results CSV file with classification columns."
    error_handling: "Malformed rows are logged and skipped; processing continues for valid rows."
