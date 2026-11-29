import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it } from "vitest";
import { dropDeletedFileFromCache, qk } from "@/lib/queries";
import type { FileMetadata } from "@flux-generated-image-storage/shared";

function file(key: string): FileMetadata {
  return {
    key,
    filename: key.split("/").pop() ?? key,
    folder: "flux/",
    size_bytes: 10,
    size_human: "10 B",
    content_type: "text/plain",
    uploaded_at: "2026-07-28T00:00:00Z",
    url: null,
  };
}

describe("dropDeletedFileFromCache", () => {
  let qc: QueryClient;

  beforeEach(() => {
    qc = new QueryClient();
  });

  it("removes the deleted row from the default list", () => {
    qc.setQueryData(qk.files(), [file("flux/a.txt"), file("flux/b.txt")]);

    dropDeletedFileFromCache(qc, "flux/a.txt");

    expect(qc.getQueryData<FileMetadata[]>(qk.files())).toEqual([
      file("flux/b.txt"),
    ]);
  });

  it("removes it from every cached prefix/limit variant", () => {
    qc.setQueryData(qk.files(), [file("flux/a.txt")]);
    qc.setQueryData(qk.files("flux/", 100), [file("flux/a.txt")]);
    qc.setQueryData(qk.files("", 25), [file("flux/a.txt")]);

    dropDeletedFileFromCache(qc, "flux/a.txt");

    expect(qc.getQueryData<FileMetadata[]>(qk.files())).toEqual([]);
    expect(qc.getQueryData<FileMetadata[]>(qk.files("flux/", 100))).toEqual(
      [],
    );
    expect(qc.getQueryData<FileMetadata[]>(qk.files("", 25))).toEqual([]);
  });

  it("evicts the deleted key's presigned URL and detail so Preview can't 404", () => {
    qc.setQueryData(qk.preview("flux/a.txt"), { url: "https://signed" });
    qc.setQueryData(qk.detail("flux/a.txt"), { md5: "abc" });

    dropDeletedFileFromCache(qc, "flux/a.txt");

    expect(qc.getQueryData(qk.preview("flux/a.txt"))).toBeUndefined();
    expect(qc.getQueryData(qk.detail("flux/a.txt"))).toBeUndefined();
  });

  it("leaves other files' cached previews alone", () => {
    qc.setQueryData(qk.preview("flux/b.txt"), { url: "https://signed-b" });

    dropDeletedFileFromCache(qc, "flux/a.txt");

    expect(qc.getQueryData(qk.preview("flux/b.txt"))).toEqual({
      url: "https://signed-b",
    });
  });

  it("does not touch the stats cache", () => {
    qc.setQueryData(qk.stats(), { total_files: 2 });

    dropDeletedFileFromCache(qc, "flux/a.txt");

    expect(qc.getQueryData(qk.stats())).toEqual({ total_files: 2 });
  });

  it("is a no-op for an unseeded cache", () => {
    expect(() =>
      dropDeletedFileFromCache(qc, "flux/missing.txt"),
    ).not.toThrow();
    expect(qc.getQueryData(qk.files())).toBeUndefined();
  });
});
