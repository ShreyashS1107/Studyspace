import { Link } from "react-router";
import { BackendStatus } from "../components/BackendStatus";
import { APP_NAME, MODULE_ITEMS } from "../config/navigation";

export function DashboardPage() {
  return (
    <div className="page">
      <section className="panel">
        <h2 className="section-title">Welcome to {APP_NAME}</h2>
        <p className="body-text">
          This is the Stage 002 application shell for the AI Academic Platform
          project. Navigation and routing are active, and the FastAPI backend
          health check is connected below. Authentication, databases, document
          uploads, and AI features are not implemented yet.
        </p>
      </section>

      <BackendStatus />

      <section>
        <h2 className="section-heading">Planned Modules (Placeholders)</h2>
        <div className="card-grid">
          {MODULE_ITEMS.map((module) => (
            <Link
              key={module.id}
              to={module.path}
              className="module-card"
            >
              <div className="module-card-header">
                <h3 className="module-card-title">{module.label}</h3>
                <span className="placeholder-tag">Placeholder</span>
              </div>
              <p className="module-card-text">{module.description}</p>
            </Link>
          ))}
        </div>
      </section>
    </div>
  );
}
