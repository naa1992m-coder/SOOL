import Link from 'next/link';
import { Shell } from './shell';
import { dbErrorMessage, requireUser } from '@/lib/supabase/server';
import { campaignAdvice, computeMetrics, daysBetween, todayIso, type CampaignInput, type DailyResult } from '@/lib/metrics';
import { platformName } from '@/lib/platforms';
import { count, dateAr, money, pct, ratioX } from '@/lib/format';

export default async function Dashboard() {
  const { supabase, user } = await requireUser();
  const today = todayIso();
  const [camps, results, auths] = await Promise.all([
    supabase.from('mk_campaigns').select('id,title,platform,status,target_amount,budget,fee_type,fee_value,starts_on,ends_on,charity_id,mk_charities(name)'),
    supabase.from('mk_results').select('campaign_id,day,spend,impressions,clicks,donations,donation_amount'),
    supabase.from('mk_authorizations').select('id,platform,ends_on,charity_id,mk_charities(name)').gte('ends_on', today).order('ends_on'),
  ]);
  const err = dbErrorMessage(camps.error);

  const byCampaign = new Map<string, DailyResult[]>();
  for (const r of results.data ?? []) {
    const list = byCampaign.get(r.campaign_id) ?? [];
    list.push({ ...r, spend: Number(r.spend), donation_amount: Number(r.donation_amount) } as DailyResult);
    byCampaign.set(r.campaign_id, list);
  }
  const rows = (camps.data ?? []).map((c) => {
    const input: CampaignInput = { ...c, target_amount: Number(c.target_amount), budget: Number(c.budget), fee_value: Number(c.fee_value), fee_type: c.fee_type };
    const rs = byCampaign.get(c.id) ?? [];
    const m = computeMetrics(input, rs, today);
    const charity = (Array.isArray(c.mk_charities) ? c.mk_charities[0] : c.mk_charities) as { name?: string } | null;
    return { c, m, rs, input, charityName: charity?.name ?? '' };
  });
  const active = rows.filter((r) => r.c.status === 'active');
  const total = rows.reduce(
    (a, r) => ({ raised: a.raised + r.m.raised, spend: a.spend + r.m.spend, donations: a.donations + r.m.donations, fee: a.fee + r.m.fee }),
    { raised: 0, spend: 0, donations: 0, fee: 0 },
  );
  const closed = rows.filter((r) => r.m.remaining === 0).length;
  const expiring = (auths.data ?? []).filter((a) => daysBetween(today, a.ends_on) <= 3);
  const missingToday = active.filter((r) => !r.rs.some((x) => x.day === today));
  const alerts = active
    .flatMap((r) => campaignAdvice(r.input, r.m, r.rs).filter((a) => a.level === 'bad' || a.level === 'warn').map((a) => ({ ...a, r })))
    .slice(0, 6);

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <h1>نظرة عامة</h1>
          <p className="muted">{dateAr(today)}</p>
        </div>
        <Link className="btn" href="/campaigns/new">+ حملة جديدة</Link>
      </div>

      {err && <div className="alert warn" style={{ marginBottom: 16 }}>{err}</div>}

      <div className="stats">
        <div className="stat"><div className="stat-label">الحملات النشطة</div><div className="stat-value">{count(active.length)}</div><div className="stat-sub">{count(closed)} رابط مكتمل</div></div>
        <div className="stat"><div className="stat-label">إجمالي التبرعات</div><div className="stat-value">{money(total.raised)}</div><div className="stat-sub">{count(total.donations)} تبرع</div></div>
        <div className="stat"><div className="stat-label">إجمالي الصرف</div><div className="stat-value">{money(total.spend)}</div><div className="stat-sub">العائد {ratioX(total.spend ? total.raised / total.spend : null)}</div></div>
        <div className="stat"><div className="stat-label">أتعابك المستحقة</div><div className="stat-value">{money(total.fee)}</div><div className="stat-sub">حسب اتفاق كل حملة</div></div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <h2>يحتاج انتباهك</h2>
          {!expiring.length && !missingToday.length && !alerts.length ? (
            <div className="alert good">لا شيء عاجل. كل شيء تحت السيطرة.</div>
          ) : (
            <>
              {expiring.map((a) => {
                const ch = (Array.isArray(a.mk_charities) ? a.mk_charities[0] : a.mk_charities) as { name?: string } | null;
                return (
                  <div key={a.id} className="alert warn">
                    تفويض {platformName(a.platform)} من <Link href={`/charities/${a.charity_id}`}>{ch?.name}</Link> ينتهي {dateAr(a.ends_on)}. اطلب تجديده قبل توقف الإعلان.
                  </div>
                );
              })}
              {missingToday.length > 0 && (
                <div className="alert info">
                  لم تُسجّل أرقام اليوم لـ {missingToday.length} حملة:{' '}
                  {missingToday.slice(0, 4).map((r, i) => (
                    <span key={r.c.id}>{i > 0 && '، '}<Link href={`/campaigns/${r.c.id}`}>{r.c.title}</Link></span>
                  ))}
                </div>
              )}
              {alerts.map((a, i) => (
                <div key={i} className={`alert ${a.level}`}>
                  <Link href={`/campaigns/${a.r.c.id}`}><strong>{a.r.c.title}:</strong></Link> {a.text}
                </div>
              ))}
            </>
          )}
        </div>

        <div className="card">
          <div className="card-head">
            <h2>الحملات النشطة</h2>
            <Link className="small" href="/campaigns?status=active">الكل ←</Link>
          </div>
          {!active.length ? (
            <div className="empty">لا توجد حملات نشطة. <Link href="/campaigns/new">ابدأ حملة</Link></div>
          ) : (
            <div className="stack">
              {active
                .sort((a, b) => b.m.progress - a.m.progress)
                .slice(0, 8)
                .map(({ c, m, charityName }) => (
                  <div key={c.id}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                      <Link href={`/campaigns/${c.id}`}>{c.title}</Link>
                      <span className="small num">{pct(m.progress, 0)}</span>
                    </div>
                    <div className="progress" style={{ margin: '4px 0' }}><span style={{ width: `${Math.min(100, m.progress * 100)}%` }} /></div>
                    <div className="small muted">
                      {charityName} · {platformName(c.platform)} · {money(m.raised)} من {money(Number(c.target_amount))}
                      {m.daysToClose ? ` · يكتمل خلال ~${m.daysToClose} يوم` : ''}
                    </div>
                  </div>
                ))}
            </div>
          )}
        </div>
      </div>
    </Shell>
  );
}
