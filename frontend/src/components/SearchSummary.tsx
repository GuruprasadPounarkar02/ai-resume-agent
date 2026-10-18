import type { SearchResult } from "../types/api";
import { formatDate } from "../utils/format";
import { RUN_STATUS } from "../utils/jobLabels";
import { StatusMark } from "./StatusMark";

/** Per-source outcome of a search: what was asked, what came back, and why a source was skipped. */
export function SearchSummary({ result }: { result: SearchResult }) {
  return (
    <div className="search-summary">
      <p className="search-summary__total">
        {result.total_new > 0
          ? `${result.total_new} new job${result.total_new === 1 ? "" : "s"} found`
          : "No new jobs this time"}
        <span className="muted"> · searched {formatDate(result.finished_at)}</span>
      </p>
      <div className="table-scroll">
        <table className="source-table">
          <caption className="visually-hidden">Results by source</caption>
          <thead>
            <tr>
              <th scope="col">Source</th>
              <th scope="col">Result</th>
              <th scope="col" className="num">
                Listings
              </th>
              <th scope="col" className="num">
                Matching
              </th>
              <th scope="col" className="num">
                New
              </th>
            </tr>
          </thead>
          <tbody>
            {result.sources.map((run) => {
              const status = RUN_STATUS[run.status];
              return (
                <tr key={run.source} className={`source-table__row--${run.status}`}>
                  <th scope="row">
                    <span className="source-table__name">
                      <StatusMark kind={status.kind} label={status.label} />
                      {run.source_name}
                    </span>
                  </th>
                  <td>
                    <span className="source-table__message">{run.message}</span>
                    {run.notes.map((note) => (
                      <span key={note} className="source-table__note">
                        {note}
                      </span>
                    ))}
                    {run.queries.length > 0 && (
                      <details className="source-table__queries">
                        <summary>
                          {run.queries.length} search{run.queries.length === 1 ? "" : "es"}
                        </summary>
                        <ul className="plain-list">
                          {run.queries.map((q) => (
                            <li key={q}>{q}</li>
                          ))}
                        </ul>
                      </details>
                    )}
                  </td>
                  <td className="num">{run.fetched_count}</td>
                  <td className="num">{run.kept_count}</td>
                  <td className="num">{run.new_count}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
