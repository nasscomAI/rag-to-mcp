skills:
  - name: classify_complaint
    description: >
      Classifies a single complaint row into category, priority, reason, and flag
      using the enforcement rules in agents.md. Prevents taxonomy drift by
      restricting output to the fixed enum, prevents severity blindness by
      keyword-checking before returning, and prevents false confidence by
      flagging ambiguous inputs for human review.
    input:
      type: dict
      fields:
        - description: string — the citizen complaint text
        - location: string — location field from the input row (optional context only)
    output:
      type: dict
      fields:
        - complaint_id: string — passed through from input row when present
        - category: string — exactly one value from the allowed enum
        - priority: string — Urgent | Standard | Low
        - reason: string — one sentence citing specific words from the description
        - flag: string — NEEDS_REVIEW or empty string
    error_handling:
      - "taxonomy drift: if LLM returns a category not in the allowed enum, reject and retry once; if still invalid, return category: Other, flag: NEEDS_REVIEW"
      - "severity blindness: if description contains any severity keyword (injury, child, school, hospital, ambulance, fire, hazard, fell, collapse) but LLM returns non-Urgent priority, override to Urgent before returning"
      - "missing justification: if reason is empty or does not quote words from the description, reject and retry once; if still missing, set reason citing available text and flag: NEEDS_REVIEW"
      - "hallucinated sub-categories: never accept invented labels — map to Other + NEEDS_REVIEW when no enum value fits"
      - "false confidence on ambiguity: if description is empty, fewer than 5 characters, or too vague to classify, return {category: Other, priority: Low, reason citing the limitation, flag: NEEDS_REVIEW} without guessing"
      - "API or LLM failure: return {category: Other, priority: Low, reason: 'Classification unavailable', flag: NEEDS_REVIEW} — do not propagate the exception"

  - name: batch_classify
    description: >
      Reads a city test CSV, classifies each complaint row via classify_complaint,
      and writes results to an output CSV with category, priority, reason, and flag
      columns added for the Director's dashboard.
    input:
      type: file
      path_pattern: data/city-test-files/test_[city].csv
      format: CSV
      required_columns:
        - description
    output:
      type: file
      path_pattern: uc-0a/results_[city].csv
      format: CSV
      columns_added:
        - category
        - priority
        - reason
        - flag
    error_handling:
      - "if input file does not exist: raise FileNotFoundError with the full path — do not proceed"
      - "if CSV header is missing required column 'description': raise ValueError naming the missing column — do not proceed"
      - "malformed rows (missing description value, unparseable fields): log the row identifier to stderr, skip the row, and continue processing remaining rows"
      - "if classify_complaint fails for a single row: write {category: Other, priority: Low, reason: 'Classification error on this row', flag: NEEDS_REVIEW} for that row and continue — never abort the entire batch"
      - "if output directory is not writable: raise IOError before processing — do not silently discard results"
