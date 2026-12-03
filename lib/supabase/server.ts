import { createServerClient } from '@supabase/ssr';
import { cookies } from 'next/headers';
import { redirect } from 'next/navigation';

export function supabaseConfigured(): boolean {
  return Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY);
}

export async function createClient() {
  const cookieStore = await cookies();
  return createServerClient(process.env.NEXT_PUBLIC_SUPABASE_URL!, process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(toSet) {
        try {
          for (const { name, value, options } of toSet) cookieStore.set(name, value, options);
        } catch {
          // يُستدعى من مكوّن خادم؛ تحديث الجلسة يتم في proxy.ts
        }
      },
    },
  });
}

/** يعيد عميل Supabase والمستخدم الحالي، أو يحوّل لصفحة الدخول. */
export async function requireUser() {
  const supabase = await createClient();
  const { data, error } = await supabase.auth.getUser();
  if (error || !data.user) redirect('/login');
  return { supabase, user: data.user };
}

/** رسالة خطأ مفهومة عند غياب جداول قاعدة البيانات. */
export function dbErrorMessage(err: { code?: string; message?: string } | null): string | null {
  if (!err) return null;
  if (err.code === '42P01' || err.code === 'PGRST205' || /does not exist|schema cache/i.test(err.message ?? '')) {
    return 'جداول قاعدة البيانات غير مطبّقة بعد. طبّق ملف الترحيل supabase/migrations في مشروع Supabase.';
  }
  return 'تعذّر تحميل البيانات. حاول مرة أخرى.';
}
