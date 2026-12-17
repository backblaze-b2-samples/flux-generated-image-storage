/**
 * Browser-local preferences that the app genuinely uses:
 * - `defaultUser` pre-fills the user on the Generate form;
 * - `defaultLinkTtl` pre-selects the lifetime in the delivery link dialog.
 *
 * Stored in `localStorage` (there is no account system). Theme is NOT here: it
 * is owned by `next-themes` (see `theme-preference.ts`).
 */

import { APP_SLUG } from "@/lib/app-config";

/** Delivery link lifetimes the UI offers, in seconds (the API clamps to 60..3600). */
export const LINK_TTL_OPTIONS = [
  { seconds: 300, label: "5 min" },
  { seconds: 900, label: "15 min" },
  { seconds: 3600, label: "1 h" },
] as const;

export type LinkTtlSeconds = (typeof LINK_TTL_OPTIONS)[number]["seconds"];

/** Same rule as the API's user ids: `^[a-z0-9][a-z0-9_-]{0,62}$`. */
export const USER_ID_RE = /^[a-z0-9][a-z0-9_-]{0,62}$/;

export interface Preferences {
  defaultUser: string;
  defaultLinkTtl: LinkTtlSeconds;
}

export const PREFERENCES_DEFAULTS: Preferences = {
  defaultUser: "demo-user",
  defaultLinkTtl: 900,
};

/** Namespaced by app slug so two of these apps on one origin cannot collide. */
export const PREFERENCES_STORAGE_KEY = `${APP_SLUG}-preferences`;

export function isLinkTtl(value: unknown): value is LinkTtlSeconds {
  return LINK_TTL_OPTIONS.some((o) => o.seconds === value);
}

export function linkTtlLabel(seconds: number): string {
  return LINK_TTL_OPTIONS.find((o) => o.seconds === seconds)?.label ?? `${seconds} s`;
}

/**
 * Read stored preferences, falling back field by field on a missing, corrupt or
 * partial blob. SSR-safe: returns the defaults when there is no `window`.
 */
export function loadPreferences(): Preferences {
  if (typeof window === "undefined") return { ...PREFERENCES_DEFAULTS };
  let stored: unknown;
  try {
    const raw = window.localStorage.getItem(PREFERENCES_STORAGE_KEY);
    if (!raw) return { ...PREFERENCES_DEFAULTS };
    stored = JSON.parse(raw);
  } catch {
    return { ...PREFERENCES_DEFAULTS };
  }
  if (typeof stored !== "object" || stored === null) return { ...PREFERENCES_DEFAULTS };
  const s = stored as Record<string, unknown>;
  return {
    defaultUser:
      typeof s.defaultUser === "string" && USER_ID_RE.test(s.defaultUser)
        ? s.defaultUser
        : PREFERENCES_DEFAULTS.defaultUser,
    defaultLinkTtl: isLinkTtl(s.defaultLinkTtl)
      ? s.defaultLinkTtl
      : PREFERENCES_DEFAULTS.defaultLinkTtl,
  };
}

/** Persist preferences. Returns false when storage is unavailable or blocked. */
export function savePreferences(values: Preferences): boolean {
  if (typeof window === "undefined") return false;
  try {
    window.localStorage.setItem(PREFERENCES_STORAGE_KEY, JSON.stringify(values));
    return true;
  } catch {
    return false;
  }
}
