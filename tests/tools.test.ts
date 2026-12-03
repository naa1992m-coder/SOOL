import { test } from 'node:test';
import assert from 'node:assert/strict';
import { buildTrackingUrl, isHttpsUrl } from '../lib/links.ts';
import { generateKeywords, toMatchTypes, trendsUrl } from '../lib/keywords.ts';
import { campaignSchema, resultSchema } from '../lib/validation.ts';

test('tracking url keeps destination and adds UTM', () => {
  const u = new URL(buildTrackingUrl({ url: 'https://ehsan.sa/campaign/123?ref=x', source: 'tiktok', medium: 'paid_social', campaign: 'كفالة أيتام رمضان', content: 'مقطع 1' }));
  assert.equal(u.hostname, 'ehsan.sa');
  assert.equal(u.searchParams.get('ref'), 'x');
  assert.equal(u.searchParams.get('utm_source'), 'tiktok');
  assert.equal(u.searchParams.get('utm_campaign'), 'كفالة_أيتام_رمضان');
  assert.equal(u.searchParams.get('utm_content'), 'مقطع_1');
});

test('rejects non-https', () => {
  assert.equal(isHttpsUrl('http://x.com'), false);
  assert.equal(isHttpsUrl('javascript:alert(1)'), false);
  assert.throws(() => buildTrackingUrl({ url: 'ftp://a.b', source: 's', medium: 'm', campaign: 'c' }));
});

test('keywords generate per cause with city and season', () => {
  const k = generateKeywords({ cause: 'orphans', city: 'أبها', occasion: 'ramadan', extra: 'كفالة طفل، كفالة يتيم' });
  assert.ok(k.core.includes('كفالة يتيم'));
  assert.ok(k.core.includes('كفالة طفل'));
  assert.equal(new Set(k.core).size, k.core.length, 'no duplicates');
  assert.ok(k.local.some((x) => x.includes('أبها')));
  assert.ok(k.seasonal.some((x) => x.includes('رمضان')));
  assert.ok(k.negatives.includes('وظائف'));
  assert.equal(toMatchTypes(['صدقة']), '"صدقة"\n[صدقة]');
  assert.ok(trendsUrl('صدقة').includes('geo=SA'));
});

test('campaign validation', () => {
  const ok = campaignSchema.safeParse({
    charity_id: '3f2504e0-4f89-41d3-9a0c-0305e82c3301', title: 'حملة', platform: 'tiktok', donation_url: 'https://ehsan.sa/x',
    target_amount: '100000', budget: '5000', fee_type: 'percent', fee_value: '10', starts_on: '2026-12-01', ends_on: '',
  });
  assert.ok(ok.success);
  assert.equal(ok.data?.ends_on, null);
  const bad = campaignSchema.safeParse({
    charity_id: '3f2504e0-4f89-41d3-9a0c-0305e82c3301', title: 'حملة', platform: 'tiktok', donation_url: 'http://ehsan.sa/x',
    target_amount: '0', budget: '0', fee_type: 'percent', fee_value: '150', starts_on: '2026-12-01', ends_on: '2026-11-01',
  });
  assert.equal(bad.success, false);
});

test('result validation rejects clicks > impressions', () => {
  const r = resultSchema.safeParse({ campaign_id: '3f2504e0-4f89-41d3-9a0c-0305e82c3301', day: '2026-12-01', spend: '10', impressions: '10', clicks: '50', donations: '0', donation_amount: '0' });
  assert.equal(r.success, false);
});
