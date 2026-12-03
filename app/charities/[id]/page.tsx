import type { Metadata } from 'next';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import { Shell } from '@/app/shell';
import { ActionForm } from '@/app/action-form';
import { requireUser } from '@/lib/supabase/server';
import { campaignStatuses, getPlatform, platformName, type CampaignStatus } from '@/lib/platforms';
import { daysBetween, todayIso } from '@/lib/metrics';
import { dateAr, money } from '@/lib/format';
import { uuid } from '@/lib/validation';
import { createAuthorization, deleteAuthorization, deleteCharity, updateCharity } from '../actions';
import { AuthorizationFields, CharityFields } from '../fields';

export const metadata: Metadata = { title: 'الجمعية' };

export default async function CharityPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!uuid.safeParse(id).success) notFound();
  const { supabase, user } = await requireUser();
  const [charity, auths, camps] = await Promise.all([
    supabase.from('mk_charities').select('*').eq('id', id).maybeSingle(),
    supabase.from('mk_authorizations').select('*').eq('charity_id', id).order('ends_on', { ascending: false }),
    supabase.from('mk_campaigns').select('id,title,platform,status,target_amount,starts_on').eq('charity_id', id).order('created_at', { ascending: false }),
  ]);
  if (!charity.data) notFound();
  const c = charity.data;
  const today = todayIso();

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <p className="small"><Link href="/charities">الجمعيات</Link> /</p>
          <h1>{c.name}</h1>
          <p className="muted">{[c.city, c.license_no && `ترخيص ${c.license_no}`, c.donation_platform].filter(Boolean).join(' · ') || 'بدون تفاصيل إضافية'}</p>
        </div>
        <Link className="btn" href={`/campaigns/new?charity=${c.id}`}>+ حملة لهذه الجمعية</Link>
      </div>

      <div className="card">
        <div className="card-head">
          <h2>تفويضات المحتوى</h2>
        </div>
        <p className="muted small">
          سجّل كل تفويض تعطيك إياه الجمعية (رمز Spark Ads، إعلان شراكة، صلاحية حساب) ومدته، حتى ينبّهك النظام قبل انتهائه.
        </p>
        {!auths.data?.length ? (
          <div className="empty">لا توجد تفويضات مسجّلة.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>المنصة</th><th>المحتوى</th><th>الرمز</th><th>المدة</th><th>الحالة</th><th></th></tr>
              </thead>
              <tbody>
                {auths.data.map((a) => {
                  const left = daysBetween(today, a.ends_on);
                  const status = a.starts_on > today ? { cls: 'info', t: 'لم يبدأ' } : left < 0 ? { cls: 'bad', t: 'منتهي' } : left <= 3 ? { cls: 'warn', t: `ينتهي خلال ${left + 1} يوم` } : { cls: 'good', t: 'ساري' };
                  return (
                    <tr key={a.id}>
                      <td>{platformName(a.platform)}</td>
                      <td>{a.content_url ? <a href={a.content_url} target="_blank" rel="noopener noreferrer">فتح المحتوى</a> : '—'}</td>
                      <td className="ltr small" style={{ maxWidth: 200, overflow: 'hidden', textOverflow: 'ellipsis' }}>{a.auth_code ?? '—'}</td>
                      <td className="small">{dateAr(a.starts_on)} ← {dateAr(a.ends_on)}</td>
                      <td><span className={`badge ${status.cls}`}>{status.t}</span></td>
                      <td>
                        <ActionForm action={deleteAuthorization} submit="حذف" confirm="حذف هذا التفويض؟" className="">
                          <input type="hidden" name="id" value={a.id} />
                          <input type="hidden" name="charity_id" value={c.id} />
                        </ActionForm>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
        <details className="add" style={{ marginTop: 14 }}>
          <summary><span className="btn btn-ghost">+ تسجيل تفويض</span></summary>
          <ActionForm action={createAuthorization} submit="حفظ التفويض">
            <AuthorizationFields charityId={c.id} />
          </ActionForm>
        </details>
      </div>

      <div className="card">
        <h2>كيف تحصل على التفويض</h2>
        <div className="grid grid-3" style={{ marginTop: 10 }}>
          {(['tiktok', 'meta', 'snapchat', 'google'] as const).map((pid) => {
            const p = getPlatform(pid)!;
            return (
              <div key={pid}>
                <h3>{p.name}</h3>
                <p className="small muted" style={{ margin: 0 }}>{p.method}</p>
                <p className="small">{p.authHint}</p>
              </div>
            );
          })}
        </div>
      </div>

      <div className="card">
        <h2>حملات الجمعية</h2>
        {!camps.data?.length ? (
          <div className="empty">لا توجد حملات.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>الحملة</th><th>المنصة</th><th className="num">المستهدف</th><th>البداية</th><th>الحالة</th></tr></thead>
              <tbody>
                {camps.data.map((m) => (
                  <tr key={m.id}>
                    <td><Link href={`/campaigns/${m.id}`}>{m.title}</Link></td>
                    <td>{platformName(m.platform)}</td>
                    <td className="num">{money(Number(m.target_amount))}</td>
                    <td>{dateAr(m.starts_on)}</td>
                    <td><span className="badge">{campaignStatuses[m.status as CampaignStatus] ?? m.status}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card">
        <details className="add">
          <summary><span className="btn btn-ghost">تعديل بيانات الجمعية</span></summary>
          <ActionForm action={updateCharity} submit="حفظ التعديلات" reset={false}>
            <input type="hidden" name="id" value={c.id} />
            <CharityFields c={c} />
          </ActionForm>
          <hr style={{ border: 0, borderTop: '1px solid var(--line)', margin: '18px 0' }} />
          <p className="small muted">حذف الجمعية يحذف تفويضاتها وحملاتها ونتائجها نهائياً.</p>
          <ActionForm action={deleteCharity} submit="حذف الجمعية نهائياً" confirm="سيُحذف كل ما يخص هذه الجمعية. متأكد؟" className="">
            <input type="hidden" name="id" value={c.id} />
          </ActionForm>
        </details>
      </div>
    </Shell>
  );
}
