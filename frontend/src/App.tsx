import React, { useEffect, useState } from 'react';
import { BarChart3, Moon, PanelsTopLeft, ShieldCheck, Sun } from 'lucide-react';
import { PlaygroundPage } from './pages/PlaygroundPage';
import { EvaluationPage } from './pages/EvaluationPage';

type Page = 'playground' | 'evaluation';
const pages = [
  { id: 'playground', label: 'Playground', Icon: PanelsTopLeft },
  { id: 'evaluation', label: 'Evaluation', Icon: BarChart3 },
] as const;

function initialTheme() {
  try {
    const preference = localStorage.getItem('theme');
    if (preference === 'dark' || preference === 'light') return preference;
  } catch { /* Storage can be unavailable in private windows. */ }
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export const App: React.FC = () => {
  const [page, setPage] = useState<Page>('playground');
  const [visitedEvaluation, setVisitedEvaluation] = useState(false);
  const [theme, setTheme] = useState(initialTheme);
  const dark = theme === 'dark';

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try { localStorage.setItem('theme', theme); } catch { /* Use the theme for this session. */ }
  }, [theme]);

  function navigate(next: Page) {
    setPage(next);
    if (next === 'evaluation') setVisitedEvaluation(true);
  }

  return (
    <div className="app-shell">
      <a className="skip-to-workspace" href="#workspace-main">Skip to workspace</a>
      <header className="app-masthead">
        <div className="masthead-inner">
          <button className="brand-lockup" aria-label="TRSM Middleware home" onClick={() => navigate('playground')}>
            <span className="brand-symbol"><ShieldCheck size={24} strokeWidth={2.2} aria-hidden="true" /></span>
            <span className="brand-name">TRSM</span>
            <span className="brand-descriptor">Middleware</span>
          </button>
          <nav aria-label="Main" className="app-navigation">
            {pages.map(({ id, label, Icon }) => (
              <button key={id} type="button" aria-current={page === id ? 'page' : undefined} onClick={() => navigate(id)}>
                <Icon size={15} strokeWidth={1.8} aria-hidden="true" />{label}
              </button>
            ))}
          </nav>
          <button className="theme-toggle" aria-label="Dark mode" aria-pressed={dark} title={dark ? 'Use light theme' : 'Use dark theme'} onClick={() => setTheme(dark ? 'light' : 'dark')}>
            {dark ? <Sun size={18} /> : <Moon size={17} />}
          </button>
        </div>
      </header>
      <main id="workspace-main" tabIndex={-1}>
        <div hidden={page !== 'playground'}><PlaygroundPage /></div>
        {visitedEvaluation && <div hidden={page !== 'evaluation'}><EvaluationPage /></div>}
      </main>
    </div>
  );
};

export default App;
