import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  createProject: vi.fn(),
  pdfInfo: undefined as { page_count: number } | undefined,
}));

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => mocks.navigate,
}));

vi.mock("@/state/config", () => ({
  useConfig: () => ({ dirty: false }),
}));

vi.mock("@/api/queries", () => ({
  usePdfs: () => ({
    data: [],
    isLoading: false,
    isFetching: false,
    refetch: vi.fn(),
  }),
  usePdfInfo: () => ({ data: mocks.pdfInfo }),
}));

vi.mock("@/api/client", () => ({
  api: { createProject: mocks.createProject },
  ApiError: class ApiError extends Error {
    status: number;

    constructor(message: string, status: number) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  },
}));

import { ApiError } from "@/api/client";
import { NewProjectCard } from "./NewProjectCard";

describe("NewProjectCard", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.pdfInfo = undefined;
  });

  it("derives the project name and config path from the PDF", () => {
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });

    expect(screen.getByLabelText("Project name")).toHaveValue("acct");
    expect(screen.getByLabelText("Config file")).toHaveValue(
      "/tmp/scans/acct.yaml",
    );
  });

  it("keeps a manually edited name when the PDF changes", () => {
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.change(screen.getByLabelText("Project name"), {
      target: { value: "custom" },
    });
    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/other.pdf" },
    });

    expect(screen.getByLabelText("Project name")).toHaveValue("custom");
    expect(screen.getByLabelText("Config file")).toHaveValue(
      "/tmp/scans/other.yaml",
    );
  });

  it("retries with overwrite after a conflict", async () => {
    mocks.createProject
      .mockRejectedValueOnce(new ApiError("config already exists", 409, null))
      .mockResolvedValueOnce({ ok: true, path: "/tmp/scans/acct.yaml" });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    await waitFor(() => expect(mocks.createProject).toHaveBeenCalledTimes(2));
    expect(mocks.createProject).toHaveBeenLastCalledWith(
      expect.objectContaining({ overwrite: true }),
    );
    expect(confirm).toHaveBeenCalled();
    confirm.mockRestore();
  });

  it("creates a single-page config by default", async () => {
    mocks.createProject.mockResolvedValue({
      ok: true,
      path: "/tmp/scans/acct.yaml",
    });
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    await waitFor(() => expect(mocks.createProject).toHaveBeenCalled());
    expect(mocks.createProject).toHaveBeenCalledWith({
      pdf: "/tmp/scans/acct.pdf",
      name: "acct",
      path: "/tmp/scans/acct.yaml",
      dpi: 150,
      pages: { page_1: 1 },
    });
    await waitFor(() =>
      expect(mocks.navigate).toHaveBeenCalledWith({
        to: "/document",
        search: { config: "/tmp/scans/acct.yaml" },
        replace: true,
      }),
    );
  });

  it("sends multiple page types", async () => {
    mocks.createProject.mockResolvedValue({
      ok: true,
      path: "/tmp/scans/acct.yaml",
    });
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.click(screen.getByRole("button", { name: /add page type/i }));
    fireEvent.change(screen.getByLabelText("Page type 1 name"), {
      target: { value: "summary" },
    });
    fireEvent.change(screen.getByLabelText("Page type 2 name"), {
      target: { value: "detail" },
    });
    fireEvent.change(screen.getByLabelText("Page type 2 reference page"), {
      target: { value: "2" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    await waitFor(() => expect(mocks.createProject).toHaveBeenCalled());
    expect(mocks.createProject).toHaveBeenCalledWith(
      expect.objectContaining({
        pages: { summary: 1, detail: 2 },
      }),
    );
  });

  it("rejects duplicate page type names before calling the API", () => {
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.click(screen.getByRole("button", { name: /add page type/i }));
    fireEvent.change(screen.getByLabelText("Page type 2 name"), {
      target: { value: "page_1" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    expect(screen.getByText("Duplicate page type: page_1")).toBeInTheDocument();
    expect(mocks.createProject).not.toHaveBeenCalled();
  });

  it("removes page-type rows and refuses to create an empty list", () => {
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Remove page type 1" }),
    );

    expect(screen.queryByLabelText("Page type 1 name")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    expect(
      screen.getAllByText("Add at least one page type.").length,
    ).toBeGreaterThan(0);
    expect(mocks.createProject).not.toHaveBeenCalled();
  });

  it("rejects a reference page outside the PDF before calling the API", () => {
    mocks.pdfInfo = { page_count: 2 };
    render(<NewProjectCard />);

    fireEvent.change(screen.getByLabelText("Reference PDF path"), {
      target: { value: "/tmp/scans/acct.pdf" },
    });
    fireEvent.change(screen.getByLabelText("Page type 1 reference page"), {
      target: { value: "3" },
    });
    fireEvent.click(screen.getByRole("button", { name: /create project/i }));

    expect(
      screen.getByText("Page type page_1 page 3 is outside 1..2."),
    ).toBeInTheDocument();
    expect(mocks.createProject).not.toHaveBeenCalled();
  });
});
