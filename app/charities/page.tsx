import type { Metadata } from 'next';
import Link from 'next/link';
import { Shell } from '@/app/shell';
import { ActionForm } from '@/app/action-form';
import { dbErrorMessage, requireUser } from '@/lib/supabase/server';
import { todayIso, daysBetween } from '@/lib/metrics';
import { createCharity } from './actions';
import { CharityFields } from './fields';

export const metadata: Metadata = { title: 'الجمعيات' };

export default async function CharitiesPage() {
  const { supabase, user } = await requireUser();
  const [charities, auths, camps] = await Promise.all([
    supabase.from('mk_charities').select('id,name,city,license_no,donation_platform,created_at').order('created_at', { ascending: false }),
    supabase.from('mk_authorizations').select('charity_id,ends_on'),
    supabase.from('mk_campaigns').select('charity_id,status'),
  ]);
  const err = dbErrorMessage(charities.error);
  const today = todayIso();

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <h1>الجمعيات والتفويضات</h1>
          <p className="muted">سجّل كل جمعية تعمل معها، وتفويضات المحتوى التي أعطتك إياها ومدة كل تفويض.</p>
        </div>
      </div>

      {err && <div className="alert warn">{err}</div>}

      <div className="card">
        <details className="add">
          <summary><span className="btn">+ إضافة جمعية</span></summary>
          <ActionForm action={createCharity} submit="حفظ الجمعية">
            <CharityFields />
          </ActionForm>
        </details>
      </div>

      <div className="card">
        {!charities.data?.length ? (
          <div className="empty">لا توجد جمعيات بعد. ابدأ بإضافة أول جمعية.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>الجمعية</th>
                  <th>المدينة</th>
                  <th>الترخيص</th>
                  <th>التفويضات السارية</th>
                  <th>الحملات النشطة</th>
                </tr>
              </thead>
              <tbody>
                {charities.data.map((c) => {
                  const live = (auths.data ?? []).filter((a) => a.charity_id === c.id && a.ends_on >= today);
                  const soon = live.filter((a) => daysBetween(today, a.ends_on) <= 3).length;
                  const active = (camps.data ?? []).filter((m) => m.charity_id === c.id && m.status === 'active').length;
                  return (
                    <tr key={c.id}>
                      <td><Link href={`/charities/${c.id}`}>{c.name}</Link></td>
                      <td>{c.city ?? '—'}</td>
                      <td className="ltr">{c.license_no ?? '—'}</td>
                      <td>
                        {live.length}
                        {soon > 0 && <span className="badge warn" style={{ marginInlineStart: 6 }}>{soon} ينتهي قريباً</span>}
                      </td>
                      <td>{active}</td>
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
