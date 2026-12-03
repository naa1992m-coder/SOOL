import type { Metadata } from 'next';
import Link from 'next/link';
import { Shell } from '@/app/shell';
import { dbErrorMessage, requireUser } from '@/lib/supabase/server';
import { campaignStatuses, platformName, type CampaignStatus } from '@/lib/platforms';
import { computeMetrics, type DailyResult } from '@/lib/metrics';
import { money, pct, ratioX } from '@/lib/format';

export const metadata: Metadata = { title: 'الحملات' };

const statusCls: Record<string, string> = { active: 'good', paused: 'warn', completed: 'info', draft: '' };

export default async function CampaignsPage({ searchParams }: { searchParams: Promise<{ status?: string }> }) {
  const { status } = await searchParams;
  const { supabase, user } = await requireUser();
  let q = supabase
    .from('mk_campaigns')
    .select('id,title,platform,status,target_amount,budget,fee_type,fee_value,starts_on,ends_on,mk_charities(name)')
    .order('created_at', { ascending: false });
  if (status && status in campaignStatuses) q = q.eq('status', status);
  const [camps, results] = await Promise.all([
    q,
    supabase.from('mk_results').select('campaign_id,day,spend,impressions,clicks,donations,donation_amount'),
  ]);
  const err = dbErrorMessage(camps.error);
  const byCampaign = new Map<string, DailyResult[]>();
  for (const r of results.data ?? []) {
    const list = byCampaign.get(r.campaign_id) ?? [];
    list.push(r as DailyResult);
    byCampaign.set(r.campaign_id, list);
  }

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <h1>الحملات</h1>
          <p className="muted">تقدّم كل رابط تبرع، وصرفه، وعائده.</p>
        </div>
        <Link className="btn" href="/campaigns/new">+ حملة جديدة</Link>
      </div>
      {err && <div className="alert warn">{err}</div>}
      <div className="actions" style={{ marginBottom: 12 }}>
        <Link className={`btn btn-sm ${status ? 'btn-ghost' : ''}`} href="/campaigns">الكل</Link>
        {Object.entries(campaignStatuses).map(([k, v]) => (
          <Link key={k} className={`btn btn-sm ${status === k ? '' : 'btn-ghost'}`} href={`/campaigns?status=${k}`}>{v}</Link>
        ))}
      </div>
      <div className="card">
        {!camps.data?.length ? (
          <div className="empty">لا توجد حملات{status ? ' بهذه الحالة' : ''}.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>الحملة</th><th>الجمعية</th><th>المنصة</th><th>الحالة</th>
                  <th className="num">المحقق</th><th>التقدّم</th><th className="num">الصرف</th><th className="num">العائد</th>
                </tr>
              </thead>
              <tbody>
                {camps.data.map((c) => {
                  const m = computeMetrics(
                    { ...c, target_amount: Number(c.target_amount), budget: Number(c.budget), fee_value: Number(c.fee_value), fee_type: c.fee_type as 'none' },
                    byCampaign.get(c.id) ?? [],
                  );
                  const charity = Array.isArray(c.mk_charities) ? c.mk_charities[0] : c.mk_charities;
                  return (
                    <tr key={c.id}>
                      <td><Link href={`/campaigns/${c.id}`}>{c.title}</Link></td>
                      <td>{(charity as { name?: string } | null)?.name ?? '—'}</td>
                      <td>{platformName(c.platform)}</td>
                      <td><span className={`badge ${statusCls[c.status] ?? ''}`}>{campaignStatuses[c.status as CampaignStatus]}</span></td>
                      <td className="num">{money(m.raised)} <span className="muted small">/ {money(Number(c.target_amount))}</span></td>
                      <td style={{ minWidth: 110 }}>
                        <div className="progress" title={pct(m.progress, 0)}><span style={{ width: `${Math.min(100, m.progress * 100)}%` }} /></div>
                        <span className="small muted">{pct(m.progress, 0)}</span>
                      </td>
                      <td className="num">{money(m.spend)}</td>
                      <td className="num">{ratioX(m.roas)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </Shell>
  );
}
