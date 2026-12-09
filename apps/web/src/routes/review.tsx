import { createFileRoute } from "@tanstack/react-router";

import { ReviewStep } from "@/components/steps/ReviewStep";
import { searchSchema } from "@/lib/search";

export const Route = createFileRoute("/review")({
  validateSearch: searchSchema,
  component: ReviewStep,
});
