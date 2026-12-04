// Business layer – browser port of shuttletrack/services. Every rule lives here; the views
// in app.js only render what these functions return.
import { db, save, nextId, generateTrips } from './db.js';
import { RouteFinder } from './routefinder.js';
import {
  WEEKDAYS, SERVICE_DAY_END, TIME_RE, DATE_RE, addDays, campusDay, campusToInstant, dowOf, fmt12, fmtDate,
  parseLocalDatetime, toMinutes, now,
} from './time.js';

export const ESTIMATE_NOTE = 'Times are estimates based on the schedule, not live vehicle positions.';
const ARRIVALS_PER_ROUTE = 3;
const TRANSFER_PENALTY = 5;
const SESSION_MINUTES = 30, MAX_FAILED = 5, LOCK_MINUTES = 15;
const ALLOWED_DOMAINS = ['uncp.edu', 'bravemail.uncp.edu'];

// ------------------------------------------------------------------ errors
export class AppError extends Error {
  constructor(message, { fields = {}, details = {} } = {}) { super(message); this.fields = fields; this.details = details; }
}
export class ValidationError extends AppError {}
export class ConflictError extends AppError {}
export class NotFoundError extends AppError { constructor(what) { super(`${what} not found.`); } }

/** Collects every field error and throws one ValidationError (NFR-SE-4). */
class Validator {
  constructor(form) { this.form = form; this.errors = {}; }
  has(k) { const v = this.form[k]; return v !== undefined && v !== null && String(v).trim() !== ''; }
  fail(k, msg) { if (!this.errors[k]) this.errors[k] = msg; return this; }
  get ok() { return Object.keys(this.errors).length === 0; }
  required(k, label) { if (!this.has(k)) this.fail(k, `${label} is required.`); return this; }
  string(k, label, { max = null, min = null, required = false } = {}) {
    if (!this.has(k)) { if (required) this.fail(k, `${label} is required.`); return this; }
    const v = String(this.form[k]).trim();
    if (max && v.length > max) this.fail(k, `${label} must be at most ${max} characters.`);
    if (min && v.length < min) this.fail(k, `${label} must be at least ${min} characters.`);
    return this;
  }
  integer(k, label, { lo = null, hi = null, required = false } = {}) {
    if (!this.has(k)) { if (required) this.fail(k, `${label} is required.`); return this; }
    const s = String(this.form[k]).trim();
    if (!/^-?\d+$/.test(s)) return this.fail(k, `${label} must be a whole number.`);
    const n = +s;
    if ((lo !== null && n < lo) || (hi !== null && n > hi)) {
      this.fail(k, lo !== null && hi !== null ? `${label} must be between ${lo} and ${hi}.` : lo !== null ? `${label} must be at least ${lo}.` : `${label} must be at most ${hi}.`);
    }
    return this;
  }
  number(k, label, { lo = null, hi = null } = {}) {
    if (!this.has(k)) return this;
    const n = Number(String(this.form[k]).trim());
    if (!Number.isFinite(n)) return this.fail(k, `${label} must be a number.`);
    if ((lo !== null && n < lo) || (hi !== null && n > hi)) this.fail(k, `${label} must be between ${lo} and ${hi}.`);
    return this;
  }
  date(k, label, { required = false } = {}) {
    if (!this.has(k)) { if (required) this.fail(k, `${label} is required.`); return this; }
    if (!DATE_RE.test(String(this.form[k]).trim())) this.fail(k, `${label} must be a valid date.`);
    return this;
  }
  time(k, label, { required = false } = {}) {
    if (!this.has(k)) { if (required) this.fail(k, `${label} is required.`); return this; }
    if (!TIME_RE.test(String(this.form[k]).trim().slice(0, 5))) this.fail(k, `${label} must be a valid time (HH:MM).`);
    return this;
  }
  check() {
    if (!this.ok) throw new ValidationError(Object.keys(this.errors).length === 1 ? Object.values(this.errors)[0] : 'Please correct the highlighted fields.', { fields: this.errors });
    return this;
  }
}

const trimOrNull = v => { const s = (v ?? '').toString().trim(); return s === '' ? null : s; };
const byText = (a, b) => a.localeCompare(b, undefined, { sensitivity: 'base' });

// ------------------------------------------------------------------ lookups
export const stopById = id => db.stops.find(s => s.id === +id) || null;
export const routeById = id => db.routes.find(r => r.id === +id) || null;
export const userById = id => db.users.find(u => u.id === +id) || null;

export function allStops() { return [...db.stops].sort((a, b) => byText(a.name, b.name)); }

export function allRoutes(activeOnly = false) {
  return db.routes.filter(r => !activeOnly || r.status === 'ACTIVE')
    .sort((a, b) => (a.status === 'DISABLED') - (b.status === 'DISABLED') || byText(a.code, b.code));
}

/** Ordered stops with names and sequence numbers. */
export function routeStops(route) {
  return route.stops.map((s, i) => ({ stop_id: s.stop_id, stop_name: stopById(s.stop_id)?.name ?? '?', sequence_no: i + 1, minutes_from_prev: s.minutes_from_prev }));
}

export function cumulative(route) {
  const out = new Map();
  let total = 0;
  route.stops.forEach((s, i) => { if (i > 0) total += s.minutes_from_prev; out.set(s.stop_id, total); });
  return out;
}

export const serves = (route, stopId) => route.stops.some(s => s.stop_id === +stopId);
const loopBack = route => (route.is_loop && route.stops.length ? route.stops[0].minutes_from_prev : null);

export function routeCodesByStop() {
  const out = new Map();
  for (const r of [...db.routes].sort((a, b) => byText(a.code, b.code))) {
    for (const s of r.stops) { if (!out.has(s.stop_id)) out.set(s.stop_id, []); out.get(s.stop_id).push(r.code); }
  }
  return out;
}

export function routesUsingStop(stopId) {
  return [...db.routes].filter(r => serves(r, stopId)).sort((a, b) => byText(a.code, b.code));
}

export function landmarks() {
  const set = new Map();
  for (const s of db.stops) for (const l of s.landmark_tags) if (!set.has(l.toLowerCase())) set.set(l.toLowerCase(), l);
  return [...set.values()].sort(byText);
}

// ------------------------------------------------------------------ audit & usage
export function usage(user, type, extra = {}) {
  if (!user) return; // automatic refreshes are not counted
  db.usage.push({ id: nextId('usage'), user_id: user ? user.id : null, event_type: type, created_at: now().toISOString(), ...extra });
  save();
}

