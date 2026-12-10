import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useSearch: () => ({ pdf: "/tmp/reference.pdf" }),
}));

vi.mock("@/state/config", () => ({
  useConfig: () => ({
    raw: {
      version: 2,
      name: "statement",
      reference: {
        pdf: "/tmp/reference.pdf",
        dpi: 150,
        pages: { summary: 1, detail: 2 },
      },
      defaults: {},
      recognition: { rules: [] },
      fields: [],
    },
    fields: [
      {
        name: "holder",
        page_type: "summary",
        kind: "text",
        box: [0, 0, 10, 10],
      },
    ],
    pageTypes: [
      ["summary", 1],
      ["detail", 2],
    ],
    configPath: "/tmp/config.yaml",
    updateRecognition: vi.fn(),
    updatePreprocess: vi.fn(),
    updatePii: vi.fn(),
  }),
}));

import { TemplateStep } from "./TemplateStep";

describe("TemplateStep", () => {
  it("counts fields by page type", () => {
    render(<TemplateStep />);

    expect(screen.getByText("1 fields")).toBeInTheDocument();
    expect(screen.getByText("0 fields")).toBeInTheDocument();
  });
});
