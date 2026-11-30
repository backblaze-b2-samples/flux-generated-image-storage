// GENERATED FILE: DO NOT EDIT.
//
// Written by `pnpm gen:api` from:
//   docs/api/openapi.json
//   scripts/gen/api-gen.config.json
//
// Hand edits are discarded by the next `pnpm gen:api`. `pnpm gen:check`
// (part of `pnpm verify:web`) fails while this file disagrees with the
// contract. To change what is here, change the FastAPI route or Pydantic
// model and re-run `pnpm contract:export && pnpm gen:api`.

/** The verbs this app's routes actually use, narrowed from the contract. */
export type ApiClientRoute = {
  method: "delete" | "get" | "post";
  path: string;
};

/**
 * Every frontend-callable operation in the contract, keyed by the name
 * `scripts/gen/api-gen.config.json` gives it. `as const` keeps each path and
 * verb a literal type, so a template-literal parameter can require a `{…}`
 * placeholder and a `.method.toUpperCase()` stays exact.
 */
export const API_CLIENT_ROUTES = {
  fileByKeyDelete: { method: "delete", path: "/files-by-key" },
  legacyFileDelete: { method: "delete", path: "/files/{key}" },
  deleteImage: { method: "delete", path: "/users/{user}/images/{image_id}" },
  ageProgress: { method: "get", path: "/age/progress" },
  eraseAudit: { method: "get", path: "/audit/erase" },
  files: { method: "get", path: "/files" },
  fileByKeyDetail: { method: "get", path: "/files-by-key/detail" },
  fileByKeyDownload: { method: "get", path: "/files-by-key/download" },
  fileByKeyMetadata: { method: "get", path: "/files-by-key/metadata" },
  fileByKeyPreview: { method: "get", path: "/files-by-key/preview" },
  legacyFileMetadata: { method: "get", path: "/files/{key}" },
  legacyFileDownload: { method: "get", path: "/files/{key}/download" },
  legacyFilePreview: { method: "get", path: "/files/{key}/preview" },
  fileStats: { method: "get", path: "/files/stats" },
  health: { method: "get", path: "/health" },
  images: { method: "get", path: "/images" },
  jobs: { method: "get", path: "/jobs" },
  job: { method: "get", path: "/jobs/{job_id}" },
  models: { method: "get", path: "/models" },
  users: { method: "get", path: "/users" },
  image: { method: "get", path: "/users/{user}/images/{image_id}" },
  ageJob: { method: "post", path: "/age" },
  generateImages: { method: "post", path: "/images" },
  eraseUser: { method: "post", path: "/users/{user}/erase" },
  imageLink: { method: "post", path: "/users/{user}/images/{image_id}/link" },
} as const satisfies Record<string, ApiClientRoute>;
