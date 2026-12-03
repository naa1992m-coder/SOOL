'use server';

import { redirect } from 'next/navigation';
import { z } from 'zod';
import { createClient } from '@/lib/supabase/server';

export type AuthState = { error?: string; notice?: string };

const schema = z.object({
  email: z.email('أدخل بريداً صحيحاً').max(200),
  password: z.string().min(8, 'كلمة المرور 8 أحرف على الأقل').max(200),
  next: z.string().optional(),
});

function safeNext(next: string | undefined): string {
  return next && next.startsWith('/') && !next.startsWith('//') ? next : '/';
}

/** يسمح بالتسجيل فقط للبريد المحدد في ATHAR_LOGIN_EMAIL أو ATHAR_ALLOWED_EMAILS إن وُجدا. */
function signupAllowed(email: string): boolean {
  const list = [process.env.ATHAR_LOGIN_EMAIL ?? '', process.env.ATHAR_ALLOWED_EMAILS ?? '']
    .join(',')
    .split(',')
    .map((s) => s.trim().toLowerCase())
    .filter(Boolean);
  return list.length === 0 || list.includes(email.toLowerCase());
}

export async function signIn(_prev: AuthState, formData: FormData): Promise<AuthState> {
  const parsed = schema.safeParse(Object.fromEntries(formData));
  if (!parsed.success) return { error: parsed.error.issues[0]?.message };
  const supabase = await createClient();
  const { error } = await supabase.auth.signInWithPassword({ email: parsed.data.email, password: parsed.data.password });
  if (error) {
    if (/confirm/i.test(error.message)) return { error: 'لم يُفعّل البريد بعد. افتح رسالة التفعيل في بريدك ثم سجّل الدخول.' };
    return { error: 'البريد أو كلمة المرور غير صحيحة.' };
  }
  redirect(safeNext(parsed.data.next));
}

export async function signUp(_prev: AuthState, formData: FormData): Promise<AuthState> {
  const parsed = schema.safeParse(Object.fromEntries(formData));
  if (!parsed.success) return { error: parsed.error.issues[0]?.message };
  if (!signupAllowed(parsed.data.email)) return { error: 'التسجيل مغلق لهذا البريد. تواصل مع مدير النظام.' };
  const supabase = await createClient();
  const { data, error } = await supabase.auth.signUp({ email: parsed.data.email, password: parsed.data.password });
  if (error) {
    if (/registered|exists/i.test(error.message)) return { error: 'هذا البريد مسجّل مسبقاً. استخدم تسجيل الدخول.' };
    if (/weak|password/i.test(error.message)) return { error: 'كلمة المرور ضعيفة. استخدم 8 أحرف أو أكثر مع أرقام ورموز.' };
    return { error: 'تعذّر إنشاء الحساب. حاول لاحقاً.' };
  }
  if (!data.session) return { notice: 'أُرسلت رسالة تفعيل إلى بريدك. افتحها ثم عد لتسجيل الدخول.' };
  redirect('/');
}
