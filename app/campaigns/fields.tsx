import { platforms } from '@/lib/platforms';
import { todayIso } from '@/lib/metrics';

type C = {
  charity_id?: string;
  title?: string;
  platform?: string;
  donation_url?: string;
  target_amount?: number | string;
  budget?: number | string;
  fee_type?: string;
  fee_value?: number | string;
  starts_on?: string;
  ends_on?: string | null;
  notes?: string | null;
};

export function CampaignFields({
  charities,
  c = {},
}: {
  charities: { id: string; name: string }[];
  c?: C;
}) {
  return (
    <>
      <div className="fields">
        <label className="field">
          الجمعية *
          <select name="charity_id" required defaultValue={c.charity_id ?? ''}>
            <option value="" disabled>اختر الجمعية</option>
            {charities.map((ch) => (
              <option key={ch.id} value={ch.id}>{ch.name}</option>
            ))}
          </select>
        </label>
        <label className="field">اسم الحملة *<input name="title" required maxLength={160} placeholder="مثل: كفالة 50 يتيماً - رمضان" defaultValue={c.title ?? ''} /></label>
        <label className="field">
          المنصة الأساسية *
          <select name="platform" required defaultValue={c.platform ?? 'tiktok'}>
            {platforms.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="field">رابط التبرع *<input name="donation_url" type="url" required placeholder="https://" defaultValue={c.donation_url ?? ''} /></label>
      <div className="fields">
        <label className="field">المبلغ المستهدف (ر.س) *<input name="target_amount" type="number" min="1" step="0.01" required defaultValue={c.target_amount ?? ''} /></label>
        <label className="field">ميزانية الإعلان (ر.س)<input name="budget" type="number" min="0" step="0.01" defaultValue={c.budget ?? 0} /></label>
        <label className="field">تبدأ *<input name="starts_on" type="date" required defaultValue={c.starts_on ?? todayIso()} /></label>
        <label className="field">تنتهي<input name="ends_on" type="date" defaultValue={c.ends_on ?? ''} /></label>
      </div>
      <div className="fields">
        <label className="field">
          أتعابك
          <select name="fee_type" defaultValue={c.fee_type ?? 'none'}>
            <option value="none">بدون / تُحسب خارج النظام</option>
            <option value="percent">نسبة من المبلغ المجموع</option>
            <option value="fixed">مبلغ ثابت</option>
          </select>
        </label>
        <label className="field">قيمة الأتعاب (% أو ر.س)<input name="fee_value" type="number" min="0" step="0.01" defaultValue={c.fee_value ?? 0} /></label>
      </div>
      <label className="field">ملاحظات<textarea name="notes" maxLength={2000} defaultValue={c.notes ?? ''} /></label>
    </>
  );
}
