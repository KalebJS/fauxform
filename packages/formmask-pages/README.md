# formmask-pages

Page type recognition scaffolding:

- `rules.py` — deterministic text/regex rules
- `order.py` — ordered/repeated page sequence fallback
- `layout.py` — ORB layout classifier placeholder
- `recognizer.py` — chooses rules, sequence, or single-template fallback

Page matching returns `PageMatch` with confidence and candidates. Recognition
never masks by itself; it only tells the document pipeline which reference page
and field set to use.
