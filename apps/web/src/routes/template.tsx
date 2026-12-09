import { createFileRoute } from "@tanstack/react-router";

import { TemplateStep } from "@/components/steps/TemplateStep";
import { searchSchema } from "@/lib/search";

export const Route = createFileRoute("/template")({
  validateSearch: searchSchema,
  component: TemplateStep,
});
