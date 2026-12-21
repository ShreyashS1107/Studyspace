export interface NavItem {
  id: string;
  label: string;
  path: string;
  description: string;
}

export const APP_NAME = "StudySpace";

export const NAV_ITEMS: NavItem[] = [
  {
    id: "dashboard",
    label: "Dashboard",
    path: "/",
    description: "Overview of the StudySpace application shell.",
  },
  {
    id: "subjects",
    label: "My Subjects",
    path: "/subjects",
    description: "Manage courses, syllabi, and subject-specific study materials.",
  },
  {
    id: "study-assistant",
    label: "Study Assistant",
    path: "/study-assistant",
    description: "Interactive Q&A and concept explanations grounded in your notes.",
  },
  {
    id: "visual-learning",
    label: "Visual Learning",
    path: "/visual-learning",
    description: "Diagrams, concept maps, and visual summaries for complex topics.",
  },
  {
    id: "assignment-research",
    label: "Assignment & Research",
    path: "/assignment-research",
    description: "Structured assistance for assignments, outlines, and literature review.",
  },
  {
    id: "exam-mode",
    label: "Exam Mode",
    path: "/exam-mode",
    description: "Focused revision, practice questions, and self-assessment tools.",
  },
  {
    id: "academic-planner",
    label: "Academic Planner",
    path: "/academic-planner",
    description: "Track deadlines, study schedules, and semester milestones.",
  },
];

export const MODULE_ITEMS = NAV_ITEMS.filter((item) => item.id !== "dashboard");
