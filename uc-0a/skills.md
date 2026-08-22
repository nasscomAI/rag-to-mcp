# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classify a single citizen complaint into exactly one category from the
      allowed enum, with a priority, a justifying reason, and a flag.
    input: >
      One complaint row as a dict with fields including description,
      location, ward (and any additional input columns preserved verbatim).
    output: >
      The same dict PLUS four classification fields:
      category (enum value), priority (Urgent or Standard),
      reason (one sentence quoting words from the description),
      flag (NEEDS_REVIEW or empty string).
    error_handling: >
      If no category trigger matches, or the description is too vague/short to
      classify confidently, output category: Other and flag: NEEDS_REVIEW.
      Never invent a category. Never leave reason empty.

  - name: batch_classify
    description: >
      Read a complaint test CSV, classify every row, and write a results CSV
      that preserves all original columns and appends the classification.
    input: >
      input_path: path to the source CSV with a header row.
      output_path: path where the results CSV will be written.
    output: >
      A CSV file with header consisting of the original columns, then
      category, priority, reason, flag — one row per input row
      (excluding skipped malformed rows). Prints a run summary.
    error_handling: >
      Malformed rows (wrong column count or empty description) are logged to
      stdout and skipped; processing continues without aborting. Missing input
      file raises an error with a clear message.