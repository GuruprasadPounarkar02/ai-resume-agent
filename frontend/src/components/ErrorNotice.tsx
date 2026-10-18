import type { ApiError } from "../services/api";

export function ErrorNotice({
  error,
  onRetry,
  retryLabel = "Try again",
}: {
  error: ApiError;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="notice notice--fault" role="alert">
      <p className="notice__message">{error.message}</p>
      {error.hint && <p className="notice__hint">{error.hint}</p>}
      {onRetry && (
        <button type="button" className="button button--quiet" onClick={onRetry}>
          {retryLabel}
        </button>
      )}
    </div>
  );
}
