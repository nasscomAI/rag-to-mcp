# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into category, priority, reason,
      and flag using the fixed taxonomy and severity-keyword rules from
      agents.md. Runs the severity-keyword scan before taxonomy matching
      so an urgent signal is never masked by an uncertain category.
    input: >
      dict with keys: complaint_id (str), description (str), and optional
      location/ward/reported_by/days_open fields. Only description drives
      classification; other fields pass through unused.
    output: >
      dict with keys: complaint_id, category (one of the 10 allowed
      values), priority (Urgent | Standard | Low), reason (one sentence
      citing words from description), flag (NEEDS_REVIEW or "").
    error_handling: >
      Vague, empty, or under-5-word descriptions that don't match any
      taxonomy keyword → category: Other, flag: NEEDS_REVIEW, reason
      states the description was too vague to classify confidently.
      Severity keywords are still checked even on vague descriptions, so
      an urgent-but-vague complaint is still flagged Urgent + NEEDS_REVIEW.

  - name: batch_classify
    description: >
      Reads a city complaint CSV, runs classify_complaint on every row,
      and writes a results CSV with the original columns plus category,
      priority, reason, and flag appended.
    input: >
      input_path (str) — path to test_[city].csv with a description column.
    output: >
      output_path (str) — path to results_[city].csv containing every
      input row plus the four classification columns.
    error_handling: >
      A row missing the description column (or with a completely empty
      description) is logged to stderr with its complaint_id and still
      written to the output as category: Other, priority: Standard,
      flag: NEEDS_REVIEW, reason: "No description provided." Processing
      continues for remaining rows — one malformed row never aborts the
      batch.
