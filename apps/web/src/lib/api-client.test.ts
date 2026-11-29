import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  deleteFile,
  getDownloadUrl,
  getFile,
  getFileDetail,
  createImageLink,
  eraseUser,
  fillPath,
  getImages,
  getPreviewUrl,
} from "./api-client";

type FileKeyOperation = {
  call: (key: string) => Promise<unknown>;
  legacyPath: (key: string) => string;
  method: "GET" | "DELETE";
  name: string;
  path: string;
  unsafeFallbackKeys: { key: string }[];
};

const operations: FileKeyOperation[] = [
  {
    call: getFile,
    legacyPath: (key) => `/files/${encodeURIComponent(key)}`,
    method: "GET",
    name: "getFile",
    path: "/files-by-key/metadata",
    unsafeFallbackKeys: [
      "stats",
      "stats/activity",
      "payroll/download",
      "payroll/preview",
      "reports/download",
      "reports/preview",
      "../secret.txt",
      "flux/%2e%2e/secret.txt",
    ].map((key) => ({ key })),
  },
  {
    call: getDownloadUrl,
    legacyPath: (key) => `/files/${encodeURIComponent(key)}/download`,
    method: "GET",
    name: "getDownloadUrl",
    path: "/files-by-key/download",
    unsafeFallbackKeys: ["../secret.txt", "flux/%2e%2e/secret.txt"].map((key) => ({
      key,
    })),
  },
  {
    call: getPreviewUrl,
    legacyPath: (key) => `/files/${encodeURIComponent(key)}/preview`,
    method: "GET",
    name: "getPreviewUrl",
    path: "/files-by-key/preview",
    unsafeFallbackKeys: ["../secret.txt", "flux/%2e%2e/secret.txt"].map((key) => ({
      key,
    })),
  },
  {
    call: deleteFile,
    legacyPath: (key) => `/files/${encodeURIComponent(key)}`,
    method: "DELETE",
    name: "deleteFile",
    path: "/files-by-key",
    unsafeFallbackKeys: ["../secret.txt", "flux/%2e%2e/secret.txt"].map((key) => ({
      key,
    })),
  },
];

const keyCases = [
  "folder/file.txt",
  "folder/file #1?.txt",
  "folder/100% complete.txt",
  "../secret.txt",
  "flux/%2e%2e/secret.txt",
  "stats",
  "stats/activity",
  "tenant-a/reports/download",
  "tenant-a/reports/preview",
].map((key) => ({ key }));

const fetchMock = vi.fn<typeof fetch>();

function jsonResponse(body: unknown) {
  return new Response(JSON.stringify(body), {
    headers: { "Content-Type": "application/json" },
    status: 200,
  });
}

function errorResponse(status: number, detail: string) {
  return new Response(JSON.stringify({ detail }), {
    headers: { "Content-Type": "application/json" },
    status,
  });
}

function requestedPath(callIndex = 0) {
  const [input] = fetchMock.mock.calls[callIndex];
  const url = new URL(input as string);
  return `${url.pathname}${url.search}`;
}

async function expectEmptyKeyRejected(call: FileKeyOperation["call"]) {
  try {
    await call("");
    throw new Error("Expected empty key to reject");
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError);
    const apiError = error as ApiError;
    expect(apiError.message).toBe("File key is required");
    expect(apiError.status).toBe(400);
  }
}

beforeEach(() => {
  fetchMock.mockReset();
  fetchMock.mockResolvedValue(jsonResponse({}));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe.each(operations)(
  "$name",
  ({ call, legacyPath, method, path, unsafeFallbackKeys }) => {
    it.each(keyCases)("sends '$key' as a query parameter", async ({ key }) => {
      await call(key);

      expect(requestedPath()).toBe(`${path}?${new URLSearchParams({ key })}`);
      const init = fetchMock.mock.calls[0][1];
      expect(init?.method ?? "GET").toBe(method);
    });

    it("rejects empty keys before making a request", async () => {
      await expectEmptyKeyRejected(call);

      expect(fetchMock).not.toHaveBeenCalled();
    });

    it("falls back to the legacy route when the query route is unavailable", async () => {
      const key = "flux/report final.txt";
      fetchMock
        .mockResolvedValueOnce(errorResponse(404, "Not Found"))
        .mockResolvedValueOnce(jsonResponse({ key }));

      await call(key);

      expect(requestedPath(0)).toBe(`${path}?${new URLSearchParams({ key })}`);
      expect(requestedPath(1)).toBe(legacyPath(key));
      expect(fetchMock).toHaveBeenCalledTimes(2);
    });

    it("does not fall back when the current API reports a missing file", async () => {
      const key = "stats";
      fetchMock.mockResolvedValueOnce(errorResponse(404, "File not found"));

      await expect(call(key)).rejects.toMatchObject({
        message: "File not found",
        status: 404,
      });

      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    it.each(unsafeFallbackKeys)(
      "does not fall back for unsafe legacy path key '$key'",
      async ({ key }) => {
        fetchMock.mockResolvedValueOnce(errorResponse(404, "Not Found"));

        await expect(call(key)).rejects.toMatchObject({
          message: "Current API version required for this file key",
          status: 404,
        });

        expect(fetchMock).toHaveBeenCalledTimes(1);
      }
    );
  }
);

// getFileDetail is a new endpoint with NO legacy path fallback (an older backend
// wouldn't serve it under any route), so it's tested on its own rather than in
// the shared legacy-fallback harness above.
describe("getFileDetail", () => {
  it.each(keyCases)("sends '$key' as a query parameter", async ({ key }) => {
    await getFileDetail(key);

    expect(requestedPath()).toBe(
      `/files-by-key/detail?${new URLSearchParams({ key })}`
    );
    const init = fetchMock.mock.calls[0][1];
    expect(init?.method ?? "GET").toBe("GET");
  });

  it("rejects empty keys before making a request", async () => {
    await expectEmptyKeyRejected(getFileDetail);

    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("does not fall back on 404: it surfaces the error in one request", async () => {
    fetchMock.mockResolvedValueOnce(errorResponse(404, "Not Found"));

    await expect(getFileDetail("flux/gone.png")).rejects.toMatchObject({
      status: 404,
    });

    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("lifecycle calls", () => {
  it("encodes path parameters and refuses a missing one", () => {
    expect(fillPath("/users/{user}/images/{image_id}", { user: "a b", image_id: "x/y" })).toBe(
      "/users/a%20b/images/x%2Fy",
    );
    expect(() => fillPath("/users/{user}/erase", { user: "" })).toThrow(ApiError);
  });

  it("omits empty query parameters when listing images", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ items: [] }));
    await getImages(undefined, "archive", "");
    expect(String(fetchMock.mock.calls[0][0])).toMatch(/\/images\?tier=archive$/);
  });

  it("sends the link TTL and the erase dry-run flag as JSON bodies", async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse({ url: "https://signed" }));
    await createImageLink("alice", "20260315T120000Z-00000001", 300);
    const [linkUrl, linkInit] = fetchMock.mock.calls[0];
    expect(String(linkUrl)).toMatch(/\/users\/alice\/images\/20260315T120000Z-00000001\/link$/);
    expect(JSON.parse(String(linkInit?.body))).toEqual({ expires_in_seconds: 300 });

    fetchMock.mockResolvedValueOnce(jsonResponse({ status: "planned" }));
    await eraseUser("alice", true);
    const [, eraseInit] = fetchMock.mock.calls[1];
    expect(eraseInit?.method).toBe("POST");
    expect(JSON.parse(String(eraseInit?.body))).toEqual({ dry_run: true });
  });
});
