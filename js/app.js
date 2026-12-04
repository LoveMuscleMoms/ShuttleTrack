// ShuttleTrack – static single-page version. Router, layouts, log-in and student views.
// Admin views live in admin.js. All data is kept in this browser (see db.js).
import { resetDemo } from './db.js';
import * as S from './services.js';
import { WEEKDAYS, fmtDate, fmtInstant } from './time.js';
import { badge, code, esc, errorFor, field, formError, icon, invalid, logo, options, readForm } from './ui.js';
import { adminRoutes } from './admin.js';

const APP_VERSION = '1.0';
const root = document.getElementById('app');
let flashes = [];

export function flash(category, message) { flashes.push([category, message]); }
export function go(path) {
  if (location.hash === `#${path}`) render(); else location.hash = `#${path}`;
}

function renderFlashes() {
  const html = flashes.map(([c, m]) => `<div class="flash ${c}" role="${c === 'error' ? 'alert' : 'status'}">${esc(m)}</div>`).join('');
  flashes = [];
  return html;
}

// ------------------------------------------------------------------ layouts
function banner() {
  const alerts = S.activeAlerts();
  if (!alerts.length) return '';
  const a = alerts[0];
  const text = a.type === 'DISRUPTION' ? `<strong>${esc(a.message)}</strong>`
    : `<strong>${a.route_code ? `Route ${esc(a.route_code)}` : 'Notice'}${a.type === 'DELAY' ? ` delayed ~${a.delay_minutes} min` : ''}:</strong> ${esc(a.message)}`;
  return `<a class="alert-banner ${a.type === 'DISRUPTION' ? 'disruption' : ''}" href="#/alerts" role="status"><span aria-hidden="true">⚠</span><span>${text}</span>${alerts.length > 1 ? `<span class="more">+${alerts.length - 1} more</span>` : ''}</a>`;
}

const demoFooter = () => `<footer class="site">ShuttleTrack ${APP_VERSION} · Times are schedule-based estimates · <a href="#/help">Help &amp; privacy</a><br>
  Demo version: data is saved only in this browser. <button type="button" class="btn link" style="font-size:inherit;font-weight:600" data-reset>Reset demo data</button></footer>`;

function studentLayout(user, active, content) {
  const link = (key, href, label) => `<a href="${href}" class="${active === key ? 'current' : ''}">${label}</a>`;
  return `<header class="topbar">
    <a class="brand" href="#/routes">${logo()} ShuttleTrack</a>
    <nav aria-label="Main">${user ? `<span class="desktop-only">${link('routes', '#/routes', 'Routes')}${link('schedules', '#/schedules', 'Schedules')}${link('finder', '#/finder', 'Route Finder')}${link('alerts', '#/alerts', 'Alerts')}${link('help', '#/help', 'Help')}</span>
      ${user.role === 'ADMIN' ? '<a href="#/admin">Admin</a>' : ''}<button class="linklike" type="button" data-logout>Log out</button>` : '<a href="#/login">Log in</a>'}</nav>
  </header>
  ${user ? `<div id="alert-banner">${banner()}</div>` : ''}
  <main id="main" class="page">${renderFlashes()}${content}</main>
  ${user ? `<nav class="bottom-nav" aria-label="Main (mobile)">
    <a href="#/routes" class="${active === 'routes' ? 'current' : ''}">${icon('routes')}Routes</a>
    <a href="#/schedules" class="${active === 'schedules' ? 'current' : ''}">${icon('schedules')}Schedules</a>
    <a href="#/finder" class="${active === 'finder' ? 'current' : ''}">${icon('finder')}Finder</a>
    <a href="#/alerts" class="${active === 'alerts' ? 'current' : ''}">${icon('alerts')}Alerts</a></nav>` : ''}
  ${demoFooter()}`;
}

