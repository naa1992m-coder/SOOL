export const platforms = [
  { id: 'meta', name: 'ميتا (إنستغرام وفيسبوك)', short: 'Meta', utmSource: 'instagram', manager: 'https://adsmanager.facebook.com/', method: 'إعلانات الشراكة (Partnership Ads)', authHint: 'تضيفك الجمعية شريكاً على المنشور من إعدادات الشراكة في إنستغرام، أو تمنحك صلاحية على الصفحة من Business Manager.' },
  { id: 'tiktok', name: 'تيك توك', short: 'TikTok', utmSource: 'tiktok', manager: 'https://ads.tiktok.com/', method: 'Spark Ads', authHint: 'تولّد الجمعية رمز تفويض Spark Ads للمقطع (من إعدادات الإعلان في المنشور) بمدة محددة، وتلصقه في مدير الإعلانات.' },
  { id: 'snapchat', name: 'سناب شات', short: 'Snapchat', utmSource: 'snapchat', manager: 'https://ads.snapchat.com/', method: 'Snap Ads / Public Profile', authHint: 'تضيفك الجمعية عضواً في Business Account بصلاحية إعلانية على ملفها العام.' },
  { id: 'google', name: 'جوجل (بحث)', short: 'Google', utmSource: 'google', manager: 'https://ads.google.com/', method: 'Google Ads / Ad Grants', authHint: 'تربط الجمعية حسابها بحسابك المدير (MCC). منحة Ad Grants تبقى باسم الجمعية ولإعلانات البحث فقط.' },
  { id: 'youtube', name: 'يوتيوب', short: 'YouTube', utmSource: 'youtube', manager: 'https://ads.google.com/', method: 'Google Ads Video', authHint: 'تربط الجمعية قناتها بحساب Google Ads المرتبط بحسابك المدير.' },
  { id: 'x', name: 'إكس', short: 'X', utmSource: 'x', manager: 'https://ads.x.com/', method: 'X Ads', authHint: 'تضيفك الجمعية مستخدماً على حسابها الإعلاني.' },
  { id: 'other', name: 'أخرى', short: 'Other', utmSource: 'other', manager: '', method: '', authHint: '' },
] as const;

export type PlatformId = (typeof platforms)[number]['id'];

export const platformIds = platforms.map((p) => p.id) as [PlatformId, ...PlatformId[]];

export function platformName(id: string): string {
  return platforms.find((p) => p.id === id)?.name ?? id;
}

export function getPlatform(id: string) {
  return platforms.find((p) => p.id === id);
}

export const campaignStatuses = {
  draft: 'مسودة',
  active: 'نشطة',
  paused: 'متوقفة',
  completed: 'مكتملة',
} as const;

export type CampaignStatus = keyof typeof campaignStatuses;