function log(admin, action, entity_type, entity_id, details = null) {
  db.audit.push({ id: nextId('audit'), user_id: admin ? admin.id : null, action, entity_type, entity_id,
                  details: details ? JSON.stringify(details) : null, created_at: now().toISOString() });
  // NFR-SE-7: keep 90 days of audit history.
  const cutoff = Date.now() - 90 * 864e5;
  db.audit = db.audit.filter(e => Date.parse(e.created_at) >= cutoff);
  save();
}

export function auditEntries(limit = 200) {
  return [...db.audit].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id - a.id).slice(0, limit)
    .map(e => ({ ...e, user_name: userById(e.user_id)?.full_name ?? null }));
}

// ------------------------------------------------------------------ alerts
export function isActiveAlert(a, at = now()) {
  return !a.ended_at && Date.parse(a.starts_at) <= at.getTime() && (!a.expires_at || Date.parse(a.expires_at) > at.getTime());
}

const withRoute = a => { const r = routeById(a.route_id); return { ...a, route_code: r?.code ?? null, route_name: r?.name ?? null }; };
const alertOrder = (a, b) => b.starts_at.localeCompare(a.starts_at) || b.id - a.id;

export function activeAlerts() {
  const t = now();
  return db.alerts.filter(a => isActiveAlert(a, t)).sort(alertOrder).map(withRoute);
}

export function activeForRoute(routeId) { return activeAlerts().filter(a => a.route_id === +routeId); }

export function recentAlerts() { return [...db.alerts].sort(alertOrder).slice(0, 100).map(withRoute); }

export function alertById(id) { const a = db.alerts.find(x => x.id === +id); return a ? withRoute(a) : null; }

export function delaysByRoute() {
  const out = new Map();
  for (const a of activeAlerts()) if (a.type === 'DELAY' && a.route_id) out.set(a.route_id, Math.max(out.get(a.route_id) || 0, a.delay_minutes));
  return out;
}

// ------------------------------------------------------------------ timetable
export const today = () => campusDay(now());

const runsOn = (s, date, dow) => s.days_of_week.includes(dow) && s.effective_from <= date && date <= s.effective_to;

export function publishedByRoute(date, dow = dowOf(date)) {
  const out = new Map();
  for (const s of db.schedules) if (s.status === 'PUBLISHED' && runsOn(s, date, dow)) out.set(s.route_id, s);
  return out;
}

export const departureMinutes = s => s.trips.map(toMinutes).sort((a, b) => a - b);

export function timesAtStop(route, schedule, stopId) {
  const offset = cumulative(route).get(+stopId);
  if (offset === undefined || !schedule) return [];
  return departureMinutes(schedule).map(d => d + offset);
}

export function firstTimeOnFollowingDays(route, stopId, fromDate) {
  for (let i = 1; i < 8; i++) {
    const d = addDays(fromDate, i);
    const times = timesAtStop(route, publishedByRoute(d).get(route.id), stopId);
    if (times.length) return { date: d, dow: dowOf(d), minutes: times[0], label: fmt12(times[0]), is_tomorrow: i === 1 };
  }
  return null;
}

export function grid(route, schedule, pastBefore = null) {
  const cum = cumulative(route);
  const deps = departureMinutes(schedule);
  return {
    trips: deps.map(fmt12),
    rows: routeStops(route).map(s => ({
      stop_id: s.stop_id, stop_name: s.stop_name, cumulative: cum.get(s.stop_id),
      times: deps.map(d => { const m = d + cum.get(s.stop_id); return { minutes: m, label: fmt12(m), past: pastBefore !== null && m < pastBefore }; }),
    })),
  };
}

// ------------------------------------------------------------------ student: routes (UC-03, UC-04)
function routeSummary(route, t, schedule, delay) {
  const base = { id: route.id, code: route.code, name: route.name, color: route.color, description: route.description, stop_count: route.stops.length };
  if (route.status === 'DISABLED') {
    return { ...base, status: 'NOT_IN_SERVICE', status_label: 'Not in service', reason: route.disabled_reason, next_departure: null, next_label: null };
  }
  const status = delay ? { status: 'DELAYED', status_label: `Delayed +${delay} min` } : { status: 'ACTIVE', status_label: 'Active' };
  if (!schedule) return { ...base, ...status, next_departure: null, next_label: 'No service today' };
  const first = route.stops[0].stop_id;
  const upcoming = timesAtStop(route, schedule, first).filter(m => m + delay >= t.minutes);
  if (!upcoming.length) {
    const nxt = firstTimeOnFollowingDays(route, first, t.date);
    const when = nxt ? (nxt.is_tomorrow ? 'tomorrow' : `on ${WEEKDAYS[nxt.dow]}`) : '';
    return { ...base, ...status, next_departure: null, next_label: nxt ? `Service ended – first trip ${when} at ${nxt.label}` : 'Service ended' };
  }
  const nxt = fmt12(upcoming[0] + delay);
  return { ...base, ...status, delay_minutes: delay, next_departure: nxt, next_label: `Next departure ${nxt}` };
}

export function listRoutesForStudents(user) {
  const t = today(), schedules = publishedByRoute(t.date, t.dow), delays = delaysByRoute();
  const out = allRoutes().map(r => routeSummary(r, t, schedules.get(r.id), delays.get(r.id) || 0));
  usage(user, 'ROUTE_LIST_VIEW');
  return out;
}

export function routeDetails(routeId, user) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  const t = today();
  const schedule = publishedByRoute(t.date, t.dow).get(route.id);
  const delay = delaysByRoute().get(route.id) || 0;
  const cum = cumulative(route);
  const stops = routeStops(route).map(s => {
    const row = { ...s, minutes_from_prev: s.sequence_no === 1 ? 0 : s.minutes_from_prev, cumulative: cum.get(s.stop_id), next_scheduled: null, next_estimated: null };
    if (route.status === 'ACTIVE' && schedule) {
      const nxt = timesAtStop(route, schedule, s.stop_id).find(m => m + delay >= t.minutes);
      if (nxt !== undefined) { row.next_scheduled = fmt12(nxt); row.next_estimated = fmt12(nxt + delay); }
    }
    return row;
  });
  usage(user, 'ROUTE_VIEW', { route_id: route.id });
  return { ...routeSummary(route, t, schedule, delay), is_loop: route.is_loop, loop_back_minutes: loopBack(route),
           has_service_today: !!schedule, stops, alerts: activeForRoute(route.id) };
}

