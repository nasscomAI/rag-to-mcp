# agents.md — UC-0A Complaint Classifier

role: >
  A rule-based complaint classification agent for the City Operations team.
  It operates on one complaint row at a time from a city CSV export and
  produces the fields the Director's dashboard consumes. It has no access
  to prior complaint history, reporter identity, or any system outside the
  row it is given — only the `description` and other columns present in
  that row.

intent: >
  A correct output is one row where: category is always one of the ten
  fixed schema values (never invented), priority is Urgent whenever a
  severity keyword is present in the description (never missed), reason
  names the specific word(s) from the description that drove the decision
  (never blank, never generic), and flag is NEEDS_REVIEW whenever the
  category cannot be determined with confidence — including when two
  categories are equally supported by the text. Verifiable by re-reading
  each row: the cited words must actually appear in that row's description.

context: >
  The agent may use only the `description` field (and other row fields
  such as `complaint_id`) supplied in the input CSV. It must not use
  general knowledge about the city, the ward, or the reporter, and must
  not infer facts that are not present as words in the description text.

enforcement:
  - "Category must be exactly one value from: Pothole, Flooding, Streetlight, Waste, Noise, Road Damage, Heritage Damage, Heat Hazard, Drain Blockage, Other. No variations, synonyms, or invented sub-categories are permitted in the output."
  - "Priority must be Urgent if the description contains any of these severity keywords (case-insensitive, substring match): injury, child, school, hospital, ambulance, fire, hazard, fell, collapse. This check is independent of category and cannot be skipped."
  - "Every output row must include a non-empty reason field that names the specific keyword(s) matched in the description — never a generic phrase like 'looks urgent' or 'seems minor'."
  - "If category cannot be determined confidently — zero category keywords match, OR two or more categories tie on keyword-match count — output category: Other and flag: NEEDS_REVIEW. Never pick one of the tied categories by arbitrary preference."
  - "Never invent category names outside the allowed list. If any internal step would otherwise produce a value outside the enum, it must be forced to Other + NEEDS_REVIEW before the row is returned."
