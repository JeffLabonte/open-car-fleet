import { useEffect, useRef, useState } from 'react';
import { requestJson } from './api.js';
import { distanceDifference, plotCoordinates, pointMeasurements } from './telemetry.js';
import './telemetry.css';

function useTelemetry(path) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setData(null); setError('');
    requestJson(path, { signal: controller.signal }).then(setData).catch((failure) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [path, revision]);
  return { data, error, reload: () => setRevision((value) => value + 1) };
}

function RequestState({ data, error, reload, t }) {
  if (error) return <p role="alert">{error} <button type="button" onClick={reload}>{t('retry')}</button></p>;
  return !data ? <p role="status">{t('loading')}</p> : null;
}

export function DeviceTokens({ t }) {
  const devices = useTelemetry('/api/v1/me/device-tokens');
  const [label, setLabel] = useState('');
  const [token, setToken] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const create = async (event) => {
    event.preventDefault(); setBusy(true); setToken(''); setError('');
    try {
      const result = await requestJson('/api/v1/me/device-tokens', { method: 'POST', body: JSON.stringify({ label }) });
      setToken(result.token); setLabel(''); devices.reload();
    } catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  const revoke = async (id) => {
    setBusy(true); setToken(''); setError('');
    try { await requestJson(`/api/v1/me/device-tokens/${id}`, { method: 'DELETE' }); devices.reload(); }
    catch (failure) { setError(failure.message); }
    finally { setBusy(false); }
  };
  return <section className="page-card"><h2>{t('deviceTokens')}</h2><p>{t('deviceTokenHelp')}</p>
    <RequestState {...devices} t={t} />{error && <p role="alert">{error}</p>}
    <form onSubmit={create} className="form-card">
      <label>{t('deviceLabel')}<input required maxLength={100} value={label} onChange={(event) => setLabel(event.target.value)} /></label>
      <button disabled={busy} type="submit">{t('createToken')}</button>
    </form>
    {token && <section role="status"><p>{t('tokenOnce')}</p><input aria-label={t('deviceTokens')} readOnly value={token} autoComplete="off" /><button type="button" onClick={() => setToken('')}>{t('dismissToken')}</button></section>}
    {devices.data && <ul>{devices.data.map((device) => <li key={device.id}>{device.label} · {new Date(device.created_at).toLocaleString()} · {device.revoked_at ? t('revoked') : <button disabled={busy} type="button" onClick={() => revoke(device.id)}>{t('revoke')}</button>}</li>)}</ul>}
  </section>;
}

function OpenStreetMap({ points, t }) {
  const container = useRef(null); const [error, setError] = useState('');
  useEffect(() => {
    let map; let cancelled = false;
    Promise.all([import('leaflet'), import('leaflet/dist/leaflet.css')]).then(([module]) => {
      if (cancelled || !points.length) return;
      const L = module.default;
      map = L.map(container.current);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
      }).on('tileerror', () => setError(t('mapUnavailable'))).addTo(map);
      const line = L.polyline(points.map((point) => [point.latitude, point.longitude])).addTo(map);
      map.fitBounds(line.getBounds(), { maxZoom: 16, padding: [20, 20] });
    }).catch(() => setError(t('mapUnavailable')));
    return () => { cancelled = true; map?.remove(); };
  }, [points, t]);
  return <>{error && <p role="alert">{error}</p>}<div className="telemetry-map" ref={container} aria-label={t('route')} /></>;
}

