import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Link, Route, Routes, useNavigate, useParams } from 'react-router-dom';
import { ApiError, requestJson } from './api.js';
import { createTranslator, normaliseLocale } from './i18n.js';
import { applyTheme, loadTheme } from './theme.js';
import { CarTrips, DeviceTokens } from './telemetry.jsx';
import './styles.css';

const AuthContext = createContext(null);
const LocaleContext = createContext(() => (key) => key);
const useAuth = () => useContext(AuthContext);
const useTranslation = () => useContext(LocaleContext);

function AuthProvider({ children }) {
  const [state, setState] = useState({ loading: true, user: null, error: null });
  const loadUser = () => {
    setState((current) => ({ ...current, loading: true, error: null }));
    requestJson('/api/v1/me').then((user) => setState({ loading: false, user, error: null })).catch((error) => {
      setState(error instanceof ApiError && error.status === 401
        ? { loading: false, user: null, error: null }
        : { loading: false, user: null, error });
    });
  };
  useEffect(loadUser, []);
  const logout = async () => {
    await requestJson('/logout/', { method: 'POST', body: '' });
    setState({ loading: false, user: null, error: null });
    window.location.assign('/login/');
  };
  return <AuthContext.Provider value={{ ...state, reload: loadUser, logout }}>{children}</AuthContext.Provider>;
}

function Shell({ children }) {
  const [locale, setLocale] = useState(() => normaliseLocale(navigator.language));
  const [theme, setTheme] = useState(() => applyTheme(loadTheme()));
  const t = useMemo(() => createTranslator(locale), [locale]);
  return <LocaleContext.Provider value={t}>
    <div className="app-shell">
      <a className="skip-link" href="#main-content">{t('skip')}</a>
      <header className="app-header">
        <Link className="brand" to="/">{t('appName')}</Link>
        <nav aria-label={t('dashboard')} className="app-nav"><Link to="/">{t('dashboard')}</Link>{' '}<Link to="/profile">{t('profile')}</Link></nav>
        <div className="header-actions">
          <button type="button" onClick={() => setTheme((current) => applyTheme(current === 'light' ? 'dark' : 'light'))} aria-label={`${t('theme')}: ${t(theme)}`}>{t(theme)}</button>
          <label><span className="visually-hidden">{t('language')}</span><select value={locale} onChange={(event) => setLocale(event.target.value)}><option value="en-CA">{t('english')}</option><option value="fr-CA">{t('french')}</option></select></label>
          <LogoutButton />
        </div>
      </header>
      <main id="main-content" tabIndex="-1">{children}</main>
    </div>
  </LocaleContext.Provider>;
}

function LogoutButton() {
  const t = useTranslation(); const auth = useAuth();
  return auth.user ? <button type="button" onClick={() => auth.logout()}>{t('signOut')}</button> : null;
}

function LoadingState({ label }) { return <p role="status" className="state-card">{label}</p>; }
function ErrorState({ message, retry }) { return <section role="alert" className="state-card state-card--error"><p>{message}</p><button type="button" onClick={retry}>Try again</button></section>; }
function LoginPage() { const t = useTranslation(); return <section className="page-card"><h1>{t('signIn')}</h1><p>{t('signInRequired')}</p><a className="button" href="/login/">{t('signIn')}</a></section>; }

function ProfilePage() {
  const t = useTranslation(); const auth = useAuth(); const [values, setValues] = useState(null); const [error, setError] = useState(null); const [saved, setSaved] = useState(false);
  useEffect(() => { if (auth.user) setValues({ first_name: auth.user.first_name, last_name: auth.user.last_name, display_name: auth.user.display_name, phone_number: auth.user.phone_number, is_mechanic: auth.user.is_mechanic }); }, [auth.user]);
  if (auth.loading || !values) return <LoadingState label={t('loading')} />;
  const submit = async (event) => { event.preventDefault(); setError(null); setSaved(false); try { await requestJson('/api/v1/me', { method: 'PATCH', body: JSON.stringify(values) }); await auth.reload(); setSaved(true); } catch (requestError) { setError(requestError.message); } };
  return <section className="page-card"><h1>{t('profile')}</h1><form className="form-card" onSubmit={submit}>{error && <p role="alert">{error}</p>}{saved && <p role="status">{t('saved')}</p>}
    {['first_name', 'last_name', 'display_name', 'phone_number'].map((field) => <label key={field}>{t(field)}<input value={values[field] || ''} onChange={(event) => setValues({ ...values, [field]: event.target.value })} /></label>)}
    <label><input type="checkbox" checked={values.is_mechanic} onChange={(event) => setValues({ ...values, is_mechanic: event.target.checked })} /> {t('mechanic')}</label>
    <button className="button" type="submit">{t('save')}</button></form><DeviceTokens t={t} /></section>;
}

