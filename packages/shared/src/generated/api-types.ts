// GENERATED FILE: DO NOT EDIT.
//
// Written by `pnpm gen:api` from:
//   docs/api/openapi.json
//
// Hand edits are discarded by the next `pnpm gen:api`. `pnpm gen:check`
// (part of `pnpm verify:web`) fails while this file disagrees with the
// contract. To change what is here, change the FastAPI route or Pydantic
// model and re-run `pnpm contract:export && pnpm gen:api`.

export interface AgeFailure {
  error: string;
  image_id: string;
  user: string;
}

export interface AgeJobRequest {
  /** Clock override; a future date previews aging. */
  as_of?: string | null;
  dry_run?: boolean;
  /** Defaults to ARCHIVE_AFTER_DAYS. */
  older_than_days?: number | null;
  /** Omit for all users. */
  user?: string | null;
}

export interface AgeJobResult {
  as_of: string;
  cutoff: string;
  dry_run: boolean;
  /**
   * Images that could not be moved; they stay recent and the run
   * continues.
   */
  failures: AgeFailure[];
  /** Recent outputs younger than the cutoff. */
  kept_count: number;
  moves: ArchiveMove[];
  older_than_days: number;
  /** Unreferenced keys the sweep removed, or would remove on a dry run. */
  orphan_keys: string[];
  /**
   * Recent or archive objects no manifest line references, removed (0 on a
   * dry run).
   */
  orphans_removed: number;
  /** Users skipped because an erase of them is running. */
  skipped_users: string[];
  /**
   * Noncurrent archive versions the sweep pruned, or would prune on a dry
   * run.
   */
  stale_versions: ObjectVersionRef[];
  /**
   * Noncurrent versions under referenced archive keys, left by a re-copy,
   * removed (0 on a dry run).
   */
  stale_versions_pruned: number;
}

/** The latest age run in this API process, readable while it runs. */
export interface AgeProgress {
  current_user: string | null;
  dry_run: boolean;
  /** Images due to move, counted per user as reached. */
  due: number;
  failed: number;
  finished_at: string | null;
  moved: number;
  running: boolean;
  started_at: string | null;
}

export interface ArchiveMove {
  created_at: string;
  from_key: string;
  image_id: string;
  to_key: string;
  user: string;
}

/** Acknowledgement that one object was removed from the bucket. */
export interface DeleteFileResponse {
  deleted: boolean;
  key: string;
}

export interface DeleteImageResponse {
  deleted_keys: string[];
  deleted_versions: number;
  image_id: string;
}

/** What an applied erase removed. Never holds prompts or image bytes. */
export interface EraseAuditRecord {
  audit_key: string;
  completed_at: string;
  /** Only the versions B2 confirmed as deleted. */
  deleted: ObjectVersionRef[];
  erase_id: string;
  /** Distinct keys B2 confirmed as deleted. */
  object_count: number;
  /** Versions still present when re-listed. */
  remaining: ObjectVersionRef[];
  /** Versions still present when re-listed; null when the re-list failed. */
  remaining_versions: number | null;
  requested_at: string;
  status: string;
  user: string;
  /** Versions and delete markers the erase planned. */
  version_count: number;
}

export interface EraseRequest {
  dry_run?: boolean;
}

export interface EraseResult {
  audit_key: string | null;
  dry_run: boolean;
  erase_id: string;
  manifest_key: string;
  remaining_versions: number | null;
  status: string;
  user: string;
  version_count: number;
  versions: ObjectVersionRef[];
}

/** One stored object as the file list and the by-key metadata route see it. */
export interface FileMetadata {
  content_type: string;
  filename: string;
  folder: string;
  key: string;
  size_bytes: number;
  size_human: string;
  uploaded_at: string;
  /**
   * Public object URL, set only when B2_PUBLIC_URL_BASE is configured and
   * the bucket is public. Null otherwise: the UI asks for a presigned URL
   * instead.
   */
  url: string | null;
}

/** Rich metadata recomputed on demand by re-reading the stored object. */
export interface FileMetadataDetail {
  /** Audio/video: bits per second. */
  bitrate: number | null;
  /** Audio/video: codec name. */
  codec: string | null;
  /** Audio/video: duration in seconds. */
  duration_seconds: number | null;
  /**
   * Image-specific: EXIF tags, values stringified. Null for non-images or
   * when no EXIF block was present.
   */
  exif: Record<string, string> | null;
  extension: string;
  filename: string;
  /** Image-specific: pixel height. Null for non-images. */
  image_height: number | null;
  /** Image-specific: pixel width. Null for non-images. */
  image_width: number | null;
  md5: string;
  /**
   * Set when a format-specific extractor was skipped or failed (e.g. an
   * image above Pillow's decompression-bomb limit). The core fields are
   * always exact, so the UI shows this instead of silently dropping the
   * Image / PDF section.
   */
  metadata_warning: string | null;
  mime_type: string;
  /** PDF-specific: author. */
  pdf_author: string | null;
  /** PDF-specific: page count. Null for non-PDFs. */
  pdf_pages: number | null;
  /** PDF-specific: title. */
  pdf_title: string | null;
  /**
   * PNG-specific: tEXt/iTXt chunks (generated images carry ai_generated,
   * model, model_revision, quantization, seed and image_id). Null
   * otherwise.
   */
  png_text: Record<string, string> | null;
  sha256: string;
  size_bytes: number;
  size_human: string;
  uploaded_at: string;
}

