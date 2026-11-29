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

/** The registry entry FLUX_QUANT resolves to on the API's device. */
export function activeModel(models: ModelInfo[]): ModelInfo | undefined {
  return models.find((m) => m.active);
}

export interface JobStageText {
  label: string;
  detail?: string;
  /** Only step-based stages have a meaningful percentage. */
  showProgress: boolean;
}

export function jobStageText(
  job: Pick<GenerationJob, "status" | "stage" | "stage_detail" | "step" | "total_steps">,
): JobStageText {
  const detail = job.stage_detail ?? undefined;
  if (job.status === "queued") {
    return { label: "Queued", detail: "Waiting for the GPU (one job at a time).", showProgress: false };
  }
  if (job.status !== "running") {
    return { label: job.status === "succeeded" ? "Succeeded" : "Failed", showProgress: true };
  }
  switch (job.stage) {
    case "loading":
      return { label: "Loading model", detail, showProgress: false };
    case "saving":
      return { label: "Saving to B2", detail, showProgress: true };
    case "generating":
      return { label: `Generating: step ${job.step} / ${job.total_steps}`, showProgress: true };
    default:
      return { label: "Starting", showProgress: false };
  }
}