function OnboardingPage() {
  const t = useTranslation(); const auth = useAuth(); const navigate = useNavigate(); const [values, setValues] = useState({ first_name: '', last_name: '', is_mechanic: false }); const [error, setError] = useState(null);
  const submit = async (event) => { event.preventDefault(); try { await requestJson('/api/v1/me/onboarding', { method: 'POST', body: JSON.stringify(values) }); await auth.reload(); navigate('/'); } catch (requestError) { setError(requestError.message); } };
  return <section className="page-card"><h1>{t('welcome')}</h1><form className="form-card" onSubmit={submit}>{error && <p role="alert">{error}</p>}<label>{t('firstName')}<input required value={values.first_name} onChange={(e) => setValues({ ...values, first_name: e.target.value })} /></label><label>{t('lastName')}<input value={values.last_name} onChange={(e) => setValues({ ...values, last_name: e.target.value })} /></label><label><input type="checkbox" checked={values.is_mechanic} onChange={(e) => setValues({ ...values, is_mechanic: e.target.checked })} /> {t('mechanic')}</label><button className="button" type="submit">{t('save')}</button></form></section>;
}

function FleetMembersPage() {
  const t = useTranslation(); const { fleetId } = useParams(); const members = useApi(`/api/v1/fleets/${fleetId}/members`); const [error, setError] = useState(null);
  if (members.loading) return <LoadingState label={t('loading')} />; if (members.error) return <ErrorState message={t('unavailable')} retry={members.reload} />;
  const changeRole = async (member, role) => { try { await requestJson(`/api/v1/fleets/${fleetId}/members/${member.id}/role`, { method: 'PATCH', body: JSON.stringify({ role }) }); members.reload(); } catch (requestError) { setError(requestError.message); } };
  return <section className="page-card"><h1>{t('members')}</h1>{error && <p role="alert">{error}</p>}<ul className="resource-list">{members.data.map((member) => <li key={member.id}><strong>{member.display_name || member.email}</strong><span>{member.email} <select value={member.role} onChange={(e) => changeRole(member, e.target.value)}><option value="viewer">{t('viewer')}</option><option value="mechanic">{t('mechanic')}</option><option value="admin">{t('admin')}</option></select></span></li>)}</ul></section>;
}

function useApi(path) {
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const load = () => {
    setState((current) => ({ ...current, loading: true, error: null }));
    requestJson(path).then((data) => setState({ loading: false, data, error: null })).catch((error) => setState({ loading: false, data: null, error }));
  };
  useEffect(load, [path]);
  return { ...state, reload: load };
}

function FleetForm({ fleet, onSaved, onCancel }) {
  const t = useTranslation();
  const [values, setValues] = useState({ name: fleet?.name || '', description: fleet?.description || '' });
  const [error, setError] = useState(null);
  const submit = async (event) => {
    event.preventDefault();
    try {
      const saved = await requestJson(fleet ? `/api/v1/fleets/${fleet.id}` : '/api/v1/fleets', { method: fleet ? 'PATCH' : 'POST', body: JSON.stringify(values) });
      onSaved(saved);
    } catch (requestError) { setError(requestError.message); }
  };
  return <form className="form-card" onSubmit={submit}>
    {error && <p role="alert">{error}</p>}
    <label>{t('name')}<input required value={values.name} onChange={(e) => setValues({ ...values, name: e.target.value })} /></label>
    <label>{t('description')}<textarea value={values.description} onChange={(e) => setValues({ ...values, description: e.target.value })} /></label>
    <button className="button" type="submit">{t('save')}</button> <button type="button" onClick={onCancel}>{t('cancel')}</button>
  </form>;
}

