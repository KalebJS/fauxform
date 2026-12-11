import { fireEvent, render, screen } from "@testing-library/react";
import { beforeAll, describe, expect, it, vi } from "vitest";

import type { ManifestRecord } from "@/api/types";

import { ReviewPages } from "./ReviewPages";

beforeAll(() => {
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  globalThis.ResizeObserver = ResizeObserverStub as never;
  const context = new Proxy(
    {},
    {
      get: (_target, prop) => {
        if (prop === "measureText") return () => ({ width: 0 });
        return vi.fn();
      },
      set: () => true,
    },
  );
  HTMLCanvasElement.prototype.getContext = vi.fn(() => context) as never;
});

const record: ManifestRecord = {
  input: "notes.pdf",
  input_path: "/tmp/notes.pdf",
  output: "notes.masked.pdf",
  page_count: 3,
  pages: [
    {
      page: 1,
      page_type: "notes",
      status: "masked",
      parse: {
        mode: "dynamic",
        action: "redact_all",
        redaction_style: "bar",
        fallback: false,
        escalated: true,
        escalation_reason: "no OCR words in the region",
        review_required: true,
      },
      fields: [
        {
          name: "notes_redaction_p1",
          page: 1,
          page_type: "notes",
          kind: "region",
          box: [36, 90, 576, 740],
          box_ref: [36, 90, 576, 740],
          box_target: [36, 90, 576, 740],
          source: "runtime_parse",
          redaction_style: "bar",
          status: "erased",
        },
      ],
    },
    {
      page: 2,
      page_type: null,
      status: "masked",
      parse: {
        mode: "dynamic",
        action: "redact_all",
        redaction_style: "bar",
        fallback: true,
        escalated: false,
        review_required: true,
      },
      fields: [
        {
          name: "fallback_redaction_p2",
          page: 2,
          page_type: null,
          kind: "region",
          box: [0, 0, 612, 792],
          box_ref: [0, 0, 612, 792],
          box_target: [0, 0, 612, 792],
          source: "runtime_parse",
          redaction_style: "bar",
          status: "erased",
        },
      ],
    },
    {
      page: 3,
      page_type: "detail",
      status: "masked",
      fields: [],
    },
  ],
};

describe("ReviewPages", () => {
  it("marks escalated and fallback pages and filters them", () => {
    render(
      <ReviewPages records={[record]} out="/tmp/out" docIndex={0} onDocChange={vi.fn()} />,
    );

    expect(screen.getByText(/Escalated to full-region redaction/)).toBeInTheDocument();
    expect(screen.getByText("no OCR words in the region")).toBeInTheDocument();
    expect(screen.getByText("runtime_parse")).toBeInTheDocument();
    expect(screen.getByText("bar")).toBeInTheDocument();

    fireEvent.click(screen.getByText("unrecognized"));
    expect(screen.getByText(/Dynamic fallback page/)).toBeInTheDocument();

    expect(screen.getByText("detail")).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText("Only pages needing review"));
    expect(screen.queryByText("detail")).not.toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Only pages needing review"));
    expect(screen.getByText("detail")).toBeInTheDocument();
  });
});
