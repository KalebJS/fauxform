# formmask-preprocess

Page normalization scaffolding:

- `orientation.py` — detect quarter-turn rotation
- `crop.py` — detect non-document space and content bounds
- `deskew.py` — estimate residual skew
- `transform.py` — apply a `PageTransform` consistently

`IdentityPreprocessor` is the current default and records an identity
`PageTransform`. The detection functions are intentionally stubs until the
normalization phase lands; keeping them importable lets the stage harness and
UI run against the final interfaces now.
