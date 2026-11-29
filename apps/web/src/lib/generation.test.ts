import { describe, expect, it } from "vitest";

import type { GenerationJob, ModelInfo } from "@flux-generated-image-storage/shared";
import { activeModel, findActiveJob, isJobActive, jobStageText } from "./generation";

const job = (over: Partial<GenerationJob>): GenerationJob =>
  ({
    job_id: "j",
    user: "alice",
    prompt: "p",
    status: "queued",
    num_images: 2,
    stage: null,
    stage_detail: null,
    step: 0,
    total_steps: 4,
    image_ids: [],
    links: [],
    error: null,
    created_at: "2026-03-15T12:00:00Z",
    started_at: null,
    finished_at: null,
    ...over,
  }) as GenerationJob;

describe("generation helpers", () => {
  it("knows which jobs are active", () => {
    expect(isJobActive(job({ status: "running" }))).toBe(true);
    expect(isJobActive(job({ status: "succeeded" }))).toBe(false);
    expect(isJobActive(undefined)).toBe(false);
    const jobs = [job({ job_id: "a", status: "failed" }), job({ job_id: "b", status: "running" })];
    expect(findActiveJob(jobs)?.job_id).toBe("b");
  });

  it("describes each stage", () => {
    expect(jobStageText(job({})).label).toBe("Queued");
    expect(
      jobStageText(job({ status: "running", stage: "generating", step: 2 })).label,
    ).toBe("Generating: step 2 / 4");
    expect(jobStageText(job({ status: "running", stage: "loading" })).showProgress).toBe(false);
    expect(jobStageText(job({ status: "failed" })).label).toBe("Failed");
  });

  it("picks the active weights", () => {
    const models = [{ id: "bf16", active: false }, { id: "gguf-q8", active: true }] as ModelInfo[];
    expect(activeModel(models)?.id).toBe("gguf-q8");
  });
});
