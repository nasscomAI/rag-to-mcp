# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: "Classifies a single complaint row into category, priority, reason, and review flag using the enforcement rules in agents.md."
    input: "dict with description, location, ward fields (description drives the decision; the rest is passthrough/context)."
    output: "dict with category (one of the 10 allowed values), priority (Urgent/Standard/Low), reason (one sentence quoting the description), flag (NEEDS_REVIEW or blank)."
    error_handling: "vague, empty, or unreadable descriptions return category: Other, priority: Low, flag: NEEDS_REVIEW, with a reason stating why — never raises, never guesses a category."

  - name: batch_classify
    description: "Reads the input CSV, applies classify_complaint to every row, and writes the results CSV — continuing past any bad row instead of aborting."
    input: "input_path (str, path to test_[city].csv), output_path (str, path to write results_[city].csv)."
    output: "writes output_path as a CSV with columns complaint_id, category, priority, reason, flag — one row per input row, same order."
    error_handling: "a row missing required columns or that fails to parse is still written with category: Other, priority: Low, flag: NEEDS_REVIEW, reason noting the parse failure — malformed rows are logged and the batch continues."
