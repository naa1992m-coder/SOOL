export const causes = [
  { id: 'orphans', name: 'كفالة الأيتام', terms: ['كفالة يتيم', 'كفالة الأيتام', 'تبرع للأيتام', 'صدقة للأيتام', 'مساعدة الأيتام', 'كسوة الأيتام'] },
  { id: 'widows', name: 'الأرامل والأسر المحتاجة', terms: ['مساعدة الأرامل', 'تبرع للأسر المحتاجة', 'دعم الأسر المتعففة', 'صدقة للأرامل', 'سداد إيجار أسرة'] },
  { id: 'patients', name: 'المرضى والعلاج', terms: ['تبرع لمريض', 'علاج المرضى المحتاجين', 'صدقة علاج', 'تبرع لغسيل الكلى', 'مساعدة مريض سرطان', 'تبرع أجهزة طبية'] },
  { id: 'water', name: 'سقيا الماء والآبار', terms: ['سقيا ماء', 'حفر بئر', 'صدقة جارية بئر', 'تبرع سقيا', 'برادة ماء صدقة'] },
  { id: 'mosques', name: 'بناء المساجد', terms: ['بناء مسجد', 'تبرع لبناء مسجد', 'صدقة جارية مسجد', 'ترميم مسجد', 'سهم في بناء مسجد'] },
  { id: 'food', name: 'السلال الغذائية وإفطار الصائم', terms: ['سلة غذائية', 'إفطار صائم', 'إطعام مسكين', 'تبرع سلال غذائية', 'وجبات للمحتاجين'] },
  { id: 'debts', name: 'فك الكرب وسداد الديون', terms: ['سداد دين', 'فك كربة', 'تفريج كربة', 'مساعدة الغارمين', 'سداد ديون المعسرين'] },
  { id: 'education', name: 'التعليم وتحفيظ القرآن', terms: ['كفالة طالب', 'تبرع لتحفيظ القرآن', 'وقف تعليمي', 'دعم طلاب العلم', 'حقيبة مدرسية'] },
  { id: 'zakat', name: 'الزكاة', terms: ['دفع الزكاة', 'زكاة المال', 'إخراج الزكاة', 'زكاة الفطر', 'مستحقي الزكاة'] },
  { id: 'general', name: 'صدقة عامة', terms: ['صدقة', 'تبرع', 'صدقة جارية', 'تبرع خيري', 'جمعية خيرية', 'صدقة عن ميت', 'صدقة عن والدي'] },
] as const;

export type CauseId = (typeof causes)[number]['id'];

const intents = ['أونلاين', 'الآن', 'موثوق', 'رسمي', 'عبر الجوال'];
const occasions: Record<string, string[]> = {
  none: [],
  ramadan: ['في رمضان', 'العشر الأواخر', 'ليلة القدر'],
  dhul_hijjah: ['في عشر ذي الحجة', 'يوم عرفة'],
  friday: ['يوم الجمعة'],
  winter: ['كسوة الشتاء', 'دفايات للمحتاجين'],
};

export const occasionOptions = [
  { id: 'none', name: 'بدون موسم' },
  { id: 'ramadan', name: 'رمضان' },
  { id: 'dhul_hijjah', name: 'عشر ذي الحجة' },
  { id: 'friday', name: 'يوم الجمعة' },
  { id: 'winter', name: 'الشتاء' },
] as const;

/** كلمات سلبية تمنع ظهور إعلان البحث لمن لا يبحث عن التبرع. */
export const negativeKeywords = [
  'وظائف', 'وظيفة', 'تطوع براتب', 'pdf', 'بحث عن', 'تعريف', 'حكم', 'شعر', 'خلفيات', 'صور',
  'تسجيل في الضمان', 'استعلام', 'قرض', 'تمويل', 'مجانا', 'تحميل',
];

export type KeywordSet = {
  core: string[];
  longTail: string[];
  local: string[];
  seasonal: string[];
  negatives: string[];
};

const uniq = (xs: string[]) => [...new Set(xs.map((x) => x.replace(/\s+/g, ' ').trim()).filter(Boolean))];

export function generateKeywords(opts: { cause: CauseId; city?: string; occasion?: string; extra?: string }): KeywordSet {
  const cause = causes.find((c) => c.id === opts.cause) ?? causes[causes.length - 1];
  const extra = (opts.extra ?? '')
    .split(/[,،\n]/)
    .map((s) => s.trim())
    .filter((s) => s.length >= 2)
    .slice(0, 10);
  const core = uniq([...cause.terms, ...extra]);
  const longTail = uniq(core.flatMap((t) => intents.slice(0, 3).map((i) => `${t} ${i}`)));
  const city = (opts.city ?? '').trim();
  const local = city ? uniq(core.slice(0, 5).flatMap((t) => [`${t} ${city}`, `${t} في ${city}`])) : [];
  const seasonal = uniq(core.slice(0, 4).flatMap((t) => (occasions[opts.occasion ?? 'none'] ?? []).map((o) => `${t} ${o}`)));
  return { core, longTail, local, seasonal, negatives: negativeKeywords };
}

export function trendsUrl(keyword: string, geo = 'SA'): string {
  const q = encodeURIComponent(keyword);
  return `https://trends.google.com/trends/explore?date=today%203-m&geo=${geo}&q=${q}`;
}

/** صيغ مطابقة Google Ads: عبارة [مطابقة تامة] و"عبارة" */
export function toMatchTypes(keywords: string[]): string {
  return keywords.flatMap((k) => [`"${k}"`, `[${k}]`]).join('\n');
}
