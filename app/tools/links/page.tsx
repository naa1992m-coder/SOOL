import type { Metadata } from 'next';
import Link from 'next/link';
import { Shell } from '@/app/shell';
import { ActionForm } from '@/app/action-form';
import { requireUser } from '@/lib/supabase/server';
import { dateAr } from '@/lib/format';
import { deleteLink } from '@/app/campaigns/actions';
import { LinkBuilder } from './link-builder';

export const metadata: Metadata = { title: 'روابط التتبع' };

export default async function LinksPage({ searchParams }: { searchParams: Promise<{ url?: string; campaign?: string; cid?: string }> }) {
  const sp = await searchParams;
  const { supabase, user } = await requireUser();
  const [camps, links] = await Promise.all([
    supabase.from('mk_campaigns').select('id,title,donation_url').order('created_at', { ascending: false }),
    supabase.from('mk_links').select('id,label,url,created_at,campaign_id,mk_campaigns(title)').order('created_at', { ascending: false }).limit(100),
  ]);

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <h1>روابط التتبع</h1>
          <p className="muted">رابط يتجه مباشرة لصفحة التبرع الرسمية، مع وسم يوضح للجمعية من أي منصة وأي حملة جاء كل متبرع.</p>
        </div>
      </div>
      <LinkBuilder
        campaigns={camps.data ?? []}
        initial={{ url: sp.url ?? '', campaign: sp.campaign ?? '', campaignId: sp.cid ?? '' }}
      />
      <div className="card">
        <h2>الروابط المحفوظة</h2>
        {!links.data?.length ? (
          <div className="empty">لا توجد روابط محفوظة.</div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>الاسم</th><th>الحملة</th><th>الرابط</th><th>التاريخ</th><th></th></tr></thead>
              <tbody>
                {links.data.map((l) => {
                  const camp = (Array.isArray(l.mk_campaigns) ? l.mk_campaigns[0] : l.mk_campaigns) as { title?: string } | null;
                  return (
                    <tr key={l.id}>
                      <td>{l.label}</td>
                      <td>{l.campaign_id ? <Link href={`/campaigns/${l.campaign_id}`}>{camp?.title}</Link> : '—'}</td>
                      <td className="ltr small" style={{ maxWidth: 380, wordBreak: 'break-all' }}>{l.url}</td>
                      <td className="small">{dateAr(l.created_at)}</td>
                      <td>
                        <ActionForm action={deleteLink} submit="حذف" confirm="حذف الرابط؟" className="">
                          <input type="hidden" name="id" value={l.id} />
                        </ActionForm>
                      </td>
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
