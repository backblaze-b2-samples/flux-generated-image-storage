import type { AgeProgress } from "@flux-generated-image-storage/shared";

/**
 * Copy for a real age run while it is still running. The run is one request
 * that takes seconds per image, so the page polls `GET /age/progress` and
 * shows the moves finished so far. Pure on purpose, so it is unit-testable.
 */
export interface AgeProgressText {
  label: string;
  detail?: string;
  /** 0-100, or null before any image is known to be due. */
  percent: number | null;
}

export function ageProgressText(progress: AgeProgress | undefined): AgeProgressText {
  if (!progress || !progress.running) return { label: "Starting the age job", percent: null };
  const { due, moved, failed } = progress;
  const failedText = failed > 0 ? `, ${failed} failed` : "";
  const label =
    due > 0 ? `Moved ${moved} of ${due} image${due === 1 ? "" : "s"}${failedText}` : "Finding images due to move";
  const detail = progress.current_user
    ? `Working on ${progress.current_user}: copy, verify, rewrite the manifest, then delete the recent copy.`
    : undefined;
  return { label, detail, percent: due > 0 ? Math.round(((moved + failed) / due) * 100) : null };
}
