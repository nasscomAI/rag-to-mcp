# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into category, priority, reason,
      and flag using the fixed taxonomy and severity keyword list defined
      in agents.md. Deterministic: the same description always produces
      the same classification (no taxonomy drift).
    input: "dict with at least a 'description' field (plus complaint_id, location, ward, reported_by, days_open if present)"
    output: "dict with complaint_id, category, priority, reason, flag"
    error_handling: >
      Vague or very short descriptions (no category or severity keyword
      match) → category: Other, priority: Standard (unless a severity
      keyword still matches), flag: NEEDS_REVIEW. Missing 'description'
      field → category: Other, flag: NEEDS_REVIEW, reason notes the
      missing field.

  - name: batch_classify
    description: >
      Reads every row of the input CSV, classifies each with
      classify_complaint, and writes a results CSV with the original
      columns plus category, priority, reason, flag.
    input: "path to input CSV (data/city-test-files/test_[city].csv)"
    output: "path to output CSV (results_[city].csv)"
    error_handling: >
      Malformed rows (e.g. unreadable encoding, missing required columns)
      are logged to stderr with their row number and skipped — processing
      continues for the remaining rows rather than crashing the batch.
