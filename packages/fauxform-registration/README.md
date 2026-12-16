# fauxform-registration

Locates the reference layout on a target page:

- ORB + RANSAC 4-DOF similarity registration (`registration`)
- Reusable ORB `FeatureSet`/`match_features` scoring (also used by page layout
  recognition)
- Normalised cross-correlation anchor patch search (`anchors`)

The registration matrix is estimated in pixels at `reference.dpi`. Convert with
`fauxform_core.render.pt_to_px` / `px_to_pt` when moving between PDF points and
pixels.