function adminLayout(user, active, content) {
  const items = [['dashboard', 'Dashboard', '#/admin'], ['routes', 'Routes', '#/admin/routes'], ['stops', 'Stops', '#/admin/stops'],
    ['schedules', 'Schedules', '#/admin/schedules'], ['fleet', 'Shuttles & Drivers', '#/admin/fleet'], ['alerts', 'Alerts / Delays', '#/admin/alerts'],
    ['statistics', 'Statistics', '#/admin/statistics'], ['audit', 'Audit log', '#/admin/audit']];
  return `<header class="topbar admin">
    <a class="brand" href="#/admin">${logo()} ShuttleTrack Admin</a>
    <nav aria-label="Account"><a href="#/routes" class="desktop-only">Student view</a><span class="user-chip">${esc(user.full_name)}</span>
      <button class="linklike" type="button" data-logout>Log out</button></nav>
  </header>
  <div class="admin-shell">
    <nav class="side-nav" aria-label="Administration">${items.map(([k, l, h]) => `<a href="${h}" class="${active === k ? 'current' : ''}">${esc(l)}</a>`).join('')}</nav>
    <main id="main" class="admin-main">${renderFlashes()}${content}${demoFooter()}</main>
  </div>`;
}

const bareLayout = content => `<main id="main" class="page narrow">${content}</main>${demoFooter()}`;

// ------------------------------------------------------------------ auth views (UC-01, UC-02)
function loginView({ state, query }) {
  const { errors = {}, message = null, values = { email: query.email || '' } } = state || {};
  return {
    title: 'Log in', layout: 'bare',
    html: `<div class="auth-hero"><span class="logo">${logo(34)}</span><h1>ShuttleTrack</h1><p class="muted">Campus shuttle routes, schedules and arrivals</p></div>
    <div class="card"><h2>Log in</h2>${renderFlashes()}${formError(message)}
      <form id="login-form" novalidate>
        ${field('email', 'University e-mail', { errors, value: values.email, type: 'email', attrs: 'autocomplete="username" required' })}
        ${field('password', 'Password', { errors, type: 'password', attrs: 'autocomplete="current-password" required' })}
        <button class="btn block" type="submit">Log in</button>
      </form>
      <p class="small muted" style="margin-top:1rem">New to ShuttleTrack? <a href="#/register">Create account</a></p>
    </div>
    <div class="card"><h2>Demo accounts</h2>
      <p class="small muted">Click one to fill in the form.</p>
      <div class="btn-row"><button type="button" class="btn secondary small" data-fill="student@uncp.edu|Shuttle2026">Student</button>
      <button type="button" class="btn secondary small" data-fill="admin@uncp.edu|Admin2026!">Administrator</button></div></div>`,
    mount(el, ctx) {
      el.querySelectorAll('[data-fill]').forEach(b => b.addEventListener('click', () => {
        const [e, p] = b.dataset.fill.split('|');
        el.querySelector('#email').value = e; el.querySelector('#password').value = p;
      }));
      el.querySelector('#login-form').addEventListener('submit', async ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        try {
          const user = await S.login(f.email.trim(), f.password);
          go(ctx.query.next || (user.role === 'ADMIN' ? '/admin' : '/routes'));
        } catch (e) { ctx.rerender({ errors: e.fields || {}, message: e.message, values: { email: f.email } }); }
      });
    },
  };
}

