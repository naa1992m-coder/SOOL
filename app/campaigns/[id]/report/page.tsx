import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Shell } from '@/app/shell';
import { requireUser } from '@/lib/supabase/server';
import { platformName } from '@/lib/platforms';
import { computeMetrics, todayIso, type DailyResult } from '@/lib/metrics';
import { count, dateAr, money, money2, pct, ratioX } from '@/lib/format';
import { uuid } from '@/lib/validation';
import { PrintButton } from './print-button';

export const metadata: Metadata = { title: 'تقرير الحملة' };

export default async function ReportPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!uuid.safeParse(id).success) notFound();
  const { supabase, user } = await requireUser();
  const [camp, results] = await Promise.all([
    supabase.from('mk_campaigns').select('*, mk_charities(name)').eq('id', id).maybeSingle(),
    supabase.from('mk_results').select('*').eq('campaign_id', id).order('day'),
  ]);
  if (!camp.data) notFound();
  const c = camp.data;
  const charity = (Array.isArray(c.mk_charities) ? c.mk_charities[0] : c.mk_charities) as { name: string } | null;
  const rows = (results.data ?? []).map((r) => ({ ...r, spend: Number(r.spend), donation_amount: Number(r.donation_amount) })) as DailyResult[];
  const m = computeMetrics(
    { target_amount: Number(c.target_amount), budget: Number(c.budget), fee_type: c.fee_type, fee_value: Number(c.fee_value), starts_on: c.starts_on, ends_on: c.ends_on, status: c.status },
    rows,
  );

  return (
    <Shell email={user.email}>
      <div className="page-head no-print">
        <p className="small"><Link href={`/campaigns/${c.id}`}>← العودة للحملة</Link></p>
        <PrintButton />
      </div>

      <div className="card">
        <p className="muted small" style={{ margin: 0 }}>تقرير حملة تسويقية · {dateAr(todayIso())}</p>
        <h1 style={{ marginTop: 4 }}>{c.title}</h1>
        <p>
          الجمعية: <strong>{charity?.name}</strong> · المنصة: {platformName(c.platform)} · المدة: {dateAr(c.starts_on)}
          {c.ends_on ? ` - ${dateAr(c.ends_on)}` : ''}
        </p>
        <p className="small ltr" style={{ textAlign: 'right' }}>{c.donation_url}</p>
      </div>

      <div className="stats" style={{ marginTop: 16 }}>
        <div className="stat"><div className="stat-label">المبلغ المجموع</div><div className="stat-value">{money(m.raised)}</div><div className="stat-sub">{pct(m.progress, 0)} من {money(Number(c.target_amount))}</div></div>
        <div className="stat"><div className="stat-label">عدد التبرعات</div><div className="stat-value">{count(m.donations)}</div><div className="stat-sub">متوسط التبرع {money(m.avgDonation)}</div></div>
        <div className="stat"><div className="stat-label">الصرف الإعلاني</div><div className="stat-value">{money(m.spend)}</div><div className="stat-sub">العائد {ratioX(m.roas)}</div></div>
        <div className="stat"><div className="stat-label">الوصول</div><div className="stat-value">{count(m.impressions)}</div><div className="stat-sub">{count(m.clicks)} نقرة · {pct(m.ctr, 2)}</div></div>
        {m.fee > 0 && <div className="stat"><div className="stat-label">أتعاب التسويق</div><div className="stat-value">{money2(m.fee)}</div><div className="stat-sub">{c.fee_type === 'percent' ? `${Number(c.fee_value)}% من المجموع` : 'مبلغ ثابت'}</div></div>}
      </div>

      <div className="card">
        <h2>التفاصيل اليومية</h2>
        {!rows.length ? (
          <div className="empty">لا توجد نتائج.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>اليوم</th><th className="num">الصرف</th><th className="num">الظهور</th><th className="num">النقرات</th><th className="num">التبرعات</th><th className="num">المبلغ</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.day}>
                    <td>{dateAr(r.day)}</td>
                    <td className="num">{money2(r.spend)}</td>
                    <td className="num">{count(r.impressions)}</td>
                    <td className="num">{count(r.clicks)}</td>
                    <td className="num">{count(r.donations)}</td>
                    <td className="num">{money(r.donation_amount)}</td>
                  </tr>
                ))}
                <tr style={{ fontWeight: 700 }}>
                  <td>الإجمالي</td>
                  <td className="num">{money2(m.spend)}</td>
                  <td className="num">{count(m.impressions)}</td>
                  <td className="num">{count(m.clicks)}</td>
                  <td className="num">{count(m.donations)}</td>
                  <td className="num">{money(m.raised)}</td>
                </tr>
              </tbody>
            </table>
          </div>
        )}
        <p className="small muted" style={{ marginTop: 12 }}>
          الأرقام مدخلة من مدير الإعلانات ومنصة التبرع. المرجع النهائي للمبالغ هو كشف منصة التبرع لدى الجمعية.
        </p>
      </div>
    </Shell>
  );
}
