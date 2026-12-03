import { NextResponse } from 'next/server';
import { createClient } from '@/lib/supabase/server';
import { uuid } from '@/lib/validation';

const cell = (v: unknown) => {
  let s = String(v ?? '');
  // منع حقن الصيغ عند فتح الملف في Excel
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};

export async function GET(_req: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!uuid.safeParse(id).success) return new NextResponse('Not found', { status: 404 });
  const supabase = await createClient();
  const { data: auth } = await supabase.auth.getUser();
  if (!auth.user) return new NextResponse('Unauthorized', { status: 401 });
  const [camp, results] = await Promise.all([
    supabase.from('mk_campaigns').select('title').eq('id', id).maybeSingle(),
    supabase.from('mk_results').select('day,spend,impressions,clicks,donations,donation_amount').eq('campaign_id', id).order('day'),
  ]);
  if (!camp.data) return new NextResponse('Not found', { status: 404 });
  const header = ['اليوم', 'الصرف', 'الظهور', 'النقرات', 'عدد التبرعات', 'مبلغ التبرعات'];
  const lines = [header, ...(results.data ?? []).map((r) => [r.day, r.spend, r.impressions, r.clicks, r.donations, r.donation_amount])]
    .map((row) => row.map(cell).join(','))
    .join('\r\n');
  const name = `campaign-${id.slice(0, 8)}.csv`;
  return new NextResponse('﻿' + lines, {
    headers: {
      'Content-Type': 'text/csv; charset=utf-8',
      'Content-Disposition': `attachment; filename="${name}"`,
      'Cache-Control': 'no-store',
    },
  });
}
