# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: "Classify a single complaint row into category, priority, reason, and flag using the fixed schema."
    input: "A complaint row dictionary that includes a description and any available location fields."
    output: "A dictionary with category, priority, reason, and flag, plus the original complaint identifier when available."
    error_handling: "If the description is vague, too short, or ambiguous, return category Other and flag NEEDS_REVIEW."

  - name: batch_classify
    description: "Read a CSV of complaint rows, classify each row, and write the results to a new CSV file."
    input: "A path to an input CSV file containing complaint rows."
    output: "A path to an output CSV file containing the classified results."
    error_handling: "Log malformed rows, skip them, and continue processing the rest of the file."
