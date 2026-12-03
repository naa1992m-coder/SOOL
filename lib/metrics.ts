export type DailyResult = {
  day: string; // YYYY-MM-DD
  spend: number;
  impressions: number;
  clicks: number;
  donations: number;
  donation_amount: number;
};

export type CampaignInput = {
  target_amount: number;
  budget: number;
  fee_type: 'none' | 'percent' | 'fixed';
  fee_value: number;
  starts_on: string;
  ends_on: string | null;
  status: string;
};

export type CampaignMetrics = {
  spend: number;
  impressions: number;
  clicks: number;
  donations: number;
  raised: number;
  ctr: number | null; // نسبة النقر
  cpc: number | null; // تكلفة النقرة
  costPerDonation: number | null;
  avgDonation: number | null;
  roas: number | null; // العائد على الإنفاق الإعلاني
  conversionRate: number | null; // من النقرة إلى التبرع
  progress: number; // 0..1+
  remaining: number;
  budgetUsed: number | null; // 0..1+
  activeDays: number;
  avgDailyRaised: number | null;
  daysToClose: number | null;
  daysLeft: number | null;
  onPace: boolean | null;
  fee: number;
};

const num = (v: unknown) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : 0;
};

const ratio = (a: number, b: number) => (b > 0 ? a / b : null);

export function daysBetween(fromIso: string, toIso: string): number {
  const a = Date.parse(fromIso + 'T00:00:00Z');
  const b = Date.parse(toIso + 'T00:00:00Z');
  return Math.round((b - a) / 86_400_000);
}

export function todayIso(now = new Date()): string {
  // توقيت الرياض UTC+3
  const riyadh = new Date(now.getTime() + 3 * 3_600_000);
  return riyadh.toISOString().slice(0, 10);
}

export function computeFee(c: Pick<CampaignInput, 'fee_type' | 'fee_value'>, raised: number): number {
  if (c.fee_type === 'percent') return round2((raised * num(c.fee_value)) / 100);
  if (c.fee_type === 'fixed') return round2(num(c.fee_value));
  return 0;
}

export function round2(n: number): number {
  return Math.round(n * 100) / 100;
}

export function computeMetrics(c: CampaignInput, rows: DailyResult[], today = todayIso()): CampaignMetrics {
  const t = rows.reduce(
    (acc, r) => {
      acc.spend += num(r.spend);
      acc.impressions += num(r.impressions);
      acc.clicks += num(r.clicks);
      acc.donations += num(r.donations);
      acc.raised += num(r.donation_amount);
      return acc;
    },
    { spend: 0, impressions: 0, clicks: 0, donations: 0, raised: 0 },
  );
  const target = num(c.target_amount);
  const activeDays = new Set(rows.map((r) => r.day)).size;
  const avgDailyRaised = activeDays > 0 ? t.raised / activeDays : null;
  const remaining = Math.max(0, target - t.raised);
  const daysToClose =
    remaining === 0 ? 0 : avgDailyRaised && avgDailyRaised > 0 ? Math.ceil(remaining / avgDailyRaised) : null;
  const daysLeft = c.ends_on ? Math.max(0, daysBetween(today, c.ends_on) + 1) : null;
  const onPace =
    remaining === 0 ? true : daysToClose !== null && daysLeft !== null ? daysToClose <= daysLeft : null;

  return {
    spend: round2(t.spend),
    impressions: t.impressions,
    clicks: t.clicks,
    donations: t.donations,
    raised: round2(t.raised),
    ctr: ratio(t.clicks, t.impressions),
    cpc: ratio(t.spend, t.clicks),
    costPerDonation: ratio(t.spend, t.donations),
    avgDonation: ratio(t.raised, t.donations),
    roas: ratio(t.raised, t.spend),
    conversionRate: ratio(t.donations, t.clicks),
    progress: target > 0 ? t.raised / target : 0,
    remaining: round2(remaining),
    budgetUsed: num(c.budget) > 0 ? t.spend / num(c.budget) : null,
    activeDays,
    avgDailyRaised: avgDailyRaised === null ? null : round2(avgDailyRaised),
    daysToClose,
    daysLeft,
    onPace,
    fee: computeFee(c, t.raised),
  };
}

export type Advice = { level: 'good' | 'warn' | 'bad' | 'info'; text: string };

