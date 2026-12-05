import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { authorized, mapNumoEvent, normalizePhone } from '../lib/tiktok-events.ts';

test('normalizePhone handles Saudi formats and masks', () => {
  assert.equal(normalizePhone('0500787208'), '+966500787208');
  assert.equal(normalizePhone('966500787208'), '+966500787208');
  assert.equal(normalizePhone('+966 50 078 7208'), '+966500787208');
  assert.equal(normalizePhone('9665********'), null);
  assert.equal(normalizePhone(undefined), null);
});

test('purchase maps to CompletePayment with hashed phone and value', () => {
  const e = mapNumoEvent({ type: 'purchase', payload: { order_id: 'ORD-1', phone: '0500787208', amount: 50, project_names: ['أمل'], time: '2026-12-05T14:22:00+03:00' } })!;
  assert.equal(e.event, 'CompletePayment');
  assert.equal(e.event_id, 'numo-purchase-ORD-1');
  assert.equal(e.user.phone, createHash('sha256').update('+966500787208').digest('hex'));
  assert.equal(e.properties.value, 50);
  assert.equal(e.properties.currency, 'SAR');
  assert.equal(e.event_time, Math.floor(Date.parse('2026-12-05T14:22:00+03:00') / 1000));
});

test('pageView is skipped; masked phone falls back to hashed_phone', () => {
  assert.equal(mapNumoEvent({ type: 'pageView', payload: {} }), null);
  const h = 'a'.repeat(64);
  const e = mapNumoEvent({ type: 'purchase', payload: { phone: '9665********', hashed_phone: h, amount: 10 } })!;
  assert.equal(e.user.phone, h);
});

test('authorized compares bearer secret', () => {
  assert.equal(authorized('Bearer s3cret', 's3cret'), true);
  assert.equal(authorized('Bearer nope', 's3cret'), false);
  assert.equal(authorized(null, 's3cret'), false);
  assert.equal(authorized('Bearer s3cret', undefined), false);
});
