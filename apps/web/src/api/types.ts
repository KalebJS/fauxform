export type Box = [number, number, number, number];

export type FieldKind = "text" | "blank" | "region" | "overlay_image";

export type Generator = {
  type: string;
  key?: string;
  separator?: string;
  groups?: number[];
  format?: string;
  min_age?: number;
  max_age?: number;
  choices?: string[];
  value?: string | number;
  image?: string;
  template?: string;
  [key: string]: unknown;
};

export type AnchorConfig = {
  patch: string;
  search?: number[];
};

export type FieldConfig = {
  name: string;
  page?: number;
  page_type?: string | null;
  kind: FieldKind | string;
  box: number[];
  anchor?: AnchorConfig;
  generator?: Generator;
  verify?: boolean;
  font_size_pt?: number | null;
  erase_graphics?: "bands" | "touched" | "none" | string;
  redaction_style?: "erase" | "bar" | string;
  source?: string;
  pii_type?: string | null;
  confidence?: number | null;
  [key: string]: unknown;
};

export type ReferenceConfig = {
  pdf: string;
  dpi?: number;
  pages: Record<string, number>;
  [key: string]: unknown;
};

export type RecognitionConfig = {
  ocr?: string;
  ocr_engine?: string;
  ocr_min_chars?: number;
  min_confidence?: number;
  layout_fallback?: boolean;
  rules?: Array<Record<string, unknown>>;
  sequence?: Array<string | Record<string, unknown>>;
  page_map?: Record<string, string | number>;
  [key: string]: unknown;
};

export type PreprocessConfig = {
  auto_rotate?: boolean;
  crop?: string;
  deskew?: string;
  perspective?: boolean;
  perspective_quad?: number[];
  margin_pt?: number;
  [key: string]: unknown;
};

export type PiiConfig = {
  detector?: string;
  language?: string;
  model?: string | null;
  min_confidence?: number | null;
  scan_on_run?: boolean;
  entity_match_threshold?: number | null;
  [key: string]: unknown;
};

/**
 * Runtime parse policy for one dynamic page type (`parse.pages[pageType]`).
 *
 * A dynamic page type may keep static fields as long as their boxes sit outside
 * `region`. The region is in reference-page points for that page type.
 */
export type ParsePolicy = {
  mode?: "dynamic" | string;
  action?: "redact_all" | "redact_detected" | string;
  redaction_style?: "bar" | "erase" | string;
  region?: number[] | null;
  ocr?: "auto" | "always" | "never" | string;
  ocr_engine?: string | null;
  detectors?: string[];
  types?: string[];
  min_confidence?: number | null;
  min_ocr_confidence?: number | null;
  min_ocr_words?: number | null;
  low_ocr_ink_fraction?: number | null;
  on_low_ocr?: "redact_all" | "review" | "fail" | string;
  [key: string]: unknown;
};

/** Global fallback policy for pages that recognition cannot route. */
export type ParseFallback = {
  mode?: "off" | "dynamic" | string;
  action?: "redact_all" | string;
  redaction_style?: "bar" | "erase" | string;
  region?: number[] | null;
  [key: string]: unknown;
};

export type ParseConfig = {
  pages?: Record<string, ParsePolicy>;
  fallback?: ParseFallback;
  [key: string]: unknown;
};

export type ConfigRaw = {
  version?: number;
  name?: string;
  reference: ReferenceConfig;
  defaults?: Record<string, unknown>;
  recognition?: RecognitionConfig;
  preprocess?: PreprocessConfig;
  pii?: PiiConfig;
  parse?: ParseConfig;
  fields: FieldConfig[];
  [key: string]: unknown;
};

export type ConfigResponse = ConfigRaw & {
  path: string | null;
  valid?: boolean;
  validation_error?: string | null;
};

export type CreateProjectRequest = {
  pdf: string;
  name?: string;
  path?: string;
  page?: number;
  dpi?: number;
  pages?: Record<string, number>;
  overwrite?: boolean;
};

export type CreateProjectResponse = {
  ok: boolean;
  path: string;
};

export type PdfItem = {
  path: string;
  name: string;
  /** Path relative to the API process cwd, suitable for the YAML config. */
  relative?: string;
};

export type PdfPageInfo = {
  page: number;
  width_pt: number;
  height_pt: number;
  rotation: number;
  label: string;
};

export type PdfInfo = {
  path: string;
  page_count: number;
  pages: PdfPageInfo[];
};

export type JobDoc = {
  input: string;
  status: string;
  fields: number;
  warnings: string[];
  error?: string;
  elapsed_s: number;
};

export type Job = {
  job_id?: string;
  state: "queued" | "running" | "done" | "cancelled" | "error" | string;
  out: string;
  run_dir?: string | null;
  config?: string | null;
  started: number;
  docs: JobDoc[];
  error?: string | null;
};

