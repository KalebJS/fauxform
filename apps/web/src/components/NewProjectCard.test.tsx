import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  navigate: vi.fn(),
  createProject: vi.fn(),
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
  usePdfInfo: () => ({ data: undefined }),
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

  it("creates the project and navigates to it", async () => {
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
      page: 1,
      dpi: 150,
    });
    await waitFor(() =>
      expect(mocks.navigate).toHaveBeenCalledWith({
        to: "/document",
        search: { config: "/tmp/scans/acct.yaml" },
        replace: true,
      }),
    );
  });
});
