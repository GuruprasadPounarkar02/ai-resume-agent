import { useCallback, useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../services/api";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/profile", label: "Resume profile", end: false },
  { to: "/jobs", label: "Jobs", end: false },
  { to: "/applications", label: "Applications", end: false },
  { to: "/queue", label: "Apply queue", end: false },
  { to: "/agent", label: "AI agent", end: false },
  { to: "/tailored", label: "Tailored resumes", end: false },
  { to: "/letters", label: "Cover letters", end: false },
  { to: "/preflight", label: "Pre-flight check", end: false },
  { to: "/settings", label: "Settings", end: false },
];

const HEALTH_INTERVAL_MS = 20_000;

/** Checks the backend now and then, and when the tab regains focus. */
function useBackendReachable() {
  const [reachable, setReachable] = useState(true);
  const [checking, setChecking] = useState(false);

  const check = useCallback(async () => {
    setChecking(true);
    try {
      await api.health();
      setReachable(true);
    } catch {
      setReachable(false);
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    void check();
    const timer = window.setInterval(() => {
      if (document.visibilityState === "visible") void check();
    }, HEALTH_INTERVAL_MS);
    const onFocus = () => void check();
    window.addEventListener("focus", onFocus);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", onFocus);
    };
  }, [check]);

  return { reachable, checking, check };
}

export function AppLayout() {
  const location = useLocation();
  const [menuOpen, setMenuOpen] = useState(false);
  const mainRef = useRef<HTMLElement>(null);
  const firstRender = useRef(true);
  const backend = useBackendReachable();

  // After moving to another page: close the mobile menu, start at the top, and move keyboard
  // and screen-reader focus to the new page (as a full page load would).
  useEffect(() => {
    setMenuOpen(false);
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    window.scrollTo(0, 0);
    mainRef.current?.focus({ preventScroll: true });
  }, [location.pathname]);

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar" aria-label="CareerPilot">
        <div className="sidebar__top">
          <div className="brand">
            <svg className="brand__mark" viewBox="0 0 32 32" aria-hidden="true">
              <circle cx="16" cy="16" r="14" />
              <path d="M16 5 L19.5 16 L16 27 L12.5 16 Z" />
            </svg>
            <span className="brand__name">CareerPilot</span>
          </div>
          <button
            type="button"
            className="menu-toggle"
            aria-expanded={menuOpen}
            aria-controls="main-nav"
            onClick={() => setMenuOpen((open) => !open)}
          >
            {menuOpen ? "Close" : "Menu"}
          </button>
        </div>
        <nav id="main-nav" aria-label="Main" className={menuOpen ? "is-open" : ""}>
          <ul className="nav">
            {NAV.map((item) => (
              <li key={item.to}>
                <NavLink to={item.to} end={item.end} className="nav__link">
                  {item.label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <p className="sidebar__foot">
          AI runs on this computer through Ollama. Your resume never goes to a cloud AI service.
        </p>
      </aside>
      <main id="main" className="main" tabIndex={-1} ref={mainRef}>
        {!backend.reachable && (
          <div className="notice notice--fault backend-down" role="alert">
            <p className="notice__message">CareerPilot can't reach its backend.</p>
            <p className="notice__hint">
              Start it in a terminal: <code>cd backend</code>, activate the virtual environment, then{" "}
              <code>uvicorn app.main:app --reload --host 127.0.0.1 --port 8000</code>. Your data is safe; it's stored in{" "}
              <code>backend/data</code>.
            </p>
            <button type="button" className="button button--small" onClick={backend.check} disabled={backend.checking}>
              {backend.checking ? "Checking…" : "Try again"}
            </button>
          </div>
        )}
        <Outlet />
      </main>
    </div>
  );
}
