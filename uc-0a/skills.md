skills:
  - name: classify_complaint
    description: >
      Classify a single citizen complaint row into category, priority, reason,
      and flag using exact schema enforcement.
    input: >
      dict with keys: complaint_id (str), description (str).
    output: >
      dict with keys: complaint_id, category, priority, reason, flag.
      category from exact allowed list, priority from severity check,
      reason one sentence citing description words, flag NEEDS_REVIEW or blank.
    error_handling: >
      If description is empty, set category to Other, priority to Low,
      reason to "No description provided", flag to NEEDS_REVIEW. Never crash.

  - name: batch_classify
    description: >
      Read an input CSV of complaints, apply classify_complaint to every row,
      write results to an output CSV.
    input: >
      Path to a CSV file with columns: complaint_id, description.
    output: >
      Path to write a CSV file with columns:
      complaint_id, category, priority, reason, flag.
    error_handling: >
      Skip malformed rows with a warning and continue. Always produce output
      even if some rows fail. Never halt on a single bad row.
