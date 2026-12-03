import { z } from 'zod';
import { platformIds } from './platforms.ts';

const optText = (max: number) =>
  z
    .string()
    .trim()
    .max(max, `النص أطول من ${max} حرفاً`)
    .transform((v) => (v === '' ? null : v))
    .nullable()
    .optional()
    .transform((v) => v ?? null);

const httpsUrl = z
  .string()
  .trim()
  .max(2000)
  .refine((v) => /^https:\/\/[^\s/$.?#].[^\s]*$/i.test(v), 'الرابط يجب أن يبدأ بـ https://');

const optHttpsUrl = z
  .string()
  .trim()
  .max(2000)
  .refine((v) => v === '' || /^https:\/\/[^\s/$.?#].[^\s]*$/i.test(v), 'الرابط يجب أن يبدأ بـ https://')
  .transform((v) => (v === '' ? null : v))
  .optional()
  .transform((v) => v ?? null);

const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/, 'تاريخ غير صحيح');
const optDate = z
  .string()
  .trim()
  .refine((v) => v === '' || /^\d{4}-\d{2}-\d{2}$/.test(v), 'تاريخ غير صحيح')
  .transform((v) => (v === '' ? null : v))
  .optional()
  .transform((v) => v ?? null);

const money = (msg: string) =>
  z.coerce.number({ error: msg }).finite(msg).min(0, msg).max(1_000_000_000, msg).transform((n) => Math.round(n * 100) / 100);
const intCount = (msg: string) => z.coerce.number({ error: msg }).int(msg).min(0, msg).max(2_000_000_000, msg);

export const uuid = z.uuid('معرّف غير صالح');

export const charitySchema = z.object({
  name: z.string().trim().min(2, 'اسم الجمعية مطلوب').max(160),
  license_no: optText(60),
  city: optText(80),
  contact_name: optText(120),
  contact_phone: optText(30),
  donation_platform: optText(120),
  notes: optText(2000),
});

export const authorizationSchema = z
  .object({
    charity_id: uuid,
    platform: z.enum(platformIds, { error: 'اختر المنصة' }),
    content_url: optHttpsUrl,
    auth_code: optText(300),
    starts_on: isoDate,
    ends_on: isoDate,
    notes: optText(1000),
  })
  .refine((v) => v.ends_on >= v.starts_on, { message: 'تاريخ الانتهاء قبل تاريخ البداية', path: ['ends_on'] });

export const campaignSchema = z
  .object({
    charity_id: uuid,
    title: z.string().trim().min(2, 'اسم الحملة مطلوب').max(160),
    platform: z.enum(platformIds, { error: 'اختر المنصة' }),
    donation_url: httpsUrl,
    target_amount: money('المبلغ المستهدف غير صحيح').refine((n) => n > 0, 'المبلغ المستهدف يجب أن يكون أكبر من صفر'),
    budget: money('الميزانية غير صحيحة'),
    fee_type: z.enum(['none', 'percent', 'fixed']),
    fee_value: money('قيمة الأتعاب غير صحيحة'),
    starts_on: isoDate,
    ends_on: optDate,
    notes: optText(2000),
  })
  .refine((v) => !v.ends_on || v.ends_on >= v.starts_on, { message: 'تاريخ النهاية قبل البداية', path: ['ends_on'] })
  .refine((v) => v.fee_type !== 'percent' || v.fee_value <= 100, { message: 'النسبة لا تتجاوز 100%', path: ['fee_value'] });

export const resultSchema = z
  .object({
    campaign_id: uuid,
    day: isoDate,
    spend: money('الصرف غير صحيح'),
    impressions: intCount('مرات الظهور يجب أن تكون عدداً صحيحاً'),
    clicks: intCount('النقرات يجب أن تكون عدداً صحيحاً'),
    donations: intCount('عدد التبرعات يجب أن يكون عدداً صحيحاً'),
    donation_amount: money('مبلغ التبرعات غير صحيح'),
  })
  .refine((v) => v.clicks <= v.impressions || v.impressions === 0, { message: 'النقرات أكثر من مرات الظهور', path: ['clicks'] });

export const statusSchema = z.object({
  id: uuid,
  status: z.enum(['draft', 'active', 'paused', 'completed']),
});

export const linkSchema = z.object({
  campaign_id: z
    .string()
    .trim()
    .transform((v) => (v === '' ? null : v))
    .pipe(uuid.nullable()),
  label: z.string().trim().min(1, 'اسم الرابط مطلوب').max(160),
  url: httpsUrl,
});

export function firstError(err: z.ZodError): string {
  return err.issues[0]?.message ?? 'بيانات غير صحيحة';
}
