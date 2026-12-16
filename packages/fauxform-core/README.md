# fauxform-core

Shared foundation for the fauxform pipeline:

- YAML template parsing and validation (`fauxform_core.config`), including page
  types, recognition, preprocess and explicit page pins
- PDF page rendering plus point/pixel conversion (`fauxform_core.render`)
- `manifest.jsonl` writing (`fauxform_core.manifest`)
- Shared page/stage contracts (`fauxform_core.schemas`, `fauxform_core.stages`)

Everything here works in PDF points with a top-left origin unless a function
name says `px`. The registration matrix is the only pixel-space exception.
