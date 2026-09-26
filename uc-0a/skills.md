# skills.md — UC-0A Complaint Classifier

skills:
  - name: classify_complaint
    description: >
      Classify a single complaint row into the municipal taxonomy. Reads the
      description and location fields, matches against the allowed category
      enum, checks for severity keywords, and produces a structured output
      with category, priority, reason, and flag.
    input: >
      A dict representing one complaint row with at minimum a 'description'
      key (free-text complaint) and optional location fields (e.g. 'area',
      'landmark', 'city').
    output: >
      A dict with four keys:
        - category: one of Pothole | Flooding | Streetlight | Waste | Noise |
          Road Damage | Heritage Damage | Heat Hazard | Drain Blockage | Other
        - priority: Urgent | Standard | Low
        - reason: one sentence citing specific words from the description
        - flag: NEEDS_REVIEW (string) or blank ("")
    error_handling: >
      If the description is too vague, very short, or does not clearly map to
      any specific category, return category: Other and flag: NEEDS_REVIEW.
      Do not raise an exception — always return a valid classification dict.

  - name: batch_classify
    description: >
      Process an entire CSV file of complaints. Reads the input CSV, calls
      classify_complaint on each row, writes results to an output CSV with
      the same columns plus category, priority, reason, and flag. Malformed
      rows are logged to stderr and skipped without stopping the batch.
    input: >
      Path to a CSV file (e.g. ../data/city-test-files/test_ahmedabad.csv).
      The CSV must have a 'description' column. Other columns are preserved
      in the output.
    output: >
      Path to a results CSV file (e.g. results_ahmedabad.csv) containing all
      original columns plus four new columns: category, priority, reason, flag.
    error_handling: >
      Rows with missing or unreadable descriptions are logged to stderr with
      the row number and skipped. Processing continues for all remaining rows.
      If the input file cannot be opened, raise FileNotFoundError with a
      clear message.
