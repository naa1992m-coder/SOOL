const sar = new Intl.NumberFormat('ar-SA', { maximumFractionDigits: 0, numberingSystem: 'latn' });
const sar2 = new Intl.NumberFormat('ar-SA', { maximumFractionDigits: 2, numberingSystem: 'latn' });
const int = new Intl.NumberFormat('ar-SA', { numberingSystem: 'latn' });

export const money = (n: number | null | undefined) => (n === null || n === undefined ? '—' : `${sar.format(n)} ر.س`);
export const money2 = (n: number | null | undefined) => (n === null || n === undefined ? '—' : `${sar2.format(n)} ر.س`);
export const count = (n: number | null | undefined) => (n === null || n === undefined ? '—' : int.format(n));
export const pct = (n: number | null | undefined, digits = 1) =>
  n === null || n === undefined ? '—' : `${(n * 100).toFixed(digits)}%`;
export const ratioX = (n: number | null | undefined) => (n === null || n === undefined ? '—' : `${n.toFixed(2)}×`);

export function dateAr(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso.length === 10 ? iso + 'T12:00:00Z' : iso);
  return d.toLocaleDateString('ar-SA-u-ca-gregory-nu-latn', { year: 'numeric', month: 'short', day: 'numeric' });
}
