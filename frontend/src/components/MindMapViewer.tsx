import { useState } from "react";

interface MindBranch {
  id: string;
  label: string;
  summary?: string;
  children?: MindBranch[];
}

interface MindMapViewerProps {
  content: Record<string, unknown>;
}

function BranchNode({
  branch,
  depth,
}: {
  branch: MindBranch;
  depth: number;
}) {
  const [expanded, setExpanded] = useState(true);
  const children = Array.isArray(branch.children) ? branch.children : [];
  const hasChildren = children.length > 0;

  return (
    <li className={`vl-mm-item vl-mm-depth-${Math.min(depth, 3)}`}>
      <div className="vl-mm-node">
        {hasChildren ? (
          <button
            type="button"
            className="vl-mm-toggle"
            aria-expanded={expanded}
            onClick={() => setExpanded((e) => !e)}
          >
            {expanded ? "−" : "+"}
          </button>
        ) : (
          <span className="vl-mm-dot" aria-hidden="true" />
        )}
        <div>
          <strong>{branch.label}</strong>
          {branch.summary && (
            <p className="planner-task-meta">{branch.summary}</p>
          )}
        </div>
      </div>
      {hasChildren && expanded && (
        <ul className="vl-mm-children">
          {children.map((child) => (
            <BranchNode key={child.id} branch={child} depth={depth + 1} />
          ))}
        </ul>
      )}
    </li>
  );
}

export function MindMapViewer({ content }: MindMapViewerProps) {
  const rootLabel =
    typeof content.root_label === "string" ? content.root_label : "Mind Map";
  const description =
    typeof content.description === "string" ? content.description : "";
  const branches = Array.isArray(content.branches)
    ? (content.branches as MindBranch[])
    : [];
  const [zoom, setZoom] = useState(1);

  if (branches.length === 0) {
    return (
      <div className="planner-inline-error">
        Mind map data is empty or could not be rendered.
      </div>
    );
  }

  return (
    <div className="vl-diagram-wrap">
      {description && <p className="body-text">{description}</p>}

      <div className="vl-toolbar">
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setZoom((z) => Math.max(0.75, Number((z - 0.1).toFixed(2))))}
          >
            Zoom −
          </button>
          <span className="planner-task-meta">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setZoom((z) => Math.min(1.4, Number((z + 0.1).toFixed(2))))}
          >
            Zoom +
          </button>
        </div>
      </div>

      <div className="vl-mm-canvas" style={{ fontSize: `${zoom}rem` }}>
        <div className="vl-mm-root">{rootLabel}</div>
        <ul className="vl-mm-tree">
          {branches.map((branch) => (
            <BranchNode key={branch.id} branch={branch} depth={1} />
          ))}
        </ul>
      </div>
    </div>
  );
}
