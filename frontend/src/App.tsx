import { lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { HOME, useAuth } from '@/auth/AuthProvider';
import { RequireRole } from '@/auth/Guards';
import { DemoLoginPage, LoginPage } from '@/auth/LoginPage';
import { AppShell } from '@/layout/AppShell';
import { LoadingBlock } from '@/ui';
import { AskPage } from '@/features/ask/AskPage';
import { QuestionPage, QuestionsPage } from '@/features/ask/QuestionsPages';
import { AdminDashboard, AuditorDashboard } from '@/features/dashboards/Dashboards';
import { DocumentsPage } from '@/features/documents/DocumentsPage';
import { DocumentPage } from '@/features/documents/DocumentPage';
import { ReviewQueuePage } from '@/features/admin/ReviewQueuePage';
import { EscalationsPage } from '@/features/admin/EscalationsPage';
import { TrustPage } from '@/features/admin/TrustPage';
import { ConflictsPage, RulePage } from '@/features/audit/ConflictPages';
import { PassportPage, PassportsPage } from '@/features/audit/PassportPages';
import { NotFound } from '@/features/NotFound';

// Dev Mode is the only optional module. It is compiled in only when the build sets VITE_DEV_MODE=1;
// otherwise this expression is replaced by `undefined` and the folder never reaches the bundle.
const DevMode = import.meta.env.VITE_DEV_MODE ? lazy(() => import('./dev-mode')) : undefined;

function Home() {
  const { me } = useAuth();
  return me?.role === 'auditor' ? <Navigate to={HOME.auditor} replace /> : <AskPage />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/demo/:role" element={<DemoLoginPage />} />
      <Route element={<RequireRole />}>
        <Route element={<AppShell />}>
          <Route path="/" element={<Home />} />
          <Route element={<RequireRole roles={['end_user', 'admin']} />}>
            <Route path="/questions" element={<QuestionsPage />} />
            <Route path="/questions/:id" element={<QuestionPage />} />
          </Route>
          <Route element={<RequireRole roles={['admin']} />}>
            <Route path="/admin" element={<AdminDashboard />} />
            <Route path="/review" element={<ReviewQueuePage />} />
            <Route path="/escalations" element={<EscalationsPage />} />
          </Route>
          <Route element={<RequireRole roles={['auditor']} />}>
            <Route path="/audit" element={<AuditorDashboard />} />
          </Route>
          <Route element={<RequireRole roles={['admin', 'auditor']} />}>
            <Route path="/documents" element={<DocumentsPage />} />
            <Route path="/documents/:uid" element={<DocumentPage />} />
            <Route path="/trust" element={<TrustPage />} />
            <Route path="/conflicts" element={<ConflictsPage />} />
            <Route path="/conflicts/rule" element={<RulePage />} />
            <Route path="/passports" element={<PassportsPage />} />
            <Route path="/passports/:hash" element={<PassportPage />} />
          </Route>
          {DevMode ? <Route path="/dev/*" element={<Suspense fallback={<LoadingBlock label="Loading Dev Mode" />}><DevMode /></Suspense>} /> : null}
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