const carFields = ['usual_name', 'make', 'model', 'colour', 'year', 'vin', 'license_plate', 'mileage'];
function CarForm({ car, fleetId, onSaved, onCancel }) {
  const t = useTranslation();
  const [values, setValues] = useState(Object.fromEntries(carFields.map((field) => [field, car?.[field] ?? ''])));
  const [error, setError] = useState(null);
  const labels = { usual_name: t('usualName'), make: t('make'), model: t('model'), colour: t('colour'), year: t('year'), vin: t('vin'), license_plate: t('licensePlate'), mileage: t('mileage') };
  const submit = async (event) => {
    event.preventDefault();
    try {
      const saved = await requestJson(car ? `/api/v1/cars/${car.id}` : `/api/v1/fleets/${fleetId}/cars`, { method: car ? 'PATCH' : 'POST', body: JSON.stringify(values) });
      onSaved(saved);
    } catch (requestError) { setError(requestError.message); }
  };
  return <form className="form-card" onSubmit={submit}>
    {error && <p role="alert">{error}</p>}
    {carFields.map((field) => <label key={field}>{labels[field]}<input type={['year', 'mileage'].includes(field) ? 'number' : 'text'} required={['make', 'model'].includes(field)} value={values[field]} onChange={(e) => setValues({ ...values, [field]: e.target.value })} /></label>)}
    <button className="button" type="submit">{t('save')}</button> <button type="button" onClick={onCancel}>{t('cancel')}</button>
  </form>;
}

function DashboardPage() {
  const t = useTranslation(); const auth = useAuth(); const navigate = useNavigate(); const fleets = useApi('/api/v1/fleets'); const [editing, setEditing] = useState(false);
  useEffect(() => { if (!auth.loading && !auth.error && !auth.user) navigate('/login', { replace: true }); }, [auth, navigate]);
  if (auth.loading || fleets.loading) return <LoadingState label={t('loading')} />;
  if (auth.error || fleets.error) return <ErrorState message={t('unavailable')} retry={() => { auth.reload(); fleets.reload(); }} />;
  if (!auth.user) return null;
  if (!auth.user.onboarding_completed) return <OnboardingPage />;
  return <section className="page-card"><p className="eyebrow">{t('dashboard')}</p><h1>{auth.user.display_name || auth.user.email}</h1>
    <div className="section-heading"><h2>{t('fleets')}</h2><button type="button" onClick={() => setEditing(true)}>{t('addFleet')}</button></div>
    {editing && <FleetForm onSaved={(fleet) => navigate(`/fleets/${fleet.id}`)} onCancel={() => setEditing(false)} />}
    {!fleets.data.length ? <p>{t('noFleets')}</p> : <ul className="resource-list">{fleets.data.map((fleet) => <li key={fleet.id}><Link to={`/fleets/${fleet.id}`}>{fleet.name}</Link><span>{fleet.description}</span></li>)}</ul>}
  </section>;
}

function FleetPage() {
  const t = useTranslation(); const { fleetId } = useParams(); const fleet = useApi(`/api/v1/fleets/${fleetId}`); const cars = useApi(`/api/v1/fleets/${fleetId}/cars`); const [editing, setEditing] = useState(false); const [adding, setAdding] = useState(false); const navigate = useNavigate();
  if (fleet.loading || cars.loading) return <LoadingState label={t('loading')} />;
  if (fleet.error || cars.error) return <ErrorState message={t('unavailable')} retry={() => { fleet.reload(); cars.reload(); }} />;
  return <section className="page-card"><p className="eyebrow">{t('fleet')}</p><div className="section-heading"><h1>{fleet.data.name}</h1><div><button type="button" onClick={() => setEditing(true)}>{t('edit')}</button>{' '}<Link className="button" to={`/fleets/${fleetId}/members`}>{t('members')}</Link></div></div><p>{fleet.data.description}</p>
    {editing && <FleetForm fleet={fleet.data} onSaved={() => { setEditing(false); fleet.reload(); }} onCancel={() => setEditing(false)} />}
    <div className="section-heading"><h2>{t('cars')}</h2><button type="button" onClick={() => setAdding(true)}>{t('addCar')}</button></div>
    {adding && <CarForm fleetId={fleetId} onSaved={(car) => navigate(`/cars/${car.id}`)} onCancel={() => setAdding(false)} />}
    {!cars.data.length ? <p>{t('noCars')}</p> : <ul className="resource-list">{cars.data.map((car) => <li key={car.id}><Link to={`/cars/${car.id}`}>{car.usual_name || car.make}</Link><span>{car.make} {car.model}</span></li>)}</ul>}
  </section>;
}

