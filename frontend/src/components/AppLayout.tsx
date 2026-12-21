import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router";
import { APP_NAME, NAV_ITEMS } from "../config/navigation";

export function AppLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const location = useLocation();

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
          <div className="brand-subtitle">Stage 001 · Foundation</div>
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
              {item.id !== "dashboard" && item.id !== "subjects" && (
                <span className="nav-badge">Soon</span>
              )}
            </NavLink>
          ))}
        </nav>

        <div className="sidebar-footer">
          Placeholder shell only. No backend or AI features are connected yet.
        </div>
      </aside>

      <div className="content-area">
        <header className="topbar">
          <h1 className="topbar-title">{currentNav.label}</h1>
          <span className="status-pill">Stage 001 Shell</span>
        </header>

        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