function registerView({ state }) {
  const { errors = {}, message = null, values = {} } = state || {};
  return {
    title: 'Create account', layout: 'bare',
    html: `<div class="auth-hero"><span class="logo">${logo(34)}</span><h1>ShuttleTrack</h1></div>
    <div class="card"><h2>Create account</h2>
      ${message ? `<div class="form-error" role="alert">${esc(message)}${(errors.email || '').startsWith('An account') ? ` <a href="#/login?email=${encodeURIComponent(values.email || '')}">Log in instead</a>` : ''}</div>` : ''}
      <form id="register-form" novalidate>
        ${field('full_name', 'Full name', { errors, value: values.full_name, attrs: 'autocomplete="name" required' })}
        ${field('email', 'University e-mail', { errors, value: values.email, type: 'email', hint: 'Use your @uncp.edu address.', attrs: 'autocomplete="email" required' })}
        ${field('password', 'Password', { errors, type: 'password', hint: 'At least 8 characters with a letter and a digit.', attrs: 'autocomplete="new-password" required' })}
        ${field('confirm_password', 'Confirm password', { errors, type: 'password', attrs: 'autocomplete="new-password" required' })}
        <button class="btn block" type="submit">Register</button>
      </form>
      <p class="small muted" style="margin-top:1rem">Already have an account? <a href="#/login">Log in</a></p>
      <p class="small muted">ShuttleTrack stores your name, university e-mail and anonymous usage counts only. <a href="#/help">Privacy notice</a></p>
    </div>`,
    mount(el, ctx) {
      el.querySelector('#register-form').addEventListener('submit', async ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        try {
          await S.register(f);
          flash('success', 'Account created. You can now log in.');
          go(`/login?email=${encodeURIComponent(f.email.trim())}`);
        } catch (e) { ctx.rerender({ errors: e.fields || {}, message: e.message, values: { full_name: f.full_name, email: f.email } }); }
      });
    },
  };
}

// ------------------------------------------------------------------ student views
function routesView({ track }) {
  const routes = S.listRoutesForStudents(track);
  return {
    title: 'Routes', active: 'routes', refresh: true,
    html: `<div class="card"><div class="card-head"><h1>Shuttle routes</h1><a class="btn secondary small" href="#/stops">Stops &amp; arrivals</a></div>
      ${!routes.length ? '<p class="empty">No shuttle routes are currently configured.</p>' : `<ul class="route-list">${routes.map(r => `
        <li><a class="route-item" href="#/route/${r.id}">${code(r.code, r.color)}
          <span class="body"><span class="title">${esc(r.name)}</span>
          <span class="sub">${r.status === 'NOT_IN_SERVICE' ? esc(r.reason) : `${esc(r.next_label)} · ${r.stop_count} stops`}</span></span>
          ${badge(r.status, r.status_label)}<span class="chev" aria-hidden="true">›</span></a></li>`).join('')}</ul>`}
    </div><p class="note">Times are estimates based on the published schedule, not live vehicle positions.</p>`,
  };
}

function routeDetailsView({ params, track }) {
  const r = S.routeDetails(params.id, track);
  return {
    title: `Route ${r.code}`, active: 'routes', refresh: true,
    html: `<p class="small"><a href="#/routes">‹ All routes</a></p>
    <div class="card">
      <div class="card-head"><div class="row">${code(r.code, r.color)}<div><h1>${esc(r.name)}</h1><div class="muted small">${esc(r.description || '')}</div></div></div>${badge(r.status, r.status_label)}</div>
      ${r.status === 'NOT_IN_SERVICE' ? `<div class="flash error" role="alert"><strong>Not in service</strong> – ${esc(r.reason)}</div>` : !r.has_service_today ? '<div class="flash info">No service today.</div>' : ''}
      ${r.alerts.filter(a => a.type === 'DELAY').map(a => `<div class="flash warning">Delayed +${a.delay_minutes} min – ${esc(a.message)}</div>`).join('')}
      <h2>Stops</h2>
      <ol class="stop-line">${r.stops.map((s, i) => `<li><a class="stop-name" href="#/stop/${s.stop_id}">${esc(s.stop_name)}</a>
        <div class="meta">${i === 0 ? 'Start' : `+${s.minutes_from_prev} min from previous · ${s.cumulative} min from start`}
        ${s.next_estimated ? ` · next ${s.next_estimated !== s.next_scheduled ? `<strong>${s.next_estimated}</strong> <s>${s.next_scheduled}</s>` : `<strong>${s.next_scheduled}</strong>`}` : ''}</div></li>`).join('')}</ol>
      ${r.is_loop ? `<p class="note">Loop route – returns to ${esc(r.stops[0].stop_name)} after ${r.loop_back_minutes} min.</p>` : ''}
      <div class="btn-row"><a class="btn secondary" href="#/schedules?route=${r.id}">View full schedule</a><a class="btn secondary" href="#/finder">Plan a trip</a></div>
    </div>`,
  };
}

