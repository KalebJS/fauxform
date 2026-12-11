import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useSearch: () => ({ pdf: "/tmp/reference.pdf" }),
}));

vi.mock("@/api/queries", () => ({
  usePdfInfo: () => ({ data: { page_count: 3 } }),
}));

const mocks = vi.hoisted(() => ({
  addPageType: vi.fn(),
  renamePageType: vi.fn(),
  setPageTypePage: vi.fn(),
  removePageType: vi.fn(),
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
    updateParsePolicy: vi.fn(),
    updateParseFallback: vi.fn(),
    addPageType: mocks.addPageType,
    renamePageType: mocks.renamePageType,
    setPageTypePage: mocks.setPageTypePage,
    removePageType: mocks.removePageType,
  }),
}));

import { TemplateStep } from "./TemplateStep";

describe("TemplateStep", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("counts fields by page type", () => {
    render(<TemplateStep />);

    expect(screen.getByText("1 fields")).toBeInTheDocument();
    expect(screen.getByText("0 fields")).toBeInTheDocument();
  });

  it("adds the next unused page type label", () => {
    render(<TemplateStep />);

    fireEvent.click(screen.getByRole("button", { name: "Add page type" }));

    expect(mocks.addPageType).toHaveBeenCalledWith("page_3", 3);
  });

  it("renames a page type on blur", () => {
    render(<TemplateStep />);

    const input = screen.getByLabelText("Page type summary name");
    fireEvent.change(input, { target: { value: "cover" } });
    fireEvent.blur(input);

    expect(mocks.renamePageType).toHaveBeenCalledWith("summary", "cover");
  });

  it("retargets a page type reference page", () => {
    render(<TemplateStep />);

    fireEvent.change(screen.getByLabelText("Page type detail reference page"), {
      target: { value: "3" },
    });

    expect(mocks.setPageTypePage).toHaveBeenCalledWith("detail", 3);
  });

  it("rejects a reference page outside the PDF", () => {
    render(<TemplateStep />);

    const input = screen.getByLabelText("Page type detail reference page");
    fireEvent.change(input, { target: { value: "4" } });
    fireEvent.blur(input);

    expect(mocks.setPageTypePage).not.toHaveBeenCalled();
  });

  it("confirms before removing a page type that owns fields", () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<TemplateStep />);

    fireEvent.click(
      screen.getByRole("button", { name: "Remove page type summary" }),
    );

    expect(confirm).toHaveBeenCalled();
    expect(mocks.removePageType).toHaveBeenCalledWith("summary");
    confirm.mockRestore();
  });
});
