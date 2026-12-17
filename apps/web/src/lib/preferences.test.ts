import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  PREFERENCES_DEFAULTS,
  PREFERENCES_STORAGE_KEY,
  USER_ID_RE,
  linkTtlLabel,
  loadPreferences,
  savePreferences,
} from "./preferences";

// jsdom is not the default test environment here, so stand up a minimal
// localStorage-backed `window` for the persistence round-trip.
function installStorage() {
  const store: Record<string, string> = {};
  vi.stubGlobal("window", {
    localStorage: {
      getItem: (k: string) => (k in store ? store[k] : null),
      setItem: (k: string, v: string) => {
        store[k] = v;
      },
    },
  });
}

describe("preferences", () => {
  beforeEach(installStorage);
  afterEach(() => vi.unstubAllGlobals());

  it("returns defaults during SSR", () => {
    vi.unstubAllGlobals();
    expect(loadPreferences()).toEqual(PREFERENCES_DEFAULTS);
    expect(savePreferences(PREFERENCES_DEFAULTS)).toBe(false);
  });

  it("round-trips through localStorage", () => {
    expect(savePreferences({ defaultUser: "alice", defaultLinkTtl: 300 })).toBe(true);
    expect(loadPreferences()).toEqual({ defaultUser: "alice", defaultLinkTtl: 300 });
  });

  it("falls back field by field on bad data", () => {
    window.localStorage.setItem(
      PREFERENCES_STORAGE_KEY,
      JSON.stringify({ defaultUser: "Not Valid", defaultLinkTtl: 900 }),
    );
    expect(loadPreferences()).toEqual({ ...PREFERENCES_DEFAULTS, defaultLinkTtl: 900 });
    window.localStorage.setItem(PREFERENCES_STORAGE_KEY, "{broken");
    expect(loadPreferences()).toEqual(PREFERENCES_DEFAULTS);
  });

  it("matches the API's user rule and labels TTLs", () => {
    expect(USER_ID_RE.test("user_1-a")).toBe(true);
    expect(USER_ID_RE.test("-a")).toBe(false);
    expect(linkTtlLabel(3600)).toBe("1 h");
  });
});
