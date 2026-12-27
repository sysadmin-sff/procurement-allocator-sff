import { useId, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import s from './PaymentMethodPicker.module.css';

const methods = [
  'Check',
  'Zelle',
  'Stripe',
  'Synchrony',
  'ACH',
  'Wire',
  'PayPal',
  'Cash',
  'Чек',
  'Кредитная карта',
  'Наличные',
  'Финансирование',
];

const icons = {
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
  check: 'm5 12 4 4L19 6',
  add: 'M12 5v14M5 12h14',
  none: 'M5 12h14',
  bank: 'M2 9 12 3l10 6H2Zm3 3v6m7-6v6m7-6v6M3 21h18',
  cash: 'M2 5h20v14H2zM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM5 12h.2M19 12h-.2',
  paper: 'M3 5h18v14H3zM6 9h4m-4 6h7m1-5 1.5 1.5L19 8',
  card: 'M2 5h20v14H2zM2 10h20M6 15h4',
  wire: 'M3 8h17l-4-4M21 16H4l4 4',
};
function iconFor(value: string) {
  if (!value) return 'none';
  if (['Check', 'Чек'].includes(value)) return 'paper';
  if (['Cash', 'Наличные'].includes(value)) return 'cash';
  if (['ACH', 'Synchrony', 'Финансирование'].includes(value)) return 'bank';
  if (['Zelle', 'Wire'].includes(value)) return 'wire';
  return 'card';
}
function Icon({ name }: { name: keyof typeof icons }) {
  return (
    <svg
      aria-hidden="true"
      width="16"
      height="16"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={icons[name]} />
    </svg>
  );
}

interface Props {
  label: string;
  value: string;
  disabled: boolean;
  onChange: (method: string) => void;
}

export function PaymentMethodPicker({ label, value, disabled, onChange }: Props) {
  const id = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const popup = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const term = query.trim();
  const choices = [...new Set(['', ...methods, value])].filter((m) =>
    (m || 'Уточнить').toLowerCase().includes(term.toLowerCase()),
  );
  const custom = term && !choices.some((m) => m.toLowerCase() === term.toLowerCase());
  if (custom) choices.push(term);

  function show() {
    setQuery('');
    setActive(value ? (methods.includes(value) ? methods.indexOf(value) + 1 : methods.length + 1) : 0);
    setOpen(true);
  }
  function close() {
    setOpen(false);
    trigger.current?.focus({ preventScroll: true });
  }
  function choose(method: string) {
    close();
    if (!disabled && method !== value) onChange(method);
  }
  useLayoutEffect(() => {
    if (!open) return;
    const panel = popup.current!;
    const button = trigger.current!;
    function position() {
      const rect = button.getBoundingClientRect();
      const viewport = window.visualViewport;
      const top = viewport?.offsetTop ?? 0;
      const bottom = top + (viewport?.height ?? window.innerHeight);
      const width = document.documentElement.clientWidth || window.innerWidth;
      if (rect.bottom < top || rect.top > bottom || rect.right < 0 || rect.left > width) {
        setOpen(false);
        return;
      }
      const below = bottom - rect.bottom - 14;
      const above = rect.top - top - 14;
      const flip = below < 352 && above > below;
      panel.style.maxHeight = Math.max(100, flip ? above : below) + 'px';
      panel.style.left =
        Math.max(
          8,
          Math.min(width - panel.offsetWidth - 8, rect.left + rect.width / 2 - panel.offsetWidth / 2),
        ) + 'px';
      panel.style.top = (flip ? rect.top - panel.offsetHeight - 6 : rect.bottom + 6) + 'px';
    }
    function dismiss(e: Event) {
      if (!panel.contains(e.target as Node) && !button.contains(e.target as Node)) setOpen(false);
    }
    position();
    const observer = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(position) : null;
    observer?.observe(panel);
    document.addEventListener('pointerdown', dismiss, true);
    document.addEventListener('focusin', dismiss, true);
    window.addEventListener('scroll', position, true);
    window.addEventListener('resize', position);
    window.visualViewport?.addEventListener('resize', position);
    return () => {
      observer?.disconnect();
      document.removeEventListener('pointerdown', dismiss, true);
      document.removeEventListener('focusin', dismiss, true);
      window.removeEventListener('scroll', position, true);
      window.removeEventListener('resize', position);
      window.visualViewport?.removeEventListener('resize', position);
    };
  }, [open]);

  useLayoutEffect(() => {
    if (open) document.getElementById(id + '-' + active)?.scrollIntoView?.({ block: 'nearest' });
  }, [open, id, active, query]);

  return (
    <>
      <button
        ref={trigger}
        type="button"
        className="methodPick"
        aria-label={label}
        title={value || 'Уточнить'}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={() => (open ? close() : show())}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            show();
          }
        }}
      >
        <span>{value || 'Уточнить'}</span>
      </button>
      {open &&
        createPortal(
          <div ref={popup} data-editing className={s.panel}>
            <div className={s.search}>
              <Icon name="search" />
              <input
                autoFocus
                role="combobox"
                aria-expanded="true"
                aria-controls={id}
                aria-autocomplete="list"
                aria-activedescendant={id + '-' + active}
                aria-label="Найти или добавить способ оплаты"
                placeholder="Найти или добавить…"
                maxLength={80}
                autoComplete="off"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setActive(0);
                }}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing) return;
                  if (e.key === 'Tab') {
                    close();
                    return;
                  }
                  if (!['ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(e.key)) return;
                  e.preventDefault();
                  if (e.key === 'Escape') close();
                  else if (e.key === 'Enter') choose(choices[active]);
                  else
                    setActive(
                      (active + (e.key === 'ArrowDown' ? 1 : -1) + choices.length) % choices.length,
                    );
                }}
              />
            </div>
            <div role="listbox" id={id} aria-label={label} className={s.list}>
              {choices.map((method, i) => {
                const isNew = custom && method === term;
                return (
                  <div
                    role="option"
                    id={id + '-' + i}
                    key={method}
                    aria-selected={method === value}
                    className={s.option}
                    data-active={i === active}
                    onPointerMove={() => setActive(i)}
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => choose(method)}
                  >
                    <Icon name={isNew ? 'add' : iconFor(method)} />
                    <span>{isNew ? 'Добавить «' + method + '»' : method || 'Уточнить'}</span>
                    {method === value && <Icon name="check" />}
                  </div>
                );
              })}
            </div>
          </div>,
          document.body,
        )}
    </>
  );
}
