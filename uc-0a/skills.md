# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into category, priority, reason,
      and flag using the fixed enforcement rules in agents.md — severity
      keyword scan first, then category matching against the fixed enum.
    input: "One complaint row as a dict with at least description, city, ward, location, complaint_id fields (from the input CSV)."
    output: "Dict with complaint_id, category, priority, reason, flag — category from the fixed enum, priority in {Urgent, Standard, Low}, reason citing description text, flag NEEDS_REVIEW or blank."
    error_handling: >
      If description is missing, empty, or too short/vague to match any
      specific category keyword, output category: Other, priority determined
      by the severity keyword scan (Urgent if present, else Standard), a
      reason noting the description was insufficient, and flag: NEEDS_REVIEW.
      The row is never dropped — always classified defensively.

  - name: batch_classify
    description: >
      Reads every row of the input CSV, classifies each with
      classify_complaint, and writes a results CSV with the same
      complaint_id order plus the four classification fields.
    input: "Path to input CSV file (data/city-test-files/test_[city].csv)."
    output: "Path to output CSV file (results_[city].csv) with columns: complaint_id, category, priority, reason, flag."
    error_handling: >
      If a row is malformed (missing complaint_id or unreadable encoding),
      log a warning to stderr with the row number and skip that row —
      processing continues for all remaining rows. The CSV file itself
      failing to open is a fatal error reported to the user.
