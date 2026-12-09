import { createFileRoute } from "@tanstack/react-router";

import { DocumentStep } from "@/components/steps/DocumentStep";
import { searchSchema } from "@/lib/search";

export const Route = createFileRoute("/document")({
  validateSearch: searchSchema,
  component: DocumentStep,
});
