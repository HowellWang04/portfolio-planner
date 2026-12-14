import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import { StudentOnly } from './components/StudentOnly';
import { ToastProvider } from './components/Toast';
import { PortfolioPlan } from './pages/PortfolioPlan';
import { ProjectLibrary } from './pages/ProjectLibrary';
import { ReviewRevisions } from './pages/ReviewRevisions';
import { RoleEvidence } from './pages/RoleEvidence';
import { SessionProvider } from './session';
import { useSession } from './sessionContext';

function Home() {
  const { me } = useSession();
  return <Navigate to={me.role === 'reviewer' ? '/review' : '/projects'} replace />;
}

export function App() {
  return (
    <ToastProvider>
      <SessionProvider>
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Home />} />
            <Route
              path="projects"
              element={
                <StudentOnly title="Project library">
                  <ProjectLibrary />
                </StudentOnly>
              }
            />
            <Route
              path="evidence"
              element={
                <StudentOnly title="Role and evidence">
                  <RoleEvidence />
                </StudentOnly>
              }
            />
            <Route
              path="plan"
              element={
                <StudentOnly title="Portfolio plan">
                  <PortfolioPlan />
                </StudentOnly>
              }
            />
            <Route path="review" element={<ReviewRevisions />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </SessionProvider>
    </ToastProvider>
  );
}

function NotFound() {
  return (
    <section className="sheet blocked">
      <h1>Page not found</h1>
      <p>This address does not match any step.</p>
    </section>
  );
}
