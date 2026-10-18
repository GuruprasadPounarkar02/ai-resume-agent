interface Props<T extends string> {
  legend: string;
  options: readonly T[];
  selected: readonly T[];
  labelFor?: (value: T) => string;
  onChange: (next: T[]) => void;
}

/** A set of on/off toggles rendered as checkboxes, so it works with keyboard and screen readers. */
export function ChipToggleGroup<T extends string>({ legend, options, selected, labelFor, onChange }: Props<T>) {
  const toggle = (value: T) =>
    onChange(selected.includes(value) ? selected.filter((v) => v !== value) : [...selected, value]);

  return (
    <fieldset className="field">
      <legend className="field__label">{legend}</legend>
      <div className="chips">
        {options.map((option) => (
          <label key={option} className="chip">
            <input type="checkbox" checked={selected.includes(option)} onChange={() => toggle(option)} />
            <span>{labelFor ? labelFor(option) : option}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
