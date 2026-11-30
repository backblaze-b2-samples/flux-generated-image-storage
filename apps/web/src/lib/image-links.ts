import type { ImageRecord } from "@flux-generated-image-storage/shared";

/**
 * URL helpers shared by the Library, image detail, Archive and Generate screens.
 *
 * "Use these settings" on an image opens /generate pre-filled from its manifest
 * entry: it creates a new image and never edits the old one (an image's
 * prompt, seed, model and revision are its provenance).
 */

export const STEP_OPTIONS = [1, 2, 3, 4] as const;
export const BATCH_OPTIONS = [1, 2, 3, 4] as const;

export function imageHref(user: string, imageId: string): string {
  return `/image?${new URLSearchParams({ user, id: imageId })}`;
}

/** The Library, filtered to one user when given. */
export function libraryHref(user?: string): string {
  return user ? `/?${new URLSearchParams({ user })}` : "/";
}

/**
 * How the image page reads a failed load: a 404 is permanent (the image was
 * deleted or erased), so Retry cannot help and only the way back is offered.
 */
export function imageLoadFailure(error: { isNotFound?: boolean } | null | undefined): {
  title: string;
  retry: boolean;
} {
  return error?.isNotFound
    ? { title: "Image not found", retry: false }
    : { title: "Couldn't load the image", retry: true };
}

export interface GenerateDefaults {
  user?: string;
  prompt?: string;
  seed?: string;
  resolution?: string;
  num_inference_steps?: string;
}

const GENERATE_FIELDS: (keyof GenerateDefaults)[] = [
  "user",
  "prompt",
  "seed",
  "resolution",
  "num_inference_steps",
];

/** Resolution preset name for an image's size, if one matches. */
export function resolutionName(
  record: Pick<ImageRecord, "width" | "height">,
  presets: { name: string; width: number; height: number }[],
): string | undefined {
  return presets.find((p) => p.width === record.width && p.height === record.height)?.name;
}

export function generateHrefFromImage(record: ImageRecord, resolution?: string): string {
  const params = new URLSearchParams({
    user: record.user,
    prompt: record.prompt,
    seed: String(record.seed),
    num_inference_steps: String(record.num_inference_steps),
  });
  if (resolution) params.set("resolution", resolution);
  return `/generate?${params}`;
}

export function readGenerateDefaults(params: URLSearchParams): GenerateDefaults {
  const out: GenerateDefaults = {};
  for (const field of GENERATE_FIELDS) {
    const value = params.get(field);
    if (value !== null) out[field] = value;
  }
  return out;
}

/** The Archive page with "Older than" set to the image's age, so the dry run includes it. */
export function archiveHrefForImage(
  record: Pick<ImageRecord, "user" | "created_at">,
  now: Date = new Date(),
): string {
  const days = Math.max(0, Math.floor((now.getTime() - new Date(record.created_at).getTime()) / 86_400_000));
  return `/archive?${new URLSearchParams({ user: record.user, days: String(days) })}`;
}
