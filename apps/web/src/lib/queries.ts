"use client";

import { useEffect } from "react";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import {
  ApiError,
  createImageLink,
  deleteFile,
  deleteImage,
  eraseUser,
  generateImages,
  getAgeProgress,
  getDownloadUrl,
  getFileDetail,
  getFiles,
  getFileStats,
  getHealth,
  getEraseAudit,
  getImage,
  getImages,
  getJob,
  getJobs,
  getModels,
  getPreviewUrl,
  getUsers,
  runAgeJob,
} from "@/lib/api-client";
import type {
  AgeJobRequest,
  AgeJobResult,
  AgeProgress,
  EraseAuditRecord,
  EraseResult,
  FileMetadata,
  FileMetadataDetail,
  FileUrlResponse,
  GenerateImagesRequest,
  GenerationJob,
  ImageList,
  ImageRecord,
  ModelInfo,
  PresignedLink,
  UserSummary,
} from "@flux-generated-image-storage/shared";
import { JOB_POLL_MS, isJobActive } from "@/lib/generation";
import { qk } from "@/lib/generated/query-keys";

// Query keys are GENERATED from the API contract (`pnpm gen:api`) and their
// hierarchy is declared in `scripts/gen/api-gen.config.json`, so invalidating
// a parent key still reaches its children and no hook can invent a key the API
// cannot answer. Re-exported here because this module is the data layer's
// public surface: components and tests import `qk` from `@/lib/queries`.
//
// The caching policy below (staleTime, refetchInterval, retry, `enabled`
// gating, the query-vs-mutation choice, and the cache surgery in
// `dropDeletedFileFromCache`) is hand-written on purpose and is never
// generated.
export { qk };

export type Health = Awaited<ReturnType<typeof getHealth>>;

/**
 * Gate a query on something being open/visible. Deliberately the only option we
 * expose, so callers can't drift the caching policy per call site: the ⌘K
 * palette reuses `useFiles`' key (and therefore its cache) instead of fetching
 * its own private, smaller list.
 */
export interface QueryGate {
  enabled?: boolean;
}

export function useFiles(prefix = "", limit = 100, { enabled = true }: QueryGate = {}) {
  return useQuery<FileMetadata[], ApiError>({
    queryKey: qk.files(prefix, limit),
    queryFn: () => getFiles(prefix, limit),
    enabled,
  });
}

export function useFileStats({ enabled = true }: QueryGate = {}) {
  return useQuery({
    queryKey: qk.stats(),
    queryFn: getFileStats,
    enabled,
  });
}

// Presigned preview URL: only fetched when `enabled` is true (e.g., when
// the dialog opens for a specific file). Kept short-lived (60s) because
// the URL itself has a presigned expiry and is cheap to regenerate.
export function usePreviewUrl(key: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: qk.preview(key ?? ""),
    queryFn: () => getPreviewUrl(key as string),
    enabled: enabled && !!key,
    staleTime: 60_000,
  });
}

// Rich metadata for an already-stored file. The server recomputes it on demand
// (a full object download), so it's only fetched when `enabled`, i.e. the
// preview dialog is open AND the user expands "Detailed metadata". Kept
// short-lived like the preview URL; cheap correctness under key overwrites.
export function useFileDetail(key: string | undefined, enabled: boolean) {
  return useQuery<FileMetadataDetail, ApiError>({
    queryKey: qk.detail(key ?? ""),
    queryFn: () => getFileDetail(key as string),
    enabled: enabled && !!key,
    staleTime: 60_000,
  });
}

// Health poll for the top-of-app B2 banner. `retry: false` and letting a
// failed fetch leave `data` undefined keeps a down API silent (the
// per-component ErrorState covers that); the banner only reacts to an up API
// reporting b2_connected: false. Polls every 60s and on window focus.
export function useHealth() {
  return useQuery<Health>({
    queryKey: qk.health(),
    queryFn: getHealth,
    refetchInterval: 60_000,
    staleTime: 30_000,
    retry: false,
  });
}

/**
 * Drop a deleted object from every cached file list, plus its own cached
 * preview/detail entries.
 *
 * Invalidation alone is not enough: the refetch re-lists the whole bucket and
 * took 5-6s in practice, so the success toast fired while the row was still
 * listed, and using that stale row's Preview 404'd. Editing the cache makes
 * the row disappear with the toast; the invalidation that follows still
 * reconciles against the server.
 *
 * Exported for tests: the mutation below is its only production caller.
 */
