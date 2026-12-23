import { useMemo, useState } from "react";

interface GraphNode {
  id: string;
  label: string;
  node_type?: string;
  category?: string;
  detail?: string;
}

interface GraphEdge {
  from_id: string;
  to_id: string;
  label?: string;
}

interface DiagramViewerProps {
  kind: "flowchart" | "concept_diagram";
  content: Record<string, unknown>;
}

const NODE_W = 190;
const NODE_H = 58;
const GAP_X = 70;
const GAP_Y = 54;

export function DiagramViewer({ kind, content }: DiagramViewerProps) {
  const nodes = useMemo(
    () => (Array.isArray(content.nodes) ? (content.nodes as GraphNode[]) : []),
    [content.nodes],
  );
  const edges = useMemo(
    () => (Array.isArray(content.edges) ? (content.edges as GraphEdge[]) : []),
    [content.edges],
  );
  const description = typeof content.description === "string" ? content.description : "";

  const [zoom, setZoom] = useState(1);
  const [selectedId, setSelectedId] = useState<string | null>(nodes[0]?.id ?? null);
  const [stepIdx, setStepIdx] = useState<number | null>(null);

  const layout = useMemo(() => {
    const positions = new Map<string, { x: number; y: number }>();
    if (kind === "flowchart") {
      nodes.forEach((n, idx) => {
        positions.set(n.id, { x: 110, y: 24 + idx * (NODE_H + GAP_Y) });
      });
      return {
        positions,
        width: 420,
        height: Math.max(180, 48 + nodes.length * (NODE_H + GAP_Y)),
      };
    }

    // Concept diagram: clean grid layout
    const cols = Math.max(2, Math.ceil(Math.sqrt(nodes.length)));
    nodes.forEach((n, idx) => {
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      positions.set(n.id, {
        x: 32 + col * (NODE_W + GAP_X),
        y: 32 + row * (NODE_H + GAP_Y + 12),
      });
    });
    const rows = Math.max(1, Math.ceil(nodes.length / cols));
    return {
      positions,
      width: Math.max(480, 64 + cols * (NODE_W + GAP_X) - GAP_X),
      height: Math.max(220, 64 + rows * (NODE_H + GAP_Y + 12)),
    };
  }, [kind, nodes]);

  if (nodes.length === 0) {
    return (
      <div className="planner-inline-error">
        Diagram data is empty or could not be rendered safely.
      </div>
    );
  }

  const activeId = stepIdx !== null ? nodes[stepIdx]?.id ?? null : selectedId;
  const activeNode = nodes.find((n) => n.id === activeId) ?? null;

  return (
    <div className="vl-diagram-wrap">
      {description && <p className="body-text">{description}</p>}

      <div className="vl-toolbar">
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.15).toFixed(2))))}
          >
            Zoom −
          </button>
          <span className="planner-task-meta">{Math.round(zoom * 100)}%</span>
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setZoom((z) => Math.min(1.6, Number((z + 0.15).toFixed(2))))}
          >
            Zoom +
          </button>
          <button type="button" className="btn-secondary" onClick={() => setZoom(1)}>
            Reset
          </button>
        </div>

        {kind === "flowchart" && (
          <div className="form-actions">
            <button
              type="button"
              className="btn-secondary"
              onClick={() =>
                setStepIdx((prev) =>
                  prev === null ? 0 : Math.max(0, prev - 1),
                )
              }
            >
              ← Prev Step
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() =>
                setStepIdx((prev) =>
                  prev === null ? 0 : Math.min(nodes.length - 1, prev + 1),
                )
              }
            >
              Next Step →
            </button>
            {stepIdx !== null && (
              <button
                type="button"
                className="btn-link"
                onClick={() => setStepIdx(null)}
              >
                Clear step highlight
              </button>
            )}
          </div>
        )}
      </div>

      <div className="vl-svg-scroll">
        <svg
          width={layout.width * zoom}
          height={layout.height * zoom}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          role="img"
          aria-label={kind === "flowchart" ? "Interactive flowchart" : "Interactive concept diagram"}
        >
          <defs>
            <marker
              id="vl-arrow"
              markerWidth="10"
              markerHeight="7"
              refX="9"
              refY="3.5"
              orient="auto"
            >
              <polygon points="0 0, 10 3.5, 0 7" fill="#64748b" />
            </marker>
          </defs>

          {edges.map((edge, idx) => {
            const p1 = layout.positions.get(edge.from_id);
            const p2 = layout.positions.get(edge.to_id);
            if (!p1 || !p2) return null;
            const x1 = p1.x + NODE_W / 2;
            const y1 = p1.y + NODE_H / 2;
            const x2 = p2.x + NODE_W / 2;
            const y2 = p2.y + NODE_H / 2;
            const mx = (x1 + x2) / 2;
            const my = (y1 + y2) / 2;
            return (
              <g key={`${edge.from_id}-${edge.to_id}-${idx}`}>
                <line
                  x1={x1}
                  y1={y1}
                  x2={x2}
                  y2={y2}
                  stroke="#64748b"
                  strokeWidth="2"
                  markerEnd="url(#vl-arrow)"
                />
                {edge.label && (
                  <g>
                    <rect
                      x={mx - 42}
                      y={my - 11}
                      width="84"
                      height="20"
                      rx="4"
                      fill="var(--surface)"
                      stroke="var(--border)"
                    />
                    <text
                      x={mx}
                      y={my + 3}
                      textAnchor="middle"
                      fontSize="11"
                      fill="var(--text-muted)"
                    >
                      {edge.label.slice(0, 16)}
                    </text>
                  </g>
                )}
              </g>
            );
          })}

          {nodes.map((node) => {
            const pos = layout.positions.get(node.id);
            if (!pos) return null;
            const isSelected = node.id === activeId;
            const fill = isSelected
              ? "var(--accent-bg)"
              : node.node_type === "decision"
                ? "var(--diagram-decision-bg)"
                : node.node_type === "start" || node.node_type === "end"
                  ? "var(--diagram-end-bg)"
                  : "var(--surface)";
            const stroke = isSelected
              ? "var(--accent)"
              : node.node_type === "decision"
                ? "#d97706"
                : "#64748b";

            return (
              <g
                key={node.id}
                transform={`translate(${pos.x}, ${pos.y})`}
                style={{ cursor: "pointer" }}
                onClick={() => {
                  setStepIdx(null);
                  setSelectedId(node.id);
                }}
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={node.node_type === "start" || node.node_type === "end" ? 28 : 8}
                  fill={fill}
                  stroke={stroke}
                  strokeWidth={isSelected ? 2.5 : 1.5}
                />
                <text
                  x={NODE_W / 2}
                  y={NODE_H / 2 + 4}
                  textAnchor="middle"
                  fontSize="12"
                  fontWeight={isSelected ? "700" : "500"}
                  fill="var(--text)"
                >
                  {node.label.length > 26 ? `${node.label.slice(0, 24)}…` : node.label}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {activeNode && (
        <div className="vl-node-inspector">
          <strong>{activeNode.label}</strong>
          {(activeNode.node_type || activeNode.category) && (
            <span className="placeholder-tag">
              {activeNode.node_type || activeNode.category}
            </span>
          )}
          {activeNode.detail && <p className="body-text">{activeNode.detail}</p>}
        </div>
      )}
    </div>
  );
}