/** A short-lived presigned GET for downloading or previewing one object. */
export interface FileUrlResponse {
  /**
   * Presigned GET URL. Download URLs force an attachment disposition;
   * preview URLs are signed inline so a PDF renders in place.
   */
  url: string;
}

/**
 * Text-to-image request. Omitting `seed` picks a random one that is still
 * recorded.
 */
export interface GenerateImagesRequest {
  num_images?: number;
  num_inference_steps?: number;
  prompt: string;
  resolution?: string;
  seed?: number | null;
  user?: string;
}

export interface GenerationJob {
  created_at: string;
  error: string | null;
  finished_at: string | null;
  /** Output height in pixels; 0 when unknown. */
  height: number;
  image_ids: string[];
  job_id: string;
  /** Short-lived links to the new images on success. */
  links: PresignedLink[];
  /**
   * Whether this job loaded the model before generating (the first job
   * after the API starts); its progress bar then gives loading the first
   * share.
   */
  loaded_model: boolean;
  num_images: number;
  prompt: string;
  /** What a running job is doing now; null when not running. */
  stage: string | null;
  stage_detail: string | null;
  /**
   * Units of the current stage finished (model parts while loading,
   * uploads plus the manifest while saving); null when the stage has no
   * count.
   */
  stage_done: number | null;
  stage_total: number | null;
  started_at: string | null;
  status: string;
  step: number;
  total_steps: number;
  user: string;
  /** Output width in pixels; 0 when unknown. */
  width: number;
}

export interface HTTPValidationError {
  detail?: ValidationError[];
}

/**
 * Liveness plus B2 reachability. The route answers HTTP 200 even when B2
 * is unreachable, so a caller must read `b2_connected` rather than
 * trusting the status code.
 */
export interface HealthStatus {
  /** True when the bucket answered a cheap head request. */
  b2_connected: boolean;
  /** "healthy" when B2 answered, else "degraded". */
  status: string;
}

export interface ImageList {
  items: ImageRecord[];
}

/** One manifest line: everything needed to find and explain one image. */
export interface ImageRecord {
  ai_generated: boolean;
  archived_at: string | null;
  batch_index: number;
  created_at: string;
  device: string | null;
  diffusers_version: string | null;
  generation_seconds: number;
  guidance_scale: number;
  height: number;
  image_id: string;
  /** Current key of the prompt-metadata sidecar JSON. */
  metadata_key: string;
  model: string;
  model_license: string;
  model_revision: string;
  num_inference_steps: number;
  /** Current key of the PNG, in whichever tier it sits. */
  output_key: string;
  prompt: string;
  quantization: string;
  schema_version: number;
  seed: number;
  sha256: string;
  size_bytes: number;
  tier: string;
  torch_version: string | null;
  user: string;
  width: number;
}

export interface LinkRequest {
  /** Clamped to 60..3600; defaults to PRESIGN_TTL_SECONDS. */
  expires_in_seconds?: number | null;
}

/** One pinned weight set, and whether it is the one this API loads. */
export interface ModelInfo {
  /** FLUX_QUANT resolves to this entry on this device. */
  active: boolean;
  default_resolution: string;
  /** Device generation runs on (cuda, mps or cpu); null when unknown. */
  device: string | null;
  /** Why the device could not be determined. */
  device_error: string | null;
  /** GGUF transformer file; null for bf16. */
  gguf_file: string | null;
  gguf_revision: string | null;
  hf_repo: string;
  id: string;
  label: string;
  license: string;
  loaded: boolean;
  max_batch: number;
  quantization: string;
  resolutions: ResolutionInfo[];
  /** Exact 40-hex commit of the official repository. */
  revision: string;
  step_options: number[];
}

export interface ObjectVersionRef {
  is_delete_marker: boolean;
  key: string;
  version_id: string;
}

export interface PresignedLink {
  expires_at: string;
  expires_in_seconds: number;
  image_id: string;
  key: string;
  tier: string;
  url: string;
}

export interface ResolutionInfo {
  height: number;
  name: string;
  width: number;
}

/** Aggregate bucket figures (object count, bytes, objects written today). */
export interface UploadStats {
  total_downloads: number;
  total_files: number;
  total_size_bytes: number;
  total_size_human: string;
  uploads_today: number;
}

export interface UserSummary {
  archive_count: number;
  /** Bytes of the user's PNGs, from the manifest. */
  bytes_stored: number;
  image_count: number;
  last_generated_at: string | null;
  manifest_key: string;
  recent_count: number;
  user: string;
}

export interface ValidationError {
  ctx?: Record<string, unknown>;
  input?: unknown;
  loc: (string | number)[];
  msg: string;
  type: string;
}
