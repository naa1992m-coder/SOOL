'use client';

import { useState } from 'react';

export function CopyBox({ value }: { value: string }) {
  const [done, setDone] = useState(false);
  return (
    <div>
      <div className="code">{value}</div>
      <div className="actions" style={{ marginTop: 8 }}>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(value);
              setDone(true);
              setTimeout(() => setDone(false), 1800);
            } catch {
              setDone(false);
            }
          }}
        >
          {done ? 'نُسخ ✓' : 'نسخ'}
        </button>
        <a className="btn btn-ghost btn-sm" href={value} target="_blank" rel="noopener noreferrer">تجربة الرابط</a>
      </div>
    </div>
  );
}
