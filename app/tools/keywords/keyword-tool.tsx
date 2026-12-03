'use client';

import { useMemo, useState } from 'react';
import { causes, generateKeywords, occasionOptions, toMatchTypes, trendsUrl, type CauseId } from '@/lib/keywords';

function Copy({ text, label = 'نسخ' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="btn btn-ghost btn-sm"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setDone(true);
          setTimeout(() => setDone(false), 1500);
        } catch {}
      }}
    >
      {done ? 'نُسخ ✓' : label}
    </button>
  );
}

function Group({ title, items, trends = false }: { title: string; items: string[]; trends?: boolean }) {
  if (!items.length) return null;
  return (
    <div>
      <div className="card-head">
        <h3 style={{ margin: 0 }}>{title} <span className="muted small">({items.length})</span></h3>
        <div className="actions">
          <Copy text={items.join('\n')} />
          {!trends ? null : <Copy text={toMatchTypes(items)} label="نسخ بصيغة جوجل" />}
        </div>
      </div>
      <div className="chips">
        {items.map((k) => (
          <span className="chip" key={k}>
            {trends ? <a href={trendsUrl(k)} target="_blank" rel="noopener noreferrer" title="افتح في Google Trends">{k}</a> : k}
          </span>
        ))}
      </div>
    </div>
  );
}

export function KeywordTool() {
  const [cause, setCause] = useState<CauseId>('orphans');
  const [city, setCity] = useState('');
  const [occasion, setOccasion] = useState('none');
  const [extra, setExtra] = useState('');
  const set = useMemo(() => generateKeywords({ cause, city, occasion, extra }), [cause, city, occasion, extra]);

  return (
    <div className="card">
      <div className="fields">
        <label className="field">
          مجال الحملة
          <select value={cause} onChange={(e) => setCause(e.target.value as CauseId)}>
            {causes.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </label>
        <label className="field">المدينة (اختياري)<input value={city} onChange={(e) => setCity(e.target.value)} placeholder="مثل: أبها" maxLength={40} /></label>
        <label className="field">
          الموسم
          <select value={occasion} onChange={(e) => setOccasion(e.target.value)}>
            {occasionOptions.map((o) => (
              <option key={o.id} value={o.id}>{o.name}</option>
            ))}
          </select>
        </label>
      </div>
      <label className="field" style={{ marginTop: 12 }}>
        كلمات من عندك (افصل بفاصلة)
        <input value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="مثل: علاج طفل، عملية قلب" maxLength={300} />
      </label>
      <div className="stack" style={{ marginTop: 18 }}>
        <Group title="الكلمات الأساسية" items={set.core} trends />
        <Group title="كلمات طويلة (نية تبرع أوضح)" items={set.longTail} trends />
        <Group title="كلمات محلية" items={set.local} trends />
        <Group title="كلمات موسمية" items={set.seasonal} trends />
        <Group title="كلمات سلبية (للاستبعاد)" items={set.negatives} />
      </div>
    </div>
  );
}
