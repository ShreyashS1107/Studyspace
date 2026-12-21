import { Navigate, Route, Routes } from "react-router";
import { AppLayout } from "./components/AppLayout";
import { MODULE_ITEMS } from "./config/navigation";
import { DashboardPage } from "./pages/DashboardPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { SubjectDetailPage } from "./pages/SubjectDetailPage";
import { SubjectsPage } from "./pages/SubjectsPage";

const PLACEHOLDER_ITEMS = MODULE_ITEMS.filter((item) => item.id !== "subjects");

export default function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="/subjects" element={<SubjectsPage />} />
        <Route path="/subjects/:subjectId" element={<SubjectDetailPage />} />
        {PLACEHOLDER_ITEMS.map((item) => (
          <Route
            key={item.id}
            path={item.path}
            element={<PlaceholderPage item={item} />}
          />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