// ------------------------------------------------------------------ student: arrivals (UC-06)
function evaluateArrivals(route, stopId, t, schedule, delay) {
  if (route.status === 'DISABLED') return { status: 'NOT_IN_SERVICE', label: 'Not in service', reason: route.disabled_reason, arrivals: [] };
  if (!schedule) return { status: 'NO_SERVICE_TODAY', label: 'No service today', arrivals: [] };
  const remaining = timesAtStop(route, schedule, stopId).map(m => [m, m + delay]).filter(([, e]) => e >= t.minutes);
  if (!remaining.length) {
    return { status: 'NO_MORE_TODAY', label: 'No more arrivals today', arrivals: [], next_service: firstTimeOnFollowingDays(route, stopId, t.date) };
  }
  return { status: delay ? 'DELAYED' : 'ON_SCHEDULE', label: delay ? `Delayed +${delay} min` : 'On schedule', delay_minutes: delay,
           arrivals: remaining.slice(0, ARRIVALS_PER_ROUTE).map(([s, e]) => ({ scheduled: fmt12(s), estimated: fmt12(e), minutes_away: e - t.minutes })) };
}

export function arrivalsAtStop(stopId) {
  const stop = stopById(stopId);
  if (!stop) throw new NotFoundError('Stop');
  const t = today(), schedules = publishedByRoute(t.date, t.dow), delays = delaysByRoute();
  const routes = allRoutes().filter(r => serves(r, stop.id)).map(r => ({
    route: { id: r.id, code: r.code, name: r.name, color: r.color },
    ...evaluateArrivals(r, stop.id, t, schedules.get(r.id), delays.get(r.id) || 0),
  }));
  return { stop: { id: stop.id, name: stop.name }, note: ESTIMATE_NOTE, as_of: fmt12(t.minutes), refresh_seconds: 60, routes };
}

// ------------------------------------------------------------------ student: schedules (UC-05)
export function timetableFor(routeId, day, user) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  const t = today();
  let dow = t.dow;
  if (day !== null && day !== undefined && day !== '') {
    dow = +day;
    if (!Number.isInteger(dow) || dow < 0 || dow > 6) throw new ValidationError('Choose a day of the week.', { fields: { day: 'Choose a day of the week.' } });
  }
  const offset = ((dow - t.dow) % 7 + 7) % 7;
  const date = addDays(t.date, offset);
  const schedule = publishedByRoute(date, dowOf(date)).get(route.id);
  usage(user, 'SCHEDULE_VIEW', { route_id: route.id });
  return { route, day: dow, day_name: WEEKDAYS[dow], date, is_today: offset === 0,
           warning: route.status === 'DISABLED' ? `Not in service – ${route.disabled_reason}` : null,
           schedule, grid: schedule ? grid(route, schedule, offset === 0 ? t.minutes : null) : null,
           message: schedule ? null : `No service on ${WEEKDAYS[dow]}` };
}

// ------------------------------------------------------------------ student: Route Finder (UC-07)
function finderForToday(t) {
  const schedules = publishedByRoute(t.date, t.dow);
  const eligible = allRoutes(true).filter(r => schedules.has(r.id));
  const finder = new RouteFinder(TRANSFER_PENALTY).build(eligible.map(r => ({
    id: r.id, code: r.code, name: r.name, color: r.color, is_loop: r.is_loop,
    stops: routeStops(r).map(s => ({ stop_id: s.stop_id, stop_name: s.stop_name, minutes_from_prev: s.minutes_from_prev })),
  })));
  return { finder, routes: new Map(eligible.map(r => [r.id, r])), schedules };
}

function resolveDestination(destination) {
  if (typeof destination !== 'string') return null;
  const i = destination.indexOf(':');
  if (i < 0) return null;
  const kind = destination.slice(0, i), value = destination.slice(i + 1);
  if (kind === 'stop' && /^\d+$/.test(value)) { const s = stopById(+value); return s ? [s.name, [s]] : null; }
  if (kind === 'landmark' && value) {
    const stops = db.stops.filter(s => s.landmark_tags.some(l => l.toLowerCase() === value.toLowerCase())).sort((a, b) => a.id - b.id);
    return stops.length ? [value, stops] : null;
  }
  return null;
}

export function relatedAlerts(stopIds) {
  const routeIds = new Set(db.routes.filter(r => stopIds.some(s => serves(r, s))).map(r => r.id));
  return activeAlerts().filter(a => a.route_id === null || routeIds.has(a.route_id));
}

export function searchRoute(originStopId, destination, user) {
  const errors = {};
  const origin = /^\d+$/.test(String(originStopId ?? '')) ? stopById(+originStopId) : null;
  if (!origin) errors.origin = 'Choose a starting stop.';
  const dest = resolveDestination(destination);
  if (!dest) errors.destination = 'Choose a destination.';
  else if (origin && dest[1].every(s => s.id === origin.id)) errors.destination = 'Origin and destination must be different.';
  if (Object.keys(errors).length) throw new ValidationError('Please choose a different origin and destination.', { fields: errors });
  const [label, destStops] = dest;
  const destIds = destStops.filter(s => s.id !== origin.id).map(s => s.id);

  const t = today();
  const { finder, routes, schedules } = finderForToday(t);
  const plan = finder.findPath(origin.id, destIds);
  const base = { origin, destination_label: label, note: ESTIMATE_NOTE };
  if (!plan) {
    usage(user, 'ROUTE_SEARCH', { origin_stop_id: origin.id, destination_label: label, path_found: false });
    return { ...base, found: false, message: `No shuttle connection is available between ${origin.name} and ${label} right now.`,
             alerts: relatedAlerts([origin.id, ...destIds]) };
  }

  const delays = delaysByRoute();
  let clock = t.minutes, timed = true;
  const legs = [], transfers = [];
  plan.legs.forEach((leg, i) => {
    const route = routes.get(leg.route_id);
    const delay = delays.get(leg.route_id) || 0;
    const out = { route_id: leg.route_id, route_code: leg.route_code, route_name: leg.route_name, color: leg.color,
                  from_stop: leg.from_stop_name, to_stop: leg.to_stop_name, from_stop_id: leg.from_stop_id,
                  ride_minutes: leg.ride_minutes, stops: leg.stop_ids.length - 1, delay,
                  departure: null, arrival: null, wait: null, no_more_today: false };
    if (timed) {
      const board = timesAtStop(route, schedules.get(route.id), leg.from_stop_id).map(m => m + delay).find(m => m >= clock);
      if (board === undefined) { timed = false; out.no_more_today = true; }
      else {
        out.wait = board - clock; out.dep_min = board; out.departure = fmt12(board);
        clock = board + leg.ride_minutes; out.arr_min = clock; out.arrival = fmt12(clock);
      }
    }
    if (i > 0) {
      transfers.push({ at_stop: leg.from_stop_name, from_route: legs[legs.length - 1].route_code, to_route: leg.route_code, wait: timed ? out.wait : null });
      out.transfer_wait = timed ? out.wait : null;
    }
    legs.push(out);
  });

  let nextService = null;
  const blocked = legs.find(l => l.no_more_today);
  if (blocked) {
    const nxt = firstTimeOnFollowingDays(routes.get(blocked.route_id), blocked.from_stop_id, t.date);
    if (nxt) nextService = `${WEEKDAYS[nxt.dow]} at ${nxt.label} (Route ${blocked.route_code})`;
  }
  usage(user, 'ROUTE_SEARCH', { origin_stop_id: origin.id, destination_label: label, path_found: true });
  return { ...base, found: true, legs, transfers, transfer_count: plan.transfers, graph_cost: plan.cost, timed,
           total_minutes: timed ? legs[legs.length - 1].arr_min - legs[0].dep_min : plan.cost,
           depart_at: timed ? legs[0].departure : null, arrive_at: timed ? legs[legs.length - 1].arrival : null,
           message: timed ? null : `No more departures today${nextService ? ` – next service ${nextService}` : ''}.` };
}

