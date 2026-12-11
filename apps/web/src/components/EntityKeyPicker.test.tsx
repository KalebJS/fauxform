import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { EntityKeyPicker } from "./EntityKeyPicker";

type HarnessProps = {
  initial: string;
  existingKeys?: string[];
  allowEmpty?: boolean;
  onValueChange?: (value: string) => void;
};

function Harness({
  initial,
  existingKeys = ["customer", "employee"],
  allowEmpty = false,
  onValueChange,
}: HarnessProps) {
  const [value, setValue] = useState(initial);
  return (
    <EntityKeyPicker
      ariaLabel="Entity key"
      existingKeys={existingKeys}
      value={value}
      allowEmpty={allowEmpty}
      emptyHint="Empty key generates independently."
      onChange={(next) => {
        setValue(next);
        onValueChange?.(next);
      }}
    />
  );
}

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

  it("filters accepted keys as the user types", () => {
    render(<Harness initial="employee" />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    expect(screen.getByRole("option", { name: "customer" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "employee" })).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "cust" } });
    expect(screen.getByRole("option", { name: "customer" })).toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: "employee" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent(/New entity/i);
  });

  it("keeps the typed key when Enter has no highlighted suggestion", () => {
    const onValueChange = vi.fn();
    render(<Harness initial="employee" onValueChange={onValueChange} />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: "vendor" } });
    expect(screen.getByRole("status")).toHaveTextContent(/No match/i);

    fireEvent.keyDown(input, { key: "Enter" });

    expect(input).toHaveValue("vendor");
    expect(onValueChange).toHaveBeenLastCalledWith("vendor");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("selects a highlighted suggestion with the keyboard", () => {
    const onValueChange = vi.fn();
    render(<Harness initial="employee" onValueChange={onValueChange} />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    expect(screen.getByRole("option", { name: "employee" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getByRole("status")).toHaveTextContent(/Use accepted key/i);
    expect(screen.getByRole("status")).toHaveTextContent(/customer/);

    fireEvent.keyDown(input, { key: "Enter" });

    expect(input).toHaveValue("customer");
    expect(onValueChange).toHaveBeenLastCalledWith("customer");
  });

  it("selects an option with the pointer", () => {
    render(<Harness initial="employee" />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    fireEvent.mouseDown(screen.getByRole("option", { name: "customer" }));

    expect(input).toHaveValue("customer");
  });

  it("trims a typed key when leaving the field", () => {
    const onValueChange = vi.fn();
    render(<Harness initial="employee" onValueChange={onValueChange} />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    fireEvent.change(input, { target: { value: " vendor " } });
    fireEvent.blur(input);

    expect(input).toHaveValue("vendor");
    expect(onValueChange).toHaveBeenLastCalledWith("vendor");
  });

  it("explains that an empty key is independent when allowed", () => {
    render(<Harness initial="" allowEmpty />);
    const input = screen.getByRole("combobox", { name: "Entity key" });

    fireEvent.focus(input);
    expect(screen.getByRole("status")).toHaveTextContent(/generates independently/i);
  });
});
