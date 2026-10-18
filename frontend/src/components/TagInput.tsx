import { useId, useState, type KeyboardEvent } from "react";

interface Props {
  label: string;
  values: string[];
  suggestions?: string[];
  placeholder?: string;
  help?: string;
  onChange: (next: string[]) => void;
}

/** Free-text list editor: type and press Enter (or comma) to add; suggestions add in one click. */
export function TagInput({ label, values, suggestions = [], placeholder, help, onChange }: Props) {
  const id = useId();
  const [draft, setDraft] = useState("");
  const has = (v: string) => values.some((x) => x.toLowerCase() === v.toLowerCase());

  const add = (raw: string) => {
    const value = raw.trim().replace(/\s+/g, " ");
    if (value && !has(value)) onChange([...values, value]);
    setDraft("");
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter" || event.key === ",") {
      event.preventDefault();
      add(draft);
    } else if (event.key === "Backspace" && !draft && values.length) {
      onChange(values.slice(0, -1));
    }
  };

  const unused = suggestions.filter((s) => !has(s));

  return (
    <div className="field">
      <label className="field__label" htmlFor={id}>
        {label}
      </label>
      <div className="tags">
        {values.map((value) => (
          <span key={value} className="tag">
            {value}
            <button
              type="button"
              className="tag__remove"
              aria-label={`Remove ${value}`}
              onClick={() => onChange(values.filter((v) => v !== value))}
            >
              ×
            </button>
          </span>
        ))}
        <input
          id={id}
          className="tags__input"
          value={draft}
          placeholder={placeholder}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
          onBlur={() => draft && add(draft)}
        />
      </div>
      {help && <p className="field__help">{help}</p>}
      {unused.length > 0 && (
        <div className="suggestions" aria-label={`Suggested ${label.toLowerCase()}`}>
          {unused.map((s) => (
            <button key={s} type="button" className="suggestion" onClick={() => add(s)}>
              + {s}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