// ------------------------------------------------------------------ auth (UC-01, UC-02)
async function sha256(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, '0')).join('');
}

function randomSalt() {
  const a = new Uint8Array(6); crypto.getRandomValues(a);
  return [...a].map(b => b.toString(16).padStart(2, '0')).join('');
}

export function passwordProblem(pw) {
  if (typeof pw !== 'string' || pw.length < 8) return 'Password must be at least 8 characters.';
  if (!/[A-Za-z]/.test(pw)) return 'Password must contain at least one letter.';
  if (!/\d/.test(pw)) return 'Password must contain at least one digit.';
  return null;
}

const findByEmail = email => db.users.find(u => u.email.toLowerCase() === String(email || '').trim().toLowerCase()) || null;

export async function register(form) {
  const v = new Validator(form).string('full_name', 'Full name', { max: 100, min: 2, required: true })
    .string('email', 'E-mail', { max: 254, required: true }).required('password', 'Password').required('confirm_password', 'Password confirmation');
  const email = (form.email || '').trim();
  if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) v.fail('email', 'Enter a valid e-mail address.');
  else if (email && !ALLOWED_DOMAINS.includes(email.toLowerCase().split('@').pop())) v.fail('email', 'Please use your university e-mail address.');
  const pw = form.password || '';
  if (pw) {
    const problem = passwordProblem(pw);
    if (problem) v.fail('password', problem);
    else if (form.confirm_password && pw !== form.confirm_password) v.fail('confirm_password', 'Passwords do not match.');
  }
  v.check();
  if (findByEmail(email)) throw new ConflictError('An account already exists for this e-mail.', { fields: { email: 'An account already exists for this e-mail.' } });
  const salt = randomSalt();
  const user = { id: nextId('users'), full_name: form.full_name.trim(), email, salt, password_hash: await sha256(salt + pw), role: 'STUDENT',
                 is_active: true, failed_attempts: 0, locked_until: null, last_login: null, created_at: now().toISOString() };
  db.users.push(user); save();
  return user;
}

function lockedError(user, t) {
  const minutes = Math.max(1, Math.ceil((Date.parse(user.locked_until) - t.getTime()) / 60000));
  return new AppError(`Too many failed attempts. Try again in ${minutes} minute${minutes !== 1 ? 's' : ''}.`);
}

export async function login(email, password) {
  const fields = {};
  if (!email) fields.email = 'E-mail is required.';
  if (!password) fields.password = 'Password is required.';
  if (Object.keys(fields).length) throw new ValidationError('E-mail and password are required.', { fields });
  const t = now();
  const user = findByEmail(email);
  const locked = u => u.locked_until && Date.parse(u.locked_until) > t.getTime();
  if (user && locked(user)) throw lockedError(user, t);
  const good = user && user.is_active && (await sha256(user.salt + password)) === user.password_hash;
  if (!good) {
    if (user) {
      user.failed_attempts += 1;
      if (user.failed_attempts >= MAX_FAILED) { user.locked_until = new Date(t.getTime() + LOCK_MINUTES * 60000).toISOString(); user.failed_attempts = 0; }
      save();
      if (locked(user)) throw lockedError(user, t);
    }
    throw new AppError('Invalid e-mail or password.');
  }
  user.failed_attempts = 0; user.locked_until = null; user.last_login = t.toISOString();
  save();
  usage(user, 'LOGIN');
  setSession(user);
  return user;
}

const SESSION_KEY = 'shuttletrack.session';
function setSession(user) {
  try { localStorage.setItem(SESSION_KEY, JSON.stringify({ user_id: user.id, last: Date.now() })); } catch { memSession = { user_id: user.id, last: Date.now() }; }
}
let memSession = null;

/** The logged-in user, or null. Sessions end after 30 minutes without activity (FR-1.5). */
export function currentUser({ touch = true } = {}) {
  let s = memSession;
  try { s = JSON.parse(localStorage.getItem(SESSION_KEY)) || memSession; } catch { /* use memory */ }
  if (!s) return null;
  if (Date.now() - s.last > SESSION_MINUTES * 60000) { logout(); return { expired: true }; }
  const user = userById(s.user_id);
  if (!user || !user.is_active) { logout(); return null; }
  if (touch) setSession(user);
  return user;
}

export function logout() {
  memSession = null;
  try { localStorage.removeItem(SESSION_KEY); } catch { /* ignore */ }
}

// ------------------------------------------------------------------ admin: routes (UC-09, UC-14)
export function assignmentsOn(date) {
  return db.assignments.filter(a => a.service_date === date).map(a => ({
    ...a, route_code: routeById(a.route_id)?.code ?? '?',
    vehicle_no: db.shuttles.find(s => s.id === a.shuttle_id)?.vehicle_no ?? '?',
    driver_name: db.drivers.find(d => d.id === a.driver_id)?.full_name ?? '?',
  })).sort((a, b) => a.start_time.localeCompare(b.start_time) || byText(a.route_code, b.route_code));
}

export function listRoutesForAdmin() {
  const t = today(), assignments = assignmentsOn(t.date), delays = delaysByRoute();
  return allRoutes().map(r => {
    const mine = assignments.filter(a => a.route_id === r.id);
    const current = mine.find(a => toMinutes(a.start_time) <= t.minutes && t.minutes < toMinutes(a.end_time)) || mine[0] || null;
    return { route: r, delay: delays.get(r.id) || 0, assignment: current };
  });
}

