import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Route, Routes, useNavigate } from 'react-router-dom';
import { ApiError, requestJson } from './api.js';
import { createTranslator, normaliseLocale } from './i18n.js';
import { applyTheme, loadTheme } from './theme.js';
import './styles.css';

const AuthContext = createContext(null);
const LocaleContext = createContext(() => (key) => key);

function useAuth() {
  return useContext(AuthContext);
}

function useTranslation() {
  return useContext(LocaleContext);
}

function AuthProvider({ children }) {
  const [state, setState] = useState({ loading: true, user: null, error: null });

  const loadUser = () => {
    setState((current) => ({ ...current, loading: true, error: null }));
    requestJson('/api/v1/me')
      .then((user) => setState({ loading: false, user, error: null }))
      .catch((error) => {
        if (error instanceof ApiError && error.status === 401) {
          setState({ loading: false, user: null, error: null });
        } else {
          setState({ loading: false, user: null, error });
        }
      });
  };

  useEffect(loadUser, []);
  return <AuthContext.Provider value={{ ...state, reload: loadUser }}>{children}</AuthContext.Provider>;
}

function Shell({ children }) {
  const [locale, setLocale] = useState(() => normaliseLocale(navigator.language));
  const [theme, setTheme] = useState(() => applyTheme(loadTheme()));
  const t = useMemo(() => createTranslator(locale), [locale]);

  const updateTheme = () => setTheme((current) => applyTheme(current === 'light' ? 'dark' : 'light'));
  return (
    <LocaleContext.Provider value={t}>
      <div className="app-shell">
      <a className="skip-link" href="#main-content">{t('skip')}</a>
      <header className="app-header">
        <Link className="brand" to="/">{t('appName')}</Link>
        <nav aria-label={t('dashboard')} className="app-nav">
          <Link to="/">{t('dashboard')}</Link>
        </nav>
        <div className="header-actions">
          <button type="button" onClick={updateTheme} aria-label={`${t('theme')}: ${t(theme)}`}>
            {t(theme)}
          </button>
          <label>
            <span className="visually-hidden">{t('language')}</span>
            <select value={locale} onChange={(event) => setLocale(event.target.value)}>
              <option value="en-CA">{t('english')}</option>
              <option value="fr-CA">{t('french')}</option>
            </select>
          </label>
        </div>
      </header>
        <main id="main-content" tabIndex="-1">{children}</main>
      </div>
    </LocaleContext.Provider>
  );
}

function LoadingState({ label }) {
  return <p role="status" className="state-card">{label}</p>;
}

function ErrorState({ message, retry }) {
  return (
    <section role="alert" className="state-card state-card--error">
      <p>{message}</p>
      <button type="button" onClick={retry}>Try again</button>
    </section>
  );
}

function EmptyState({ message }) {
  return <p className="state-card">{message}</p>;
}

function LoginPage() {
  const t = useTranslation();
  return <section className="page-card"><h1>{t('signIn')}</h1><p>{t('signInRequired')}</p><a className="button" href="/login/">{t('signIn')}</a></section>;
}

function DashboardPage() {
  const t = useTranslation();
  const { loading, user, error, reload } = useAuth();
  const navigate = useNavigate();
  useEffect(() => {
    if (!loading && !error && !user) navigate('/login', { replace: true });
  }, [error, loading, navigate, user]);
  if (loading) return <LoadingState label={t('loading')} />;
  if (error) return <ErrorState message={t('unavailable')} retry={reload} />;
  if (!user) return null;
  return (
    <section className="page-card">
      <p className="eyebrow">{t('dashboard')}</p>
      <h1>{user.display_name || user.email}</h1>
      <EmptyState message={t('empty')} />
    </section>
  );
}

function NotFoundPage() {
  const t = useTranslation();
  return <section className="page-card"><h1>404</h1><p>{t('unavailable')}</p><Link className="button" to="/">{t('dashboard')}</Link></section>;
}

function App() {
  return (
    <AuthProvider>
      <Shell>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </Shell>
    </AuthProvider>
  );
}

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
