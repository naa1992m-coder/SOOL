'use client';

import { useActionState, useEffect, useRef } from 'react';

export type ActionState = { error?: string; ok?: string; at?: number };
type Action = (prev: ActionState, formData: FormData) => Promise<ActionState>;

/** نموذج يرسل لإجراء خادم، يعرض الخطأ أو النجاح، ويفرّغ الحقول بعد النجاح. */
export function ActionForm({
  action,
  children,
  submit,
  reset = true,
  className = 'form',
  confirm,
}: {
  action: Action;
  children?: React.ReactNode;
  submit: string;
  reset?: boolean;
  className?: string;
  confirm?: string;
}) {
  const [state, formAction, pending] = useActionState<ActionState, FormData>(action, {});
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (state.ok && reset) ref.current?.reset();
  }, [state, reset]);
  return (
    <form
      ref={ref}
      className={className}
      action={formAction}
      onSubmit={(e) => {
        if (confirm && !window.confirm(confirm)) e.preventDefault();
      }}
    >
      {children}
      {state.error && <div className="alert bad" role="alert">{state.error}</div>}
      {state.ok && <div className="alert good" role="status">{state.ok}</div>}
      <div className="actions">
        <button className={confirm ? 'btn btn-danger btn-sm' : 'btn'} disabled={pending}>
          {pending ? 'جارٍ الحفظ…' : submit}
        </button>
      </div>
    </form>
  );
}
