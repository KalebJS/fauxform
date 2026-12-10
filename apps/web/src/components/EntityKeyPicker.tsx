import { useState } from "react";

import { Input, Select } from "@/components/ui";
import { cn } from "@/lib/cn";

/** Native select value that cannot collide with a config entity key. */
const NEW_KEY = "\u0000new-entity-key";

type EntityKeyPickerProps = {
  value: string;
  existingKeys: string[];
  onChange: (value: string) => void;
  ariaLabel: string;
  newAriaLabel?: string;
  /** Field editor: blank means "generate independently". */
  allowEmpty?: boolean;
  emptyLabel?: string;
  newLabel?: string;
  placeholder?: string;
  className?: string;
  selectClassName?: string;
  inputClassName?: string;
};

/**
 * Pick an entity key already present in the config or type a new one.
 *
 * With no existing keys the control is a plain input, matching the old
 * behaviour. Once keys exist it becomes a select plus a conditional input so
 * reusing an accepted entity is an explicit choice instead of a remembered
 * spelling.
 */
export function EntityKeyPicker({
  value,
  existingKeys,
  onChange,
  ariaLabel,
  newAriaLabel,
  allowEmpty = false,
  emptyLabel = "Independent (no shared entity)",
  newLabel = "New entity key…",
  placeholder = "e.g. employee",
  className,
  selectClassName,
  inputClassName,
}: EntityKeyPickerProps) {
  const [creating, setCreating] = useState(false);
  const trimmed = value.trim();
  const isExisting = trimmed !== "" && existingKeys.includes(trimmed);
  const showInput =
    creating ||
    (trimmed !== "" && !isExisting) ||
    (!allowEmpty && trimmed === "");

  const input = (label: string, focus = false) => (
    <Input
      aria-label={label}
      className={inputClassName}
      value={value}
      onChange={(event) => {
        setCreating(true);
        onChange(event.target.value);
      }}
      placeholder={placeholder}
      spellCheck={false}
      autoFocus={focus}
    />
  );

  // Keep the old accessible name when there is nothing to pick from.
  if (!existingKeys.length) return input(ariaLabel);

  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
      <Select
        aria-label={ariaLabel}
        className={selectClassName}
        value={showInput ? NEW_KEY : trimmed}
        onChange={(event) => {
          const next = event.target.value;
          if (next === NEW_KEY) {
            setCreating(true);
            // Keep a proposed key that is not accepted yet; clear an accepted
            // selection so the new entity starts from a blank name.
            if (isExisting) onChange("");
            return;
          }
          setCreating(false);
          onChange(next);
        }}
      >
        {allowEmpty ? <option value="">{emptyLabel}</option> : null}
        {existingKeys
          .filter((key) => key !== NEW_KEY)
          .map((key) => (
            <option key={key} value={key}>
              {key}
            </option>
          ))}
        <option value={NEW_KEY}>{newLabel}</option>
      </Select>
      {showInput
        ? input(newAriaLabel ?? `${ariaLabel} (new)`, creating)
        : null}
    </div>
  );
}
