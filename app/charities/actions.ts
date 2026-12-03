'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';
import { requireUser } from '@/lib/supabase/server';
import { authorizationSchema, charitySchema, firstError, uuid } from '@/lib/validation';
import type { ActionState } from '@/app/action-form';

const fail = (error: string): ActionState => ({ error });

export async function createCharity(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = charitySchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_charities').insert(parsed.data);
  if (error) return fail('تعذّر حفظ الجمعية.');
  revalidatePath('/charities');
  return { ok: 'أُضيفت الجمعية.', at: Date.now() };
}

export async function updateCharity(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  const parsed = charitySchema.safeParse(Object.fromEntries(fd));
  if (!id.success) return fail('معرّف غير صالح');
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_charities').update(parsed.data).eq('id', id.data);
  if (error) return fail('تعذّر تحديث الجمعية.');
  revalidatePath(`/charities/${id.data}`);
  return { ok: 'حُفظت التعديلات.', at: Date.now() };
}

export async function deleteCharity(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  if (!id.success) return fail('معرّف غير صالح');
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_charities').delete().eq('id', id.data);
  if (error) return fail('تعذّر الحذف.');
  revalidatePath('/charities');
  redirect('/charities');
}

export async function createAuthorization(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = authorizationSchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_authorizations').insert(parsed.data);
  if (error) return fail('تعذّر حفظ التفويض.');
  revalidatePath(`/charities/${parsed.data.charity_id}`);
  revalidatePath('/');
  return { ok: 'سُجّل التفويض.', at: Date.now() };
}

export async function deleteAuthorization(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  const charity = uuid.safeParse(fd.get('charity_id'));
  if (!id.success || !charity.success) return fail('معرّف غير صالح');
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_authorizations').delete().eq('id', id.data);
  if (error) return fail('تعذّر الحذف.');
  revalidatePath(`/charities/${charity.data}`);
  return { ok: 'حُذف التفويض.', at: Date.now() };
}
