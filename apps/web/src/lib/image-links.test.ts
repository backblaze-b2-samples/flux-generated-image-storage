import { describe, expect, it } from "vitest";

import type { ImageRecord } from "@flux-generated-image-storage/shared";
import {
  archiveHrefForImage,
  generateHrefFromImage,
  imageHref,
  imageLoadFailure,
  libraryHref,
  readGenerateDefaults,
  resolutionName,
} from "./image-links";

const record = {
  user: "alice",
  image_id: "20260315T120000Z-00000001",
  prompt: "a teapot & cup",
  seed: 42,
  num_inference_steps: 4,
  width: 768,
  height: 768,
  created_at: "2026-03-10T12:00:00Z",
} as ImageRecord;

describe("image links", () => {
  it("builds the detail URL", () => {
    expect(imageHref("alice", record.image_id)).toBe(
      "/image?user=alice&id=20260315T120000Z-00000001",
    );
  });

  it("round-trips 'Use these settings' through the URL", () => {
    const href = generateHrefFromImage(record, "768");
    const params = new URL(href, "http://x").searchParams;
    expect(readGenerateDefaults(params)).toEqual({
      user: "alice",
      prompt: "a teapot & cup",
      seed: "42",
      num_inference_steps: "4",
      resolution: "768",
    });
  });

  it("maps sizes to presets", () => {
    expect(resolutionName(record, [{ name: "768", width: 768, height: 768 }])).toBe("768");
    expect(resolutionName({ width: 1, height: 1 }, [])).toBeUndefined();
  });

  it("opens the archive dry run at the image's age", () => {
    expect(archiveHrefForImage(record, new Date("2026-03-15T13:00:00Z"))).toBe(
      "/archive?user=alice&days=5",
    );
  });

  it("links the Library filtered to one user", () => {
    expect(libraryHref("alice")).toBe("/?user=alice");
    expect(libraryHref()).toBe("/");
  });

  it("offers Retry only for an error that can pass", () => {
    expect(imageLoadFailure({ isNotFound: true })).toEqual({ title: "Image not found", retry: false });
    expect(imageLoadFailure({ isNotFound: false })).toEqual({
      title: "Couldn't load the image",
      retry: true,
    });
    expect(imageLoadFailure(null).retry).toBe(true);
  });
});
