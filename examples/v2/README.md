# v2 examples

`multipage.example.yaml` is the illustrative shape for a multi-page statement.
Replace its reference path and page numbers before using it.

`multipage.sample.yaml` runs against the generated sample fixture. From the repo
root:

```bash
python samples/make_samples.py
formmask run --config examples/v2/multipage.sample.yaml \
  --input samples/multipage_statement.pdf --out /tmp/fm_mp --seed 7 --review
```

For the live inspector:

```bash
formmask serve --config examples/v2/multipage.sample.yaml
# open /pipeline
```

The reference PDF resolves against the process cwd, so run from the repo root.
