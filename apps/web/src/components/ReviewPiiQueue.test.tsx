import type { ComponentProps } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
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
    config: vi.fn(),
  },
}));

import { api } from "@/api/client";
import type { ConfigResponse, ManifestRecord, PiiQueueRow } from "@/api/types";
import { toast } from "sonner";

import { ReviewPiiQueue } from "./ReviewPiiQueue";

const mockedAccept = vi.mocked(api.acceptPii);
const mockedConfig = vi.mocked(api.config);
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

const runConfig: ConfigResponse = {
  version: 2,
  name: "run",
  reference: { pdf: "/tmp/in/form.pdf", pages: { page_1: 1 } },
  fields: [],
  path: "/tmp/run.yaml",
  valid: true,
  validation_error: null,
};

beforeEach(() => {
  mockedAccept.mockReset();
  mockedConfig.mockReset();
  mockedToastError.mockReset();
  mockedAccept.mockResolvedValue({
    ok: true,
    path: "/tmp/run.yaml",
    fields: [{ name: "pii_email", kind: "text", box: [1, 2, 3, 4] }],
    skipped: [],
  });
  mockedConfig.mockResolvedValue(runConfig);
});

function renderQueue(props: ComponentProps<typeof ReviewPiiQueue>) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ReviewPiiQueue {...props} />
    </QueryClientProvider>,
  );
}

describe("ReviewPiiQueue", () => {
  it("disables acceptance for already auto-masked dynamic candidates", () => {
    const dynamic: PiiQueueRow = {
      ...email,
      text: "typed note phone 555-0100",
      pii_type: "phone",
      auto_masked: true,
      parse_action: "redact_detected",
      page_type: "notes",
    };
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [dynamic, email],
      onAccepted: vi.fn(),
    });

    expect(screen.getByText(/auto-masked · redact_detected/)).toBeInTheDocument();
    expect(screen.getByLabelText("Select phone candidate")).toBeDisabled();
    expect(screen.getByLabelText("Select email candidate")).not.toBeDisabled();

    fireEvent.change(screen.getByLabelText("State"), {
      target: { value: "masked" },
    });
    expect(screen.getByText(/typed note phone/)).toBeInTheDocument();
    expect(screen.queryByText("alice@example.com")).not.toBeInTheDocument();
  });

  it("accepts only mapped selections into the run config", async () => {
    const onAccepted = vi.fn();
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [email, unmapped],
      onAccepted,
    });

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
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [entityEmail],
      onAccepted,
    });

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
    renderQueue({
      records: [],
      out: "/tmp/out",
      rows: [first, second],
      onAccepted: vi.fn(),
    });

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
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [email, { ...email, text: "bob@example.com" }, unmapped],
      onAccepted: vi.fn(),
    });

    fireEvent.click(screen.getByLabelText("Select all field-ready"));
    expect(screen.getByText("2 selected")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Select all field-ready"));
    expect(screen.getByText("0 selected")).toBeInTheDocument();
  });

  it("refuses acceptance without a config path", () => {
    renderQueue({
      records: [{ ...record, config: undefined }],
      out: "/tmp/out",
      rows: [email],
      onAccepted: vi.fn(),
    });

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
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [email],
      activeConfigPath: "/tmp/run.yaml",
      dirty: true,
      onAccepted: vi.fn(),
    });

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
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [email],
      activeConfigPath: "/tmp/./run.yaml",
      dirty: true,
      onAccepted: vi.fn(),
    });

    fireEvent.click(screen.getByLabelText("Select email candidate"));
    fireEvent.click(
      screen.getByRole("button", { name: "Accept selected as fields" }),
    );

    expect(mockedAccept).not.toHaveBeenCalled();
    expect(
      screen.getByText(/Field changes are unsaved/),
    ).toBeInTheDocument();
  });

  it("reuses an accepted entity key from the active config", async () => {
    const entityEmail: PiiQueueRow = {
      ...email,
      entity_key: "employee",
      entity_label: "Employee",
      entity_kind: "person",
      entity_role: "email",
      entity_confidence: 0.95,
    };
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [entityEmail],
      activeConfigPath: "/tmp/run.yaml",
      activeEntityKeys: ["account_holder"],
      onAccepted: vi.fn(),
    });

    fireEvent.change(screen.getByLabelText("Entity key for Employee"), {
      target: { value: "account_holder" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Accept entity/ }));

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/run.yaml",
        candidates: [{ ...entityEmail, entity_key: "account_holder" }],
      }),
    );
    expect(mockedConfig).not.toHaveBeenCalled();
  });

  it("loads accepted keys from a run config that is not active", async () => {
    mockedConfig.mockResolvedValueOnce({
      ...runConfig,
      fields: [
        {
          name: "customer_name",
          page_type: "page_1",
          kind: "text",
          box: [10, 10, 100, 20],
          generator: { type: "person_name", key: "customer" },
        },
      ],
    });
    const entityEmail: PiiQueueRow = {
      ...email,
      entity_key: "employee",
      entity_label: "Employee",
      entity_kind: "person",
      entity_role: "email",
      entity_confidence: 0.95,
    };
    renderQueue({
      records: [record],
      out: "/tmp/out",
      rows: [entityEmail],
      onAccepted: vi.fn(),
    });

    const keySelect = await screen.findByRole("combobox", {
      name: "Entity key for Employee",
    });
    await waitFor(() =>
      expect(mockedConfig).toHaveBeenCalledWith("/tmp/run.yaml"),
    );
    fireEvent.change(keySelect, { target: { value: "customer" } });
    fireEvent.click(screen.getByRole("button", { name: /Accept entity/ }));

    await waitFor(() =>
      expect(mockedAccept).toHaveBeenCalledWith({
        config: "/tmp/run.yaml",
        candidates: [{ ...entityEmail, entity_key: "customer" }],
      }),
    );
  });
});
