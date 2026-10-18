import { useId, useRef, useState, type DragEvent } from "react";

const ACCEPTED = [".pdf", ".docx"];

interface Props {
  maxSizeMb: number;
  busy?: boolean;
  compact?: boolean;
  onFile: (file: File) => void;
}

/** Drag-and-drop or click to choose a resume. Checks type and size before upload;
 *  the server checks the actual contents again. */
export function FileDrop({ maxSizeMb, busy = false, compact = false, onFile }: Props) {
  const inputId = useId();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);

  const accept = (file: File | undefined) => {
    if (!file) return;
    const ext = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!ACCEPTED.includes(ext)) {
      setProblem(`“${file.name}” isn't a PDF or .docx file.`);
      return;
    }
    if (file.size > maxSizeMb * 1024 * 1024) {
      setProblem(`“${file.name}” is larger than ${maxSizeMb} MB.`);
      return;
    }
    setProblem(null);
    onFile(file);
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    if (!busy) accept(event.dataTransfer.files[0]);
  };

  return (
    <div>
      <div
        className={`drop${dragging ? " drop--active" : ""}${compact ? " drop--compact" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        {!compact && (
          <svg className="drop__icon" viewBox="0 0 40 48" aria-hidden="true">
            <path d="M4 2h22l10 10v32a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2z" />
            <path d="M26 2v10h10M11 24h18M11 31h18M11 38h11" />
          </svg>
        )}
        <p className="drop__text">
          {compact ? "Drop a newer version here, or " : "Drop your resume here, or "}
          <label htmlFor={inputId} className="drop__browse">
            choose a file
          </label>
        </p>
        <p className="drop__help">PDF or Word (.docx), up to {maxSizeMb} MB</p>
        <input
          ref={input}
          id={inputId}
          className="visually-hidden"
          type="file"
          accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          disabled={busy}
          onChange={(e) => {
            accept(e.target.files?.[0]);
            if (input.current) input.current.value = "";
          }}
        />
      </div>
      {problem && (
        <p className="field__error" role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}
