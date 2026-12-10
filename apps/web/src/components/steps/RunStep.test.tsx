import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useNavigate: () => vi.fn(),
  useSearch: () => ({}),
}));

const queryState = vi.hoisted(() => ({
  invalidateQueries: vi.fn(),
  jobState: "running",
}));

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: queryState.invalidateQueries }),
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
            state: queryState.jobState,
            out: "/tmp/out",
            run_dir: "/tmp/out/run-1",
            docs: [
              {
                input: "in.pdf",
                status: queryState.jobState === "needs-review" ? "error" : "done",
                fields: 1,
                warnings: [],
                elapsed_s: 1,
              },
            ],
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
  queryState.jobState = "running";
  queryState.invalidateQueries.mockReset();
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
        allow_unrecognized: false,
        require_registration: false,
        require_page_types: false,
      }),
    );

    fireEvent.click(await screen.findByRole("button", { name: /Cancel/ }));
    await waitFor(() => expect(mockedCancel).toHaveBeenCalledWith("job-1"));
  });

  it("forwards the verification policy choices", async () => {
    mockedRun.mockResolvedValueOnce({ job_id: "job-3", out: "/tmp/out" });

    render(<RunStep />);
    fireEvent.click(screen.getByLabelText("Allow unrecognized pages"));
    fireEvent.click(screen.getByLabelText("Require registration"));
    fireEvent.click(screen.getByLabelText("Require page types"));
    fireEvent.click(screen.getByRole("button", { name: /Test reference/ }));

    await waitFor(() =>
      expect(mockedRun).toHaveBeenCalledWith(
        expect.objectContaining({
          allow_unrecognized: true,
          require_registration: true,
          require_page_types: true,
        }),
      ),
    );
  });

  it("treats needs-review as finished and offers review results", async () => {
    queryState.jobState = "needs-review";
    mockedRun.mockResolvedValueOnce({ job_id: "job-2", out: "/tmp/out" });

    render(<RunStep />);
    fireEvent.click(screen.getByRole("button", { name: /Test reference/ }));

    expect(await screen.findByText("Job needs-review")).toBeInTheDocument();
    expect(screen.getByText("Review results")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Cancel/ })).toBeNull();
    await waitFor(() =>
      expect(queryState.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["manifest"],
      }),
    );
  });
});
