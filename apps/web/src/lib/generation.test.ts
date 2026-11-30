import { describe, expect, it } from "vitest";

import type { GenerationJob, ModelInfo } from "@flux-generated-image-storage/shared";
import {
  activeModel,
  findActiveJob,
  formatElapsed,
  isJobActive,
  jobPercent,
  jobStageText,
  jobToShow,
  progressUnitKey,
} from "./generation";

const job = (over: Partial<GenerationJob>): GenerationJob =>
  ({
    job_id: "j",
    user: "alice",
    prompt: "p",
    status: "queued",
    num_images: 2,
    stage: null,
    stage_detail: null,
    stage_done: null,
    stage_total: null,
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
    ).toBe("Generating: step 3 / 4");
    expect(jobStageText(job({ status: "running", stage: "loading" })).showProgress).toBe(false);
    expect(jobStageText(job({ status: "failed" })).label).toBe("Failed");
  });

  it("picks the active weights", () => {
    const models = [{ id: "bf16", active: false }, { id: "gguf-q8", active: true }] as ModelInfo[];
    expect(activeModel(models)?.id).toBe("gguf-q8");
  });

  it("shows the newest active job, else the newest finished one", () => {
    const done = job({ job_id: "done", status: "succeeded" });
    const older = job({ job_id: "older", status: "failed" });
    expect(jobToShow([done, older])?.job_id).toBe("done");
    expect(jobToShow([done, job({ job_id: "run", status: "running" })])?.job_id).toBe("run");
    expect(jobToShow([])).toBeUndefined();
  });

  it("keeps the bar below 100% until every post-denoise stage is done", () => {
    const last = jobPercent(job({ status: "running", stage: "generating", step: 4 }));
    const decoding = jobPercent(job({ status: "running", stage: "decoding", step: 4 }));
    const upload1 = jobPercent(
      job({ status: "running", stage: "saving", step: 4, stage_done: 0, stage_total: 3 }),
    );
    const manifest = jobPercent(
      job({ status: "running", stage: "saving", step: 4, stage_done: 2, stage_total: 3 }),
    );
    // The last step and the decode start are reported together: same value.
    expect(last).toBeLessThanOrEqual(decoding!);
    expect(decoding).toBeLessThan(upload1!);
    expect(upload1).toBeLessThan(manifest!);
    expect(manifest).toBeLessThan(100);
    expect(jobPercent(job({ status: "succeeded", step: 4 }))).toBe(100);
    expect(jobPercent(job({ status: "queued" }))).toBeNull();
  });

  it("gives model loading and the post-denoise stages their own text", () => {
    const loading = jobStageText(
      job({ status: "running", stage: "loading", stage_done: 1, stage_total: 3, stage_detail: "x" }),
    );
    expect(loading.label).toBe("Loading model: part 2 of 3");
    expect(loading.showProgress).toBe(true);
    // Loading owns the first half of a job that loads the model.
    expect(jobPercent(job({ status: "running", stage: "loading", stage_done: 1, stage_total: 4, loaded_model: true }))).toBe(13);
    expect(jobStageText(job({ status: "running", stage: "encoding" })).label).toBe("Encoding the prompt");
    expect(jobStageText(job({ status: "running", stage: "decoding", step: 4 })).label).toBe(
      "Decoding images",
    );
    expect(
      jobStageText(job({ status: "running", stage: "saving", stage_done: 1, stage_total: 3 })).label,
    ).toBe("Saving to B2");
  });

  it("never moves the bar backwards across a job that loads the model", () => {
    const run = (over: Partial<GenerationJob>) =>
      jobPercent(job({ status: "running", loaded_model: true, ...over }))!;
    const sequence = [
      run({ stage: "loading", stage_done: 0, stage_total: 6 }),
      run({ stage: "loading", stage_done: 2, stage_total: 6 }),
      run({ stage: "loading", stage_done: 5, stage_total: 6 }),
      run({ stage: "encoding" }),
      run({ stage: "generating", step: 1 }),
      run({ stage: "generating", step: 3 }),
      run({ stage: "decoding", step: 4 }),
      run({ stage: "saving", step: 4, stage_done: 0, stage_total: 3 }),
      run({ stage: "saving", step: 4, stage_done: 2, stage_total: 3 }),
      jobPercent(job({ status: "succeeded", loaded_model: true, step: 4 }))!,
    ];
    for (let i = 1; i < sequence.length; i++) expect(sequence[i]).toBeGreaterThan(sequence[i - 1]);
    expect(sequence[0]).toBe(0);
    expect(sequence.at(-1)).toBe(100);
    // A job on an already-loaded model uses the whole bar for generation.
    expect(jobPercent(job({ status: "running", stage: "encoding" }))).toBe(0);
  });

  it("labels the denoising step in flight, from step 1 as soon as encoding ends", () => {
    const gen = (step: number) => jobStageText(job({ status: "running", stage: "generating", step })).label;
    expect(gen(0)).toBe("Generating: step 1 / 4");
    expect(gen(3)).toBe("Generating: step 4 / 4");
    expect(gen(4)).toBe("Generating: step 4 / 4");
  });

  it("creeps within a long stage but stays below where the next one starts", () => {
    const at = (over: Partial<GenerationJob>, ms: number) =>
      jobPercent(job({ status: "running", ...over }), ms)!;
    const cases: [Partial<GenerationJob>, Partial<GenerationJob>][] = [
      [{ stage: "encoding" }, { stage: "generating", step: 0 }],
      [{ stage: "generating", step: 0 }, { stage: "generating", step: 1 }],
      [{ stage: "decoding", step: 4 }, { stage: "saving", step: 4, stage_done: 0, stage_total: 5 }],
      [
        { stage: "loading", stage_done: 0, stage_total: 6, loaded_model: true },
        { stage: "loading", stage_done: 1, stage_total: 6, loaded_model: true },
      ],
      [
        { stage: "loading", stage_done: 5, stage_total: 6, loaded_model: true },
        { stage: "encoding", loaded_model: true },
      ],
    ];
    for (const [current, next] of cases) {
      const start = at(current, 0);
      const later = at(current, 25_000);
      const muchLater = at(current, 600_000);
      expect(later).toBeGreaterThan(start);
      expect(muchLater).toBeGreaterThanOrEqual(later);
      expect(muchLater).toBeLessThan(at(next, 0));
    }
    // Elapsed time never moves a finished job.
    expect(jobPercent(job({ status: "succeeded" }), 60_000)).toBe(100);
  });

  it("starts a new creep only when the reported unit of work changes", () => {
    const key = (over: Partial<GenerationJob>) => progressUnitKey(job({ status: "running", ...over }));
    expect(key({ stage: "generating", step: 1, stage_detail: "a" })).toBe(
      key({ stage: "generating", step: 1, stage_detail: "b" }),
    );
    expect(key({ stage: "generating", step: 1 })).not.toBe(key({ stage: "generating", step: 2 }));
    expect(key({ stage: "loading", stage_done: 1, stage_total: 6 })).not.toBe(
      key({ stage: "loading", stage_done: 2, stage_total: 6 }),
    );
  });

  it("formats how long a job has been running", () => {
    const start = "2026-03-15T12:00:00Z";
    expect(formatElapsed(start, Date.parse(start) + 4_400)).toBe("4s");
    expect(formatElapsed(start, Date.parse(start) + 83_000)).toBe("1m 23s");
    expect(formatElapsed(start, Date.parse(start) - 1_000)).toBe("0s");
    expect(formatElapsed(null, Date.now())).toBeNull();
  });
});
