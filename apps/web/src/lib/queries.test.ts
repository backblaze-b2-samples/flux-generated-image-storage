import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it } from "vitest";
import {
  applyAgeResultToUsers,
  applyEraseToUsers,
  applyImageDeleteToUsers,
  dropDeletedFileFromCache,
  qk,
} from "@/lib/queries";
import type {
  AgeJobResult,
  ArchiveMove,
  FileMetadata,
  UserSummary,
} from "@flux-generated-image-storage/shared";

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

describe("user counts follow a lifecycle change before the refetch lands", () => {
  let qc: QueryClient;
  const summary = (user: string, recent: number, archive: number): UserSummary => ({
    user,
    image_count: recent + archive,
    recent_count: recent,
    archive_count: archive,
    bytes_stored: (recent + archive) * 100,
    manifest_key: `flux/manifests/${user}.jsonl`,
    last_generated_at: null,
  });
  const move = (user: string): ArchiveMove =>
    ({ user, image_id: "i", from_key: "a", to_key: "b", created_at: "2026-11-30T00:00:00Z" }) as ArchiveMove;

  beforeEach(() => {
    qc = new QueryClient();
    qc.setQueryData(qk.users(), [summary("alice", 3, 0), summary("bob", 1, 1)]);
  });

  it("moves each applied archive move from recent to archive", () => {
    applyAgeResultToUsers(qc, {
      dry_run: false,
      moves: [move("alice"), move("alice"), move("alice")],
    } as AgeJobResult);
    const [alice, bob] = qc.getQueryData<UserSummary[]>(qk.users())!;
    expect([alice.recent_count, alice.archive_count, alice.image_count]).toEqual([0, 3, 3]);
    expect([bob.recent_count, bob.archive_count]).toEqual([1, 1]);
  });

  it("leaves the counts alone for a dry run", () => {
    applyAgeResultToUsers(qc, { dry_run: true, moves: [move("alice")] } as AgeJobResult);
    expect(qc.getQueryData<UserSummary[]>(qk.users())![0].recent_count).toBe(3);
  });

  it("drops an erased user and counts one deleted image off its tier", () => {
    applyEraseToUsers(qc, "bob");
    expect(qc.getQueryData<UserSummary[]>(qk.users())!.map((u) => u.user)).toEqual(["alice"]);
    applyImageDeleteToUsers(qc, { user: "alice", tier: "recent", size_bytes: 100 });
    const [alice] = qc.getQueryData<UserSummary[]>(qk.users())!;
    expect([alice.recent_count, alice.image_count, alice.bytes_stored]).toEqual([2, 2, 200]);
  });

  it("is a no-op for an unseeded cache", () => {
    const empty = new QueryClient();
    applyAgeResultToUsers(empty, { dry_run: false, moves: [move("alice")] } as AgeJobResult);
    expect(empty.getQueryData(qk.users())).toBeUndefined();
  });
});
