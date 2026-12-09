# formmask-pages

Page type recognition:

- `rules.py` — deterministic text/regex rules
- `order.py` — document-level sequence alignment (repeats anywhere, optional
  entries)
- `layout.py` — ORB layout-similarity fallback against reference page rasters
- `recognizer.py` — whole-document cascade: page-map override → rules →
  sequence → single-template → layout → below-threshold rule → unmatched

Page matching returns `PageMatch` with confidence, candidates, text source and
warnings. Recognition never masks by itself; it only tells the document pipeline
which reference page and field set to use.
