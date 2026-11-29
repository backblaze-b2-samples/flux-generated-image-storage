import { z } from "zod";

import { LINK_TTL_OPTIONS, USER_ID_RE } from "@/lib/preferences";
import { THEME_OPTIONS } from "@/lib/theme-preference";

/**
 * Validation for the Settings form (`components/settings/settings-form.tsx`).
 *
 * Kept outside the component so the rules and their user-facing messages are
 * unit-tested without rendering the form. See `docs/features/settings.md`.
 * The link lifetime is a string because the Select binds strings.
 */
export const settingsSchema = z.object({
  theme: z.enum(THEME_OPTIONS),
  defaultUser: z
    .string()
    .regex(
      USER_ID_RE,
      "Use lowercase letters, digits, '_' and '-', starting with a letter or digit"
    ),
  defaultLinkTtl: z.enum(
    LINK_TTL_OPTIONS.map((o) => String(o.seconds)) as [string, ...string[]]
  ),
});

export type SettingsValues = z.infer<typeof settingsSchema>;
