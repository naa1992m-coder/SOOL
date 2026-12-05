import { createHash, timingSafeEqual } from 'node:crypto';

// تحويل أحداث Numo (منصة التبرع) إلى أحداث TikTok Events API.
// توثيق Numo: https://docs.numonetwork.sa/v1/webhooks.html

export type NumoEvent = { type: string; payload: Record<string, unknown> };

export type TikTokEvent = {
  event: string;
  event_time: number;
  event_id?: string;
  user: Record<string, string>;
  properties: Record<string, unknown>;
  page?: { url: string };
};

const EVENT_MAP: Record<string, string> = {
  purchase: 'CompletePayment',
  checkout: 'InitiateCheckout',
  paymentInfo: 'AddPaymentInfo',
  basket: 'AddToCart',
  contentView: 'ViewContent',
  signUp: 'CompleteRegistration',
  subscription: 'Subscribe',
};

const sha256 = (v: string) => createHash('sha256').update(v).digest('hex');

/** رقم سعودي → صيغة E.164 (+9665XXXXXXXX)، أو null إذا غير صالح أو مقنّع. */
export function normalizePhone(raw: unknown): string | null {
  if (typeof raw !== 'string' || raw.includes('*')) return null;
  let d = raw.replace(/\D/g, '');
  if (d.startsWith('00')) d = d.slice(2);
  if (d.startsWith('05') && d.length === 10) d = '966' + d.slice(1);
  if (d.startsWith('5') && d.length === 9) d = '966' + d;
  return /^9665\d{8}$/.test(d) ? '+' + d : null;
}

function toUnix(t: unknown): number {
  const ms = typeof t === 'string' ? Date.parse(t) : NaN;
  return Math.floor((Number.isFinite(ms) ? ms : Date.now()) / 1000);
}

function num(v: unknown): number | undefined {
  const n = typeof v === 'string' ? Number(v) : v;
  return typeof n === 'number' && Number.isFinite(n) ? n : undefined;
}

/** يرجع null للأحداث التي لا نرسلها (مثل pageView). */
export function mapNumoEvent(e: NumoEvent): TikTokEvent | null {
  const event = EVENT_MAP[e.type];
  if (!event) return null;
  const p = e.payload ?? {};

  const user: Record<string, string> = {};
  const phone = normalizePhone(p.phone);
  if (phone) user.phone = sha256(phone);
  else if (typeof p.hashed_phone === 'string' && /^[a-f0-9]{64}$/i.test(p.hashed_phone)) user.phone = p.hashed_phone.toLowerCase();
  if (typeof p.email === 'string' && p.email.includes('@')) user.email = sha256(p.email.trim().toLowerCase());

  const value = num(p.amount) ?? num(p.value) ?? num(p.total);
  const names = Array.isArray(p.project_names) ? p.project_names.map(String) : [];
  const properties: Record<string, unknown> = { currency: typeof p.currency === 'string' ? p.currency : 'SAR', content_type: 'product' };
  if (value !== undefined) properties.value = value;
  if (names.length) properties.contents = names.map((n) => ({ content_id: n, content_name: n }));

  const id = p.order_id ?? p.id;
  const out: TikTokEvent = { event, event_time: toUnix(p.time ?? p.created_at), user, properties };
  if (id !== undefined && id !== null) out.event_id = `numo-${e.type}-${String(id)}`;
  if (typeof p.url === 'string') out.page = { url: p.url };
  return out;
}

/** مقارنة آمنة لترويسة Authorization: Bearer <secret>. */
export function authorized(header: string | null, secret: string | undefined): boolean {
  if (!secret || !header) return false;
  const a = Buffer.from(header.replace(/^Bearer\s+/i, '').trim());
  const b = Buffer.from(secret);
  return a.length === b.length && timingSafeEqual(a, b);
}
