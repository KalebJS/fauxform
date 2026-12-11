import { useEffect, useId, useMemo, useState } from "react";
import { Check, ChevronDown, Plus } from "lucide-react";

import { Input } from "@/components/ui";
import { cn } from "@/lib/cn";

type EntityKeyPickerProps = {
  value: string;
  existingKeys: string[];
  onChange: (value: string) => void;
  ariaLabel: string;
  /** Field editor: an empty key means "generate independently". */
  allowEmpty?: boolean;
  emptyHint?: string;
  placeholder?: string;
  className?: string;
  inputClassName?: string;
};

/**
 * Single-field entity key picker.
 *
 * Typing filters the keys already accepted in the config. The current text is
 * always the key, so leaving a non-matching value as-is creates a new entity;
 * pressing Enter with no highlighted suggestion closes the list and keeps it.
 */
export function EntityKeyPicker({
  value,
  existingKeys,
  onChange,
  ariaLabel,
  allowEmpty = false,
  emptyHint = "An empty key generates independently.",
  placeholder = "e.g. employee",
  className,
  inputClassName,
}: EntityKeyPickerProps) {
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const listId = useId();

  const trimmed = value.trim();
  const lower = trimmed.toLowerCase();
  const exact = trimmed !== "" && existingKeys.includes(trimmed);
  const canCreate = trimmed !== "" && !exact;

  const matches = useMemo(() => {
    // Focusing an existing or empty value shows the whole list; only an
    // actual search string narrows it.
    if (!lower || exact) return existingKeys;
    return existingKeys.filter((key) => key.toLowerCase().includes(lower));
  }, [existingKeys, exact, lower]);

  useEffect(() => {
    setHighlight(-1);
  }, [value]);

  // Nothing to pick from: keep the compact original input.
  if (!existingKeys.length) {
    return (
      <Input
        aria-label={ariaLabel}
        className={inputClassName}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        spellCheck={false}
      />
    );
  }

  const activeIndex = highlight >= 0 && highlight < matches.length ? highlight : -1;
  const active = activeIndex >= 0 ? matches[activeIndex] : null;
  let hint: string;
  if (active) {
    hint =
      active === trimmed
        ? `Existing entity “${active}”.`
        : `Use accepted key “${active}” — Enter.`;
  } else if (!trimmed) {
    hint = allowEmpty ? emptyHint : "Type an entity key.";
  } else if (exact) {
    hint = `Existing entity “${trimmed}”.`;
  } else if (matches.length) {
    hint = `New entity “${trimmed}” — Enter to use.`;
  } else {
    hint = `No match — Enter uses “${trimmed}” as a new key.`;
  }

  const choose = (key: string) => {
    onChange(key);
    setOpen(false);
    setHighlight(-1);
  };

  const commitTyped = () => {
    setOpen(false);
    setHighlight(-1);
    if (trimmed !== value) onChange(trimmed);
  };

  return (
    <div className={cn("relative", className)}>
      <Input
        role="combobox"
        aria-label={ariaLabel}
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-activedescendant={
          open && activeIndex >= 0
            ? `${listId}-option-${activeIndex}`
            : undefined
        }
        aria-haspopup="listbox"
        className={cn("pr-7", inputClassName)}
        value={value}
        onChange={(event) => {
          onChange(event.target.value);
          setOpen(true);
          setHighlight(-1);
        }}
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          setHighlight(-1);
          if (trimmed !== value) onChange(trimmed);
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            setOpen(true);
            if (matches.length) {
              setHighlight(activeIndex < 0 ? 0 : (activeIndex + 1) % matches.length);
            }
            return;
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
            if (matches.length) {
              setHighlight(
                activeIndex <= 0 ? matches.length - 1 : activeIndex - 1,
              );
            }
            return;
          }
          if (event.key === "Enter") {
            event.preventDefault();
            if (open && activeIndex >= 0) {
              choose(matches[activeIndex]);
              return;
            }
            commitTyped();
            return;
          }
          if (event.key === "Escape") {
            event.preventDefault();
            setOpen(false);
            setHighlight(-1);
          }
        }}
        placeholder={placeholder}
        spellCheck={false}
        autoComplete="off"
      />
      <ChevronDown className="pointer-events-none absolute right-2 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
      {open ? (
        <div className="absolute left-0 top-full z-30 mt-1 w-full min-w-48 overflow-hidden rounded-md border border-line bg-panel shadow-lg">
          <ul
            id={listId}
            role="listbox"
            aria-label={`${ariaLabel} options`}
            className="max-h-44 overflow-auto py-1 empty:py-0"
          >
            {matches.map((key, index) => (
              <li
                key={key}
                id={`${listId}-option-${index}`}
                role="option"
                aria-selected={key === trimmed}
                className={cn(
                  "flex cursor-pointer items-center gap-1.5 px-2 py-1 text-xs text-ink hover:bg-slate-100",
                  index === activeIndex && "bg-accent/10 text-accent",
                )}
                onMouseDown={(event) => {
                  event.preventDefault();
                  choose(key);
                }}
                onClick={() => choose(key)}
              >
                {key === trimmed ? (
                  <Check className="h-3 w-3 shrink-0" />
                ) : (
                  <span className="h-3 w-3 shrink-0" />
                )}
                <span className="truncate font-mono text-[11px]">{key}</span>
              </li>
            ))}
          </ul>
          <div
            role="status"
            className={cn(
              "flex items-start gap-1.5 px-2 py-1.5 text-[10px] leading-4 text-muted",
              matches.length && "border-t border-line",
            )}
          >
            {active || exact ? (
              <Check className="mt-0.5 h-3 w-3 shrink-0" />
            ) : canCreate ? (
              <Plus className="mt-0.5 h-3 w-3 shrink-0" />
            ) : null}
            <span>{hint}</span>
          </div>
        </div>
      ) : null}
    </div>
  );
}
