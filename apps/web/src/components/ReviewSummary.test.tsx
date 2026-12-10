import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { ManifestRecord } from "@/api/types";

import { ReviewSummary } from "./ReviewSummary";

const records: ManifestRecord[] = [
  {
    input: "a.pdf",
    status: "done",
    page_count: 2,
    fields: [
      { name: "name", page: 1, kind: "text", box: [0, 0, 1, 1], status: "replaced" },
      {
        name: "sig",
        page: 2,
        kind: "region",
        box: [0, 0, 1, 1],
        status: "replaced-raster",
      },
    ],
    pages: [
      { page: 1, page_type: "summary", verify: { ok: true } },
      { page: 2, page_type: "transactions", verify: { ok: true } },
    ],
    verify: { ok: true },
    warnings: [],
  },
  {
    input: "b.pdf",
    status: "done",
    error: "StageError: boom",
    page_count: 1,
    fields: [
      {
        name: "ssn",
        page: 1,
        kind: "text",
        box: [0, 0, 1, 1],
        status: "verify-failed",
      },
    ],
    pages: [
      {
        page: 1,
        page_type: null,
        verify: { ok: false },
        warnings: ["page type could not be determined"],
      },
    ],
    verify: { ok: false },
    warnings: ["document warning", "page type could not be determined"],
  },
  {
    input: "c.pdf",
    status: "done",
    page_count: 0,
    fields: [],
    pages: [],
    warnings: [],
  },
];

function statValue(label: string): HTMLElement {
  const labelNode = screen.getByText(label);
  const container = labelNode.parentElement;
  if (!container) throw new Error(`no container for ${label}`);
  return container;
}

describe("ReviewSummary", () => {
  it("summarizes documents, pages, verification and statuses", () => {
    render(<ReviewSummary records={records} />);

    expect(within(statValue("Documents")).getByText("3")).toBeInTheDocument();
    expect(screen.getByText("1 error(s)")).toBeInTheDocument();
    expect(within(statValue("Pages / fields")).getByText("3 / 3")).toBeInTheDocument();
    expect(screen.getByText("1 / 2")).toBeInTheDocument();
    expect(screen.getByText("1 failed")).toBeInTheDocument();
    expect(within(statValue("Unmatched pages")).getByText("1")).toBeInTheDocument();
    expect(within(statValue("Warnings")).getByText("2")).toBeInTheDocument();

    expect(screen.getByText("replaced · 1")).toBeInTheDocument();
    expect(screen.getByText("replaced-raster · 1")).toBeInTheDocument();
    expect(screen.getByText("verify-failed · 1")).toBeInTheDocument();
  });

  it("counts the top-level/page warning union once per document", () => {
    render(
      <ReviewSummary
        records={[
          {
            input: "d.pdf",
            status: "done",
            page_count: 1,
            fields: [],
            pages: [
              {
                page: 1,
                page_type: "summary",
                warnings: ["shared warning", "page-only warning"],
              },
            ],
            warnings: ["shared warning", "top-only warning"],
          },
        ]}
      />,
    );

    // shared + page-only + top-only, with the page copy of the shared string
    // not counted twice.
    expect(within(statValue("Warnings")).getByText("3")).toBeInTheDocument();
  });

  it("flags absent page types in the warning summary", () => {
    render(
      <ReviewSummary
        records={[
          {
            input: "e.pdf",
            status: "done",
            page_count: 1,
            fields: [],
            pages: [{ page: 1, page_type: "summary", warnings: [] }],
            warnings: [
              "page type 'detail' has configured fields but no page in this document was recognized as that type; those fields were not applied",
            ],
          },
        ]}
      />,
    );

    expect(
      within(statValue("Warnings")).getByText("1 page type missing"),
    ).toBeInTheDocument();
  });

  it("renders nothing without records", () => {
    const { container } = render(<ReviewSummary records={[]} />);
    expect(container).toBeEmptyDOMElement();
  });
});