export type ManifestField = FieldConfig & {
  page: number;
  box_ref?: number[];
  box_target?: number[];
  box_source?: number[];
  old_text?: string;
  new_text?: string;
  status?: string;
  anchor_score?: number;
  generator?: string | Generator;
};

export type ManifestRegistration = {
  inliers?: number;
  inlier_count?: number;
  inlier_ratio?: number;
  scale?: number;
  angle_deg?: number;
  method?: string;
  warning?: string | null;
};

export type ManifestPreprocess = {
  rotation_deg?: number;
  crop_box?: number[];
  deskew_deg?: number;
  perspective_quad?: number[] | null;
  source_width?: number;
  source_height?: number;
  normalized_width?: number;
  normalized_height?: number;
};

export type ManifestRecognition = {
  method?: string;
  confidence?: number;
  text_source?: string;
  ocr_engine?: string | null;
  candidates?: unknown[];
  [key: string]: unknown;
};

export type ManifestVerify = {
  ok?: boolean;
  old_removed?: boolean;
  changed_outside_fields?: number;
  fields_checked?: number;
  fields_failed?: number;
  errors?: string[];
  status?: string;
  [key: string]: unknown;
};

/** Page-level parse record written by the dynamic parse pipeline. */
export type ManifestParse = {
  mode?: string;
  action?: string;
  redaction_style?: string;
  fallback?: boolean;
  escalated?: boolean;
  escalation_reason?: string | null;
  detections?: number;
  review_required?: boolean;
  [key: string]: unknown;
};

export type ManifestPage = {
  page: number;
  page_type?: string | null;
  status?: string;
  recognition?: ManifestRecognition;
  preprocess?: ManifestPreprocess;
  reference_page?: number;
  registration?: ManifestRegistration | null;
  deskew?: { mode?: string; angle_deg?: number } | null;
  parse?: ManifestParse | null;
  fields?: ManifestField[];
  pii_candidates?: PiiCandidate[];
  verify?: ManifestVerify | null;
  warnings?: string[];
};

export type ManifestRecord = {
  manifest_version?: number;
  run_id?: string;
  config?: string;
  input: string;
  input_path?: string;
  output?: string;
  seed?: number;
  page_count?: number;
  pages?: ManifestPage[];
  fields?: ManifestField[];
  pii_candidates?: PiiCandidate[];
  entities?: PiiEntitySuggestion[];
  verify?: ManifestVerify | null;
  review_required?: boolean;
  status?: string;
  warnings?: string[];
  error?: string;
  elapsed_s?: number;
};

export type PiiCandidate = {
  page: number;
  page_type?: string | null;
  text: string;
  pii_type: string;
  confidence: number;
  box: number[];
  box_source?: number[];
  box_target?: number[];
  box_ref?: number[];
  source?: string;
  scan_source?: "reference" | "target";
  label?: string;
  entity_key?: string | null;
  entity_label?: string | null;
  entity_kind?: string | null;
  entity_role?: string | null;
  entity_confidence?: number | null;
  entity_reasons?: string[];
  field_kind?: string | null;
  generator_type?: string | null;
  auto_masked?: boolean;
  parse_action?: string | null;
};

export type PiiEntitySuggestion = {
  key: string;
  label: string;
  kind: "person" | "organization" | "date" | string;
  confidence: number;
  reasons: string[];
  members: PiiCandidate[];
  pages: number[];
};

export type PiiQueueRow = PiiCandidate & {
  input?: string;
  input_path?: string;
  output?: string;
  config?: string | null;
  run_id?: string | null;
};

export type StageResult<T = Record<string, unknown>> = {
  stage: string;
  ok: boolean;
  data: T;
  metrics: Record<string, unknown>;
  warnings: string[];
  artifacts: unknown[];
  elapsed_s: number;
  error?: string | null;
};

export type PiiData = {
  page?: number;
  page_type?: string | null;
  candidates?: PiiCandidate[];
  entities?: PiiEntitySuggestion[];
};

export type RunRequest = {
  config?: string;
  inputs: string[];
  seed: number;
  out: string;
  allow_unrecognized?: boolean;
  require_registration?: boolean;
  require_page_types?: boolean;
};

export type RunResponse = {
  job_id: string;
  out?: string;
  run_dir?: string;
  config?: string;
};

export type PiiRequest = {
  config?: string;
  pdf?: string;
  page?: number;
  page_type?: string;
  detector?: string;
  language?: string;
  model?: string | null;
  min_confidence?: number;
  scan_source?: "reference" | "target";
};

export type PiiAcceptResponse = {
  ok: boolean;
  path: string;
  fields: FieldConfig[];
  skipped: FieldConfig[];
};