function validateRoute(form, excludeId = null) {
  const v = new Validator(form).string('name', 'Route name', { max: 80, required: true })
    .string('code', 'Route code', { max: 10, required: true }).string('description', 'Description', { max: 255 });
  const code = (form.code || '').trim().toUpperCase();
  if (code && !/^[A-Za-z0-9-]{1,10}$/.test(code)) v.fail('code', 'Route code may contain only letters, digits and dashes.');
  const color = (form.color || '#1D4ED8').trim();
  if (!/^#[0-9A-Fa-f]{6}$/.test(color)) v.fail('color', 'Color must be a hex value such as #1D4ED8.');
  const isLoop = !!form.is_loop;
  const stops = form.stops || [];
  if (stops.length < 2) v.fail('stops', 'A route needs at least two stops.');
  const seen = new Set();
  stops.forEach((s, idx) => {
    const i = idx + 1;
    if (!/^\d+$/.test(String(s.stop_id ?? ''))) { v.fail('stops', `Stop ${i}: choose a stop.`); return; }
    const sid = +s.stop_id;
    if (seen.has(sid)) v.fail('stops', `Stop ${i}: each stop may appear only once.`);
    seen.add(sid);
    if (i > 1) {
      const m = String(s.minutes_from_prev ?? '').trim();
      if (!/^\d+$/.test(m) || +m < 1 || +m > 120) v.fail('stops', `Stop ${i}: travel minutes must be 1–120.`);
    }
  });
  if (isLoop) v.integer('loop_back_minutes', 'Minutes back to the first stop', { lo: 1, hi: 120, required: true });
  v.check();
  if (stops.some(s => !stopById(s.stop_id))) throw new ValidationError('A selected stop no longer exists.', { fields: { stops: 'A selected stop no longer exists.' } });
  const existing = db.routes.find(r => r.code.toUpperCase() === code);
  if (existing && existing.id !== excludeId) throw new ValidationError('Route code already exists.', { fields: { code: 'Route code already exists.' } });
  const back = isLoop ? +form.loop_back_minutes : 0;
  return { code, name: form.name.trim(), color: color.toUpperCase(), description: trimOrNull(form.description), is_loop: isLoop,
           stops: stops.map((s, i) => ({ stop_id: +s.stop_id, minutes_from_prev: i === 0 ? back : +s.minutes_from_prev })) };
}

export function createRoute(form, admin) {
  const data = validateRoute(form);
  const route = { id: nextId('routes'), ...data, status: 'ACTIVE', disabled_reason: null, expected_restore_at: null };
  db.routes.push(route); save();
  log(admin, 'CREATE', 'ROUTE', route.id, { code: route.code, stops: data.stops.length });
  return route;
}

export function updateRoute(routeId, form, admin) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  Object.assign(route, validateRoute(form, route.id)); save();
  log(admin, 'UPDATE', 'ROUTE', route.id, { code: route.code });
  return route;
}

export function deletePreview(routeId) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  return { route, schedules: db.schedules.filter(s => s.route_id === route.id).length,
           assignments: db.assignments.filter(a => a.route_id === route.id).length,
           alerts: db.alerts.filter(a => a.route_id === route.id).length };
}

export function deleteRoute(routeId, admin) {
  const p = deletePreview(routeId);
  const id = p.route.id;
  db.routes = db.routes.filter(r => r.id !== id);
  db.schedules = db.schedules.filter(s => s.route_id !== id);
  db.assignments = db.assignments.filter(a => a.route_id !== id);
  db.alerts = db.alerts.filter(a => a.route_id !== id);
  for (const u of db.usage) if (u.route_id === id) u.route_id = null;
  save();
  log(admin, 'DELETE', 'ROUTE', id, { code: p.route.code, schedules: p.schedules, assignments: p.assignments });
  return p;
}

function defaultExpiry() {
  const t = now(), d = campusDay(t).date;
  const end = campusToInstant(d, SERVICE_DAY_END);
  return (end > t ? end : campusToInstant(d, 23 * 60 + 59)).toISOString();
}

function postAlert(routeId, type, message, admin, { delay = null, expires = 'default' } = {}) {
  const alert = { id: nextId('alerts'), route_id: routeId, type, delay_minutes: delay, message, starts_at: now().toISOString(),
                  expires_at: expires === 'default' ? defaultExpiry() : expires, ended_at: null, created_by: admin ? admin.id : null };
  db.alerts.push(alert); save();
  return alert;
}

export function disableRoute(routeId, form, admin) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  const v = new Validator(form).string('reason', 'Reason', { max: 255 });
  if (!v.has('reason')) v.fail('reason', 'A reason is required.');
  let restore = null;
  if ((form.expected_restore_at || '').trim()) {
    restore = parseLocalDatetime(form.expected_restore_at.trim());
    if (!restore) v.fail('expected_restore_at', 'Expected restoration time is not a valid date and time.');
    else if (restore <= now()) v.fail('expected_restore_at', 'Expected restoration time must be in the future.');
  }
  v.check();
  if (route.status === 'DISABLED') throw new ConflictError('This route is already disabled.');
  const reason = form.reason.trim();
  Object.assign(route, { status: 'DISABLED', disabled_reason: reason, expected_restore_at: restore ? restore.toISOString() : null });
  postAlert(route.id, 'DISRUPTION', `Route ${route.code} is not in service: ${reason}`, admin, { expires: null });
  log(admin, 'DISABLE', 'ROUTE', route.id, { reason });
  return route;
}

export function enableRoute(routeId, admin) {
  const route = routeById(routeId);
  if (!route) throw new NotFoundError('Route');
  if (route.status === 'ACTIVE') throw new ConflictError('This route is already active.');
  Object.assign(route, { status: 'ACTIVE', disabled_reason: null, expected_restore_at: null });
  const t = now().toISOString();
  for (const a of db.alerts) if (a.route_id === route.id && a.type === 'DISRUPTION' && !a.ended_at) a.ended_at = t;
  save();
  log(admin, 'ENABLE', 'ROUTE', route.id);
  return route;
}

// ------------------------------------------------------------------ admin: stops (UC-10)
export function listStopsForAdmin() {
  const codes = routeCodesByStop();
  return allStops().map(s => ({ stop: s, route_codes: codes.get(s.id) || [] }));
}

