import type { Metadata } from 'next';
import { Shell } from '@/app/shell';
import { requireUser } from '@/lib/supabase/server';
import { KeywordTool } from './keyword-tool';

export const metadata: Metadata = { title: 'الكلمات المفتاحية' };

export default async function KeywordsPage() {
  const { user } = await requireUser();
  return (
    <Shell email={user.email}>
      <div className="page-head">
        <div>
          <h1>الكلمات المفتاحية</h1>
          <p className="muted">كلمات يبحث بها الناس عن الصدقة والتبرع، جاهزة لإعلانات بحث جوجل (ومنحة Ad Grants) واستهداف الاهتمامات في تيك توك وسناب.</p>
        </div>
      </div>
      <KeywordTool />
      <div className="card">
        <h2>كيف تستخدمها</h2>
        <ul className="small" style={{ margin: 0, paddingInlineStart: 20 }}>
          <li><strong>جوجل:</strong> انسخ صيغة المطابقة إلى المجموعة الإعلانية، وأضف الكلمات السلبية على مستوى الحملة حتى لا تدفع على بحث لا يقصد التبرع.</li>
          <li><strong>تيك توك وسناب:</strong> استخدم الكلمات الأساسية في الاستهداف بالكلمات والاهتمامات، وفي نص الإعلان والهاشتاقات.</li>
          <li><strong>المواسم:</strong> البحث عن الصدقة يرتفع بقوة في رمضان وعشر ذي الحجة وليلة الجمعة. افتح رابط Google Trends لترى الذروة وتجهّز الميزانية قبلها.</li>
        </ul>
      </div>
    </Shell>
  );
}
