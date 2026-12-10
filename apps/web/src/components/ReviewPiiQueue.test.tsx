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
    acceptPii: vi.fn(),
  },
}));

import { api } from "@/api/client";
import type { ManifestRecord, PiiQueueRow } from "@/api/types";
import { toast } from "sonner";

import { ReviewPiiQueue } from "./ReviewPiiQueue";

const mockedAccept = vi.mocked(api.acceptPii);
const mockedToastError = vi.mocked(toast.error);

const email: PiiQueueRow = {
  input: "form.pdf",
  input_path: "/tmp/in/form.pdf",
  output: "form.masked.pdf",
  page: 1,
  text: "alice@example.com",
  pii_type: "email",
  confidence: 0.9,
  box: [10, 20, 30, 40],
  box_source: [11, 21, 31, 41],
  box_ref: [12, 22, 32, 42],
};

const unmapped: PiiQueueRow = {
  ...email,
  text: "1234 5678 9012",
  pii_type: "account",
  box_ref: undefined,
};

const record: ManifestRecord = {
  input: "form.pdf",
  input_path: "/tmp/in/form.pdf",
  output: "form.masked.pdf",
  config: "/tmp/run.yaml",
  page_count: 1,
};

beforeEach(() => {
  mockedAccept.mockReset();
  mockedToastError.mockReset();
  mockedAccept.mockResolvedValue({
    ok: true,
    path: "/tmp/run.yaml",
    fields: [{ name: "pii_email", kind: "text", box: [1, 2, 3, 4] }],
    skipped: [],
  });
});

describe("ReviewPiiQueue", () => {
  it("accepts only mapped selections into the run config", async () => {
    const onAccepted = vi.fn();
    render(
      <ReviewPiiQueue
        records={[record]}
        out="/tmp/out"
        rows={[email, unmapped]}
        onAccepted={onAccepted}
      />,
    );

    expect(screen.getByLabelText("Select account candidate")).toBeDisabled();
    fireEvent.click(screen.getByLabelText("Select email candidate"));
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/run.yaml",
        candidates: [email],
      }),
    );
    expect(onAccepted).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument(),
    );
  });

  it("accepts a suggested entity from queued rows", async () => {
    const entityEmail: PiiQueueRow = {
      ...email,
      entity_key: "employee",
      entity_label: "Employee",
      entity_kind: "person",
      entity_role: "email",
      entity_confidence: 0.95,
      entity_reasons: ["same first/last across pages"],
    };
    const onAccepted = vi.fn();
    render(
      <ReviewPiiQueue
        records={[record]}
        out="/tmp/out"
        rows={[entityEmail]}
        onAccepted={onAccepted}
      />,
    );

    expect(screen.getByText("Suggested entities")).toBeInTheDocument();
    expect(screen.getByText("Employee")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Accept entity/ }));

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/run.yaml",
        candidates: [entityEmail],
      }),
    );
    expect(onAccepted).toHaveBeenCalledTimes(1);
  });

  it("accepts each row into the config recorded for its run", async () => {
    const first = { ...email, config: "/tmp/first.yaml", run_id: "run-a" };
    const second = {
      ...email,
      text: "bob@example.com",
      config: "/tmp/second.yaml",
      run_id: "run-b",
    };
    render(
      <ReviewPiiQueue
        records={[]}
        out="/tmp/out"
        rows={[first, second]}
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("Select all field-ready"));
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    await waitFor(() => expect(mockedAccept).toHaveBeenCalledTimes(2));
    expect(mockedAccept).toHaveBeenNthCalledWith(1, {
      config: "/tmp/first.yaml",
      candidates: [first],
    });
    expect(mockedAccept).toHaveBeenNthCalledWith(2, {
      config: "/tmp/second.yaml",
      candidates: [second],
    });
  });

  it("selects every field-ready row with the bulk checkbox", async () => {
    render(
      <ReviewPiiQueue
        records={[record]}
        out="/tmp/out"
        rows={[email, { ...email, text: "bob@example.com" }, unmapped]}
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("Select all field-ready"));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Select all field-ready"));
    expect(screen.getByText("0 selected")).toBeInTheDocument();
  });

  it("refuses acceptance without a config path", () => {
    render(
      <ReviewPiiQueue
        records={[{ ...record, config: undefined }]}
        out="/tmp/out"
        rows={[email]}
        onAccepted={vi.fn()}
      />,
    );

    expect(
      screen.getByText(/Open the config that produced the run/),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Select email candidate"));
    expect(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    ).toBeDisabled();
    expect(mockedAccept).not.toHaveBeenCalled();
  });

  it("blocks acceptance while the active config has unsaved edits", () => {
    render(
      <ReviewPiiQueue
        records={[record]}
        out="/tmp/out"
        rows={[email]}
        activeConfigPath="/tmp/run.yaml"
        dirty
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("Select email candidate"));
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    expect(mockedAccept).not.toHaveBeenCalled();
    expect(
      screen.getByText(/Field changes are unsaved/),
    ).toBeInTheDocument();
  });

  it("normalizes config paths before applying the dirty guard", () => {
    render(
      <ReviewPiiQueue
        records={[record]}
        out="/tmp/out"
        rows={[email]}
        activeConfigPath="/tmp/./run.yaml"
        dirty
        onAccepted={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("Select email candidate"));
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    expect(mockedAccept).not.toHaveBeenCalled();
    expect(
      screen.getByText(/Field changes are unsaved/),
    ).toBeInTheDocument();
  });
});
