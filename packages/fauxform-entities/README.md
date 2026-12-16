# fauxform-entities

Advisory entity grouping for PII review.

`infer_entities(candidates, threshold=0.8)` clusters detected PII candidates
into proposed person, organization and date entities.  It uses the form label
that produced each candidate, page blocks, matching original values across
pages, and normalized edit-distance matching for names/organizations, and
annotates candidates with an editable `entity_key`/`entity_role`.

The result is review metadata, never an automatic masking decision.  Accepted
fields copy `entity_key` into their generator so keyed values stay coherent.
