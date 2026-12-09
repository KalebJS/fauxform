import { createFileRoute } from "@tanstack/react-router";

import { RunStep } from "@/components/steps/RunStep";
import { searchSchema } from "@/lib/search";

export const Route = createFileRoute("/run")({
  validateSearch: searchSchema,
  component: RunStep,
});
