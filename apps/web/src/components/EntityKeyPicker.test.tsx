import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { EntityKeyPicker } from "./EntityKeyPicker";

describe("EntityKeyPicker", () => {
  it("stays a plain input when the config has no accepted keys", () => {
    const onChange = vi.fn();
    render(
      <EntityKeyPicker
        ariaLabel="Entity key"
        existingKeys={[]}
        value="employee"
        onChange={onChange}
      />,
    );

    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    const input = screen.getByLabelText("Entity key");
    expect(input).toHaveValue("employee");

    fireEvent.change(input, { target: { value: "person" } });
    expect(onChange).toHaveBeenCalledWith("person");
  });

  it("selects an accepted key from the dropdown", () => {
    const onChange = vi.fn();
    render(
      <EntityKeyPicker
        ariaLabel="Entity key"
        existingKeys={["customer", "employee"]}
        value="employee"
        onChange={onChange}
      />,
    );

    const select = screen.getByRole("combobox", { name: "Entity key" });
    expect(select).toHaveValue("employee");
    expect(screen.queryByLabelText("New entity key")).not.toBeInTheDocument();

    fireEvent.change(select, { target: { value: "customer" } });
    expect(onChange).toHaveBeenCalledWith("customer");
  });

  it("reveals a text input for a new key", () => {
    const onChange = vi.fn();
    render(
      <EntityKeyPicker
        ariaLabel="Entity key"
        newAriaLabel="New entity key"
        existingKeys={["employee"]}
        value="employee"
        onChange={onChange}
      />,
    );

    const select = screen.getByRole("combobox", { name: "Entity key" });
    const option = screen.getByRole("option", { name: "New entity key…" });
    fireEvent.change(select, {
      target: { value: (option as HTMLOptionElement).value },
    });
    expect(onChange).toHaveBeenCalledWith("");

    fireEvent.change(screen.getByLabelText("New entity key"), {
      target: { value: "vendor" },
    });
    expect(onChange).toHaveBeenCalledWith("vendor");
  });

  it("defaults to the new-key input when the value is not accepted yet", () => {
    render(
      <EntityKeyPicker
        ariaLabel="Entity key"
        newAriaLabel="New entity key"
        existingKeys={["employee"]}
        value="vendor"
        onChange={vi.fn()}
      />,
    );

    expect(screen.getByRole("combobox", { name: "Entity key" })).toBeInTheDocument();
    expect(screen.getByLabelText("New entity key")).toHaveValue("vendor");
  });

  it("offers an independent option when blank keys are allowed", () => {
    const onChange = vi.fn();
    render(
      <EntityKeyPicker
        ariaLabel="Entity key"
        existingKeys={["employee"]}
        value="employee"
        allowEmpty
        onChange={onChange}
      />,
    );

    const option = screen.getByRole("option", {
      name: "Independent (no shared entity)",
    });
    fireEvent.change(screen.getByRole("combobox", { name: "Entity key" }), {
      target: { value: option.getAttribute("value") ?? "" },
    });
    expect(onChange).toHaveBeenCalledWith("");
  });
});
