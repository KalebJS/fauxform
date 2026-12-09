import { createFileRoute } from "@tanstack/react-router";

import { FieldsStep } from "@/components/steps/FieldsStep";
import { searchSchema } from "@/lib/search";

export const Route = createFileRoute("/fields")({
  validateSearch: searchSchema,
  component: FieldsStep,
});
