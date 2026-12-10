import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("sonner", () => ({
  toast: {
    error: vi.fn(),
    info: vi.fn(),
    success: vi.fn(),
    warning: vi.fn(),
  },
}));

vi.mock("@/api/client", () => ({
  api: {
    pii: vi.fn(),
    acceptPii: vi.fn(),
  },
}));

import { api } from "@/api/client";
import type { PiiAcceptResponse, PiiCandidate } from "@/api/types";
import { toast } from "sonner";

import { PiiPanel } from "./PiiPanel";

const mockedPii = vi.mocked(api.pii);
const mockedAccept = vi.mocked(api.acceptPii);
const mockedToastError = vi.mocked(toast.error);

const candidate: PiiCandidate = {
  page: 1,
  text: "alice@example.com",
  pii_type: "email",
  confidence: 0.97,
  box: [10, 20, 30, 40],
  box_source: [11, 21, 31, 41],
  box_target: [12, 22, 32, 42],
  box_ref: [13, 23, 33, 43],
};

function scanResult() {
  return {
    stage: "pii",
    ok: true,
    data: { page: 1, candidates: [candidate] },
    metrics: {},
    warnings: [],
    artifacts: [],
    elapsed_s: 0.01,
    error: null,
  };
}

async function scanAndSelect() {
  fireEvent.click(screen.getByRole("button", { name: /Scan/ }));
  await screen.findByText("alice@example.com");
  fireEvent.click(screen.getByLabelText("Select email candidate"));
}

beforeEach(() => {
  mockedPii.mockReset();
  mockedAccept.mockReset();
  mockedToastError.mockReset();
  mockedPii.mockResolvedValue(scanResult());
});

