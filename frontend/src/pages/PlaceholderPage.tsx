import { Link } from "react-router";
import type { NavItem } from "../config/navigation";

interface PlaceholderPageProps {
  item: NavItem;
}

export function PlaceholderPage({ item }: PlaceholderPageProps) {
  return (
    <div className="page">
      <section className="panel">
        <div className="placeholder-header">
          <h2 className="section-title">{item.label}</h2>
          <span className="placeholder-tag">Not Implemented</span>
        </div>

        <p className="body-text">{item.description}</p>

        <div className="notice-box" role="status">
          <strong>Placeholder Route:</strong> This module is not functional in
          Stage 001. It exists only to verify application navigation and layout
          structure.
        </div>

        <Link to="/" className="back-link">
          Back to Dashboard
        </Link>
      </section>
    </div>
  );
}
