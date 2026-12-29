export function plotCoordinates(points, xField, yField) {
  const valid = points.filter((point) => Number.isFinite(point[xField]) && Number.isFinite(point[yField]));
  if (!valid.length) return '';
  const xs = valid.map((point) => point[xField]);
  const ys = valid.map((point) => point[yField]);
  const minX = Math.min(...xs); const minY = Math.min(...ys);
  const rangeX = Math.max(...xs) - minX || 1;
  const rangeY = Math.max(...ys) - minY || 1;
  return valid.map((point) => `${20 + (point[xField] - minX) / rangeX * 560},${280 - (point[yField] - minY) / rangeY * 260}`).join(' ');
}

export function distanceDifference(trip) {
  return Number.isFinite(trip.obd_distance_km) && Number.isFinite(trip.gps_distance_km)
    ? trip.gps_distance_km - trip.obd_distance_km : null;
}

export const pointMeasurements = ['accuracy_m', 'altitude_m', 'bearing_deg', 'gps_speed_kmh', 'obd_speed_kmh', 'rpm', 'fuel_level_pct', 'coolant_temp_c', 'fuel_rate_lph'];
