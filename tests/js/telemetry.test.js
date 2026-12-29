import test from 'node:test';
import assert from 'node:assert/strict';
import { distanceDifference, plotCoordinates } from '../../web/src/telemetry.js';
import { createTranslator } from '../../web/src/i18n.js';

test('distance comparison preserves zero and unknown measurements', () => {
  assert.equal(distanceDifference({ obd_distance_km: 0, gps_distance_km: 5 }), 5);
  assert.equal(distanceDifference({ obd_distance_km: 5, gps_distance_km: 3 }), -2);
  assert.equal(distanceDifference({ obd_distance_km: 0, gps_distance_km: null }), null);
});

test('local route handles stationary points and unknown coordinates without external requests', () => {
  assert.equal(plotCoordinates([{ latitude: 0, longitude: 0 }, { latitude: null, longitude: 1 }], 'longitude', 'latitude'), '20,280');
  assert.equal(plotCoordinates([], 'longitude', 'latitude'), '');
  assert.equal(plotCoordinates([{ longitude: -1, latitude: -1 }, { longitude: 1, latitude: 1 }], 'longitude', 'latitude'), '20,280 580,20');
});

test('telemetry privacy and mileage explanations are localised', () => {
  const t = createTranslator('fr-CA');
  assert.match(t('mapPrivacy'), /OpenStreetMap/);
  assert.match(t('mileageNotUpdated'), /ne modifie pas/);
  assert.equal(t('deviceTokens'), 'Jetons d’appareil');
});
