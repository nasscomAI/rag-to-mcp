# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into category, priority, reason,
      and flag using fixed keyword rules against the CMC taxonomy and the
      severity-keyword list. A tie between two or more categories on
      keyword-match count is treated as ambiguous, not resolved by guessing.
    input: "dict for one CSV row; must contain 'complaint_id' and 'description'"
    output: "dict: {complaint_id, category, priority, reason, flag}"
    error_handling: >
      Description shorter than 8 characters -> category Other, flag
      NEEDS_REVIEW, reason states it was too short to classify confidently.
      Zero category keyword matches -> Other + NEEDS_REVIEW. Two or more
      categories tied on keyword-match count -> Other + NEEDS_REVIEW
      (ambiguous), never a confident single pick between the tied options.

  - name: batch_classify
    description: >
      Reads a city complaint CSV, classifies every row via
      classify_complaint, and writes a results CSV with complaint_id,
      category, priority, reason, flag columns.
    input: "input_path: str (source CSV path), output_path: str (destination CSV path)"
    output: "Writes output_path CSV; prints a summary line with row and skip counts."
    error_handling: >
      A row that raises an exception during classification (e.g. missing
      required columns) is logged as a warning with its row number and
      skipped; processing continues for all remaining rows so one malformed
      row never aborts the batch.
