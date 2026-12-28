import type { Values } from './Installation';

const cash = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});
export function workLabel(type: string, overhead = false) {
  if (type !== 'Прочее') return type;
  return overhead ? 'Прочие расходы отдела' : 'Прочие типы работ';
}

export function fmt(key: string, value: Values[string] | undefined) {
  if (value == null || value === '') return '—';
  if (typeof value === 'string')
    return ['D', 'E'].includes(key) ? value.split('-').reverse().join('.') : value;
  if (key.startsWith('n_') || ['count', 'G'].includes(key)) return value.toLocaleString('ru');
  return ['share', 'progress', 'margin', 'N', 'P', 'W', 'Y', 'AA', 'AC', 'AH'].includes(key)
    ? value + '%'
    : cash.format(value);
}
