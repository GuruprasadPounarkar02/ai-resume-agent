import { Route, Routes } from "react-router-dom";
import { useDocumentTitle } from "./hooks/useDocumentTitle";
import { AppLayout } from "./layouts/AppLayout";
import { AgentPage } from "./pages/AgentPage";
import { ApplicationPage } from "./pages/ApplicationPage";
import { ApplicationsPage } from "./pages/ApplicationsPage";
import { ApplyQueuePage } from "./pages/ApplyQueuePage";
import { CoverLetterPage } from "./pages/CoverLetterPage";
import { CoverLettersPage } from "./pages/CoverLettersPage";
import { DashboardPage } from "./pages/DashboardPage";
import { JobDetailPage } from "./pages/JobDetailPage";
import { JobsPage } from "./pages/JobsPage";
import { PreflightPage } from "./pages/PreflightPage";
import { ResumeProfilePage } from "./pages/ResumeProfilePage";
import { ResumeVersionPage } from "./pages/ResumeVersionPage";
import { SettingsPage } from "./pages/SettingsPage";
import { TailoredResumesPage } from "./pages/TailoredResumesPage";

function NotFound() {
  useDocumentTitle("Page not found");
  return (
    <div className="page">
      <header className="page__header">
        <h1>Page not found</h1>
        <p className="lede">Use the menu on the left to find your way back.</p>
      </header>
    </div>
  );
}

export function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<DashboardPage />} />
        <Route path="profile" element={<ResumeProfilePage />} />
        <Route path="jobs" element={<JobsPage />} />
        <Route path="jobs/:id" element={<JobDetailPage />} />
        <Route path="tailored" element={<TailoredResumesPage />} />
        <Route path="tailored/:id" element={<ResumeVersionPage />} />
        <Route path="letters" element={<CoverLettersPage />} />
        <Route path="letters/:id" element={<CoverLetterPage />} />
        <Route path="applications" element={<ApplicationsPage />} />
        <Route path="applications/:id" element={<ApplicationPage />} />
        <Route path="queue" element={<ApplyQueuePage />} />
        <Route path="agent" element={<AgentPage />} />
        <Route path="preflight" element={<PreflightPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