function MaintenancePanel({ carId }) {
  const t = useTranslation();
  const jobs = useApi(`/api/v1/cars/${carId}/work-jobs`);
  const reports = useApi(`/api/v1/cars/${carId}/reports`);
  const inspections = useApi(`/api/v1/cars/${carId}/inspections`);
  const documents = useApi(`/api/v1/cars/${carId}/documents`);
  const [draft, setDraft] = useState(null);
  const [error, setError] = useState(null);
  const create = async (path, body, reload) => {
    try {
      await requestJson(`/api/v1/cars/${carId}/${path}`, { method: 'POST', body: JSON.stringify(body) });
      reload();
      setDraft(null);
    } catch (requestError) { setError(requestError.message); }
  };
  if ([jobs, reports, inspections, documents].some((resource) => resource.loading)) return <LoadingState label={t('loading')} />;
  if ([jobs, reports, inspections, documents].some((resource) => resource.error)) return <ErrorState message={t('unavailable')} retry={() => [jobs, reports, inspections, documents].forEach((resource) => resource.reload())} />;
  return <section aria-labelledby="maintenance-heading">
    <div className="section-heading"><h2 id="maintenance-heading">{t('maintenance')}</h2><div>
      <button type="button" onClick={() => setDraft('job')}>{t('workJobs')} +</button>{' '}
      <button type="button" onClick={() => setDraft('report')}>{t('reports')} +</button>{' '}
      <button type="button" onClick={() => setDraft('inspection')}>{t('inspections')} +</button>{' '}
      <button type="button" onClick={() => setDraft('document')}>{t('documents')} +</button>
    </div></div>
    {error && <p role="alert">{error}</p>}
    {draft === 'job' && <form className="form-card" onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void create('work-jobs', { title: form.get('title'), notes: form.get('notes'), status: 'pending', urgency: 'ahead', required_items: [] }, jobs.reload); }}>
      <label>{t('title')}<input name="title" required /></label><label>{t('notes')}<textarea name="notes" /></label><button className="button" type="submit">{t('save')}</button>
    </form>}
    {draft === 'report' && <form className="form-card" onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void create('reports', { job_name: form.get('title'), date_done: new Date().toISOString().slice(0, 10), note: form.get('notes') }, reports.reload); }}>
      <label>{t('title')}<input name="title" required /></label><label>{t('notes')}<textarea name="notes" /></label><button className="button" type="submit">{t('save')}</button>
    </form>}
    {draft === 'document' && <form className="form-card" onSubmit={(event) => { event.preventDefault(); const form = new FormData(event.currentTarget); void create('documents', { title: form.get('title'), content: form.get('notes') }, documents.reload); }}>
      <label>{t('title')}<input name="title" required /></label><label>{t('notes')}<textarea name="notes" /></label><button className="button" type="submit">{t('save')}</button>
    </form>}
    {draft === 'inspection' && <InspectionDraft carId={carId} onSaved={() => { inspections.reload(); setDraft(null); }} />}
    <div className="maintenance-grid">
      <ResourceGroup title={t('workJobs')} items={jobs.data} empty={t('noMaintenance')} render={(item) => <><strong>{item.title}</strong><span>{item.status}</span></>} />
      <ResourceGroup title={t('reports')} items={reports.data} empty={t('noMaintenance')} render={(item) => <><strong>{item.job_name}</strong><span>{item.date_done}</span></>} />
      <ResourceGroup title={t('inspections')} items={inspections.data} empty={t('noInspections')} render={(item) => <><strong>{item.is_draft ? t('saveDraft') : t('finalize')}</strong><span>{item.notes || '—'}</span></>} />
      <ResourceGroup title={t('documents')} items={documents.data} empty={t('noDocuments')} render={(item) => <><strong>{item.title}</strong><span>{item.content || '—'}</span></>} />
    </div>
  </section>;
}

