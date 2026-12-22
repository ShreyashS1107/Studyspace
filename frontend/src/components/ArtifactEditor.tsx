import { useState } from "react";
import {
  type GeneratedArtifact,
  getDocxExportUrl,
  getPptxExportUrl,
} from "../api/research";

interface SectionItem {
  heading: string;
  content: string;
  source_labels?: string[];
}

interface SlideItem {
  slide_number?: number;
  title: string;
  bullets: string[];
  visual_suggestion?: string;
  speaker_notes?: string;
  source_labels?: string[];
}

interface ArtifactEditorProps {
  subjectId: string;
  projectId: string;
  artifact: GeneratedArtifact;
  onSave: (title: string, content: Record<string, unknown>) => Promise<void>;
  onDelete: () => Promise<void>;
}

export function ArtifactEditor({
  subjectId,
  projectId,
  artifact,
  onSave,
  onDelete,
}: ArtifactEditorProps) {
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [title, setTitle] = useState(artifact.title);
  const [abstract, setAbstract] = useState(
    typeof artifact.content.abstract === "string" ? artifact.content.abstract : "",
  );
  const [sections, setSections] = useState<SectionItem[]>(() =>
    Array.isArray(artifact.content.sections)
      ? (artifact.content.sections as SectionItem[]).map((s) => ({ ...s }))
      : [],
  );
  const [slides, setSlides] = useState<SlideItem[]>(() =>
    Array.isArray(artifact.content.slides)
      ? (artifact.content.slides as SlideItem[]).map((s) => ({
          ...s,
          bullets: Array.isArray(s.bullets) ? [...s.bullets] : [],
        }))
      : [],
  );

  const references = Array.isArray(artifact.content.references)
    ? (artifact.content.references as string[])
    : [];
  const sourcedNote =
    typeof artifact.content.sourced_facts_note === "string"
      ? artifact.content.sourced_facts_note
      : "";

  const handleSave = async () => {
    setSaving(true);
    try {
      const updatedContent: Record<string, unknown> = {
        ...artifact.content,
        title,
      };
      if (sections.length > 0) updatedContent.sections = sections;
      if (slides.length > 0) updatedContent.slides = slides;
      if (typeof artifact.content.abstract === "string" || abstract) {
        updatedContent.abstract = abstract;
      }
      await onSave(title, updatedContent);
      setEditing(false);
    } finally {
      setSaving(false);
    }
  };

  return (
    <article className="exam-question-card">
      <div className="planner-task-top">
        <div>
          <strong>{artifact.title}</strong>
          <div className="planner-task-meta">
            {artifact.artifact_type} · v{artifact.version}
            {artifact.citation_style ? ` · ${artifact.citation_style}` : ""}
          </div>
        </div>
        <div className="form-actions">
          <button
            type="button"
            className="btn-secondary"
            onClick={() => setEditing((e) => !e)}
          >
            {editing ? "Cancel Edit" : "Edit"}
          </button>
          <a
            className="btn-secondary"
            href={getDocxExportUrl(subjectId, projectId, artifact.id)}
          >
            Export DOCX
          </a>
          {artifact.artifact_type === "presentation" && (
            <a
              className="btn-secondary"
              href={getPptxExportUrl(subjectId, projectId, artifact.id)}
            >
              Export PPTX
            </a>
          )}
          <button type="button" className="btn-danger" onClick={onDelete}>
            Delete
          </button>
        </div>
      </div>

      {editing ? (
        <div className="planner-form">
          <label className="form-field">
            <span>Title</span>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          {(typeof artifact.content.abstract === "string" || abstract) && (
            <label className="form-field">
              <span>Abstract</span>
              <textarea
                rows={3}
                value={abstract}
                onChange={(e) => setAbstract(e.target.value)}
              />
            </label>
          )}
          {sections.map((sec, idx) => (
            <div key={idx} className="vl-node-inspector">
              <label className="form-field">
                <span>Section Heading</span>
                <input
                  type="text"
                  value={sec.heading}
                  onChange={(e) =>
                    setSections((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, heading: e.target.value } : item,
                      ),
                    )
                  }
                />
              </label>
              <label className="form-field">
                <span>Content</span>
                <textarea
                  rows={4}
                  value={sec.content}
                  onChange={(e) =>
                    setSections((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, content: e.target.value } : item,
                      ),
                    )
                  }
                />
              </label>
            </div>
          ))}
          {slides.map((sl, idx) => (
            <div key={idx} className="vl-node-inspector">
              <label className="form-field">
                <span>Slide {sl.slide_number ?? idx + 1} Title</span>
                <input
                  type="text"
                  value={sl.title}
                  onChange={(e) =>
                    setSlides((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, title: e.target.value } : item,
                      ),
                    )
                  }
                />
              </label>
              <label className="form-field">
                <span>Bullets (one per line)</span>
                <textarea
                  rows={3}
                  value={sl.bullets.join("\n")}
                  onChange={(e) =>
                    setSlides((prev) =>
                      prev.map((item, i) =>
                        i === idx
                          ? { ...item, bullets: e.target.value.split("\n") }
                          : item,
                      ),
                    )
                  }
                />
              </label>
              <label className="form-field">
                <span>Speaker Notes</span>
                <textarea
                  rows={2}
                  value={sl.speaker_notes ?? ""}
                  onChange={(e) =>
                    setSlides((prev) =>
                      prev.map((item, i) =>
                        i === idx
                          ? { ...item, speaker_notes: e.target.value }
                          : item,
                      ),
                    )
                  }
                />
              </label>
            </div>
          ))}
          <button
            type="button"
            className="btn-primary"
            disabled={saving}
            onClick={handleSave}
          >
            {saving ? "Saving..." : "Save Changes"}
          </button>
        </div>
      ) : (
        <div className="vl-explanation">
          {abstract && (
            <div>
              <h4>Abstract</h4>
              <p className="body-text">{abstract}</p>
            </div>
          )}
          {sections.map((sec, idx) => (
            <div key={idx}>
              <h4>{sec.heading}</h4>
              <p className="body-text">{sec.content}</p>
              {sec.source_labels && sec.source_labels.length > 0 && (
                <p className="planner-task-meta">
                  Citations: {sec.source_labels.join(", ")}
                </p>
              )}
            </div>
          ))}
          {slides.map((sl, idx) => (
            <div key={idx} className="planner-summary-item" style={{ display: "block" }}>
              <strong>
                Slide {sl.slide_number ?? idx + 1}: {sl.title}
              </strong>
              <ul>
                {sl.bullets.map((b, bi) => (
                  <li key={bi}>{b}</li>
                ))}
              </ul>
              {sl.speaker_notes && (
                <p className="planner-task-meta">
                  Speaker notes: {sl.speaker_notes}
                </p>
              )}
            </div>
          ))}
          {references.length > 0 && (
            <div>
              <h4>References</h4>
              <ul>
                {references.map((r, ri) => (
                  <li key={ri}>{r}</li>
                ))}
              </ul>
            </div>
          )}
          {sourcedNote && (
            <div className="notice-box">{sourcedNote}</div>
          )}
        </div>
      )}
    </article>
  );
}