function TripPoints({ carId, tripId, t }) {
  const [cursors, setCursors] = useState([-1]);
  const [basemap, setBasemap] = useState(false);
  const cursor = cursors[cursors.length - 1];
  const points = useTelemetry(`/api/v1/cars/${carId}/trips/${tripId}/points?after_seq=${cursor}`);
  const items = points.data?.items || [];
  const speedPoints = items.map((point) => ({ ...point, elapsed: Date.parse(point.recorded_at) }));
  const speedValues = items.flatMap((point) => [point.gps_speed_kmh, point.obd_speed_kmh]).filter(Number.isFinite);
  const maxSpeed = Math.max(1, ...speedValues);
  const times = speedPoints.map((point) => point.elapsed);
  const firstTime = Math.min(...times); const duration = Math.max(...times) - firstTime || 1;
  const speedLine = (field) => speedPoints.filter((point) => Number.isFinite(point[field]))
    .map((point) => `${20 + (point.elapsed - firstTime) / duration * 560},${280 - point[field] / maxSpeed * 260}`).join(' ');
  const route = plotCoordinates(items, 'longitude', 'latitude');
  const [routeX, routeY] = route.split(' ')[0].split(',');
  return <section><RequestState {...points} t={t} />
    {points.data && (!items.length ? <p>{t('noPoints')}</p> : <>
      <p>{t('routeSegment')} ({items[0].seq}–{items.at(-1).seq})</p>
      <h4>{t('route')}</h4><svg className="telemetry-chart" viewBox="0 0 600 300" role="img" aria-label={t('localRoute')}><polyline points={route} fill="none" stroke="currentColor" strokeWidth="3" /><circle cx={routeX} cy={routeY} r="4" fill="currentColor" /></svg>
      <p>{t('mapPrivacy')}</p><label><input type="checkbox" checked={basemap} onChange={(event) => setBasemap(event.target.checked)} /> {t('enableMap')}</label>
      {basemap && <OpenStreetMap points={items} t={t} />}
      <h4>{t('speedChart')}</h4>{!speedValues.length ? <p>{t('noSpeed')}</p> : <><p>{t('gpsSpeed')} ({t('blueLine')}) · {t('obdSpeed')} ({t('orangeLine')}) · 0–{maxSpeed.toFixed(1)} km/h · {new Date(firstTime).toLocaleTimeString()}–{new Date(Math.max(...times)).toLocaleTimeString()}</p>
      <svg className="telemetry-chart" viewBox="0 0 600 300" role="img" aria-label={t('speedChart')}><polyline points={speedLine('gps_speed_kmh')} fill="none" stroke="#0969da" strokeWidth="3" /><polyline points={speedLine('obd_speed_kmh')} fill="none" stroke="#bc4c00" strokeDasharray="6 3" strokeWidth="3" /></svg>
      </>}
      <details><summary>{t('recordedPoints')}</summary><div className="telemetry-table"><table><thead><tr>{['seq', 'recorded_at', 'latitude', 'longitude', ...pointMeasurements].map((field) => <th key={field}>{t(field)}</th>)}</tr></thead><tbody>{items.map((point) => <tr key={point.seq}>{['seq', 'recorded_at', 'latitude', 'longitude', ...pointMeasurements].map((field) => <td key={field}>{point[field] ?? '—'}</td>)}</tr>)}</tbody></table></div></details>
    </>)}
    {cursors.length > 1 && <button type="button" onClick={() => setCursors((values) => values.slice(0, -1))}>{t('previous')}</button>}
    {points.data?.next_after_seq != null && <button type="button" onClick={() => setCursors((values) => [...values, points.data.next_after_seq])}>{t('next')}</button>}
  </section>;
}

export function CarTrips({ carId, t }) {
  const [offset, setOffset] = useState(0); const [selected, setSelected] = useState(null);
  const trips = useTelemetry(`/api/v1/cars/${carId}/trips?offset=${offset}`);
  const measurement = (value, unit) => value == null ? '—' : `${value.toFixed(2)} ${unit}`;
  return <section className="page-card"><h2>{t('trips')}</h2><RequestState {...trips} t={t} />
    {trips.data && <><p>{t('recordedMileage')}: {trips.data.recorded_mileage_km ?? '—'} km. {t('mileageNotUpdated')}</p>
      {!trips.data.items.length && <p>{t('noTrips')}</p>}
      <ul className="resource-list">{trips.data.items.map((trip) => <li key={trip.trip_id}><button type="button" onClick={() => setSelected(trip.trip_id)}>{new Date(trip.started_at).toLocaleString()}</button>
        <span>{trip.ended_at ? new Date(trip.ended_at).toLocaleString() : t('inProgress')}</span>
        <span>OBD: {measurement(trip.obd_distance_km, 'km')} · GPS: {measurement(trip.gps_distance_km, 'km')} · {t('distanceDifference')}: {measurement(distanceDifference(trip), 'km')} · {t('fuelConsumed')}: {measurement(trip.fuel_consumed_l, 'L')}</span>
      </li>)}</ul>
      {offset > 0 && <button type="button" onClick={() => { setSelected(null); setOffset(offset - 50); }}>{t('previous')}</button>}
      {trips.data.next_offset != null && <button type="button" onClick={() => { setSelected(null); setOffset(trips.data.next_offset); }}>{t('next')}</button>}
    </>}
    {selected && <TripPoints key={selected} carId={carId} tripId={selected} t={t} />}
  </section>;
}
