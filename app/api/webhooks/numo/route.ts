import { NextResponse } from 'next/server';
import { authorized, mapNumoEvent, type NumoEvent } from '@/lib/tiktok-events';

// يستقبل Webhook من منصة Numo ويرسل التبرعات لتيك توك كأحداث تحويل.
// المتغيرات: NUMO_WEBHOOK_SECRET, TIKTOK_EVENTS_TOKEN, TIKTOK_PIXEL_CODE

const TIKTOK_URL = 'https://business-api.tiktok.com/open_api/v1.3/event/track/';

// Numo ترسل من متصفح المتبرع، فنحتاج CORS ونقيّد المصدر بمواقع الجمعية.
const ALLOWED_ORIGINS = (process.env.NUMO_ALLOWED_ORIGINS ?? 'https://anfas-h.org.sa,https://www.anfas-h.org.sa,https://anfashealth.numoplatform.com')
  .split(',')
  .map((o) => o.trim())
  .filter(Boolean);

function cors(req: Request): Record<string, string> {
  const origin = req.headers.get('origin');
  if (!origin || !ALLOWED_ORIGINS.includes(origin)) return {};
  return {
    'Access-Control-Allow-Origin': origin,
    'Access-Control-Allow-Methods': 'POST, OPTIONS',
    'Access-Control-Allow-Headers': 'Authorization, Content-Type',
    'Access-Control-Max-Age': '86400',
    Vary: 'Origin',
  };
}

export async function OPTIONS(req: Request) {
  const origin = req.headers.get('origin');
  console.log('numo-webhook preflight from', origin);
  return new NextResponse(null, { status: 204, headers: cors(req) });
}

export async function POST(req: Request) {
  const h = cors(req);
  const origin = req.headers.get('origin');
  if (origin && !ALLOWED_ORIGINS.includes(origin)) {
    console.warn('numo-webhook: blocked origin', origin);
    return NextResponse.json({ error: 'forbidden origin' }, { status: 403 });
  }
  if (!authorized(req.headers.get('authorization'), process.env.NUMO_WEBHOOK_SECRET)) {
    console.warn('numo-webhook: unauthorized', origin);
    return NextResponse.json({ error: 'unauthorized' }, { status: 401, headers: h });
  }

  let body: NumoEvent;
  try {
    body = (await req.json()) as NumoEvent;
  } catch {
    return NextResponse.json({ error: 'invalid json' }, { status: 400, headers: h });
  }

  const event = mapNumoEvent(body);
  if (!event) return NextResponse.json({ ok: true, skipped: body?.type ?? null }, { headers: h });

  const token = process.env.TIKTOK_EVENTS_TOKEN;
  const pixel = process.env.TIKTOK_PIXEL_CODE;
  if (!token || !pixel) {
    console.error('numo-webhook: TikTok env missing');
    return NextResponse.json({ ok: true, forwarded: false }, { headers: h });
  }

  try {
    const res = await fetch(TIKTOK_URL, {
      method: 'POST',
      headers: { 'Access-Token': token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ event_source: 'web', event_source_id: pixel, data: [event] }),
    });
    const out = (await res.json().catch(() => ({}))) as { code?: number; message?: string };
    console.log('numo-webhook', body.type, event.event, event.event_id, 'tiktok', res.status, out.code, out.message);
    return NextResponse.json({ ok: true, forwarded: out.code === 0, event: event.event }, { headers: h });
  } catch (err) {
    console.error('numo-webhook: tiktok request failed', err);
    // نرد 200 حتى لا تعيد Numo الإرسال بلا نهاية؛ الخطأ مسجّل في السجلات.
    return NextResponse.json({ ok: true, forwarded: false }, { headers: h });
  }
}
