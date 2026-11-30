import { describe, expect, it } from "vitest";

import type { AgeProgress } from "@flux-generated-image-storage/shared";
import { ageProgressText } from "./age-progress";

const progress = (over: Partial<AgeProgress>): AgeProgress =>
  ({
    running: true,
    dry_run: false,
    due: 0,
    moved: 0,
    failed: 0,
    current_user: null,
    started_at: null,
    finished_at: null,
    ...over,
  }) as AgeProgress;

describe("ageProgressText", () => {
  it("counts moves done out of the due images", () => {
    const t = ageProgressText(progress({ due: 3, moved: 1, current_user: "alice" }));
    expect(t.label).toBe("Moved 1 of 3 images");
    expect(t.percent).toBe(33);
    expect(t.detail).toContain("alice");
  });

  it("counts failures and has no percent before anything is due", () => {
    expect(ageProgressText(progress({ due: 2, moved: 1, failed: 1 })).label).toBe(
      "Moved 1 of 2 images, 1 failed",
    );
    expect(ageProgressText(progress({})).percent).toBeNull();
    expect(ageProgressText(undefined).label).toBe("Starting the age job");
  });
});
