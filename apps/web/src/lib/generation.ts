import type { GenerationJob, ModelInfo } from "@flux-generated-image-storage/shared";

/**
 * Pure helpers for the Generate screen: job polling, which running job a page
 * re-attaches to, how a job's stage reads, and which weights this API runs.
 */

/** How often a running job is polled. */
export const JOB_POLL_MS = 1000;

export function isJobActive(job: Pick<GenerationJob, "status"> | undefined): boolean {
  return job?.status === "queued" || job?.status === "running";
}

/** The newest queued or running job (the API lists jobs newest first). */
export function findActiveJob(jobs: GenerationJob[]): GenerationJob | undefined {
  return jobs.find(isJobActive);
}

/**
 * The job the Current job card shows when the page did not just queue one:
 * the newest active job, else the newest finished one, so a result made
 * before navigating away is still on screen when the user comes back.
 */
export function jobToShow(jobs: GenerationJob[]): GenerationJob | undefined {
  return findActiveJob(jobs) ?? jobs[0];
}

/** The registry entry FLUX_QUANT resolves to on the API's device. */
export function activeModel(models: ModelInfo[]): ModelInfo | undefined {
  return models.find((m) => m.active);
}

export interface JobStageText {
  label: string;
  detail?: string;
  /** Whether `jobPercent` has a meaningful value for this stage. */
  showProgress: boolean;
}

type ProgressFields = Pick<
  GenerationJob,
  | "status"
  | "stage"
  | "stage_detail"
  | "stage_done"
  | "stage_total"
  | "step"
  | "total_steps"
  | "loaded_model"
>;

/**
 * Share of a generation's bar each stage owns once the model is loaded. Most
 * of a run is denoising, but decode and the uploads take real time too, so the
 * bar only reaches 100 when the job has succeeded.
 */
const BAR = {
  encoding: [0, 10],
  generating: [10, 75],
  decoding: [75, 85],
  saving: [85, 100],
} as const satisfies Record<string, readonly [number, number]>;

/**
 * Share of the bar model loading owns, on the job that loads the model (the
 * first one after the API starts). The generation stages are scaled into the
 * rest, so the bar is one scale for the whole job and never moves backwards.
 */
const LOAD_SHARE = 50;

/**
 * Within one reported unit of work (a load part, a denoising step, an upload)
 * the bar creeps from the unit's start toward its end, so a long unit never
 * freezes it. The creep slows as it goes and stops short of the end: the bar
 * reaches the next unit's start only when the API reports that unit.
 */
const CREEP_TAU_MS = 10_000;
const CREEP_MAX = 0.9;

function creep(elapsedMs: number): number {
  return elapsedMs > 0 ? CREEP_MAX * (1 - Math.exp(-elapsedMs / CREEP_TAU_MS)) : 0;
}

/** [start, end] of the unit `done` of `total` inside the band [from, to]. */
function unitInBand(from: number, to: number, done: number | null | undefined, total: number | null | undefined): [number, number] {
  const n = total && total > 0 ? total : 1;
  const d = Math.min(done ?? 0, n);
  return [from + ((to - from) * d) / n, from + ((to - from) * Math.min(d + 1, n)) / n];
}

/** The current unit on the generation scale (0-100), or null outside those stages. */
function generationUnit(job: ProgressFields): [number, number] | null {
  switch (job.stage) {
    case "encoding":
    case "decoding":
      // No count inside these stages: the whole band is one unit.
      return [...BAR[job.stage]];
    case "generating":
      return unitInBand(...BAR.generating, job.step, job.total_steps);
    case "saving":
      return unitInBand(...BAR.saving, job.stage_done, job.stage_total);
    default:
      return null;
  }
}

/** The current unit on the whole bar (0-100), or null when it has none. */
function barUnit(job: ProgressFields): [number, number] | null {
  if (job.stage === "loading") {
    return job.stage_total ? unitInBand(0, LOAD_SHARE, job.stage_done, job.stage_total) : null;
  }
  const unit = generationUnit(job);
  if (!unit || !job.loaded_model) return unit;
  const scale = (pct: number) => LOAD_SHARE + ((100 - LOAD_SHARE) * pct) / 100;
  return [scale(unit[0]), scale(unit[1])];
}

/**
 * What identifies the unit of work a running job is on: the bar's creep
 * restarts when this changes, and only then (a new detail line alone does not).
 */
export function progressUnitKey(job: ProgressFields): string {
  return [job.status, job.stage, job.stage_done, job.stage_total, job.step].join("|");
}

/**
 * The progress bar value (0-100) for a job, or null when it has none. On the
 * job that loads the model, loading (parts done so far) fills the first
 * LOAD_SHARE and generation the rest; otherwise generation fills the bar.
 * `unitElapsedMs` is how long the job has been on its current unit (see
 * `progressUnitKey`); it moves the bar within that unit, never past it.
 */
export function jobPercent(job: ProgressFields, unitElapsedMs = 0): number | null {
  if (job.status === "succeeded") return 100;
  if (job.status !== "running") return null;
  const unit = barUnit(job);
  if (!unit) return null;
  const [from, to] = unit;
  const start = Math.round(from);
  const value = Math.round(from + (to - from) * creep(unitElapsedMs));
  // Rounding must not land the creep on the next unit's start.
  return Math.max(start, Math.min(value, Math.round(to) - 1));
}

/** "1m 23s" since `startedAt`, or null before the job starts. */
export function formatElapsed(startedAt: string | null | undefined, now: number): string | null {
  if (!startedAt) return null;
  const seconds = Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000));
  const minutes = Math.floor(seconds / 60);
  return minutes > 0 ? `${minutes}m ${seconds % 60}s` : `${seconds}s`;
}

export function jobStageText(job: ProgressFields): JobStageText {
  const detail = job.stage_detail ?? undefined;
  if (job.status === "queued") {
    return { label: "Queued", detail: "Waiting for the GPU (one job at a time).", showProgress: false };
  }
  if (job.status !== "running") {
    const succeeded = job.status === "succeeded";
    return { label: succeeded ? "Succeeded" : "Failed", showProgress: succeeded };
  }
  switch (job.stage) {
    case "loading": {
      const counted = !!job.stage_total;
      const label = counted
        ? `Loading model: part ${Math.min((job.stage_done ?? 0) + 1, job.stage_total!)} of ${job.stage_total}`
        : "Loading model";
      return { label, detail, showProgress: counted };
    }
    case "encoding":
      return { label: "Encoding the prompt", detail, showProgress: true };
    case "generating":
      // The step in flight: step 0 is reported as soon as the prompt is encoded.
      return {
        label: `Generating: step ${Math.min((job.step ?? 0) + 1, job.total_steps)} / ${job.total_steps}`,
        showProgress: true,
      };
    case "decoding":
      return { label: "Decoding images", detail, showProgress: true };
    case "saving":
      return { label: "Saving to B2", detail, showProgress: true };
    default:
      return { label: "Starting", showProgress: false };
  }
}
