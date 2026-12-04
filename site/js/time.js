// Campus-time helpers (SRS §2.4: all schedules are in America/New_York).
// Times of day are integer minutes after midnight; instants are ISO strings (UTC).
export const TZ = 'America/New_York';
export const SERVICE_DAY_END = 23 * 60;
export const WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
export const WEEKDAYS_SHORT = WEEKDAYS.map(d => d.slice(0, 3));

const partsFmt = new Intl.DateTimeFormat('en-US', {
  timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit',
  second: '2-digit', hourCycle: 'h23', weekday: 'short',
});

function parts(date) {
  const o = {};
  for (const p of partsFmt.formatToParts(date)) o[p.type] = p.value;
  return { y: +o.year, mo: +o.month, d: +o.day, h: +o.hour % 24, mi: +o.minute, s: +o.second, wd: WEEKDAYS_SHORT.indexOf(o.weekday) };
}

const pad = n => String(n).padStart(2, '0');

export function now() { return new Date(); }

/** { date: 'YYYY-MM-DD', dow: 0 (Sun)…6, minutes: minute of day } in campus time. */
export function campusDay(instant = now()) {
  const p = parts(instant);
  return { date: `${p.y}-${pad(p.mo)}-${pad(p.d)}`, dow: p.wd, minutes: p.h * 60 + p.mi };
}

function offsetMinutes(date) {
  const p = parts(date);
  return (Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi, p.s) - Math.floor(date.getTime() / 1000) * 1000) / 60000;
}

/** Campus date + minute of day → Date (UTC instant). */
export function campusToInstant(dateStr, minutes) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const guess = Date.UTC(y, m - 1, d, Math.floor(minutes / 60), minutes % 60);
  let t = guess - offsetMinutes(new Date(guess)) * 60000;
  const off2 = offsetMinutes(new Date(t));
  t = guess - off2 * 60000;
  return new Date(t);
}

export function dowOf(dateStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

export function addDays(dateStr, n) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return `${t.getUTCFullYear()}-${pad(t.getUTCMonth() + 1)}-${pad(t.getUTCDate())}`;
}

export function toMinutes(hhmm) {
  const [h, m] = String(hhmm).split(':');
  return (+h) * 60 + (+m);
}

export function toHHMM(minutes) {
  const m = ((minutes % 1440) + 1440) % 1440;
  return `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
}

/** 845 → '2:05 PM' */
export function fmt12(minutes) {
  const m = ((minutes % 1440) + 1440) % 1440;
  const h = Math.floor(m / 60);
  return `${h % 12 === 0 ? 12 : h % 12}:${pad(m % 60)} ${h < 12 ? 'AM' : 'PM'}`;
}

/** ISO instant → '10/21/2026 2:05 PM' in campus time. */
export function fmtInstant(iso) {
  if (!iso) return '—';
  const p = parts(new Date(iso));
  return `${pad(p.mo)}/${pad(p.d)}/${p.y} ${fmt12(p.h * 60 + p.mi)}`;
}

export function fmtDate(dateStr) {
  const [y, m, d] = dateStr.split('-');
  return `${m}/${d}/${y}`;
}

/** '2026-10-21T16:30' typed in a datetime-local field (campus time) → Date, or null. */
export function parseLocalDatetime(text) {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}):(\d{2})/.exec(text || '');
  if (!m) return null;
  return campusToInstant(m[1], (+m[2]) * 60 + (+m[3]));
}

export const TIME_RE = /^([01]\d|2[0-3]):[0-5]\d$/;
export const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