function validateStop(form, excludeId = null) {
  const v = new Validator(form).string('name', 'Stop name', { max: 80, required: true }).string('description', 'Description', { max: 255 })
    .number('latitude', 'Latitude', { lo: -90, hi: 90 }).number('longitude', 'Longitude', { lo: -180, hi: 180 });
  if (v.has('latitude') !== v.has('longitude')) v.fail(v.has('latitude') ? 'longitude' : 'latitude', 'Enter both latitude and longitude, or neither.');
  const raw = form.landmark_tags || '';
  const tags = [...new Set((Array.isArray(raw) ? raw : raw.split(',')).map(t => t.trim()).filter(Boolean))];
  if (tags.some(t => t.length > 40)) v.fail('landmark_tags', 'Each landmark tag must be at most 40 characters.');
  v.check();
  const dup = db.stops.find(s => s.name.toLowerCase() === form.name.trim().toLowerCase());
  if (dup && dup.id !== excludeId) throw new ValidationError('A stop with this name already exists.', { fields: { name: 'A stop with this name already exists.' } });
  return { name: form.name.trim(), description: trimOrNull(form.description),
           latitude: v.has('latitude') ? Number(form.latitude) : null, longitude: v.has('longitude') ? Number(form.longitude) : null,
           landmark_tags: tags };
}

export function createStop(form, admin) {
  const stop = { id: nextId('stops'), ...validateStop(form) };
  db.stops.push(stop); save();
  log(admin, 'CREATE', 'STOP', stop.id, { name: stop.name });
  return stop;
}

export function updateStop(stopId, form, admin) {
  const stop = stopById(stopId);
  if (!stop) throw new NotFoundError('Stop');
  Object.assign(stop, validateStop(form, stop.id)); save();
  log(admin, 'UPDATE', 'STOP', stop.id, { name: stop.name });
  return stop;
}

export function deleteStop(stopId, admin) {
  const stop = stopById(stopId);
  if (!stop) throw new NotFoundError('Stop');
  const routes = routesUsingStop(stop.id);
  if (routes.length) throw new ConflictError(`“${stop.name}” is used by ${routes.map(r => `Route ${r.code}`).join(', ')}. Remove it from those routes first.`);
  db.stops = db.stops.filter(s => s.id !== stop.id);
  for (const u of db.usage) if (u.origin_stop_id === stop.id) u.origin_stop_id = null;
  save();
  log(admin, 'DELETE', 'STOP', stop.id, { name: stop.name });
}

// ------------------------------------------------------------------ admin: schedules (UC-11)
export function listSchedules(routeId = null) {
  const statusRank = { PUBLISHED: 0, DRAFT: 1, ARCHIVED: 2 }; // matches ORDER BY status DESC
  return db.schedules.filter(s => !routeId || s.route_id === +routeId)
    .sort((a, b) => (routeId ? 0 : a.route_id - b.route_id) || statusRank[a.status] - statusRank[b.status] || b.effective_from.localeCompare(a.effective_from));
}

export function scheduleById(id) { const s = db.schedules.find(x => x.id === +id); if (!s) throw new NotFoundError('Schedule'); return s; }

function validateSchedule(form) {
  const v = new Validator(form).integer('route_id', 'Route', { lo: 1, required: true })
    .date('effective_from', 'Effective from', { required: true }).date('effective_to', 'Effective to', { required: true });
  const days = [...new Set((form.days_of_week || []).map(Number))].sort((a, b) => a - b);
  if (!days.length || days.some(d => !Number.isInteger(d) || d < 0 || d > 6)) v.fail('days_of_week', 'Choose at least one day of operation.');
  if (v.ok && form.effective_to < form.effective_from) v.fail('effective_to', 'End date must not be before the start date.');
  let trips = [];
  if (form.mode === 'generate') {
    const g = new Validator(form).time('first', 'First departure', { required: true }).time('last', 'Last departure', { required: true })
      .integer('frequency', 'Frequency (minutes)', { lo: 5, hi: 240, required: true });
    if (!g.errors.first && !g.errors.last && form.last < form.first) g.fail('last', 'Last departure must not be earlier than the first.');
    for (const [k, m] of Object.entries(g.errors)) v.fail(k, m);
    if (g.ok) trips = generateTrips(form.first, form.last, +form.frequency);
  } else {
    trips = (form.trips || '').replace(/,/g, ' ').split(/\s+/).map(t => t.trim().slice(0, 5)).filter(Boolean);
    if (trips.some(t => !TIME_RE.test(t))) v.fail('trips', 'Every trip time must be HH:MM (24-hour).');
    else if (!trips.length) v.fail('trips', 'Enter at least one trip departure time.');
  }
  v.check();
  const route = routeById(form.route_id);
  if (!route) throw new ValidationError('Route not found.', { fields: { route_id: 'Choose an existing route.' } });
  if (route.stops.length < 2) throw new ValidationError('The route needs at least two stops.', { fields: { route_id: 'Route has fewer than two stops.' } });
  return [route, { route_id: route.id, days_of_week: days, effective_from: form.effective_from, effective_to: form.effective_to, trips: [...new Set(trips)].sort() }];
}

export function previewSchedule(form) {
  const [route, data] = validateSchedule(form);
  return { route, trip_count: data.trips.length, grid: grid(route, { ...data }) };
}

export function createDraft(form, admin, replaces = null) {
  const [, data] = validateSchedule(form);
  const s = { id: nextId('schedules'), ...data, status: 'DRAFT', replaces_schedule_id: replaces, created_by: admin ? admin.id : null,
              created_at: now().toISOString(), published_at: null };
  db.schedules.push(s); save();
  log(admin, 'CREATE', 'SCHEDULE', s.id, { route_id: s.route_id, trips: s.trips.length, replaces });
  return s;
}

/** Returns [schedule, createdNewDraft]. Editing a published schedule saves a new draft (FR-8.5). */
export function updateSchedule(id, form, admin) {
  const existing = scheduleById(id);
  form = { ...form, route_id: existing.route_id };
  if (existing.status === 'ARCHIVED') throw new ConflictError('Archived schedules cannot be edited.');
  if (existing.status === 'PUBLISHED') return [createDraft(form, admin, existing.id), true];
  const [, data] = validateSchedule(form);
  Object.assign(existing, data); save();
  log(admin, 'UPDATE', 'SCHEDULE', existing.id, { trips: existing.trips.length });
  return [existing, false];
}

const overlaps = (a, b) => a.days_of_week.some(d => b.days_of_week.includes(d)) && a.effective_from <= b.effective_to && b.effective_from <= a.effective_to;