export function dropDeletedFileFromCache(qc: QueryClient, fileKey: string) {
  qc.setQueriesData<FileMetadata[]>(
    // Partial key: matches qk.files(prefix, limit) for every prefix/limit.
    { queryKey: [...qk.all, "files"] },
    (previous) =>
      previous ? previous.filter((file) => file.key !== fileKey) : previous,
  );
  // A presigned URL for a deleted key can only 404 now.
  qc.removeQueries({ queryKey: qk.preview(fileKey) });
  qc.removeQueries({ queryKey: qk.detail(fileKey) });
}

/**
 * Fetch a download URL for one file.
 *
 * A mutation, not a query: it has a server side effect (it bumps the download
 * counter) and it must never be cached or replayed. Being a mutation is also
 * what gives the UI an honest pending state: the old code awaited the presign
 * inside a plain click handler, so a slow round trip left the screen completely
 * unchanged and a user could not tell a working download from a dead button.
 *
 * The caller performs the navigation (see `lib/browser-download.ts`) and gets
 * `isPending` / `variables` for the pending row.
 */
export function useDownloadUrl() {
  const qc = useQueryClient();
  return useMutation<FileUrlResponse, ApiError, FileMetadata>({
    mutationFn: (file) => getDownloadUrl(file.key),
    // The server counted a download, so the cached bucket stats are now
    // stale. Cheap: /files/stats reads a cached bucket listing.
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.stats() }),
  });
}

export function useDeleteFile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (fileKey: string) => deleteFile(fileKey),
    onSuccess: (_data, fileKey) => {
      // Remove the row immediately, then reconcile everything (lists, stats)
      // against the server in the background.
      dropDeletedFileFromCache(qc, fileKey);
      qc.invalidateQueries({ queryKey: qk.all });
    },
  });
}

// --- Models, users, images ---------------------------------------------------

export function useModels() {
  return useQuery<ModelInfo[], ApiError>({
    queryKey: qk.models(),
    queryFn: getModels,
    staleTime: 30_000,
  });
}

export function useUsers() {
  return useQuery<UserSummary[], ApiError>({
    queryKey: qk.users(),
    queryFn: getUsers,
  });
}

export function useImages(user?: string, tier = "all", q?: string) {
  return useQuery<ImageList, ApiError>({
    queryKey: qk.images(user, tier, q),
    queryFn: () => getImages(user, tier, q),
    // A new filter keeps the current grid on screen while it loads.
    placeholderData: keepPreviousData,
  });
}

export function useImage(user: string | undefined, imageId: string | undefined) {
  return useQuery<ImageRecord, ApiError>({
    queryKey: [...qk.image(), user, imageId],
    queryFn: () => getImage(user as string, imageId as string),
    enabled: !!user && !!imageId,
    retry: (count, error) => !error.isNotFound && count < 2,
  });
}

/**
 * A short-lived link to show an image (thumbnail or detail view). Cached for
 * well under its lifetime, so a rendered `<img>` never points at an expired URL.
 */
export function useImageLink(record: ImageRecord | undefined, ttlSeconds = 900) {
  return useQuery<PresignedLink, ApiError>({
    queryKey: [...qk.image(), "link", record?.user, record?.image_id, record?.output_key],
    queryFn: () =>
      createImageLink(record?.user as string, record?.image_id as string, ttlSeconds),
    enabled: !!record,
    staleTime: Math.max(30, ttlSeconds - 120) * 1000,
  });
}

/** Everything a stored image appears in: lists, detail, users, the explorer. */
export function invalidateImageViews(qc: QueryClient) {
  qc.invalidateQueries({ queryKey: [...qk.all, "images"] });
  qc.invalidateQueries({ queryKey: qk.users() });
  qc.invalidateQueries({ queryKey: [...qk.all, "files"] });
  qc.invalidateQueries({ queryKey: qk.stats() });
}

/**
 * The /users counts are recomputed from every manifest, which takes seconds
 * with many users, so a lifecycle result is applied to the cached list first:
 * the counts agree with the result the moment it shows, and the invalidation
 * that follows replaces them with the server's numbers.
 */
function updateUsers(qc: QueryClient, update: (users: UserSummary[]) => UserSummary[]) {
  qc.setQueryData<UserSummary[]>(qk.users(), (users) => (users ? update(users) : users));
}

/** A real age run's moves, each from its user's recent count to the archive count. */
export function applyAgeResultToUsers(qc: QueryClient, result: AgeJobResult) {
  if (result.dry_run) return;
  const moved = new Map<string, number>();
  for (const m of result.moves) moved.set(m.user, (moved.get(m.user) ?? 0) + 1);
  updateUsers(qc, (users) =>
    users.map((u) => {
      const n = Math.min(moved.get(u.user) ?? 0, u.recent_count);
      return n ? { ...u, recent_count: u.recent_count - n, archive_count: u.archive_count + n } : u;
    }),
  );
}

