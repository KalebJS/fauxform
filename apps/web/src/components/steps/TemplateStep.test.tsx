import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useSearch: () => ({ pdf: "/tmp/reference.pdf" }),
}));

vi.mock("@/state/config", () => ({
  useConfig: () => ({
    raw: {
      version: 1,
      name: "legacy",
      reference: { pdf: "/tmp/reference.pdf", page: 2, dpi: 150 },
      defaults: {},
      recognition: { rules: [] },
      fields: [],
    },
    fields: [{ name: "holder", page: 1, kind: "text", box: [0, 0, 10, 10] }],
    isV2: false,
    pageTypes: [["page_1", 2]],
    configPath: "/tmp/config.yaml",
    updateRecognition: vi.fn(),
    updatePreprocess: vi.fn(),
    updatePii: vi.fn(),
  }),
}));

import { TemplateStep } from "./TemplateStep";

describe("TemplateStep", () => {
  it("counts v1 fields by their target page, not the reference page", () => {
    render(<TemplateStep />);

    expect(screen.getByText("1 fields")).toBeInTheDocument();
  });
});
