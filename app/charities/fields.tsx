import { platforms } from '@/lib/platforms';
import { todayIso } from '@/lib/metrics';

type Charity = {
  name?: string | null;
  license_no?: string | null;
  city?: string | null;
  contact_name?: string | null;
  contact_phone?: string | null;
  donation_platform?: string | null;
  notes?: string | null;
};

export function CharityFields({ c = {} }: { c?: Charity }) {
  return (
    <>
      <div className="fields">
        <label className="field">اسم الجمعية *<input name="name" required maxLength={160} defaultValue={c.name ?? ''} /></label>
        <label className="field">رقم الترخيص<input name="license_no" maxLength={60} defaultValue={c.license_no ?? ''} /></label>
        <label className="field">المدينة<input name="city" maxLength={80} defaultValue={c.city ?? ''} /></label>
        <label className="field">منصة التبرع<input name="donation_platform" maxLength={120} placeholder="مثل: إحسان، منصة الجمعية" defaultValue={c.donation_platform ?? ''} /></label>
        <label className="field">مسؤول التواصل<input name="contact_name" maxLength={120} defaultValue={c.contact_name ?? ''} /></label>
        <label className="field">جوال التواصل<input name="contact_phone" maxLength={30} inputMode="tel" className="ltr" defaultValue={c.contact_phone ?? ''} /></label>
      </div>
      <label className="field">ملاحظات<textarea name="notes" maxLength={2000} defaultValue={c.notes ?? ''} /></label>
    </>
  );
}

export function AuthorizationFields({ charityId }: { charityId: string }) {
  const today = todayIso();
  const inAMonth = new Date(Date.parse(today) + 30 * 86_400_000).toISOString().slice(0, 10);
  return (
    <>
      <input type="hidden" name="charity_id" value={charityId} />
      <div className="fields">
        <label className="field">
          المنصة *
          <select name="platform" required defaultValue="tiktok">
            {platforms.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </label>
        <label className="field">رابط المحتوى<input name="content_url" type="url" placeholder="https://" /></label>
        <label className="field">رمز التفويض أو الكود<input name="auth_code" maxLength={300} className="ltr" /></label>
        <label className="field">يبدأ *<input name="starts_on" type="date" required defaultValue={today} /></label>
        <label className="field">ينتهي *<input name="ends_on" type="date" required defaultValue={inAMonth} /></label>
      </div>
      <label className="field">ملاحظات<input name="notes" maxLength={1000} /></label>
    </>
  );
}
