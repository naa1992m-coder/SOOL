export type TrackingInput = {
  url: string;
  source: string;
  medium: string;
  campaign: string;
  content?: string;
};

const slug = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '_')
    .replace(/[^\p{L}\p{N}_\-]/gu, '')
    .slice(0, 80);

export function isHttpsUrl(value: string): boolean {
  try {
    const u = new URL(value.trim());
    return u.protocol === 'https:' && Boolean(u.hostname) && u.hostname.includes('.');
  } catch {
    return false;
  }
}

/** يبني رابطاً يتجه مباشرة لصفحة التبرع مع معاملات UTM حتى تقيس الجمعية مصدر كل تبرع. */
export function buildTrackingUrl(input: TrackingInput): string {
  if (!isHttpsUrl(input.url)) throw new Error('الرابط يجب أن يبدأ بـ https://');
  const u = new URL(input.url.trim());
  const params: [string, string | undefined][] = [
    ['utm_source', input.source],
    ['utm_medium', input.medium],
    ['utm_campaign', input.campaign],
    ['utm_content', input.content],
  ];
  for (const [k, v] of params) {
    const s = v ? slug(v) : '';
    if (s) u.searchParams.set(k, s);
    else u.searchParams.delete(k);
  }
  return u.toString();
}

export const mediums = [
  { id: 'paid_social', name: 'إعلان ممول في التواصل' },
  { id: 'cpc', name: 'إعلان بحث' },
  { id: 'video', name: 'إعلان فيديو' },
  { id: 'organic', name: 'منشور مجاني' },
  { id: 'messaging', name: 'رسائل (واتساب وتيليجرام)' },
  { id: 'referral', name: 'إحالة أو مؤثر' },
] as const;
