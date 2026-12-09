import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  reload: vi.fn(),
  refetchManifest: vi.fn(),
  refetchQueue: vi.fn(),
}));

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children?: React.ReactNode }) => <span>{children}</span>,
  useNavigate: () => vi.fn(),
  useSearch: () => ({ out: "/tmp/out", mode: "pii" }),
}));

vi.mock("@tanstack/react-query", () => ({
  useQueryClient: () => ({ invalidateQueries: vi.fn() }),
}));

vi.mock("@/api/queries", () => ({
  useManifest: () => ({
    data: [
      {
        input: "form.pdf",
        input_path: "/tmp/form.pdf",
        output: "form.masked.pdf",
        page_count: 1,
      },
    ],
    refetch: mocks.refetchManifest,
    isLoading: false,
    error: null,
  }),
  usePiiQueue: () => ({
    data: [],
    refetch: mocks.refetchQueue,
    isLoading: false,
    error: null,
  }),
}));

vi.mock("@/state/config", () => ({
  useConfig: () => ({
    configPath: "/tmp/config.yaml",
    dirty: false,
    reload: mocks.reload,
  }),
}));

vi.mock("@/components/ReviewPiiQueue", () => ({
  ReviewPiiQueue: ({ onAccepted }: { onAccepted: () => Promise<void> }) => (
    <button type="button" onClick={() => void onAccepted()}>
      Accept PII
    </button>
  ),
}));

import { ReviewStep } from "./ReviewStep";

beforeEach(() => {
  mocks.reload.mockReset();
  mocks.reload.mockResolvedValue(undefined);
  mocks.refetchManifest.mockReset();
  mocks.refetchQueue.mockReset();
});

describe("ReviewStep", () => {
  it("reloads the config after accepting PII candidates", async () => {
    render(<ReviewStep />);

    fireEvent.click(screen.getByRole("button", { name: "Accept PII" }));

    await waitFor(() => expect(mocks.reload).toHaveBeenCalledTimes(1));
    expect(mocks.refetchManifest).toHaveBeenCalled();
    expect(mocks.refetchQueue).toHaveBeenCalled();
  });
});