function stopsView() {
  const codes = S.routeCodesByStop();
  const rows = S.allStops().filter(s => codes.has(s.id));
  return {
    title: 'Stops', active: 'routes',
    html: `<div class="card"><h1>Stops</h1><p class="muted small">Choose a stop to see the next estimated arrivals.</p>
      <ul class="route-list">${rows.map(s => `<li><a class="route-item" href="#/stop/${s.id}"><span class="body"><span class="title">${esc(s.name)}</span>
        <span class="sub">Routes ${esc(codes.get(s.id).join(', '))}${s.landmark_tags.length ? ` · ${esc(s.landmark_tags.join(', '))}` : ''}</span></span>
        <span class="chev" aria-hidden="true">›</span></a></li>`).join('')}</ul></div>`,
  };
}

function stopArrivalsView({ params }) {
  const a = S.arrivalsAtStop(params.id);
  const groups = a.routes.map(r => `<section class="arrival-group">
    <div class="row">${code(r.route.code, r.route.color, 'sm')}<strong>${esc(r.route.name)}</strong>${badge(r.status, r.label)}</div>
    ${r.arrivals.length ? `<div class="times">${r.arrivals.map(t => `<span class="time-pill ${r.status === 'DELAYED' ? 'late' : ''}">${t.estimated}<small>${t.minutes_away < 1 ? 'due' : `${t.minutes_away} min`}</small></span>`).join('')}</div>
      ${r.status === 'DELAYED' ? `<div class="note">Scheduled ${r.arrivals.map(t => t.scheduled).join(', ')}</div>` : ''}`
    : r.status === 'NOT_IN_SERVICE' ? `<p class="note">${esc(r.reason)}</p>`
    : r.status === 'NO_MORE_TODAY' ? `<p class="note">${r.next_service ? `First trip ${r.next_service.is_tomorrow ? 'tomorrow' : WEEKDAYS[r.next_service.dow]} at ${r.next_service.label}` : 'No service in the next week'}</p>` : ''}
  </section>`).join('') || '<p class="empty">No routes serve this stop.</p>';
  return {
    title: a.stop.name, active: 'routes', refresh: true,
    html: `<p class="small"><a href="#/stops">‹ All stops</a></p>
    <div class="card"><h1>${esc(a.stop.name)}</h1><p class="note">${esc(a.note)}</p>
      <div aria-live="polite">${groups}<p class="loading">Updated ${a.as_of} · refreshes every minute</p></div></div>`,
  };
}

function schedulesView({ query, user }) {
  const routes = S.allRoutes();
  const routeId = query.route ? +query.route : routes[0]?.id;
  let data = null, error = null;
  if (routeId) {
    try { data = S.timetableFor(routeId, query.day ?? null, user); } catch (e) { error = e.message; }
  }
  const t = S.today();
  const day = data ? data.day : t.dow;
  return {
    title: 'Schedules', active: 'schedules',
    html: `<div class="card"><h1>Schedules</h1>
      <form id="sched-form" class="inline-fields">
        <div class="field"><label for="route">Route</label><select id="route" name="route">${options(routes, routeId, r => r.id, r => `${r.code} – ${r.name}`)}</select></div>
        <div class="field"><label for="day">Day</label><select id="day" name="day">${WEEKDAYS.map((d, i) => `<option value="${i}" ${i === day ? 'selected' : ''}>${d}${i === t.dow ? ' (today)' : ''}</option>`).join('')}</select></div>
        <div class="field" style="align-self:end"><button class="btn" type="submit">Show timetable</button></div>
      </form>${formError(error)}</div>
    ${data ? `<div class="card">
      <div class="card-head"><div class="row">${code(data.route.code, data.route.color)}<h2>${esc(data.route.name)} · ${data.day_name} ${fmtDate(data.date)}</h2></div></div>
      ${data.warning ? `<div class="flash error" role="alert">${esc(data.warning)}</div>` : ''}
      ${data.message ? `<p class="empty">${esc(data.message)}</p>` : timetable(data.grid, true)}
    </div>` : routes.length ? '' : '<div class="card"><p class="empty">No shuttle routes are currently configured.</p></div>'}`,
    mount(el) {
      el.querySelector('#sched-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        go(`/schedules?route=${f.route}&day=${f.day}`);
      });
    },
  };
}

