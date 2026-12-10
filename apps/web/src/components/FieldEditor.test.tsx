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

describe("FieldEditor entity template", () => {
  it("edits a template generator and keeps the entity key", () => {
    const onChange = vi.fn();
    const templateField = {
      ...field,
      generator: {
        type: "template",
        key: "employee",
        template: "{first} {last}",
      },
    };
    render(
      <FieldEditor
        config={config}
        field={templateField}
        onChange={onChange}
        onDuplicate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByPlaceholderText("{first} {last}"), {
      target: { value: "{last}, {first}" },
    });

    expect(onChange).toHaveBeenCalledWith({
      generator: {
        type: "template",
        key: "employee",
        template: "{last}, {first}",
      },
    });
  });
});

describe("FieldEditor entity key", () => {
  const keyedConfig = {
    ...config,
    fields: [
      {
        name: "holder",
        page_type: "summary",
        kind: "text",
        box: [10, 10, 100, 30],
        generator: { type: "person_name", key: "employee" },
      },
      {
        name: "customer",
        page_type: "detail",
        kind: "text",
        box: [10, 40, 100, 60],
        generator: { type: "email", key: "customer" },
      },
    ],
  };
  const keyedField = {
    ...field,
    generator: { type: "email", key: "employee" },
  };

  it("picks an existing accepted key", () => {
    const onChange = vi.fn();
    render(
      <FieldEditor
        config={keyedConfig}
        field={keyedField}
        onChange={onChange}
        onDuplicate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    fireEvent.change(screen.getByRole("combobox", { name: "Entity key" }), {
      target: { value: "customer" },
    });

    expect(onChange).toHaveBeenCalledWith({
      generator: { type: "email", key: "customer" },
    });
  });

  it("creates a new key from the picker", () => {
    const onChange = vi.fn();
    render(
      <FieldEditor
        config={keyedConfig}
        field={keyedField}
        onChange={onChange}
        onDuplicate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    const option = screen.getByRole("option", { name: "New entity key…" });
    fireEvent.change(screen.getByRole("combobox", { name: "Entity key" }), {
      target: { value: option.getAttribute("value") ?? "" },
    });
    onChange.mockClear();
    fireEvent.change(screen.getByLabelText("New entity key"), {
      target: { value: "vendor" },
    });

    expect(onChange).toHaveBeenCalledWith({
      generator: { type: "email", key: "vendor" },
    });
  });

  it("clears the key for an independent field", () => {
    const onChange = vi.fn();
    render(
      <FieldEditor
        config={keyedConfig}
        field={keyedField}
        onChange={onChange}
        onDuplicate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    const option = screen.getByRole("option", {
      name: "Independent (no shared entity)",
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Entity key" }), {
      target: { value: option.getAttribute("value") ?? "" },
    });

    expect(onChange).toHaveBeenCalledWith({
      generator: { type: "email", key: undefined },
    });
  });
});

describe("FieldEditor pin", () => {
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
