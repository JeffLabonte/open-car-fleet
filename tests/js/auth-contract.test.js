import test from 'node:test';
import assert from 'node:assert/strict';
import { csrfTokenFromCookie } from '../../web/src/api.js';

test('extracts and decodes the Django CSRF cookie for API writes', () => {
  assert.equal(csrfTokenFromCookie('session=x; csrftoken=abc%2B123; theme=dark'), 'abc+123');
  assert.equal(csrfTokenFromCookie('session=x'), '');
});