export function timetable(grid, studentHeaders = false) {
  return `<div class="table-wrap"><table class="timetable"><thead><tr><th scope="col">Stop</th>${grid.trips.map((t, i) => `<th scope="col">${studentHeaders ? `Trip ${i + 1}` : i + 1}</th>`).join('')}</tr></thead>
    <tbody>${grid.rows.map(row => `<tr><th scope="row">${esc(row.stop_name)}</th>${row.times.map(c => `<td class="${c.past ? 'past' : ''}">${c.label}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    ${studentHeaders ? '<p class="note">Past trips today are greyed out.</p>' : ''}`;
}

function finderView({ state, user }) {
  const { errors = {}, message = null, values = {}, result = null } = state || {};
  const stops = S.allStops(), marks = S.landmarks();
  let right;
  if (result && result.found) {
    right = `<div class="itinerary" aria-live="polite">
      <div class="summary"><span class="big">${result.timed ? `≈ ${result.total_minutes} min` : `${result.total_minutes} min ride`}</span>
        <span>${result.transfer_count} transfer${result.transfer_count === 1 ? '' : 's'}</span>
        ${result.timed ? `<span class="muted">Leave ${result.depart_at} · arrive ${result.arrive_at}</span>` : ''}</div>
      <ol>${result.legs.map((leg, i) => `${i > 0 ? `<li class="transfer"><span aria-hidden="true">⇄</span><span>Transfer at <strong>${esc(leg.from_stop)}</strong> to Route ${esc(leg.route_code)}${leg.transfer_wait !== null && leg.transfer_wait !== undefined ? `, wait ≈ ${leg.transfer_wait} min` : ''}</span></li>` : ''}
        <li class="leg">${code(leg.route_code, leg.color)}<div><strong>Route ${esc(leg.route_code)} – ${esc(leg.route_name)}</strong>
          <div>${esc(leg.from_stop)} → ${esc(leg.to_stop)}</div>
          <div class="small muted">${leg.departure ? `Departs ${leg.departure} · arrives ${leg.arrival} · ` : ''}${leg.ride_minutes} min, ${leg.stops} stop${leg.stops === 1 ? '' : 's'}${leg.delay ? ` · <span class="badge warn">Delayed +${leg.delay} min</span>` : ''}</div>
          ${leg.no_more_today ? '<div class="small"><strong>No more departures today.</strong></div>' : ''}</div></li>`).join('')}</ol></div>
      ${result.message ? `<div class="flash warning" style="margin-top:.75rem">${esc(result.message)}</div>` : ''}
      <p class="note" style="margin-top:.5rem">${esc(result.note)}</p>`;
  } else if (result) {
    right = `<div class="card"><h2>No route found</h2><p>${esc(result.message)}</p>
      ${result.alerts.map(a => `<div class="flash ${a.type === 'DISRUPTION' ? 'error' : 'warning'}">${esc(a.message)}</div>`).join('')}</div>`;
  } else {
    right = '<div class="card"><h2>How it works</h2><p class="muted">Choose where you are and where you want to go. ShuttleTrack finds the fastest shuttle connection right now, including any transfer between routes.</p></div>';
  }
  return {
    title: 'Route Finder', active: 'finder',
    html: `<div class="grid-2"><div class="card"><h1>Find a route</h1>${formError(message)}
      <form id="finder-form" novalidate>
        <div class="field"><label for="origin">From</label><select id="origin" name="origin" ${invalid('origin', errors)}><option value="">Choose a stop…</option>${options(stops, values.origin, s => s.id, s => s.name)}</select>${errorFor('origin', errors)}</div>
        <div class="field"><label for="destination">To</label><select id="destination" name="destination" ${invalid('destination', errors)}><option value="">Choose a destination…</option>
          <optgroup label="Places">${options(marks, values.destination, l => `landmark:${l}`, l => l)}</optgroup>
          <optgroup label="Stops">${options(stops, values.destination, s => `stop:${s.id}`, s => s.name)}</optgroup></select>${errorFor('destination', errors)}</div>
        <button class="btn block" type="submit">Find best route</button>
      </form></div><div>${right}</div></div>`,
    mount(el, ctx) {
      el.querySelector('#finder-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        try { ctx.rerender({ values: f, result: S.searchRoute(f.origin, f.destination, user) }); }
        catch (e) { ctx.rerender({ values: f, errors: e.fields || {}, message: e.message }); }
      });
    },
  };
}

function alertsView() {
  const alerts = S.activeAlerts();
  const kind = { DELAY: 'Delay', DISRUPTION: 'Not in service', INFO: 'Announcement' };
  return {
    title: 'Alerts', active: 'alerts', refresh: true,
    html: `<div class="card"><h1>Service alerts</h1>${alerts.map(a => `
      <div class="flash ${a.type === 'DISRUPTION' ? 'error' : a.type === 'DELAY' ? 'warning' : 'info'}">
        <strong>${a.route_code ? `Route ${esc(a.route_code)} – ` : ''}${kind[a.type]}${a.delay_minutes ? ` (+${a.delay_minutes} min)` : ''}</strong>
        <div>${esc(a.message)}</div><div class="small">Posted ${fmtInstant(a.starts_at)}${a.expires_at ? ` · expected to end ${fmtInstant(a.expires_at)}` : ''}</div></div>`).join('')
      || '<p class="empty">All shuttles are running as scheduled.</p>'}</div>`,
  };
}

function helpView() {
  return {
    title: 'Help', active: 'help', public: true,
    html: `<div class="card"><h1>Help &amp; FAQ</h1><dl class="faq">
      <dt>How do I read a schedule?</dt><dd>Open <em>Schedules</em>, pick a route and a day. Each column is one trip; each row shows when that trip reaches a stop. Past trips today are greyed out.</dd>
      <dt>What do the arrival times mean?</dt><dd>They are the published schedule plus any delay reported by the transportation office. ShuttleTrack does not track vehicles live, so treat times as estimates.</dd>
      <dt>What do "Delayed", "Not in service" and "No service today" mean?</dt><dd><strong>Delayed +n min</strong>: the office reported a delay; times already include it. <strong>Not in service</strong>: the route is temporarily closed – the reason is shown. <strong>No service today</strong>: the route does not run today.</dd>
      <dt>How does the Route Finder work?</dt><dd>Choose your stop and a destination (a stop or a place such as Walmart). It looks for the fastest connection on the routes running today, including a transfer if that is quicker, and shows when to leave and where to change.</dd>
      <dt>Why am I logged out?</dt><dd>For security, sessions end after 30 minutes without activity.</dd>
      <dt>Where is my data kept?</dt><dd>This is the static demo version of ShuttleTrack. Accounts, routes and changes are saved in your own browser only, so other people do not see your changes. Use <em>Reset demo data</em> at the bottom of any page to start over.</dd>
    </dl></div>
    <div class="card" id="privacy"><h2>Privacy notice</h2>
      <p>ShuttleTrack stores your name, university e-mail address and a record of which pages you use (route views, schedule views and Route Finder searches). Usage is reported to the transportation office only as totals so it can improve service. Passwords are stored only as salted hashes. Data is handled under the university's IT acceptable-use and data-privacy policies.</p></div>`,
  };
}

// ------------------------------------------------------------------ router
const ROUTES = [
  ['/login', loginView, { public: true }],
  ['/register', registerView, { public: true }],
  ['/help', helpView, { public: true }],
  ['/routes', routesView],
  ['/route/:id', routeDetailsView],
  ['/stops', stopsView],
  ['/stop/:id', stopArrivalsView],
  ['/schedules', schedulesView],
  ['/finder', finderView],
  ['/alerts', alertsView],
  ...adminRoutes.map(([p, v]) => [p, v, { admin: true }]),
].map(([pattern, view, opts = {}]) => {
  const keys = [];
  const re = new RegExp(`^${pattern.replace(/:(\w+)/g, (_, k) => { keys.push(k); return '([^/]+)'; })}$`);
  return { re, keys, view, ...opts };
});

let current = null;

function parseHash() {
  const raw = location.hash.replace(/^#/, '') || '/routes';
  const [path, qs = ''] = raw.split('?');
  return { path, query: Object.fromEntries(new URLSearchParams(qs)) };
}

export function render(state = null, { keepScroll = false, auto = false } = {}) {
  const { path, query } = parseHash();
  const match = ROUTES.map(r => ({ r, m: r.re.exec(path) })).find(x => x.m);
  if (!match) { go('/routes'); return; }
  const { r, m } = match;
  const params = Object.fromEntries(r.keys.map((k, i) => [k, decodeURIComponent(m[i + 1])]));
  let user = S.currentUser();
  if (user && user.expired) { flash('info', 'Your session expired after 30 minutes without activity. Please log in again.'); user = null; }
  if (!r.public && !user) { go(`/login?next=${encodeURIComponent(path + (Object.keys(query).length ? `?${new URLSearchParams(query)}` : ''))}`); return; }
  if (user && (path === '/login' || path === '/register')) { go(user.role === 'ADMIN' ? '/admin' : '/routes'); return; }
  if (r.admin && user.role !== 'ADMIN') { flash('error', 'Administrators only.'); go('/routes'); return; }

  const ctx = { params, query, user, track: auto ? null : user, state, rerender: s => render(s) };
  let v;
  try { v = r.view(ctx); }
  catch (e) {
    if (!(e instanceof S.AppError)) console.error(e);
    v = { title: 'Not found', html: `<div class="card"><h1>Something went wrong</h1><p>${esc(e.message)}</p><a class="btn secondary" href="#/routes">Back to routes</a></div>` };
  }
  const layout = v.layout || (r.admin ? 'admin' : 'student');
  root.innerHTML = layout === 'bare' ? bareLayout(v.html) : layout === 'admin' ? adminLayout(user, v.active, v.html) : studentLayout(user, v.active, v.html);
  document.title = `${v.title} · ShuttleTrack`;
  current = { path, refresh: !!v.refresh };
  wireCommon();
  if (v.mount) v.mount(root, ctx);
  if (!state && !keepScroll) window.scrollTo(0, 0);
}

function wireCommon() {
  root.querySelectorAll('[data-logout]').forEach(b => b.addEventListener('click', () => { S.logout(); flash('success', 'You have been logged out.'); go('/login'); }));
  root.querySelectorAll('[data-reset]').forEach(b => b.addEventListener('click', () => {
    if (!window.confirm('Reset all demo data in this browser? Accounts you registered and any changes will be lost.')) return;
    resetDemo(); S.logout(); flash('success', 'Demo data was reset.'); go('/login');
  }));
}

window.addEventListener('hashchange', () => render());
// CI-3 / FR-4.5: arrival times and the alert banner refresh every minute.
setInterval(() => {
  if (current && current.refresh && !document.hidden) render(null, { keepScroll: true, auto: true });
}, 60000);
render();
