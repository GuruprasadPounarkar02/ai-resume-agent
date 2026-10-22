import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNotice } from "../components/ErrorNotice";
import { JobCard } from "../components/JobCard";
import { SearchSummary } from "../components/SearchSummary";
import { toApiError, useApi } from "../hooks/useApi";
import { useElapsed } from "../hooks/useElapsed";
import { api, type ApiError } from "../services/api";
import type { ExperienceLevel, Job, JobFacets, JobListParams, SearchResult, UserState } from "../types/api";
import { formatDate, formatDuration } from "../utils/format";
import { LEVEL_LABELS, WORK_MODE_LABELS } from "../utils/jobLabels";
import { Loading } from "../components/Loading";
import { useDocumentTitle } from "../hooks/useDocumentTitle";

const PAGE_SIZE = 30;

const MY_COUNTRIES = "__mine__";

type Filters = Required<Pick<JobListParams, "q" | "level" | "work_mode" | "source" | "state" | "sort">> & {
  country: string;
  hide_low: boolean;
  include_closed: boolean;
  posted_within_days: number;
  found_since_run: string;
};

const DEFAULT_FILTERS: Filters = {
  q: "",
  country: MY_COUNTRIES,
  level: "",
  work_mode: "",
  source: "",
  state: "active",
  sort: "match",
  hide_low: true,
  include_closed: false,
  posted_within_days: 0,
  found_since_run: "",
};

const STATE_LABELS: Record<Filters["state"], string> = {
  active: "To review (not dismissed)",
  new: "Not reviewed yet",
  shortlisted: "Shortlisted",
  dismissed: "Not interested",
  all: "All",
};

function toParams(f: Filters, offset: number, myCountries: string[], minScore: number): JobListParams {
  const { hide_low, ...rest } = f;
  return {
    ...rest,
    country: f.country === MY_COUNTRIES ? myCountries : f.country,
    min_score: hide_low && minScore > 0 ? minScore : undefined,
    posted_within_days: f.posted_within_days || undefined,
    found_since_run: f.found_since_run || undefined,
    limit: PAGE_SIZE,
    offset,
  };
}

function matchesState(state: UserState, filter: Filters["state"]): boolean {
  if (filter === "all") return true;
  if (filter === "active") return state !== "dismissed";
  return state === filter;
}

