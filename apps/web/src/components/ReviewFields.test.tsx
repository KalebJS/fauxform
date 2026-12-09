import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import type { ManifestField, ManifestRecord } from "@/api/types";
import { reviewKey } from "@/lib/manifest";
import { isReviewed } from "@/lib/storage";

import { ReviewFields } from "./ReviewFields";

const field: ManifestField = {
  name: "holder_name",
  page: 1,
  kind: "text",
  box: [10, 20, 30, 40],
  box_ref: [10, 20, 30, 40],
  box_target: [10, 20, 30, 40],
  box_source: [10, 20, 30, 40],
  old_text: "Alice Smith",
  new_text: "Jordan Alvarez",
  status: "replaced",
};

const record: ManifestRecord = {
  input: "form.pdf",
  input_path: "/tmp/in/form.pdf",
  output: "form.masked.pdf",
  page_count: 1,
  pages: [{ page: 1, fields: [field] }],
  fields: [field],
};

const out = "/tmp/out";

beforeEach(() => {
  localStorage.clear();
});

describe("ReviewFields", () => {
  it("persists reviewed state and hides reviewed rows on demand", () => {
    render(<ReviewFields records={[record]} out={out} />);

    expect(screen.getByText(/0 \/ 1/)).toBeInTheDocument();
    const checkbox = screen.getByLabelText("Mark holder_name reviewed");
    expect(checkbox).not.toBeChecked();

    fireEvent.click(checkbox);
    expect(checkbox).toBeChecked();
    expect(screen.getByText(/1 \/ 1/)).toBeInTheDocument();
    expect(isReviewed(reviewKey(out, record, field))).toBe(true);

    fireEvent.click(screen.getByLabelText("Hide reviewed"));
    expect(screen.queryByText("holder_name")).not.toBeInTheDocument();
    expect(screen.getByText(/1 \/ 1/)).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText("Hide reviewed"));
    expect(screen.getByText("holder_name")).toBeInTheDocument();
  });

  it("clears the stored flag when the row is unchecked", () => {
    render(<ReviewFields records={[record]} out={out} />);

    const checkbox = screen.getByLabelText("Mark holder_name reviewed");
    fireEvent.click(checkbox);
    fireEvent.click(checkbox);

    expect(checkbox).not.toBeChecked();
    expect(isReviewed(reviewKey(out, record, field))).toBe(false);
    expect(screen.getByText(/0 \/ 1/)).toBeInTheDocument();
  });
});
