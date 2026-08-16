# skills.md — UC-0A Complaint Classifier
# INSTRUCTIONS: Same as agents.md — paste README into AI, ask for skills.md YAML

skills:
  - name: classify_complaint
    description: Classifies one complaint row into exactly one allowed category with a priority, a one-sentence reason citing the specific words from the description, and a NEEDS_REVIEW flag when the category cannot be determined confidently.
    input: A single complaint row as a dict with description and location fields.
    output: A dict with complaint_id, category (one of the 10 allowed values), priority (Urgent/Standard/Low), reason, and flag (NEEDS_REVIEW or blank).
    error_handling: Vague or short descriptions with no category keyword, or descriptions that equally support two categories, return category Other with flag NEEDS_REVIEW; empty descriptions are flagged NEEDS_REVIEW.

  - name: batch_classify
    description: Reads a test CSV of complaints, applies classify_complaint to every row, and writes a results CSV with complaint_id, category, priority, reason, flag.
    input: Path to the input test CSV file.
    output: Path to the output results CSV file.
    error_handling: Malformed rows are caught and written as Other/NEEDS_REVIEW with the exception message, and processing continues without aborting the batch.
