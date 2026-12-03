import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Shell } from '@/app/shell';
import { ActionForm } from '@/app/action-form';
import { requireUser } from '@/lib/supabase/server';
import { campaignStatuses, getPlatform, platformName, type CampaignStatus } from '@/lib/platforms';
import { campaignAdvice, computeMetrics, todayIso, type CampaignInput, type DailyResult } from '@/lib/metrics';
import { buildTrackingUrl } from '@/lib/links';
import { count, dateAr, money, money2, pct, ratioX } from '@/lib/format';
import { uuid } from '@/lib/validation';
import { deleteCampaign, deleteResult, saveResult, setCampaignStatus, updateCampaign } from '../actions';
import { CampaignFields } from '../fields';
import { CopyBox } from '@/app/tools/copy-box';

export const metadata: Metadata = { title: 'الحملة' };

export default async function CampaignPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!uuid.safeParse(id).success) notFound();
  const { supabase, user } = await requireUser();
  const [camp, results, charities, auths] = await Promise.all([
    supabase.from('mk_campaigns').select('*, mk_charities(id,name)').eq('id', id).maybeSingle(),
    supabase.from('mk_results').select('*').eq('campaign_id', id).order('day', { ascending: false }),
    supabase.from('mk_charities').select('id,name').order('name'),
    supabase.from('mk_authorizations').select('platform,ends_on,starts_on,charity_id'),
  ]);
  if (!camp.data) notFound();
  const c = camp.data;
  const charity = (Array.isArray(c.mk_charities) ? c.mk_charities[0] : c.mk_charities) as { id: string; name: string } | null;
  const rows = (results.data ?? []).map((r) => ({
    ...r,
    spend: Number(r.spend),
    donation_amount: Number(r.donation_amount),
  })) as (DailyResult & { id: string })[];
  const input: CampaignInput = {
    target_amount: Number(c.target_amount),
    budget: Number(c.budget),
    fee_type: c.fee_type,
    fee_value: Number(c.fee_value),
    starts_on: c.starts_on,
    ends_on: c.ends_on,
    status: c.status,
  };
  const m = computeMetrics(input, rows);
  const advice = c.status === 'completed' ? [] : campaignAdvice(input, m, rows);
  const today = todayIso();
  const p = getPlatform(c.platform);
  const liveAuth = (auths.data ?? []).some(
    (a) => a.charity_id === c.charity_id && a.platform === c.platform && a.starts_on <= today && a.ends_on >= today,
  );
  let tracking = '';
  try {
    tracking = buildTrackingUrl({ url: c.donation_url, source: p?.utmSource ?? 'other', medium: c.platform === 'google' ? 'cpc' : 'paid_social', campaign: c.title });
  } catch {
    tracking = c.donation_url;
  }

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <p className="small"><Link href="/campaigns">الحملات</Link> / {charity && <Link href={`/charities/${charity.id}`}>{charity.name}</Link>}</p>
          <h1>{c.title}</h1>
          <p className="muted">
            {platformName(c.platform)} · من {dateAr(c.starts_on)}{c.ends_on ? ` إلى ${dateAr(c.ends_on)}` : ''} ·{' '}
            <span className="badge">{campaignStatuses[c.status as CampaignStatus]}</span>
          </p>
        </div>
        <div className="actions">
          <Link className="btn btn-ghost" href={`/campaigns/${c.id}/report`}>تقرير الجمعية</Link>
          {p?.manager && <a className="btn" href={p.manager} target="_blank" rel="noopener noreferrer">فتح مدير الإعلانات</a>}
        </div>
      </div>

      {!liveAuth && c.status === 'active' && c.platform !== 'other' && (
        <div className="alert warn" style={{ marginBottom: 16 }}>
          لا يوجد تفويض ساري مسجّل من الجمعية على منصة {platformName(c.platform)}.{' '}
          {charity && <Link href={`/charities/${charity.id}`}>سجّل التفويض</Link>}
        </div>
      )}

      <div className="stats">
        <div className="stat">
          <div className="stat-label">المحقق من الهدف</div>
          <div className="stat-value">{pct(m.progress, 0)}</div>
          <div className="progress" style={{ margin: '6px 0' }}><span style={{ width: `${Math.min(100, m.progress * 100)}%` }} /></div>
          <div className="stat-sub">{money(m.raised)} من {money(input.target_amount)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">المتبقي</div>
          <div className="stat-value">{money(m.remaining)}</div>
          <div className="stat-sub">{m.daysToClose === null ? 'لا تكفي البيانات للتوقع' : m.daysToClose === 0 ? 'اكتمل' : `يكتمل خلال ~${m.daysToClose} يوم`}</div>
        </div>
        <div className="stat">
          <div className="stat-label">الصرف الإعلاني</div>
          <div className="stat-value">{money(m.spend)}</div>
          <div className="stat-sub">{m.budgetUsed === null ? 'بدون ميزانية محددة' : `${pct(m.budgetUsed, 0)} من ${money(input.budget)}`}</div>
        </div>
        <div className="stat">
          <div className="stat-label">العائد على الإعلان</div>
          <div className="stat-value">{ratioX(m.roas)}</div>
          <div className="stat-sub">تبرعات ÷ صرف</div>
        </div>
        <div className="stat">
          <div className="stat-label">تكلفة التبرع الواحد</div>
          <div className="stat-value">{money2(m.costPerDonation)}</div>
          <div className="stat-sub">{count(m.donations)} تبرع · متوسط {money(m.avgDonation)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">نسبة النقر</div>
          <div className="stat-value">{pct(m.ctr, 2)}</div>
          <div className="stat-sub">{count(m.clicks)} نقرة · تكلفة النقرة {money2(m.cpc)}</div>
        </div>
      </div>

      {advice.length > 0 && (
        <div className="card">
          <h2>مساعد الحملة</h2>
          {advice.map((a, i) => (
            <div key={i} className={`alert ${a.level}`}>{a.text}</div>
          ))}
        </div>
      )}

      <div className="grid grid-2" style={{ marginTop: 16 }}>
        <div className="card">
          <h2>تسجيل أرقام يوم</h2>
          <p className="small muted">انقل الأرقام من مدير الإعلانات (الصرف، الظهور، النقرات) ومن منصة التبرع (عدد التبرعات ومبلغها). إدخال نفس اليوم مرة ثانية يستبدل أرقامه.</p>
          <ActionForm action={saveResult} submit="حفظ أرقام اليوم">
            <input type="hidden" name="campaign_id" value={c.id} />
            <div className="fields">
              <label className="field">اليوم<input name="day" type="date" required defaultValue={today} /></label>
              <label className="field">الصرف (ر.س)<input name="spend" type="number" min="0" step="0.01" required defaultValue={0} /></label>
              <label className="field">مرات الظهور<input name="impressions" type="number" min="0" step="1" required defaultValue={0} /></label>
              <label className="field">النقرات<input name="clicks" type="number" min="0" step="1" required defaultValue={0} /></label>
              <label className="field">عدد التبرعات<input name="donations" type="number" min="0" step="1" required defaultValue={0} /></label>
              <label className="field">مبلغ التبرعات (ر.س)<input name="donation_amount" type="number" min="0" step="0.01" required defaultValue={0} /></label>
            </div>
          </ActionForm>
        </div>

        <div className="card">
          <h2>رابط التتبع للحملة</h2>
          <p className="small muted">استخدم هذا الرابط في الإعلان بدل الرابط المجرد، حتى تظهر تبرعات الحملة في إحصاءات منصة التبرع باسم المصدر.</p>
          <CopyBox value={tracking} />
          <p className="small" style={{ marginTop: 10 }}><Link href={`/tools/links?url=${encodeURIComponent(c.donation_url)}&campaign=${encodeURIComponent(c.title)}&cid=${c.id}`}>إنشاء روابط لمنصات أخرى ←</Link></p>
          {p?.method && <p className="small">طريقة الإعلان: <strong>{p.method}</strong></p>}
          <h3 style={{ marginTop: 14 }}>الحالة</h3>
          <div className="actions">
            {(Object.keys(campaignStatuses) as CampaignStatus[])
              .filter((s) => s !== c.status)
              .map((s) => (
                <ActionForm key={s} action={setCampaignStatus} submit={`تحويل إلى: ${campaignStatuses[s]}`} className="">
                  <input type="hidden" name="id" value={c.id} />
                  <input type="hidden" name="status" value={s} />
                </ActionForm>
              ))}
          </div>
        </div>
      </div>

      <div className="card" style={{ marginTop: 16 }}>
        <div className="card-head">
          <h2>النتائج اليومية</h2>
          <a className="btn btn-ghost btn-sm" href={`/campaigns/${c.id}/export`}>تنزيل CSV</a>
        </div>
        {!rows.length ? (
          <div className="empty">لا توجد نتائج مسجّلة.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>اليوم</th><th className="num">الصرف</th><th className="num">الظهور</th><th className="num">النقرات</th>
                  <th className="num">نسبة النقر</th><th className="num">التبرعات</th><th className="num">المبلغ</th><th className="num">العائد</th><th></th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{dateAr(r.day)}</td>
                    <td className="num">{money2(r.spend)}</td>
                    <td className="num">{count(r.impressions)}</td>
                    <td className="num">{count(r.clicks)}</td>
                    <td className="num">{pct(r.impressions ? r.clicks / r.impressions : null, 2)}</td>
                    <td className="num">{count(r.donations)}</td>
                    <td className="num">{money(r.donation_amount)}</td>
                    <td className="num">{ratioX(r.spend ? r.donation_amount / r.spend : null)}</td>
                    <td>
                      <ActionForm action={deleteResult} submit="حذف" confirm="حذف أرقام هذا اليوم؟" className="">
                        <input type="hidden" name="id" value={r.id} />
                        <input type="hidden" name="campaign_id" value={c.id} />
                      </ActionForm>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <details className="add">
          <summary><span className="btn btn-ghost">تعديل بيانات الحملة</span></summary>
          <ActionForm action={updateCampaign} submit="حفظ التعديلات" reset={false}>
            <input type="hidden" name="id" value={c.id} />
            <CampaignFields charities={charities.data ?? []} c={c} />
          </ActionForm>
          <hr style={{ border: 0, borderTop: '1px solid var(--line)', margin: '18px 0' }} />
          <ActionForm action={deleteCampaign} submit="حذف الحملة نهائياً" confirm="ستُحذف الحملة وكل نتائجها. متأكد؟" className="">
            <input type="hidden" name="id" value={c.id} />
          </ActionForm>
        </details>
      </div>
    </Shell>
  );
}