describe("PiiPanel", () => {
  it("scans with the configured settings", async () => {
    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        pii={{
          detector: "presidio",
          language: "de",
          model: "de_core_news_sm",
          min_confidence: 0.8,
        }}
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));

    await waitFor(() =>
      expect(mockedPii).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        pdf: "/tmp/form.pdf",
        page: 1,
        page_type: undefined,
        detector: "presidio",
        language: "de",
        model: "de_core_news_sm",
        min_confidence: 0.8,
        scan_source: "reference",
      }),
    );
  });

  it("sends the in-memory policy even when the config is dirty", async () => {
    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        pii={{ detector: "regex", min_confidence: 0.4 }}
        dirty
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));

    await waitFor(() =>
      expect(mockedPii).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        pdf: "/tmp/form.pdf",
        page: 1,
        page_type: undefined,
        detector: "regex",
        min_confidence: 0.4,
        scan_source: "reference",
      }),
    );
  });

  it("drops a scan result that resolves after the page changes", async () => {
    let resolveScan!: (value: ReturnType<typeof scanResult>) => void;
    mockedPii.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveScan = resolve;
        }),
    );
    const { rerender } = render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));
    await waitFor(() => expect(mockedPii).toHaveBeenCalledTimes(1));

    rerender(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={2}
        onAccepted={vi.fn()}
      />,
    );

    resolveScan(scanResult());
    await waitFor(() =>
      expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument(),
    );
  });

  it("clears candidates when the page changes", async () => {
    const { rerender } = render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        onAccepted={vi.fn()}
      />,
    );
    await scanAndSelect();
    expect(screen.getByText("alice@example.com")).toBeInTheDocument();

    rerender(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={2}
        onAccepted={vi.fn()}
      />,
    );

    await waitFor(() =>
      expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument(),
    );
  });

  it("accepts only the selected candidate and clears the list", async () => {
    mockedAccept.mockResolvedValueOnce({
      ok: true,
      path: "/tmp/config.yaml",
      fields: [{ name: "email", kind: "text", box: [0, 0, 1, 1] }],
      skipped: [],
    } satisfies PiiAcceptResponse);
    const onAccepted = vi.fn();

    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        onAccepted={onAccepted}
      />,
    );
    await scanAndSelect();
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        candidates: [candidate],
      }),
    );
    expect(onAccepted).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument(),
    );
  });

  it("accepts a suggested entity with an editable key", async () => {
    const entityCandidate: PiiCandidate = {
      ...candidate,
      entity_key: "employee",
      entity_role: "email",
    };
    mockedPii.mockResolvedValueOnce({
      ...scanResult(),
      data: {
        page: 1,
        candidates: [entityCandidate],
        entities: [
          {
            key: "employee",
            label: "Employee",
            kind: "person",
            confidence: 0.95,
            reasons: ["same first/last across pages"],
            members: [entityCandidate],
            pages: [1, 4],
          },
        ],
      },
    });
    mockedAccept.mockResolvedValueOnce({
      ok: true,
      path: "/tmp/config.yaml",
      fields: [{ name: "employee_email", kind: "text", box: [0, 0, 1, 1] }],
      skipped: [],
    } satisfies PiiAcceptResponse);
    const onAccepted = vi.fn();

    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        onAccepted={onAccepted}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));
    await screen.findByText("Suggested entities");
    expect(screen.getByText("Employee")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Entity key for Employee"), {
      target: { value: "person" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Accept entity/ }));

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        candidates: [{ ...entityCandidate, entity_key: "person" }],
      }),
    );
    expect(onAccepted).toHaveBeenCalledTimes(1);
  });

  it("reuses an accepted entity key from the config", async () => {
    const entityCandidate: PiiCandidate = {
      ...candidate,
      entity_key: "employee",
      entity_role: "email",
    };
    mockedPii.mockResolvedValueOnce({
      ...scanResult(),
      data: {
        page: 1,
        candidates: [entityCandidate],
        entities: [
          {
            key: "employee",
            label: "Employee",
            kind: "person",
            confidence: 0.95,
            reasons: [],
            members: [entityCandidate],
            pages: [1],
          },
        ],
      },
    });
    mockedAccept.mockResolvedValueOnce({
      ok: true,
      path: "/tmp/config.yaml",
      fields: [{ name: "account_holder_email", kind: "text", box: [0, 0, 1, 1] }],
      skipped: [],
    } satisfies PiiAcceptResponse);

    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        entityKeys={["account_holder"]}
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));
    await screen.findByText("Suggested entities");
    fireEvent.change(screen.getByLabelText("Entity key for Employee"), {
      target: { value: "account_holder" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Accept entity/ }));

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        candidates: [{ ...entityCandidate, entity_key: "account_holder" }],
      }),
    );
  });

  it("removes only the accepted entity from the review list", async () => {
    const employee: PiiCandidate = {
      ...candidate,
      text: "Xavier Blake",
      pii_type: "person",
      entity_key: "employee",
      entity_role: "person",
    };
    const employer: PiiCandidate = {
      ...candidate,
      text: "Quincy Hart",
      pii_type: "person",
      entity_key: "employer_rep",
      entity_role: "person",
      box: [20, 30, 40, 50],
      box_source: [21, 31, 41, 51],
      box_ref: [23, 33, 43, 53],
    };
    mockedPii.mockResolvedValueOnce({
      ...scanResult(),
      data: {
        page: 1,
        candidates: [employee, employer],
        entities: [
          {
            key: "employee",
            label: "Employee",
            kind: "person",
            confidence: 0.95,
            reasons: [],
            members: [employee],
            pages: [1],
          },
          {
            key: "employer_rep",
            label: "Employer representative",
            kind: "person",
            confidence: 0.9,
            reasons: [],
            members: [employer],
            pages: [1],
          },
        ],
      },
    });
    mockedAccept.mockResolvedValueOnce({
      ok: true,
      path: "/tmp/config.yaml",
      fields: [{ name: "employee_person", kind: "text", box: [0, 0, 1, 1] }],
      skipped: [],
    } satisfies PiiAcceptResponse);
    const onAccepted = vi.fn();

    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        onAccepted={onAccepted}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Scan/ }));
    await screen.findByText("Employee");
    fireEvent.click(screen.getAllByRole("button", { name: /Accept entity/ })[0]);

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/config.yaml",
        candidates: [employee],
      }),
    );
    expect(screen.queryByText("Employee")).not.toBeInTheDocument();
    expect(screen.getByText("Employer representative")).toBeInTheDocument();
    expect(screen.getAllByText("Quincy Hart").length).toBeGreaterThan(0);
  });

  it("refuses acceptance while field edits are dirty", async () => {
    render(
      <PiiPanel
        configPath="/tmp/config.yaml"
        pdf="/tmp/form.pdf"
        page={1}
        dirty
        onAccepted={vi.fn()}
      />,
    );
    await scanAndSelect();
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    expect(mockedAccept).not.toHaveBeenCalled();
    expect(mockedToastError).toHaveBeenCalledWith(
      "Save or discard field changes before accepting PII",
    );
  });
});
