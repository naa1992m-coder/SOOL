import { test } from 'node:test';
import assert from 'node:assert/strict';
import { campaignAdvice, computeFee, computeMetrics, daysBetween, type CampaignInput, type DailyResult } from '../lib/metrics.ts';

const base: CampaignInput = { target_amount: 100_000, budget: 10_000, fee_type: 'percent', fee_value: 10, starts_on: '2026-12-01', ends_on: '2026-12-10', status: 'active' };
const day = (d: string, spend: number, impressions: number, clicks: number, donations: number, amount: number): DailyResult => ({ day: d, spend, impressions, clicks, donations, donation_amount: amount });

test('totals and ratios', () => {
  const m = computeMetrics(base, [day('2026-12-01', 500, 20000, 300, 40, 8000), day('2026-12-02', 500, 20000, 300, 40, 12000)], '2026-12-03');
  assert.equal(m.spend, 1000);
  assert.equal(m.raised, 20000);
  assert.equal(m.donations, 80);
  assert.equal(m.roas, 20);
  assert.equal(m.costPerDonation, 12.5);
  assert.equal(m.ctr, 600 / 40000);
  assert.equal(m.progress, 0.2);
  assert.equal(m.remaining, 80000);
  assert.equal(m.avgDailyRaised, 10000);
  assert.equal(m.daysToClose, 8);
  assert.equal(m.daysLeft, 8); // 3..10 inclusive
  assert.equal(m.onPace, true);
  assert.equal(m.fee, 2000);
});

test('no data gives nulls, not NaN', () => {
  const m = computeMetrics(base, [], '2026-12-03');
  assert.equal(m.roas, null);
  assert.equal(m.ctr, null);
  assert.equal(m.daysToClose, null);
  assert.equal(m.progress, 0);
});

test('completed target', () => {
  const m = computeMetrics(base, [day('2026-12-01', 100, 1000, 10, 5, 120000)], '2026-12-02');
  assert.equal(m.remaining, 0);
  assert.equal(m.daysToClose, 0);
  assert.equal(m.onPace, true);
  assert.equal(campaignAdvice(base, m, [])[0].level, 'info');
});

test('fees', () => {
  assert.equal(computeFee({ fee_type: 'none', fee_value: 50 }, 1000), 0);
  assert.equal(computeFee({ fee_type: 'fixed', fee_value: 750 }, 1000), 750);
  assert.equal(computeFee({ fee_type: 'percent', fee_value: 7.5 }, 1000), 75);
});

test('advice flags weak CTR and poor return', () => {
  const rows = [day('2026-12-01', 400, 50000, 100, 2, 100), day('2026-12-02', 400, 50000, 100, 2, 100), day('2026-12-03', 400, 50000, 100, 2, 100)];
  const m = computeMetrics(base, rows, '2026-12-04');
  const levels = campaignAdvice(base, m, rows).map((a) => a.level);
  assert.ok(levels.includes('bad'));
});

test('daysBetween', () => {
  assert.equal(daysBetween('2026-12-01', '2026-12-31'), 30);
  assert.equal(daysBetween('2026-12-31', '2026-12-01'), -30);
});