/**
 * مساعد الحملة: توصيات مبنية على قواعد واضحة من أرقام الحملة.
 * لا يغني عن قراءة مدير الإعلانات، لكنه يلفت الانتباه لما يحتاج قراراً.
 */
export function campaignAdvice(c: CampaignInput, m: CampaignMetrics, rows: DailyResult[]): Advice[] {
  const out: Advice[] = [];
  if (rows.length === 0) {
    out.push({ level: 'info', text: 'لا توجد نتائج بعد. أدخل أرقام أول يوم من مدير الإعلانات حتى يبدأ التحليل.' });
    return out;
  }
  if (m.remaining === 0) {
    out.push({ level: 'good', text: 'اكتمل المبلغ المستهدف. أوقف الإعلان في مدير الإعلانات وحدّث حالة الحملة إلى "مكتملة" ثم أرسل التقرير للجمعية.' });
    return out;
  }
  if (m.impressions >= 1000 && m.ctr !== null && m.ctr < 0.006) {
    out.push({ level: 'bad', text: 'نسبة النقر ضعيفة (أقل من 0.6%). جرّب مقطعاً بافتتاحية أقوى في أول 3 ثوانٍ، أو نصاً يذكر الحالة والمبلغ المتبقي بوضوح.' });
  } else if (m.ctr !== null && m.ctr >= 0.015) {
    out.push({ level: 'good', text: 'نسبة النقر ممتازة. المحتوى يشد الجمهور، فركّز على تحسين صفحة التبرع والاستهداف.' });
  }
  if (m.clicks >= 100 && m.conversionRate !== null && m.conversionRate < 0.02) {
    out.push({ level: 'warn', text: 'نقرات كثيرة وتبرعات قليلة. راجع صفحة التبرع: سرعة التحميل، وضوح زر التبرع، ووجود مبالغ مقترحة.' });
  }
  if (m.spend > 0 && m.roas !== null) {
    if (m.activeDays >= 3 && m.roas < 1) {
      out.push({ level: 'bad', text: `كل ريال إعلان يجلب ${m.roas.toFixed(2)} ريال تبرعات فقط. أوقف الإعلانات الأضعف أو غيّر الجمهور قبل زيادة الصرف.` });
    } else if (m.roas >= 3) {
      out.push({ level: 'good', text: `العائد قوي: كل ريال إعلان يجلب ${m.roas.toFixed(1)} ريال. يمكن زيادة الميزانية تدريجياً (20% يومياً) دون إرباك الخوارزمية.` });
    }
  }
  if (m.budgetUsed !== null && m.budgetUsed >= 0.9 && m.progress < 0.9) {
    out.push({ level: 'warn', text: `استُهلك ${Math.round(m.budgetUsed * 100)}% من الميزانية والمحقق ${Math.round(m.progress * 100)}% من الهدف. اتفق مع الجمعية على تعزيز الميزانية أو تمديد المدة.` });
  }
  if (m.onPace === false && m.daysLeft !== null) {
    out.push({ level: 'warn', text: `بالوتيرة الحالية يحتاج الرابط ${m.daysToClose} يوماً، والمتبقي من مدة الحملة ${m.daysLeft} يوماً. زد الميزانية للإعلانات الرابحة أو أضف منصة ثانية.` });
  } else if (m.onPace === true && m.daysToClose !== null && m.daysToClose > 0) {
    out.push({ level: 'good', text: `بالوتيرة الحالية يكتمل الرابط خلال ${m.daysToClose} يوماً تقريباً.` });
  }
  const sorted = [...rows].sort((a, b) => a.day.localeCompare(b.day));
  if (sorted.length >= 4) {
    const last2 = sorted.slice(-2);
    const prev2 = sorted.slice(-4, -2);
    const cpd = (rs: DailyResult[]) => {
      const d = rs.reduce((s, r) => s + num(r.donations), 0);
      const sp = rs.reduce((s, r) => s + num(r.spend), 0);
      return d > 0 ? sp / d : null;
    };
    const a = cpd(prev2);
    const b = cpd(last2);
    if (a !== null && b !== null && b > a * 1.4) {
      out.push({ level: 'warn', text: 'تكلفة التبرع ارتفعت أكثر من 40% في آخر يومين. قد يكون الجمهور تشبّع بالمقطع: جهّز مقطعاً جديداً.' });
    }
  }
  if (out.length === 0) out.push({ level: 'info', text: 'الأرقام ضمن المعدل الطبيعي. واصل المتابعة اليومية.' });
  return out;
}