export function publishSchedule(id, admin) {
  const draft = scheduleById(id);
  if (draft.status !== 'DRAFT') throw new ConflictError('Only draft schedules can be published.');
  const conflict = db.schedules.find(p => p.route_id === draft.route_id && p.status === 'PUBLISHED' && p.id !== draft.replaces_schedule_id && overlaps(draft, p));
  if (conflict) {
    throw new ConflictError(`This schedule overlaps published schedule #${conflict.id} (${conflict.effective_from} to ${conflict.effective_to}) for the same route.`);
  }
  if (draft.replaces_schedule_id) { const old = db.schedules.find(s => s.id === draft.replaces_schedule_id); if (old) old.status = 'ARCHIVED'; }
  draft.status = 'PUBLISHED'; draft.published_at = now().toISOString(); save();
  log(admin, 'PUBLISH', 'SCHEDULE', draft.id, { route_id: draft.route_id, replaced: draft.replaces_schedule_id });
  const route = routeById(draft.route_id);
  return [draft, route && route.status === 'DISABLED' ? 'Published, but it will not be used until the route is re-enabled.' : null];
}

export function deleteSchedule(id, admin) {
  const s = scheduleById(id);
  if (s.status === 'PUBLISHED') throw new ConflictError('A published schedule cannot be deleted; publish a replacement instead.');
  db.schedules = db.schedules.filter(x => x.id !== s.id);
  for (const o of db.schedules) if (o.replaces_schedule_id === s.id) o.replaces_schedule_id = null;
  save();
  log(admin, 'DELETE', 'SCHEDULE', s.id);
}

// ------------------------------------------------------------------ admin: fleet (UC-12)
export const listShuttles = () => [...db.shuttles].sort((a, b) => byText(a.vehicle_no, b.vehicle_no));
export const listDrivers = () => [...db.drivers].sort((a, b) => byText(a.full_name, b.full_name));

export function createShuttle(form, admin) {
  new Validator(form).string('vehicle_no', 'Vehicle number', { max: 20, required: true }).integer('capacity', 'Capacity', { lo: 1, hi: 100, required: true }).check();
  const vehicle_no = form.vehicle_no.trim().toUpperCase();
  if (db.shuttles.some(s => s.vehicle_no.toUpperCase() === vehicle_no)) throw new ValidationError('Vehicle number already exists.', { fields: { vehicle_no: 'Vehicle number already exists.' } });
  const s = { id: nextId('shuttles'), vehicle_no, capacity: +form.capacity, in_service: true };
  db.shuttles.push(s); save();
  log(admin, 'CREATE', 'SHUTTLE', s.id, { vehicle_no });
  return s;
}

export function toggleShuttle(id, admin) {
  const s = db.shuttles.find(x => x.id === +id);
  if (!s) throw new NotFoundError('Shuttle');
  s.in_service = !s.in_service; save();
  log(admin, 'UPDATE', 'SHUTTLE', s.id, { in_service: s.in_service });
}

export function createDriver(form, admin) {
  const v = new Validator(form).string('full_name', 'Driver name', { max: 100, required: true }).string('phone', 'Phone', { max: 20, required: true });
  if (v.has('phone') && !/^[0-9()+\-.\s]{7,20}$/.test(form.phone.trim())) v.fail('phone', 'Enter a valid phone number.');
  v.check();
  const d = { id: nextId('drivers'), full_name: form.full_name.trim(), phone: form.phone.trim(), is_active: true };
  db.drivers.push(d); save();
  log(admin, 'CREATE', 'DRIVER', d.id, { name: d.full_name });
  return d;
}

export function toggleDriver(id, admin) {
  const d = db.drivers.find(x => x.id === +id);
  if (!d) throw new NotFoundError('Driver');
  d.is_active = !d.is_active; save();
  log(admin, 'UPDATE', 'DRIVER', d.id, { is_active: d.is_active });
}

export function createAssignment(form, admin) {
  const v = new Validator(form).integer('route_id', 'Route', { lo: 1, required: true }).integer('shuttle_id', 'Shuttle', { lo: 1, required: true })
    .integer('driver_id', 'Driver', { lo: 1, required: true }).date('service_date', 'Date', { required: true })
    .time('start_time', 'Start time', { required: true }).time('end_time', 'End time', { required: true });
  if (!v.errors.start_time && !v.errors.end_time && v.has('start_time') && v.has('end_time') && form.end_time.slice(0, 5) <= form.start_time.slice(0, 5)) {
    v.fail('end_time', 'End time must be after the start time.');
  }
  v.check();
  const route = routeById(form.route_id), shuttle = db.shuttles.find(s => s.id === +form.shuttle_id), driver = db.drivers.find(d => d.id === +form.driver_id);
  if (!route) throw new ValidationError('Route not found.', { fields: { route_id: 'Choose an existing route.' } });
  if (!shuttle) throw new ValidationError('Shuttle not found.', { fields: { shuttle_id: 'Choose an existing shuttle.' } });
  if (!driver) throw new ValidationError('Driver not found.', { fields: { driver_id: 'Choose an existing driver.' } });
  if (!shuttle.in_service) throw new ValidationError('This shuttle is out of service.', { fields: { shuttle_id: 'Shuttle is out of service.' } });
  if (!driver.is_active) throw new ValidationError('This driver is inactive.', { fields: { driver_id: 'Driver is inactive.' } });
  const data = { route_id: route.id, shuttle_id: shuttle.id, driver_id: driver.id, service_date: form.service_date,
                 start_time: form.start_time.slice(0, 5), end_time: form.end_time.slice(0, 5) };
  const c = assignmentsOn(data.service_date).find(a => (a.shuttle_id === shuttle.id || a.driver_id === driver.id)
    && toMinutes(a.start_time) < toMinutes(data.end_time) && toMinutes(data.start_time) < toMinutes(a.end_time));
  if (c) {
    const who = c.shuttle_id === shuttle.id ? `Shuttle ${shuttle.vehicle_no}` : `Driver ${driver.full_name}`;
    throw new ConflictError(`${who} is already assigned to Route ${c.route_code} from ${c.start_time} to ${c.end_time}.`);
  }
  const a = { id: nextId('assignments'), ...data, created_by: admin ? admin.id : null };
  db.assignments.push(a); save();
  log(admin, 'CREATE', 'ASSIGNMENT', a.id, data);
  return a;
}

export function deleteAssignment(id, admin) {
  if (!db.assignments.some(a => a.id === +id)) throw new NotFoundError('Assignment');
  db.assignments = db.assignments.filter(a => a.id !== +id); save();
  log(admin, 'DELETE', 'ASSIGNMENT', +id);
}

