<!-- last_verified: 2026-11-29 -->
# Feature: Settings

## Purpose
Keep the few preferences this app genuinely uses: the theme, the default user for new images, and the default delivery link lifetime.

## Used By
- UI: `/settings` (`SettingsForm`); the Generate form reads the default user, the Get link dialog reads the default lifetime
- API: none. There is no account system
- Storage: `next-themes`' own key for Theme; `localStorage` (`<app slug>-preferences`) for the default user and link lifetime

## Core Functions
- `apps/web/src/lib/theme-preference.ts`: `THEME_OPTIONS`, `DEFAULT_THEME`, `normalizeTheme()`
- `apps/web/src/lib/preferences.ts`: `Preferences`, `PREFERENCES_DEFAULTS`, `LINK_TTL_OPTIONS`, `USER_ID_RE`, `loadPreferences()`, `savePreferences()`
- `apps/web/src/lib/settings-schema.ts`: validation rules and messages (zod)
- `apps/web/src/components/settings/settings-form.tsx`: the form (react-hook-form + zod, built from the shared UI primitives)

## Inputs
- `theme`: `light | dark | system`
- `defaultUser`: matches the API's user rule `^[a-z0-9][a-z0-9_-]{0,62}$` (default `demo-user`)
- `defaultLinkTtl`: 5 min, 15 min (default) or 1 h

## Outputs
- Theme applied via `setTheme()`; the other two written to `localStorage`
- Success toast, or a warning toast when the browser blocks storage (theme still changes)

## Flow
- The form opens pre-filled: theme from `next-themes`, the rest from `loadPreferences()`
- Save applies the theme and stores the rest; Generate and the Get link dialog read them the next time they open

## Edge Cases
- Corrupt or partial stored blob -> defaults field by field
- An invalid stored user id -> falls back to `demo-user`
- Storage blocked -> warning toast, no false success
- SSR / no `window` -> defaults

## UX States
- Loading: defaults for one frame, then the stored values
- Invalid: inline field errors

## Verification
- Test files: `apps/web/src/lib/preferences.test.ts`, `apps/web/src/lib/settings-schema.test.ts`, `apps/web/src/lib/theme-preference.test.ts`
- Focused verify command: `pnpm test:web`
- Default pre-PR verify command: `pnpm verify`
- Pass criteria: all green; a saved default user pre-fills Generate after a reload

## Related Docs
- [App Workflows](../app-workflows.md)
- [ARCHITECTURE.md](../../ARCHITECTURE.md)
