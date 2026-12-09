# formmask-core

Shared foundation for the formmask pipeline:

- YAML template parsing and validation (`formmask_core.config`), including v2
  page templates, recognition, preprocess and explicit page pins
- PDF page rendering plus point/pixel conversion (`formmask_core.render`)
- Filesystem cache helpers (`formmask_core.cache`)
- `manifest.jsonl` writing (`formmask_core.manifest`)
- Shared page/stage contracts (`formmask_core.schemas`, `formmask_core.stages`)

Everything here works in PDF points with a top-left origin unless a function
name says `px`. The registration matrix is the only pixel-space exception.
