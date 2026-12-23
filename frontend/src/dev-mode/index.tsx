/**
 * Dev Mode (frontend). Read-only: every request in this folder is a GET.
 * Mounted by App.tsx only when the build sets VITE_DEV_MODE=1. To remove it for production, delete this folder
 * and the single `DevMode` lines in src/App.tsx; nothing else imports from here.
 */
import { NavLink, Route, Routes } from 'react-router-dom';
import { Icon } from '@/ui';
import { WorkflowsPage } from './WorkflowsPage';
import { SampleWorkflowPage, WorkflowPage } from './WorkflowPage';
import { PipelinesPage } from './PipelinesPage';
import { GraphPage } from './GraphPage';
import s from './dev.module.css';

export default function DevMode() {
  const link = ({ isActive }: { isActive: boolean }) => [s.subLink, isActive ? s.subActive : ''].join(' ');
  return (
    <>
      <div className={s.banner} role="note">
        <span className={s.flag}><Icon name="terminal" size={14} />Dev Mode</span>
        <span className={s.bannerText}>Read-only. You are looking at recorded workflows and the document graph. Nothing here changes any data.</span>
      </div>
      <nav className={s.subnav} aria-label="Dev Mode">
        <NavLink to="/dev" end className={link}><Icon name="activity" size={16} />Workflows</NavLink>
        <NavLink to="/dev/pipelines" className={link}><Icon name="layers" size={16} />How it works</NavLink>
        <NavLink to="/dev/graph" className={link}><Icon name="network" size={16} />Knowledge graph</NavLink>
      </nav>
      <Routes>
        <Route index element={<WorkflowsPage />} />
        <Route path="workflows/:id" element={<WorkflowPage />} />
        <Route path="sample" element={<SampleWorkflowPage />} />
        <Route path="graph" element={<GraphPage />} />
        <Route path="pipelines" element={<PipelinesPage />} />
      </Routes>
    </>
  );
}