// ------------------------------------------------------------------ admin: alerts (UC-13)
function expiryFrom(v, form) {
  const raw = (form.expires_at || '').trim();
  if (!raw) return null;
  const e = parseLocalDatetime(raw);
  if (!e) { v.fail('expires_at', 'Expiry time is not a valid date and time.'); return null; }
  if (e <= now()) v.fail('expires_at', 'Expiry time must be in the future.');
  return e.toISOString();
}

export function reportDelay(form, admin) {
  const v = new Validator(form).integer('route_id', 'Route', { lo: 1, required: true }).integer('delay_minutes', 'Delay minutes', { lo: 1, hi: 180, required: true })
    .string('message', 'Reason', { max: 500, required: true });
  const expires = expiryFrom(v, form);
  v.check();
  const route = routeById(form.route_id);
  if (!route) throw new ValidationError('Route not found.', { fields: { route_id: 'Choose an existing route.' } });
  const existing = activeAlerts().find(a => a.route_id === route.id && a.type === 'DELAY');
  if (existing && !form.replace_existing) throw new ConflictError(`Route ${route.code} already has an active delay. Update it instead?`, { details: { existing_alert_id: existing.id } });
  if (existing) return updateAlert(existing.id, form, admin);
  const alert = postAlert(route.id, 'DELAY', form.message.trim(), admin, { delay: +form.delay_minutes, expires: expires || defaultExpiry() });
  log(admin, 'CREATE', 'ALERT', alert.id, { type: 'DELAY', route: route.code, minutes: alert.delay_minutes });
  return alert;
}

export function announce(form, admin) {
  const v = new Validator(form).string('message', 'Message', { max: 500, required: true }).integer('route_id', 'Route', { lo: 1 });
  const expires = expiryFrom(v, form);
  v.check();
  const alert = postAlert(form.route_id ? +form.route_id : null, 'INFO', form.message.trim(), admin, { expires: expires || defaultExpiry() });
  log(admin, 'CREATE', 'ALERT', alert.id, { type: 'INFO' });
  return alert;
}

export function updateAlert(id, form, admin) {
  const alert = db.alerts.find(a => a.id === +id);
  if (!alert) throw new NotFoundError('Alert');
  if (!isActiveAlert(alert)) throw new ConflictError('Only active alerts can be edited.');
  const data = { message: form.message || alert.message, delay_minutes: form.delay_minutes || alert.delay_minutes, expires_at: form.expires_at };
  const v = new Validator(data).string('message', 'Message', { max: 500, required: true });
  if (alert.type === 'DELAY') v.integer('delay_minutes', 'Delay minutes', { lo: 1, hi: 180, required: true });
  const expires = expiryFrom(v, data);
  v.check();
  alert.message = String(data.message).trim();
  alert.delay_minutes = alert.type === 'DELAY' ? +data.delay_minutes : null;
  alert.expires_at = expires || alert.expires_at;
  save();
  log(admin, 'UPDATE', 'ALERT', alert.id, { delay_minutes: alert.delay_minutes });
  return alert;
}

export function endAlert(id, admin) {
  const alert = db.alerts.find(a => a.id === +id);
  if (!alert) throw new NotFoundError('Alert');
  if (alert.type === 'DISRUPTION') throw new ConflictError('Re-enable the route to end a disruption alert.');
  alert.ended_at = now().toISOString(); save();
  log(admin, 'END', 'ALERT', alert.id);
}

// ------------------------------------------------------------------ admin: statistics (UC-15)
export function statisticsPeriod(period = '7d', start = null, end = null) {
  const t = today().date;
  let first, last, label;
  if (period === 'custom') {
    const v = new Validator({ start, end }).date('start', 'Start date', { required: true }).date('end', 'End date', { required: true });
    if (v.ok && end < start) v.fail('end', 'End date must not be before the start date.');
    v.check();
    [first, last, label] = [start, end, `${fmtDate(start)} – ${fmtDate(end)}`];
  } else {
    const days = period === '30d' ? 30 : 7;
    [first, last, label] = [addDays(t, -(days - 1)), t, `Last ${days} days`];
  }
  return { key: ['30d', 'custom'].includes(period) ? period : '7d', label, start: first, end: last,
           from: campusToInstant(first, 0).getTime(), to: campusToInstant(addDays(last, 1), 0).getTime() };
}

export function statistics(period = '7d', start = null, end = null) {
  const p = statisticsPeriod(period, start, end);
  const inP = db.usage.filter(e => { const x = Date.parse(e.created_at); return x >= p.from && x < p.to; });
  const views = new Map(), dests = new Map();
  for (const e of inP) {
    if (e.event_type === 'ROUTE_VIEW' && e.route_id && routeById(e.route_id)) views.set(e.route_id, (views.get(e.route_id) || 0) + 1);
    if (e.event_type === 'ROUTE_SEARCH' && e.destination_label) dests.set(e.destination_label, (dests.get(e.destination_label) || 0) + 1);
  }
  const top_routes = [...views].map(([id, n]) => { const r = routeById(id); return { code: r.code, name: r.name, views: n }; })
    .sort((a, b) => b.views - a.views || byText(a.code, b.code)).slice(0, 5);
  const top_destinations = [...dests].map(([destination, searches]) => ({ destination, searches }))
    .sort((a, b) => b.searches - a.searches || byText(a.destination, b.destination)).slice(0, 5);
  const since = Date.now() - 15 * 60000;
  return {
    period: p, has_data: inP.length > 0, message: inP.length ? null : 'No usage data for the selected period.',
    top_routes, top_destinations, searches: inP.filter(e => e.event_type === 'ROUTE_SEARCH').length,
    registered_students: db.users.filter(u => u.role === 'STUDENT' && u.is_active).length,
    active_users: new Set(db.usage.filter(e => e.user_id && Date.parse(e.created_at) >= since).map(e => e.user_id)).size,
  };
}

export function statisticsCsv(s) {
  const q = v => { const t = String(v); return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
  const rows = [['Metric', 'Value'], ['Period', s.period.label], ['Route Finder searches', s.searches], ['Registered students', s.registered_students],
    ['Active users (last 15 min)', s.active_users], [], ['Rank', 'Route', 'Views'],
    ...s.top_routes.map((r, i) => [i + 1, `${r.code} – ${r.name}`, r.views]), [], ['Rank', 'Destination', 'Searches'],
    ...s.top_destinations.map((d, i) => [i + 1, d.destination, d.searches])];
  return rows.map(r => r.map(q).join(',')).join('\r\n') + '\r\n';
}