/** A completed erase removes the user's manifest, so the user leaves the list. */
export function applyEraseToUsers(qc: QueryClient, user: string) {
  updateUsers(qc, (users) => users.filter((u) => u.user !== user));
}

/** One deleted image, off its user's totals and its tier's count. */
export function applyImageDeleteToUsers(
  qc: QueryClient,
  record: Pick<ImageRecord, "user" | "tier" | "size_bytes">,
) {
  const tierKey = record.tier === "archive" ? "archive_count" : "recent_count";
  updateUsers(qc, (users) =>
    users.map((u) =>
      u.user === record.user
        ? {
            ...u,
            image_count: Math.max(0, u.image_count - 1),
            [tierKey]: Math.max(0, u[tierKey] - 1),
            bytes_stored: Math.max(0, u.bytes_stored - record.size_bytes),
          }
        : u,
    ),
  );
}

// --- Jobs --------------------------------------------------------------------

export function useJobs() {
  return useQuery<GenerationJob[], ApiError>({
    queryKey: qk.jobs(),
    queryFn: getJobs,
    refetchInterval: (query) =>
      (query.state.data ?? []).some(isJobActive) ? JOB_POLL_MS * 2 : false,
  });
}

/** Poll one job until it finishes; on success the new images exist, so refresh the views. */
export function useJob(jobId: string | undefined) {
  const qc = useQueryClient();
  const query = useQuery<GenerationJob, ApiError>({
    queryKey: [...qk.job(), jobId],
    queryFn: () => getJob(jobId as string),
    enabled: !!jobId,
    refetchInterval: (q) => (isJobActive(q.state.data) || !q.state.data ? JOB_POLL_MS : false),
  });
  const status = query.data?.status;
  useEffect(() => {
    if (status === "succeeded") invalidateImageViews(qc);
    if (status === "succeeded" || status === "failed") {
      qc.invalidateQueries({ queryKey: qk.jobs() });
    }
  }, [qc, status]);
  return query;
}

// --- Mutations ---------------------------------------------------------------

export function useGenerateImages() {
  const qc = useQueryClient();
  return useMutation<GenerationJob, ApiError, GenerateImagesRequest>({
    mutationFn: generateImages,
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.jobs() }),
  });
}

export function useDeleteImage() {
  const qc = useQueryClient();
  return useMutation<unknown, ApiError, ImageRecord>({
    mutationFn: (record) => deleteImage(record.user, record.image_id),
    onSuccess: (_result, record) => {
      applyImageDeleteToUsers(qc, record);
      invalidateImageViews(qc);
    },
  });
}

/** A delivery link is minted per click (it expires), so it is a mutation, never cached. */
export function useCreateLink() {
  return useMutation<
    PresignedLink,
    ApiError,
    { user: string; imageId: string; expiresInSeconds: number }
  >({
    mutationFn: ({ user, imageId, expiresInSeconds }) =>
      createImageLink(user, imageId, expiresInSeconds),
  });
}

export function useAgeJob() {
  const qc = useQueryClient();
  return useMutation<AgeJobResult, ApiError, AgeJobRequest>({
    mutationFn: runAgeJob,
    onSuccess: (result) => {
      if (result.dry_run) return;
      applyAgeResultToUsers(qc, result);
      invalidateImageViews(qc);
    },
  });
}

/** Poll the running age job's counts; only while a real (non-dry) run is pending. */
export function useAgeProgress(enabled: boolean) {
  return useQuery<AgeProgress, ApiError>({
    queryKey: qk.ageProgress(),
    queryFn: getAgeProgress,
    enabled,
    refetchInterval: enabled ? JOB_POLL_MS : false,
    gcTime: 0,
  });
}

export function useEraseAudit(user?: string) {
  return useQuery<EraseAuditRecord[], ApiError>({
    queryKey: qk.eraseAudit(user),
    queryFn: () => getEraseAudit(user),
  });
}

export function useEraseUser() {
  const qc = useQueryClient();
  return useMutation<EraseResult, ApiError, { user: string; dryRun: boolean }>({
    mutationFn: ({ user, dryRun }) => eraseUser(user, dryRun),
    onSettled: (result, _error, { dryRun }) => {
      if (dryRun) return;
      if (result?.status === "completed") applyEraseToUsers(qc, result.user);
      invalidateImageViews(qc);
      qc.invalidateQueries({ queryKey: [...qk.all, "audit"] });
    },
  });
}