function ResourceGroup({ title, items, empty, render }) {
  return <section className="page-card"><h3>{title}</h3>{!items.length ? <p>{empty}</p> : <ul className="resource-list">{items.map((item) => <li key={item.id}>{render(item)}</li>)}</ul>}</section>;
}

function InspectionDraft({ carId, onSaved }) {
  const t = useTranslation(); const [inspection, setInspection] = useState(null); const [notes, setNotes] = useState(''); const [error, setError] = useState(null);
  useEffect(() => { requestJson(`/api/v1/cars/${carId}/inspections`, { method: 'POST', body: JSON.stringify({ notes: '', enabled_categories: [] }) }).then((value) => { setInspection(value); setNotes(value.notes); }).catch((requestError) => setError(requestError.message)); }, [carId]);
  useEffect(() => { if (!inspection) return undefined; const timer = setTimeout(() => requestJson(`/api/v1/inspections/${inspection.id}`, { method: 'PATCH', body: JSON.stringify({ notes }) }).catch((requestError) => setError(requestError.message)), 500); return () => clearTimeout(timer); }, [inspection, notes]);
  if (error) return <p role="alert">{error}</p>;
  if (!inspection) return <LoadingState label={t('loading')} />;
  return <form className="form-card" onSubmit={(event) => { event.preventDefault(); requestJson(`/api/v1/inspections/${inspection.id}/finalize`, { method: 'POST', body: JSON.stringify({ notes }) }).then(onSaved).catch((requestError) => setError(requestError.message)); }}>
    <label>{t('notes')}<textarea value={notes} onChange={(event) => setNotes(event.target.value)} /></label><button className="button" type="submit">{t('finalize')}</button>
  </form>;
}

function CarPage() {
  const t = useTranslation(); const { carId } = useParams(); const car = useApi(`/api/v1/cars/${carId}`); const [editing, setEditing] = useState(false); const navigate = useNavigate();
  if (car.loading) return <LoadingState label={t('loading')} />;
  if (car.error) return <ErrorState message={t('unavailable')} retry={car.reload} />;
  return <section className="page-card"><p className="eyebrow">{t('cars')}</p><h1>{car.data.usual_name || car.data.make}</h1><dl><dt>{t('make')}</dt><dd>{car.data.make}</dd><dt>{t('model')}</dt><dd>{car.data.model}</dd><dt>{t('vin')}</dt><dd>{car.data.vin || '—'}</dd><dt>{t('licensePlate')}</dt><dd>{car.data.license_plate || '—'}</dd></dl><button type="button" onClick={() => setEditing(true)}>{t('edit')}</button>
    {editing && <CarForm car={car.data} onSaved={() => { setEditing(false); car.reload(); }} onCancel={() => setEditing(false)} />}
    <MaintenancePanel carId={carId} />
    <CarTrips carId={carId} t={t} />
    <p><Link to={`/fleets/${car.data.fleet_id}`}>{t('fleet')}</Link> · <button type="button" onClick={() => navigate(-1)}>{t('cancel')}</button></p>
  </section>;
}

function NotFoundPage() { const t = useTranslation(); return <section className="page-card"><h1>404</h1><p>{t('unavailable')}</p><Link className="button" to="/">{t('dashboard')}</Link></section>; }
function App() { return <AuthProvider><Shell><Routes><Route path="/" element={<DashboardPage />} /><Route path="/login" element={<LoginPage />} /><Route path="/profile" element={<ProfilePage />} /><Route path="/onboarding" element={<OnboardingPage />} /><Route path="/fleets/:fleetId" element={<FleetPage />} /><Route path="/fleets/:fleetId/members" element={<FleetMembersPage />} /><Route path="/cars/:carId" element={<CarPage />} /><Route path="*" element={<NotFoundPage />} /></Routes></Shell></AuthProvider>; }
createRoot(document.getElementById('root')).render(<React.StrictMode><BrowserRouter><App /></BrowserRouter></React.StrictMode>);
