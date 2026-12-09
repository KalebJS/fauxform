import { z } from "zod";

export const searchSchema = z.object({
  config: z.string().optional().catch(undefined),
  pdf: z.string().optional().catch(undefined),
  page: z.coerce.number().int().min(1).optional().catch(undefined),
  pageType: z.string().optional().catch(undefined),
  out: z.string().optional().catch(undefined),
  mode: z.enum(["fields", "pages", "pii"]).optional().catch(undefined),
  doc: z.coerce.number().int().min(0).optional().catch(undefined),
});

export type Search = z.infer<typeof searchSchema>;

export const defaultSearch: Search = {};
