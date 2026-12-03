'use client';

import { useActionState, useState } from 'react';
import { signIn, signUp, type AuthState } from './actions';

export function LoginForm({ next }: { next?: string }) {
  const [mode, setMode] = useState<'in' | 'up'>('in');
  const [inState, inAction, inPending] = useActionState<AuthState, FormData>(signIn, {});
  const [upState, upAction, upPending] = useActionState<AuthState, FormData>(signUp, {});
  const state = mode === 'in' ? inState : upState;
  const pending = mode === 'in' ? inPending : upPending;

  return (
    <form className="form" action={mode === 'in' ? inAction : upAction}>
      <input type="hidden" name="next" value={next ?? ''} />
      <label className="field">
        البريد الإلكتروني
        <input name="email" type="email" autoComplete="email" required />
      </label>
      <label className="field">
        كلمة المرور
        <input name="password" type="password" autoComplete={mode === 'in' ? 'current-password' : 'new-password'} minLength={8} required />
      </label>
      {state.error && <div className="alert bad" role="alert">{state.error}</div>}
      {state.notice && <div className="alert good" role="status">{state.notice}</div>}
      <button className="btn" disabled={pending}>
        {pending ? 'لحظة…' : mode === 'in' ? 'دخول' : 'إنشاء حساب'}
      </button>
      <button type="button" className="btn btn-ghost" onClick={() => setMode(mode === 'in' ? 'up' : 'in')}>
        {mode === 'in' ? 'ليس لديك حساب؟ أنشئ حساباً' : 'لديك حساب؟ سجّل الدخول'}
      </button>
    </form>
  );
}
