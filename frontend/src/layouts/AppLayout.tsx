import { NavLink, Outlet } from "react-router-dom";

const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/profile", label: "Resume profile", end: false },
  { to: "/jobs", label: "Jobs", end: false },
  { to: "/applications", label: "Applications", end: false },
  { to: "/tailored", label: "Tailored resumes", end: false },
  { to: "/letters", label: "Cover letters", end: false },
  { to: "/preflight", label: "Pre-flight check", end: false },
  { to: "/settings", label: "Settings", end: false },
];

export function AppLayout() {
  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <div className="brand">
          <svg className="brand__mark" viewBox="0 0 32 32" aria-hidden="true">
            <circle cx="16" cy="16" r="14" />
            <path d="M16 5 L19.5 16 L16 27 L12.5 16 Z" />
          </svg>
          <span className="brand__name">CareerPilot</span>
        </div>
        <nav aria-label="Main">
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
      <main id="main" className="main" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
