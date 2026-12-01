import { z } from "zod";

// Runtime validation of responses. The generated OpenAPI types only check
// code at compile time; the network can return anything.
export const healthSchema = z.object({ status: z.literal("ok") });

export const appInfoSchema = z.object({
  min_app_version: z
    .string()
    .regex(/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/),
  apk_url: z.string().nullable(),
});

export type Health = z.infer<typeof healthSchema>;
export type AppInfo = z.infer<typeof appInfoSchema>;
