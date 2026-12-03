'use client';

import { useMemo, useState } from 'react';
import { buildTrackingUrl, isHttpsUrl, mediums } from '@/lib/links';
import { platforms } from '@/lib/platforms';
import { ActionForm } from '@/app/action-form';
import { saveLink } from '@/app/campaigns/actions';
import { CopyBox } from '../copy-box';

type Camp = { id: string; title: string; donation_url: string };

export function LinkBuilder({ campaigns, initial }: { campaigns: Camp[]; initial: { url: string; campaign: string; campaignId: string } }) {
  const [campaignId, setCampaignId] = useState(initial.campaignId);
  const [url, setUrl] = useState(initial.url);
  const [platform, setPlatform] = useState('tiktok');
  const [medium, setMedium] = useState('paid_social');
  const [campaign, setCampaign] = useState(initial.campaign);
  const [content, setContent] = useState('');

  const result = useMemo(() => {
    if (!url) return { ok: false as const, msg: 'أدخل رابط التبرع' };
    if (!isHttpsUrl(url)) return { ok: false as const, msg: 'الرابط يجب أن يبدأ بـ https://' };
    if (!campaign.trim()) return { ok: false as const, msg: 'أدخل اسم الحملة' };
    const source = platforms.find((p) => p.id === platform)?.utmSource ?? 'other';
    return { ok: true as const, url: buildTrackingUrl({ url, source, medium, campaign, content }) };
  }, [url, platform, medium, campaign, content]);

  return (
    <div className="card">
      <div className="fields">
        <label className="field">
          اختر حملة (اختياري)
          <select
            value={campaignId}
            onChange={(e) => {
              const c = campaigns.find((x) => x.id === e.target.value);
              setCampaignId(e.target.value);
              if (c) {
                setUrl(c.donation_url);
                setCampaign(c.title);
              }
            }}
          >
            <option value="">بدون</option>
            {campaigns.map((c) => (
              <option key={c.id} value={c.id}>{c.title}</option>
            ))}
          </select>
        </label>
        <label className="field">
          المنصة
          <select value={platform} onChange={(e) => {
            setPlatform(e.target.value);
            setMedium(e.target.value === 'google' ? 'cpc' : e.target.value === 'youtube' ? 'video' : 'paid_social');
          }}>
            {platforms.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
        </label>
        <label className="field">
          نوع الزيارة
          <select value={medium} onChange={(e) => setMedium(e.target.value)}>
            {mediums.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
        </label>
      </div>
      <div className="fields" style={{ marginTop: 12 }}>
        <label className="field" style={{ gridColumn: '1 / -1' }}>رابط التبرع<input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://" /></label>
        <label className="field">اسم الحملة<input value={campaign} onChange={(e) => setCampaign(e.target.value)} maxLength={80} /></label>
        <label className="field">نسخة الإعلان (اختياري)<input value={content} onChange={(e) => setContent(e.target.value)} placeholder="مثل: مقطع_1" maxLength={60} /></label>
      </div>
      <div style={{ marginTop: 14 }}>
        {result.ok ? (
          <>
            <CopyBox value={result.url} />
            <ActionForm action={saveLink} submit="حفظ الرابط" className="form" reset={false}>
              <input type="hidden" name="url" value={result.url} />
              <input type="hidden" name="campaign_id" value={campaignId} />
              <input type="hidden" name="label" value={`${platforms.find((p) => p.id === platform)?.short} · ${campaign}${content ? ' · ' + content : ''}`} />
            </ActionForm>
          </>
        ) : (
          <div className="alert info">{result.msg}</div>
        )}
      </div>
    </div>
  );
}
