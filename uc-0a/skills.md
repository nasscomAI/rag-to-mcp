skills:
  - name: classify_complaint
    description: >
      Classifies a single municipal complaint record into a structured output containing
      validated category, priority level, justification reason, and review flag.
    input:
      type: object
      properties:
        complaint_id: string
        date_raised: string
        city: string
        ward: string
        location: string
        description: string
        reported_by: string
        days_open: string or integer
      required:
        - description
    output:
      type: object
      properties:
        category: string (Must be one of: Pothole, Flooding, Streetlight, Waste, Noise, Road Damage, Heritage Damage, Heat Hazard, Drain Blockage, Other)
        priority: string (Must be one of: Urgent, Standard, Low)
        reason: string (One sentence citing specific words from description)
        flag: string (NEEDS_REVIEW or empty)
      required:
        - category
        - priority
        - reason
        - flag
    error_handling: >
      For vague, missing, or extremely short complaint descriptions (e.g. fewer than 5 characters or ambiguous text),
      default category to 'Other', set priority appropriately, set reason to cite the input limitation,
      and strictly set flag to 'NEEDS_REVIEW'.

  - name: batch_classify
    description: >
      Reads a CSV file containing multiple municipal complaint records, executes individual complaint
      classification with post-processing rule enforcement, and outputs a complete CSV file with all original
      columns plus category, priority, reason, and flag.
    input:
      type: string
      description: File path to the input test CSV (e.g., ../data/city-test-files/test_pune.csv)
    output:
      type: string
      description: File path to the output results CSV (e.g., results_pune.csv)
    error_handling: >
      Malformed CSV rows, missing essential columns, or rows causing LLM/API errors are logged with warning details
      and handled gracefully (either safely defaulted to category='Other' and flag='NEEDS_REVIEW' or skipped),
      ensuring batch execution finishes without crashing.
