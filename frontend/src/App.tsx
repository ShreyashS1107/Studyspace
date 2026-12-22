import { Navigate, Route, Routes } from "react-router";
import { AppLayout } from "./components/AppLayout";
import { AcademicPlannerPage } from "./pages/AcademicPlannerPage";
import { AssignmentResearchPage } from "./pages/AssignmentResearchPage";
import { DashboardPage } from "./pages/DashboardPage";
import { ExamModePage } from "./pages/ExamModePage";
import { StudyAssistantPage } from "./pages/StudyAssistantPage";
import { SubjectDetailPage } from "./pages/SubjectDetailPage";
import { SubjectsPage } from "./pages/SubjectsPage";
import { VisualLearningPage } from "./pages/VisualLearningPage";

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="/subjects" element={<SubjectsPage />} />
        <Route path="/subjects/:subjectId" element={<SubjectDetailPage />} />
        <Route path="/study-assistant" element={<StudyAssistantPage />} />
        <Route path="/academic-planner" element={<AcademicPlannerPage />} />
        <Route path="/exam-mode" element={<ExamModePage />} />
        <Route path="/visual-learning" element={<VisualLearningPage />} />
        <Route path="/assignment-research" element={<AssignmentResearchPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
