# skills.md — UC-0A Complaint Classifier
# INSTRUCTIONS: Same as agents.md — paste README into AI, ask for skills.md YAML

skills:
  - name: classify_complaint
    description: >
      Classify a single citizen complaint into a category, priority, reason,
      and flag. Category must be one of the 10 allowed values. Priority is
      Urgent if severity keywords are present. Reason cites specific words
      from the description. Flag is NEEDS_REVIEW if ambiguous.
    input: >
      A dict with complaint_id, description, and location fields from a CSV row.
    output: >
      A dict with keys: complaint_id, category, priority, reason, flag.
    error_handling: >
      Vague or very short descriptions (< 10 words) default to category Other
      with flag NEEDS_REVIEW. Always returns a valid dict.

  - name: batch_classify
    description: >
      Read a CSV of complaints, classify each row using classify_complaint,
      write results to an output CSV with columns: complaint_id, category,
      priority, reason, flag.
    input: >
      Path to input CSV file. Path to output CSV file.
    output: >
      Writes output CSV to the specified path. Prints summary to stdout.
    error_handling: >
      Malformed rows (missing fields, parse errors) are logged to stderr and
      skipped. Processing continues for remaining rows.
