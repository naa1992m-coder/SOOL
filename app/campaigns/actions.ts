'use server';

import { revalidatePath } from 'next/cache';
import { redirect } from 'next/navigation';
import { requireUser } from '@/lib/supabase/server';
import { campaignSchema, firstError, linkSchema, resultSchema, statusSchema, uuid } from '@/lib/validation';
import type { ActionState } from '@/app/action-form';

const fail = (error: string): ActionState => ({ error });

export async function createCampaign(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = campaignSchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { data, error } = await supabase.from('mk_campaigns').insert({ ...parsed.data, status: 'active' }).select('id').single();
  if (error || !data) return fail('تعذّر إنشاء الحملة. تأكد أن الجمعية موجودة.');
  revalidatePath('/campaigns');
  revalidatePath('/');
  redirect(`/campaigns/${data.id}`);
}

export async function updateCampaign(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  const parsed = campaignSchema.safeParse(Object.fromEntries(fd));
  if (!id.success) return fail('معرّف غير صالح');
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_campaigns').update(parsed.data).eq('id', id.data);
  if (error) return fail('تعذّر حفظ التعديلات.');
  revalidatePath(`/campaigns/${id.data}`);
  return { ok: 'حُفظت التعديلات.', at: Date.now() };
}

export async function setCampaignStatus(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = statusSchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_campaigns').update({ status: parsed.data.status }).eq('id', parsed.data.id);
  if (error) return fail('تعذّر تحديث الحالة.');
  revalidatePath(`/campaigns/${parsed.data.id}`);
  revalidatePath('/campaigns');
  revalidatePath('/');
  return { ok: 'حُدّثت الحالة.', at: Date.now() };
}

export async function deleteCampaign(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  if (!id.success) return fail('معرّف غير صالح');
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_campaigns').delete().eq('id', id.data);
  if (error) return fail('تعذّر الحذف.');
  revalidatePath('/campaigns');
  revalidatePath('/');
  redirect('/campaigns');
}

/** يحفظ أرقام يوم واحد؛ إن وُجد اليوم مسبقاً تُستبدل أرقامه. */
export async function saveResult(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = resultSchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_results').upsert(parsed.data, { onConflict: 'campaign_id,day' });
  if (error) return fail('تعذّر حفظ النتائج.');
  revalidatePath(`/campaigns/${parsed.data.campaign_id}`);
  revalidatePath('/');
  return { ok: 'حُفظت أرقام اليوم.', at: Date.now() };
}

export async function deleteResult(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  const campaign = uuid.safeParse(fd.get('campaign_id'));
  if (!id.success || !campaign.success) return fail('معرّف غير صالح');
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_results').delete().eq('id', id.data);
  if (error) return fail('تعذّر الحذف.');
  revalidatePath(`/campaigns/${campaign.data}`);
  return { ok: 'حُذف.', at: Date.now() };
}

export async function saveLink(_p: ActionState, fd: FormData): Promise<ActionState> {
  const parsed = linkSchema.safeParse(Object.fromEntries(fd));
  if (!parsed.success) return fail(firstError(parsed.error));
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_links').insert(parsed.data);
  if (error) return fail('تعذّر حفظ الرابط.');
  revalidatePath('/tools/links');
  if (parsed.data.campaign_id) revalidatePath(`/campaigns/${parsed.data.campaign_id}`);
  return { ok: 'حُفظ الرابط.', at: Date.now() };
}

export async function deleteLink(_p: ActionState, fd: FormData): Promise<ActionState> {
  const id = uuid.safeParse(fd.get('id'));
  if (!id.success) return fail('معرّف غير صالح');
  const { supabase } = await requireUser();
  const { error } = await supabase.from('mk_links').delete().eq('id', id.data);
  if (error) return fail('تعذّر الحذف.');
  revalidatePath('/tools/links');
  return { ok: 'حُذف.', at: Date.now() };
}
