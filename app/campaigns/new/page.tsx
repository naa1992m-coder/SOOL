import type { Metadata } from 'next';
import Link from 'next/link';
import { Shell } from '@/app/shell';
import { ActionForm } from '@/app/action-form';
import { requireUser } from '@/lib/supabase/server';
import { createCampaign } from '../actions';
import { CampaignFields } from '../fields';

export const metadata: Metadata = { title: 'حملة جديدة' };

export default async function NewCampaignPage({ searchParams }: { searchParams: Promise<{ charity?: string }> }) {
  const { charity } = await searchParams;
  const { supabase, user } = await requireUser();
  const { data: charities } = await supabase.from('mk_charities').select('id,name').order('name');

  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <p className="small"><Link href="/campaigns">الحملات</Link> /</p>
          <h1>حملة جديدة</h1>
          <p className="muted">كل حملة = رابط تبرع واحد بمبلغ مستهدف. تدير الإعلان نفسه من مدير الإعلانات، وتسجّل هنا نتائجه.</p>
        </div>
      </div>
      <div className="card">
        {!charities?.length ? (
          <div className="empty">
            أضف جمعية أولاً. <Link href="/charities">إضافة جمعية</Link>
          </div>
        ) : (
          <ActionForm action={createCampaign} submit="إنشاء الحملة" reset={false}>
            <CampaignFields charities={charities} c={{ charity_id: charity }} />
          </ActionForm>
        )}
      </div>
    </Shell>
  );
}
