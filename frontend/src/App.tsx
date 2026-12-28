import { Link, Route, Routes } from "react-router-dom";

import { AppLayout, ProtectedRoute } from "./components/Layout";
import AiRoadmapPage from "./pages/AiRoadmapPage";
import AuditPage from "./pages/Audit";
import CreateInstancePage from "./pages/CreateInstance";
import DashboardPage from "./pages/Dashboard";
import DemoPage from "./pages/Demo";
import ExecutivePage from "./pages/Executive";
import HelpPage from "./pages/Help";
import InstanceDetailPage from "./pages/InstanceDetail";
import InstancesPage from "./pages/Instances";
import LandingPage from "./pages/Landing";
import LoginPage from "./pages/Login";
import PolicyPage from "./pages/Policy";
import ProfilePage from "./pages/Profile";
import ProvidersPage from "./pages/Providers";

function NotFoundPage() {
  return (
    <div className="page-center">
      <div className="auth-card">
        <h1>Page not found</h1>
        <p className="muted">The page you requested does not exist.</p>
        <Link to="/" className="btn btn-primary">
          Go to landing page
        </Link>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage />} />
      <Route path="/app" element={<AppLayout />}>
        {/* Public self-service demonstration and roadmap: no cloud credentials required. */}
        <Route path="demo" element={<DemoPage />} />
        <Route path="ai-roadmap" element={<AiRoadmapPage />} />
        <Route element={<ProtectedRoute />}>
          <Route index element={<DashboardPage />} />
          <Route path="executive" element={<ExecutivePage />} />
          <Route path="providers" element={<ProvidersPage />} />
          <Route path="instances" element={<InstancesPage />} />
          <Route path="instances/detail" element={<InstanceDetailPage />} />
          <Route path="create" element={<CreateInstancePage />} />
          <Route path="policy" element={<PolicyPage />} />
          <Route path="audit" element={<AuditPage />} />
          <Route path="help" element={<HelpPage />} />
          <Route path="settings" element={<ProfilePage />} />
        </Route>
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}
