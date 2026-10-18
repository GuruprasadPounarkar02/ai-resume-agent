import type { Evidence } from "../types/api";

/** Where an item was found in the resume, or why it needs checking. */
export function EvidenceNote({ item, label = "Found in" }: { item: Evidence; label?: string }) {
  return (
    <div className="evidence">
      {item.verified && item.evidence && (
        <p className="evidence__found">
          <span className="evidence__mark evidence__mark--ok" aria-hidden="true">
            ✓
          </span>
          {label} {item.source_section ?? "your resume"}: <q>{item.evidence}</q>
        </p>
      )}
      {item.warnings.map((warning) => (
        <p key={warning} className="evidence__warn">
          <span className="evidence__mark evidence__mark--warn" aria-hidden="true">
            !
          </span>
          {warning}
        </p>
      ))}
    </div>
  );
}
