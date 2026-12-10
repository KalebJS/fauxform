import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { FieldEditor } from "@/components/FieldEditor";

const config = {
  version: 2,
  reference: { pdf: "form.pdf", dpi: 150, pages: { summary: 1, detail: 2 } },
  fields: [],
};

const field = {
  name: "detail_total",
  page_type: "detail",
  kind: "text" as const,
  box: [10, 10, 100, 30] as [number, number, number, number],
  generator: { type: "constant", value: "$1.00" },
};

describe("FieldEditor v2 pin", () => {
  it("asks for a target page instead of reusing the reference page", () => {
    const onChange = vi.fn();
    render(
      <FieldEditor
        config={config}
        field={field}
        onChange={onChange}
        onDuplicate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    fireEvent.click(screen.getByLabelText("Pin to one target page"));

    expect(onChange).not.toHaveBeenCalled();
    const input = screen.getByPlaceholderText("target page");
    expect(input).toHaveValue(null);
    expect(screen.getByText(/not its reference page/i)).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "3" } });
    expect(onChange).toHaveBeenCalledWith({ page: 3 });
    expect(onChange).not.toHaveBeenCalledWith({ page: 2 });
  });
});
