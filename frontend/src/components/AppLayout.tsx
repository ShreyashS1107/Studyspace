import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { APP_NAME, NAV_ITEMS } from "../config/navigation";

type Theme = "light" | "dark";

function getInitialTheme(): Theme {
  if (typeof window === "undefined") return "light";
  const current = document.documentElement.dataset.theme;
  if (current === "dark" || current === "light") return current;
  try {
    const saved = window.localStorage.getItem("studyspace-theme");
    if (saved === "dark" || saved === "light") return saved;
  } catch {
    // Ignore storage access errors.
  }
  return "light";
}

export function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [theme, setTheme] = useState<Theme>(getInitialTheme);
  const location = useLocation();

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      window.localStorage.setItem("studyspace-theme", theme);
    } catch {
      // Ignore storage access errors.
    }
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  };

  const currentNav =
    NAV_ITEMS.find((item) =>
      item.path === "/"
        ? location.pathname === "/"
        : location.pathname === item.path ||
          location.pathname.startsWith(`${item.path}/`),
    ) ?? NAV_ITEMS[0];

  const closeSidebar = () => setSidebarOpen(false);

  return (
    <div className="app-shell">
      <header className="mobile-header">
        <button
          type="button"
          className="menu-button"
          aria-label="Toggle navigation menu"
          aria-expanded={sidebarOpen}
          aria-controls="sidebar-nav"
          onClick={() => setSidebarOpen((open) => !open)}
        >
          Menu
        </button>
        <span className="mobile-brand">{APP_NAME}</span>
      </header>

      {sidebarOpen && (
        <div
          className="sidebar-backdrop"
          aria-hidden="true"
          onClick={closeSidebar}
        />
      )}

      <aside
        id="sidebar-nav"
        className={`sidebar ${sidebarOpen ? "sidebar--open" : ""}`}
        aria-label="Main navigation"
      >
        <div className="sidebar-header">
          <div className="brand-title">{APP_NAME}</div>
          <div className="brand-subtitle">AI Academic Platform</div>
        </div>

        <nav className="nav-list">
          {NAV_ITEMS.map((item) => (
            <NavLink
              key={item.id}
              to={item.path}
              end={item.path === "/"}
              onClick={closeSidebar}
              className={({ isActive }) =>
                `nav-link ${isActive ? "nav-link--active" : ""}`
              }
            >
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          All core StudySpace modules are connected to the FastAPI backend.
        </div>
      </aside>

      <div className="content-area">
        <header className="topbar">
          <h1 className="topbar-title">{currentNav.label}</h1>
          <div className="topbar-actions">
            <button
              type="button"
              className="theme-toggle"
              onClick={toggleTheme}
              aria-pressed={theme === "dark"}
              aria-label={
                theme === "dark"
                  ? "Switch to light mode"
                  : "Switch to dark mode"
              }
            >
              {theme === "dark" ? "☀ Light Mode" : "☾ Dark Mode"}
            </button>
            <span className="status-pill">Local Ready</span>
          </div>
        </header>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
