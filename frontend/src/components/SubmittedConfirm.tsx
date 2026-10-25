import { useState } from "react";
import { toApiError } from "../hooks/useApi";
import { api, type ApiError } from "../services/api";
import type { ApplicationDetail } from "../types/api";
import { ErrorNotice } from "./ErrorNotice";

function today(): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** "I submitted it": asks you to confirm before the application is marked as applied. */
export function SubmittedConfirm({ applicationId, onDone }: { applicationId: number; onDone: (app: ApplicationDetail) => void }) {
  const [open, setOpen] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [date, setDate] = useState(today());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);

  if (!open) {
    return (
      <button type="button" className="button button--quiet" onClick={() => setOpen(true)}>
        I submitted it
      </button>
    );
  }
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await api.updateApplication(applicationId, { status: "applied", confirm_applied: true, applied_on: date || null }));
      setOpen(false);
    } catch (err) {
      setError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="confirm-applied" role="group" aria-label="Confirm you applied">
      <label className="check-label">
        <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />I have submitted this
        application on the employer's site
      </label>
      <div className="field field--tight">
        <label className="field__label" htmlFor={`applied-${applicationId}`}>
          Date applied
        </label>
        <input
          id={`applied-${applicationId}`}
          type="date"
          className="input"
          value={date}
          max={today()}
          onChange={(e) => setDate(e.target.value)}
        />
      </div>
      {error && <ErrorNotice error={error} onRetry={() => setError(null)} retryLabel="Dismiss" />}
      <div className="button-row">
        <button type="button" className="button button--small" disabled={!confirmed || busy} onClick={save}>
          Mark as applied
        </button>
        <button type="button" className="button button--small button--quiet" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}