export function JobsPage() {
  useDocumentTitle("Jobs");
  const settings = useApi(api.settings);
  const latest = useApi(api.latestSearch);
  const sources = useApi(api.jobSources);

  const [filters, setFilters] = useState<Filters>(DEFAULT_FILTERS);
  const [qDraft, setQDraft] = useState("");
  const [items, setItems] = useState<Job[]>([]);
  const [total, setTotal] = useState(0);
  const [facets, setFacets] = useState<JobFacets | null>(null);
  const [listError, setListError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [undo, setUndo] = useState<{ job: Job; previous: UserState } | null>(null);

  const [excludeSenior, setExcludeSenior] = useState(true);
  const [searching, setSearching] = useState(false);
  const [searchResult, setSearchResult] = useState<SearchResult | null>(null);
  const [searchError, setSearchError] = useState<ApiError | null>(null);
  const elapsed = useElapsed(searching);
  const requestId = useRef(0);
  const myCountries = settings.data?.job_preferences.countries ?? null;
  const myCountriesRef = useRef<string[]>([]);
  myCountriesRef.current = myCountries ?? [];
  const minScore = settings.data?.job_preferences.min_match_score ?? 0;
  const minScoreRef = useRef(0);
  minScoreRef.current = minScore;
  const [hasProfile, setHasProfile] = useState<boolean | null>(null);

  const load = useCallback(async (f: Filters, offset: number) => {
    const id = ++requestId.current;
    if (offset === 0) setLoading(true);
    else setLoadingMore(true);
    try {
      const result = await api.jobs(toParams(f, offset, myCountriesRef.current, minScoreRef.current));
      if (id !== requestId.current) return;
      setItems((prev) => (offset === 0 ? result.items : [...prev, ...result.items]));
      setTotal(result.total);
      setFacets(result.facets);
      setHasProfile(result.has_profile);
      setListError(null);
    } catch (err) {
      if (id === requestId.current) setListError(toApiError(err));
    } finally {
      if (id === requestId.current) {
        setLoading(false);
        setLoadingMore(false);
      }
    }
  }, []);

  // Wait for the saved countries before the first load, so "My countries" means something.
  const countriesReady = myCountries !== null || settings.error !== null;
  const countriesKey = (myCountries ?? []).join("|");
  useEffect(() => {
    if (countriesReady) void load(filters, 0);
  }, [filters, load, countriesReady, countriesKey, minScore]);

  // Search the text box after the user pauses typing.
  useEffect(() => {
    const timer = window.setTimeout(() => setFilters((f) => (f.q === qDraft ? f : { ...f, q: qDraft })), 300);
    return () => window.clearTimeout(timer);
  }, [qDraft]);

  const setFilter = <K extends keyof Filters>(key: K, value: Filters[K]) => setFilters((f) => ({ ...f, [key]: value }));

  const clearFilters = () => {
    setQDraft("");
    setFilters(DEFAULT_FILTERS);
  };

  const runSearch = async () => {
    setSearching(true);
    setSearchError(null);
    try {
      const result = await api.searchJobs({ exclude_senior: excludeSenior });
      setSearchResult(result);
      sources.reload();
      void load(filters, 0);
    } catch (err) {
      setSearchError(toApiError(err));
    } finally {
      setSearching(false);
    }
  };

  const changeState = async (job: Job, state: UserState) => {
    setBusyId(job.id);
    try {
      const updated = await api.setJobState(job.id, state);
      if (matchesState(state, filters.state)) {
        setItems((prev) => prev.map((j) => (j.id === job.id ? { ...j, user_state: updated.user_state } : j)));
      } else {
        setItems((prev) => prev.filter((j) => j.id !== job.id));
        setTotal((t) => Math.max(0, t - 1));
        setUndo({ job, previous: job.user_state });
      }
    } catch (err) {
      setListError(toApiError(err));
    } finally {
      setBusyId(null);
    }
  };

  const undoChange = async () => {
    if (!undo) return;
    const { job, previous } = undo;
    setUndo(null);
    try {
      await api.setJobState(job.id, previous);
      void load(filters, 0);
    } catch (err) {
      setListError(toApiError(err));
    }
  };

  const prefs = settings.data?.job_preferences;
  const lastRun = searchResult ?? latest.data ?? null;
  const sourceNames = Object.fromEntries((sources.data?.sources ?? []).map((s) => [s.id, s.name]));
  const usable = (sources.data?.sources ?? []).filter((s) => s.enabled && s.key_configured);
  const hiddenElsewhere = Object.values(facets?.countries ?? {}).reduce((a, b) => a + b, 0);
  const filtersActive = JSON.stringify({ ...filters, q: qDraft }) !== JSON.stringify(DEFAULT_FILTERS);

  return (
    <div className="page page--wide">
      <header className="page__header">
        <h1>Jobs</h1>
        <p className="lede">
          Real listings from job sites and company careers pages, filtered to your target roles. CareerPilot never
          applies for you: you apply on the original site.
        </p>
      </header>

      <section className="panel search-panel" aria-labelledby="search-heading">
        <div className="search-panel__head">
          <div>
            <h2 id="search-heading">Find new jobs</h2>
            {prefs ? (
              <p className="search-panel__what">
                {prefs.role_categories.length ? prefs.role_categories.join(", ") : "No roles chosen"}
                {" in "}
                {prefs.countries.length ? prefs.countries.join(", ") : "any country"}
                {" · "}
                <Link to="/settings">Change</Link>
              </p>
            ) : (
              <p className="muted">Loading your preferences…</p>
            )}
            {sources.data && (
              <p className="field__help">
                Using {usable.length} of {sources.data.sources.length} sources: {usable.map((s) => s.name).join(", ")}.{" "}
                <Link to="/settings#job-sources">Manage sources</Link>
              </p>
            )}
          </div>
          <div className="search-panel__go">
            <label className="check-label">
              <input type="checkbox" checked={excludeSenior} onChange={(e) => setExcludeSenior(e.target.checked)} />
              Leave out senior, lead and manager roles
            </label>
            <button
              type="button"
              className="button"
              onClick={runSearch}
              disabled={searching || !prefs || prefs.role_categories.length === 0}
            >
              {searching ? "Searching…" : "Search now"}
            </button>
          </div>
        </div>
        {prefs && prefs.role_categories.length === 0 && (
          <p className="notice notice--warn notice__message">
            Add at least one role in <Link to="/settings">Settings</Link> so CareerPilot knows what to look for.
          </p>
        )}
        {searching && (
          <p className="progress" role="status">
            Asking each job source ({formatDuration(elapsed)}). This usually takes under a minute.
          </p>
        )}
        {searchError && <ErrorNotice error={searchError} onRetry={runSearch} />}
        {lastRun && !searching && (
          <details className="search-panel__last" open={searchResult !== null}>
            <summary>
              {searchResult ? "Results of this search" : `Last search: ${formatDate(lastRun.finished_at)}`}
              {` · ${lastRun.total_new} new`}
            </summary>
            <SearchSummary result={lastRun} />
            {lastRun.total_new > 0 && filters.found_since_run !== lastRun.run_id && (
              <button
                type="button"
                className="button button--quiet button--small"
                onClick={() => setFilter("found_since_run", lastRun.run_id)}
              >
                Show only the {lastRun.total_new} new job{lastRun.total_new === 1 ? "" : "s"}
              </button>
            )}
          </details>
        )}
      </section>

      <section aria-labelledby="list-heading" className="jobs-section">
        <h2 id="list-heading" className="section-title">
          Your jobs <span className="muted">({total})</span>
        </h2>

        <form className="filters" role="search" onSubmit={(e) => e.preventDefault()}>
          <div className="filters__field filters__field--grow">
            <label htmlFor="f-q">Search titles and companies</label>
            <input id="f-q" className="input" value={qDraft} onChange={(e) => setQDraft(e.target.value)} />
          </div>
          <FilterSelect
            id="f-country"
            label="Country"
            value={filters.country}
            onChange={(v) => setFilter("country", v)}
            allLabel="All countries"
            options={[
              ...(myCountries && myCountries.length
                ? ([[MY_COUNTRIES, `My countries (${myCountries.join(", ")})`]] as [string, string][])
                : []),
              ["Remote (Europe)", "Remote, Europe or worldwide"],
              ["Remote", "Any remote"],
              ...facetOptions(facets?.countries, (k) => k || "Not stated"),
            ]}
          />
          <FilterSelect
            id="f-level"
            label="Level"
            value={filters.level}
            onChange={(v) => setFilter("level", v)}
            options={facetOptions(facets?.levels, (k) => LEVEL_LABELS[k as ExperienceLevel] ?? k)}
          />
          <FilterSelect
            id="f-mode"
            label="Work mode"
            value={filters.work_mode}
            onChange={(v) => setFilter("work_mode", v)}
            options={facetOptions(facets?.work_modes, (k) => WORK_MODE_LABELS[k] ?? k)}
          />
          <FilterSelect
            id="f-source"
            label="Source"
            value={filters.source}
            onChange={(v) => setFilter("source", v)}
            options={facetOptions(facets?.sources, (k) => sourceNames[k] ?? k)}
          />
          <div className="filters__field">
            <label htmlFor="f-posted">Posted</label>
            <select
              id="f-posted"
              className="input"
              value={filters.posted_within_days}
              onChange={(e) => setFilter("posted_within_days", Number(e.target.value))}
            >
              <option value={0}>Any time</option>
              <option value={1}>Last 24 hours</option>
              <option value={3}>Last 3 days</option>
              <option value={7}>Last week</option>
              <option value={14}>Last 2 weeks</option>
              <option value={30}>Last month</option>
            </select>
          </div>
          <div className="filters__field">
            <label htmlFor="f-state">Show</label>
            <select
              id="f-state"
              className="input"
              value={filters.state}
              onChange={(e) => setFilter("state", e.target.value as Filters["state"])}
            >
              {Object.entries(STATE_LABELS).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </div>
          <div className="filters__field">
            <label htmlFor="f-sort">Sort by</label>
            <select
              id="f-sort"
              className="input"
              value={hasProfile === false && filters.sort === "match" ? "posted" : filters.sort}
              onChange={(e) => setFilter("sort", e.target.value as Filters["sort"])}
            >
              {hasProfile !== false && <option value="match">Best match</option>}
              <option value="posted">Newest posted</option>
              <option value="found">Recently found</option>
            </select>
          </div>
          {hasProfile && minScore > 0 && (
            <label className="check-label filters__check">
              <input
                type="checkbox"
                checked={filters.hide_low}
                onChange={(e) => setFilter("hide_low", e.target.checked)}
              />
              Hide scores below {minScore}
            </label>
          )}
          <label className="check-label filters__check">
            <input
              type="checkbox"
              checked={filters.include_closed}
              onChange={(e) => setFilter("include_closed", e.target.checked)}
            />
            Include closed jobs
          </label>
          {filtersActive && (
            <button type="button" className="link-button filters__clear" onClick={clearFilters}>
              Clear filters
            </button>
          )}
        </form>

        {hasProfile === false && (
          <p className="notice notice--draft notice__message">
            Match scores appear once your profile is saved. <Link to="/profile">Go to Resume profile</Link>
          </p>
        )}

        {filters.found_since_run && (
          <p className="notice notice--success notice__message">
            Showing only jobs found in the latest search.{" "}
            <button type="button" className="link-button" onClick={() => setFilter("found_since_run", "")}>
              Show all
            </button>
          </p>
        )}

        {undo && (
          <div className="notice notice--draft" role="status">
            <p className="notice__message">“{undo.job.title}” moved out of this list.</p>
            <div className="notice__actions">
              <button type="button" className="button button--quiet button--small" onClick={undoChange}>
                Undo
              </button>
              <button type="button" className="button button--quiet button--small" onClick={() => setUndo(null)}>
                Dismiss
              </button>
            </div>
          </div>
        )}

        {listError ? (
          <ErrorNotice error={listError} onRetry={() => load(filters, 0)} />
        ) : loading && items.length === 0 ? (
          <Loading />
        ) : items.length === 0 ? (
          <div className="empty">
            {hasProfile && filters.hide_low && minScore > 0 ? (
              <>
                <p>
                  No jobs score {minScore} or more{filtersActive ? " with these filters" : ""}. You can change the
                  minimum in Settings.
                </p>
                <button type="button" className="button button--quiet" onClick={() => setFilter("hide_low", false)}>
                  Show all scores
                </button>
              </>
            ) : !filtersActive && hiddenElsewhere > 0 ? (
              <>
                <p>
                  None of your jobs are in your countries yet. {hiddenElsewhere} job{hiddenElsewhere === 1 ? " is" : "s are"}{" "}
                  in other places.
                </p>
                <button type="button" className="button button--quiet" onClick={() => setFilter("country", "")}>
                  Show all countries
                </button>
              </>
            ) : filtersActive ? (
              <>
                <p>No jobs match these filters.</p>
                <button type="button" className="button button--quiet" onClick={clearFilters}>
                  Clear filters
                </button>
              </>
            ) : (
              <p>No jobs yet. Choose “Search now” to look for jobs that match your preferences.</p>
            )}
          </div>
        ) : (
          <>
            <div className="job-list">
              {items.map((job) => (
                <JobCard key={job.id} job={job} busy={busyId === job.id} onState={changeState} />
              ))}
            </div>
            {items.length < total && (
              <button
                type="button"
                className="button button--quiet load-more"
                disabled={loadingMore}
                onClick={() => load(filters, items.length)}
              >
                {loadingMore ? "Loading…" : `Show more (${total - items.length} left)`}
              </button>
            )}
          </>
        )}
      </section>
    </div>
  );
}

function facetOptions(counts: Record<string, number> | undefined, label: (key: string) => string): [string, string][] {
  if (!counts) return [];
  return Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .map(([key, count]) => [key || "__none__", `${label(key)} (${count})`]);
}

function FilterSelect({
  id,
  label,
  value,
  options,
  onChange,
  allLabel = "All",
}: {
  id: string;
  label: string;
  allLabel?: string;
  value: string;
  options: [string, string][];
  onChange: (value: string) => void;
}) {
  const known = options.some(([v]) => v === value);
  return (
    <div className="filters__field">
      <label htmlFor={id}>{label}</label>
      <select id={id} className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{allLabel}</option>
        {!known && value && value !== MY_COUNTRIES && <option value={value}>{value}</option>}
        {options
          // The first option for a value wins (e.g. a country called "Remote" and the "Any remote" choice).
          .filter(([v], i) => v !== "__none__" && options.findIndex(([o]) => o === v) === i)
          .map(([v, text]) => (
            <option key={v} value={v}>
              {text}
            </option>
          ))}
      </select>
    </div>
  );
}
