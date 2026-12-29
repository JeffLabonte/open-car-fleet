import test from 'node:test';
import assert from 'node:assert/strict';
import { normaliseLocale } from '../../web/src/i18n.js';
import { normaliseTheme } from '../../web/src/theme.js';

test('normalises supported Canadian locales', () => {
  assert.equal(normaliseLocale('fr-FR'), 'fr-CA');
  assert.equal(normaliseLocale('en-US'), 'en-CA');
  assert.equal(normaliseLocale(undefined), 'en-CA');
});

test('falls back to the light theme for invalid values', () => {
  assert.equal(normaliseTheme('dark'), 'dark');
  assert.equal(normaliseTheme('solarized'), 'light');
});
