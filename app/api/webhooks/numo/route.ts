import { NextResponse } from 'next/server';
import { authorized, mapNumoEvent, type NumoEvent } from '@/lib/tiktok-events';

// يستقبل Webhook من منصة Numo ويرسل التبرعات لتيك توك كأحداث تحويل.
// المتغيرات: NUMO_WEBHOOK_SECRET, TIKTOK_EVENTS_TOKEN, TIKTOK_PIXEL_CODE

const TIKTOK_URL = 'https://business-api.tiktok.com/open_api/v1.3/event/track/';

export async function POST(req: Request) {
  if (!authorized(req.headers.get('authorization'), process.env.NUMO_WEBHOOK_SECRET)) {
    return NextResponse.json({ error: 'unauthorized' }, { status: 401 });
  }

  let body: NumoEvent;
  try {
    body = (await req.json()) as NumoEvent;
  } catch {
    return NextResponse.json({ error: 'invalid json' }, { status: 400 });
  }

  const event = mapNumoEvent(body);
  if (!event) return NextResponse.json({ ok: true, skipped: body?.type ?? null });

  const token = process.env.TIKTOK_EVENTS_TOKEN;
  const pixel = process.env.TIKTOK_PIXEL_CODE;
  if (!token || !pixel) {
    console.error('numo-webhook: TikTok env missing');
    return NextResponse.json({ ok: true, forwarded: false });
  }

  try {
    const res = await fetch(TIKTOK_URL, {
      method: 'POST',
      headers: { 'Access-Token': token, 'Content-Type': 'application/json' },
      body: JSON.stringify({ event_source: 'web', event_source_id: pixel, data: [event] }),
    });
    const out = (await res.json().catch(() => ({}))) as { code?: number; message?: string };
    console.log('numo-webhook', body.type, event.event, event.event_id, 'tiktok', res.status, out.code, out.message);
    return NextResponse.json({ ok: true, forwarded: out.code === 0, event: event.event });
  } catch (err) {
    console.error('numo-webhook: tiktok request failed', err);
    // نرد 200 حتى لا تعيد Numo الإرسال بلا نهاية؛ الخطأ مسجّل في السجلات.
    return NextResponse.json({ ok: true, forwarded: false });
  }
}
