import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useNavigate: () => vi.fn(),
  useSearch: () => ({}),
}));

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));

vi.mock("@/api/queries", () => ({
  usePdfs: () => ({
    data: [{ path: "/tmp/in.pdf", name: "in.pdf" }],
    isLoading: false,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
  }),
  useJob: (jobId?: string | null) =>
    jobId
      ? {
          data: {
            job_id: jobId,
            state: "running",
            out: "/tmp/out",
            docs: [],
          },
          error: null,
        }
      : { data: undefined, error: null },
}));

vi.mock("@/state/config", () => ({
  useConfig: () => ({
    configPath: "/tmp/config.yaml",
    dirty: false,
    raw: { reference: { pdf: "/tmp/in.pdf" } },
  }),
}));

vi.mock("@/api/client", () => ({
  api: {
    run: vi.fn(),
    cancel: vi.fn(),
  },
}));

vi.mock("sonner", () => ({
  toast: {
    error: vi.fn(),
    info: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
  },
}));

import { api } from "@/api/client";

import { RunStep } from "./RunStep";

const mockedRun = vi.mocked(api.run);
const mockedCancel = vi.mocked(api.cancel);

beforeEach(() => {
  localStorage.clear();
  mockedRun.mockReset();
  mockedCancel.mockReset();
});

describe("RunStep", () => {
  it("requests cancellation for the running job", async () => {
    mockedRun.mockResolvedValueOnce({ job_id: "job-1", out: "/tmp/out" });
    mockedCancel.mockResolvedValueOnce({ ok: true });

    render(<RunStep />);
    fireEvent.click(screen.getByRole("button", { name: /Test reference/ }));

    await waitFor(() =>
      expect(mockedRun).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        inputs: ["/tmp/in.pdf"],
        seed: 1,
        out: "./out",
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: /Cancel/ }));
    await waitFor(() => expect(mockedCancel).toHaveBeenCalledWith("job-1"));
  });
});
