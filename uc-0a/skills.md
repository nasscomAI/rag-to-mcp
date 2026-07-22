# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into the fixed taxonomy, assigning
      priority via severity-keyword detection and producing a reason grounded
      in the description text. Never fabricates a category outside the
      allowed enum and never assigns Urgent/Standard/Low without checking the
      severity keyword list first.
    input: >
      One complaint row as a dict, e.g. {complaint_id, date_raised, city,
      ward, location, description, reported_by, days_open}. Only
      "description" (and optionally "location") are used for classification;
      other fields pass through unchanged to the output.
    output: >
      A dict with complaint_id, category (one of the 10 allowed values),
      priority (Urgent | Standard | Low), reason (one sentence citing
      description text), and flag (NEEDS_REVIEW or "").
    error_handling: >
      If description is missing, empty, or too short/vague to confidently
      match a category, return category: Other, flag: NEEDS_REVIEW, and a
      reason stating the description was insufficient for classification —
      never guess a specific category on ambiguous input. Any severity
      keyword found still forces priority: Urgent even when category is Other.

  - name: batch_classify
    description: >
      Reads every row of an input complaint CSV, classifies each row via
      classify_complaint, and writes a results CSV with the classification
      columns appended. Used to produce the per-city results file required
      for submission.
    input: >
      Path to the input CSV file (e.g. data/city-test-files/test_pune.csv).
    output: >
      Path to the output CSV file (e.g. results_pune.csv), containing all
      original columns plus category, priority, reason, and flag.
    error_handling: >
      If a row is malformed (missing required columns or unreadable encoding),
      log the row number and error to stderr, write that row to the output
      with category: Other, priority: Standard, flag: NEEDS_REVIEW, and a
      reason noting the parse failure — then continue processing remaining
      rows rather than aborting the whole batch. If the input file itself
      cannot be opened, raise a clear error and exit before writing any output.
