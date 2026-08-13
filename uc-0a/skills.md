# skills.md — UC-0A Complaint Classifier
# Framework: R.I.C.E · CRAFT
# Updated manually after reviewing UC-0A README and agents.md requirements.
# Two skills defined: classify_complaint (single row) and batch_classify (CSV batch).

skills:
  - name: classify_complaint
    description: >
      Reads a single citizen complaint row and returns a structured
      classification dict. Applies the full enforcement ruleset from agents.md:
      category must be from the fixed enum, priority must be Urgent if any
      severity keyword is present (injury, child, school, hospital, ambulance,
      fire, hazard, fell, collapse), reason must cite specific words from the
      description, and ambiguous inputs must be flagged for human review.
    input:
      type: dict
      fields:
        - description: "str — the complaint text submitted by the citizen (required)"
        - location: "str — location or area name (optional, used for context only)"
    output:
      type: dict
      fields:
        - category: "str — exactly one of: Pothole, Flooding, Streetlight, Waste, Noise, Road Damage, Heritage Damage, Heat Hazard, Drain Blockage, Other"
        - priority: "str — one of: Urgent, Standard, Low"
        - reason: "str — one sentence citing specific words from the description"
        - flag: "str — 'NEEDS_REVIEW' if category is uncertain or description is ambiguous; blank otherwise"
    error_handling: >
      If the description is vague, too short to classify, or does not match
      any category with confidence, output category: Other and flag: NEEDS_REVIEW.
      Never leave the reason field empty. Never output a category outside the
      allowed enum regardless of how well it seems to fit.

  - name: batch_classify
    description: >
      Reads a city test CSV file row by row, calls classify_complaint on each
      row, and writes the results to an output CSV file. Processing must not
      stop on individual row failures. Malformed or unreadable rows are logged
      with their row number and skipped. The output file path follows the
      convention uc-0a/results_[city].csv.
    input:
      type: str
      description: >
        Absolute or relative path to the input CSV file.
        Expected location: data/city-test-files/test_[city].csv
        Valid city values: pune, hyderabad, kolkata, ahmedabad
    output:
      type: str
      description: >
        Path to the results CSV file written by the skill.
        Output location: uc-0a/results_[city].csv
        Columns: all original input columns plus category, priority, reason, flag
    error_handling: >
      Malformed rows (missing required fields, encoding errors, empty rows) are
      logged to stderr with the row index and the nature of the error, then
      skipped. Processing continues to the next row. The output CSV is always
      written even if some rows were skipped. A summary line is printed at the
      end: total rows processed, rows skipped, output file path.
