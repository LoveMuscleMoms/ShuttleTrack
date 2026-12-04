// Administrator views (UC-09 – UC-15): dashboard, routes, stops, schedules, fleet, alerts,
// statistics and audit log.
import * as S from './services.js';
import { WEEKDAYS_SHORT, fmtDate, fmtInstant } from './time.js';
import { badge, capitalize, code, esc, errorFor, field, formError, invalid, options, readForm } from './ui.js';
import { flash, go, timetable } from './app.js';

const routeStatus = (r, delay) => r.status === 'DISABLED' ? badge('DISABLED', 'Disabled') : delay ? badge('DELAYED', `Delayed +${delay} min`) : badge('ACTIVE', 'Active');
const days = s => s.days_of_week.map(d => WEEKDAYS_SHORT[d]).join(', ');
const confirmClick = (el, sel, msg, fn) => el.querySelectorAll(sel).forEach(b => b.addEventListener('click', () => { if (window.confirm(msg(b))) fn(b); }));

/** Runs an admin action; on error re-renders the page with the message and field errors. */
function attempt(ctx, values, fn) {
  try { fn(); } catch (e) {
    if (!(e instanceof S.AppError)) { console.error(e); }
    ctx.rerender({ ...ctx.state, values, errors: e.fields || {}, message: e.message, details: e.details || {} });
  }
}

// ------------------------------------------------------------------ dashboard
function dashboard() {
  const t = S.today(), routes = S.listRoutesForAdmin(), alerts = S.activeAlerts(), stats = S.statistics('7d');
  const counts = { active: routes.filter(r => r.route.status === 'ACTIVE').length, disabled: routes.filter(r => r.route.status === 'DISABLED').length,
    delayed: routes.filter(r => r.delay).length, alerts: alerts.length, assignments: S.assignmentsOn(t.date).length, active_users: stats.active_users };
  const stat = (v, l) => `<div class="stat"><div class="value">${v}</div><div class="label">${l}</div></div>`;
  return {
    title: 'Dashboard', active: 'dashboard',
    html: `<h1>Today's service · ${fmtDate(t.date)}</h1>
    <div class="grid-stats">${stat(counts.active, 'Active routes')}${stat(counts.delayed, 'Delayed routes')}${stat(counts.disabled, 'Not in service')}
      ${stat(counts.alerts, 'Active alerts')}${stat(counts.assignments, 'Assignments today')}${stat(counts.active_users, 'Active users (15 min)')}</div>
    <div class="grid-2">
      <div class="card"><div class="card-head"><h2>Routes</h2><a class="btn small secondary" href="#/admin/routes">Manage</a></div>
        <ul class="route-list">${routes.map(({ route: r, delay, assignment: a }) => `<li class="route-item">${code(r.code, r.color, 'sm')}
          <span class="body"><span class="title">${esc(r.name)}</span><span class="sub">${a ? `${esc(a.vehicle_no)} / ${esc(a.driver_name)}` : 'No assignment today'}</span></span>
          ${routeStatus(r, delay)}</li>`).join('')}</ul></div>
      <div class="card"><div class="card-head"><h2>Active alerts</h2><a class="btn small" href="#/admin/alerts">Report delay</a></div>
        ${alerts.map(a => `<div class="flash ${a.type === 'DISRUPTION' ? 'error' : 'warning'}"><strong>${a.route_code ? `Route ${esc(a.route_code)}` : 'General'}</strong> – ${esc(a.message)}</div>`).join('')
          || '<p class="muted">No active alerts. All shuttles are running as scheduled.</p>'}
        <h2 style="margin-top:1rem">Quick links</h2>
        <div class="btn-row"><a class="btn secondary small" href="#/admin/routes/new">+ Add route</a><a class="btn secondary small" href="#/admin/schedules/new">+ New schedule</a><a class="btn secondary small" href="#/admin/fleet">+ Assignment</a></div></div>
    </div>`,
  };
}

// ------------------------------------------------------------------ routes (UC-09, UC-14)
function routesList() {
  const rows = S.listRoutesForAdmin();
  return {
    title: 'Routes', active: 'routes',
    html: `<div class="card-head"><h1>Routes</h1><a class="btn green" href="#/admin/routes/new">+ Add route</a></div>
    <div class="table-wrap"><table><thead><tr><th>Route</th><th>Stops</th><th>Shuttle / Driver (today)</th><th>Status</th><th>Actions</th></tr></thead><tbody>
    ${rows.map(({ route: r, delay, assignment: a }) => `<tr>
      <td><div class="row">${code(r.code, r.color, 'sm')}<span>${esc(r.code)} – ${esc(r.name)}</span></div></td><td>${r.stops.length}</td>
      <td>${a ? `${esc(a.vehicle_no)} / ${esc(a.driver_name)}` : '<span class="muted">—</span>'}</td>
      <td>${routeStatus(r, delay)}${r.status === 'DISABLED' ? `<div class="small muted">${esc(r.disabled_reason)}</div>` : ''}</td>
      <td class="actions"><a class="btn link" href="#/admin/routes/${r.id}/edit">Edit</a>
        ${r.status === 'ACTIVE' ? `<a class="btn link" href="#/admin/routes/${r.id}/disable">Disable</a>` : `<button class="btn link" type="button" data-enable="${r.id}" data-code="${esc(r.code)}">Re-enable</button>`}
        <a class="btn link danger" href="#/admin/routes/${r.id}/delete">Delete</a></td></tr>`).join('') || '<tr><td colspan="5" class="empty">No routes yet.</td></tr>'}
    </tbody></table></div>`,
    mount(el, ctx) {
      confirmClick(el, '[data-enable]', b => `Re-enable Route ${b.dataset.code}? Its disruption alert will end.`, b => {
        try { const r = S.enableRoute(b.dataset.enable, ctx.user); flash('success', `Route ${r.code} is back in service.`); }
        catch (e) { flash('error', e.message); }
        go('/admin/routes');
      });
    },
  };
}

function routeForm({ params, state, user }) {
  const route = params.id ? S.routeById(params.id) : null;
  if (params.id && !route) throw new S.NotFoundError('Route');
  const { errors = {}, message = null } = state || {};
  const values = state?.values || (route
    ? { code: route.code, name: route.name, color: route.color, description: route.description || '', is_loop: route.is_loop,
        loop_back_minutes: route.is_loop ? route.stops[0].minutes_from_prev : '', stops: route.stops.map(s => ({ ...s })) }
    : { color: '#1D4ED8', stops: [{ stop_id: '', minutes_from_prev: '' }, { stop_id: '', minutes_from_prev: '' }] });
  const allStops = S.allStops();
  const row = (s, i) => `<li><span class="seq">${i + 1}</span>
    <select name="stop_id" aria-label="Stop ${i + 1}"><option value="">Choose a stop…</option>${options(allStops, s.stop_id, x => x.id, x => x.name)}</select>
    <input name="minutes" type="number" min="1" max="120" inputmode="numeric" value="${i === 0 ? '' : esc(s.minutes_from_prev)}" aria-label="Minutes from previous stop" ${i === 0 ? 'readonly placeholder="start"' : 'placeholder="min"'}>
    <span class="btn-row"><button type="button" class="btn small secondary" data-up aria-label="Move up">↑</button><button type="button" class="btn small secondary" data-down aria-label="Move down">↓</button><button type="button" class="btn small secondary" data-remove aria-label="Remove stop">✕</button></span></li>`;
  return {
    title: route ? 'Edit route' : 'Add route', active: 'routes',
    html: `<p class="small"><a href="#/admin/routes">‹ Routes</a></p>
    <div class="card" style="max-width:760px"><h1>${route ? `Edit Route ${esc(route.code)}` : 'Add route'}</h1>${formError(message)}
      <form id="route-form" novalidate>
        <div class="inline-fields">
          ${field('code', 'Route code', { errors, value: values.code, hint: 'Unique, e.g. A or E', attrs: 'maxlength="10" required' })}
          ${field('name', 'Route name', { errors, value: values.name, attrs: 'maxlength="80" required' })}
          ${field('color', 'Display color', { errors, value: values.color || '#1D4ED8', type: 'color' })}
        </div>
        ${field('description', 'Description', { errors, value: values.description, attrs: 'maxlength="255"' })}
        <fieldset><legend>Ordered stops</legend>
          <p class="hint">Add at least two stops in the order the shuttle visits them, with the travel minutes from the previous stop (1–120).</p>
          ${errorFor('stops', errors)}
          <ol class="stop-editor" data-stop-editor>${values.stops.map(row).join('')}</ol>
          <button type="button" class="btn small secondary" data-add-stop>+ Add stop</button>
        </fieldset>
        <div class="field"><label class="check"><input id="is_loop" type="checkbox" name="is_loop" value="1" ${values.is_loop ? 'checked' : ''}> Loop route (returns to the first stop)</label></div>
        <div data-loop-field>${field('loop_back_minutes', 'Minutes from the last stop back to the first', { errors, value: values.loop_back_minutes, type: 'number', attrs: 'min="1" max="120"' })}</div>
        <div class="btn-row"><button class="btn green" type="submit">Save</button><a class="btn secondary" href="#/admin/routes">Cancel</a></div>
      </form></div>`,
    mount(el, ctx) {
      const editor = el.querySelector('[data-stop-editor]');
      const renumber = () => editor.querySelectorAll('li').forEach((li, i) => {
        li.querySelector('.seq').textContent = i + 1;
        const m = li.querySelector('input[name="minutes"]');
        m.readOnly = i === 0; m.placeholder = i === 0 ? 'start' : 'min';
        if (i === 0) m.value = '';
      });
      editor.addEventListener('click', e => {
        const li = e.target.closest('li'); if (!li) return;
        if (e.target.matches('[data-up]') && li.previousElementSibling) li.parentNode.insertBefore(li, li.previousElementSibling);
        if (e.target.matches('[data-down]') && li.nextElementSibling) li.parentNode.insertBefore(li.nextElementSibling, li);
        if (e.target.matches('[data-remove]') && editor.querySelectorAll('li').length > 1) li.remove();
        renumber();
      });
      el.querySelector('[data-add-stop]').addEventListener('click', () => {
        const copy = editor.querySelector('li:last-child').cloneNode(true);
        copy.querySelector('select').value = ''; copy.querySelector('input[name="minutes"]').value = '';
        editor.appendChild(copy); renumber();
      });
      const loop = el.querySelector('#is_loop'), loopField = el.querySelector('[data-loop-field]');
      const sync = () => { loopField.hidden = !loop.checked; };
      loop.addEventListener('change', sync); sync();
      el.querySelector('#route-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        const stops = [...editor.querySelectorAll('li')].map(li => ({ stop_id: li.querySelector('select').value, minutes_from_prev: li.querySelector('input').value }))
          .filter((s, i) => s.stop_id || (i > 0 && s.minutes_from_prev));
        const form = { ...f, is_loop: !!f.is_loop, stops };
        attempt(ctx, form, () => {
          const r = route ? S.updateRoute(route.id, form, user) : S.createRoute(form, user);
          flash('success', `Route ${r.code} saved.`);
          go('/admin/routes');
        });
      });
    },
  };
}

function routeDisable({ params, state, user }) {
  const route = S.routeById(params.id);
  if (!route) throw new S.NotFoundError('Route');
  const { errors = {}, message = null, values = {} } = state || {};
  return {
    title: 'Disable route', active: 'routes',
    html: `<div class="card confirm" role="alertdialog" aria-labelledby="t"><h1 id="t">Disable Route ${esc(route.code)} – ${esc(route.name)}</h1>
      <p>Students will see this route as <strong>Not in service</strong> with your reason, and the Route Finder will stop using it. A disruption alert is posted automatically.</p>
      ${message && !Object.keys(errors).length ? formError(message) : ''}
      <form id="disable-form" novalidate>
        <div class="field"><label for="reason">Reason (shown to students)</label><textarea id="reason" name="reason" maxlength="255" required ${invalid('reason', errors)}>${esc(values.reason || '')}</textarea>${errorFor('reason', errors)}</div>
        ${field('expected_restore_at', 'Expected restoration (optional)', { errors, value: values.expected_restore_at, type: 'datetime-local' })}
        <div class="btn-row"><a class="btn secondary" href="#/admin/routes">Cancel</a><button class="btn danger" type="submit">Confirm – disable route</button></div>
      </form></div>`,
    mount(el, ctx) {
      el.querySelector('#disable-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        attempt(ctx, f, () => { S.disableRoute(route.id, f, user); flash('success', `Route ${route.code} disabled and a disruption alert posted.`); go('/admin/routes'); });
      });
    },
  };
}

function routeDelete({ params, user }) {
  const p = S.deletePreview(params.id);
  return {
    title: 'Delete route', active: 'routes',
    html: `<div class="card confirm" role="alertdialog" aria-labelledby="t"><h1 id="t">Delete Route ${esc(p.route.code)} – ${esc(p.route.name)}?</h1>
      <p>This permanently deletes the route and everything that depends on it:</p>
      <ul><li>${p.schedules} schedule(s) and their trips</li><li>${p.assignments} shuttle/driver assignment(s)</li><li>${p.alerts} service alert(s)</li></ul>
      <p class="muted small">To take a route out of service temporarily, use <a href="#/admin/routes/${p.route.id}/disable">Disable</a> instead.</p>
      <div class="btn-row"><a class="btn secondary" href="#/admin/routes">Cancel</a><button class="btn danger" type="button" data-delete>Delete route</button></div></div>`,
    mount(el) {
      el.querySelector('[data-delete]').addEventListener('click', () => { S.deleteRoute(p.route.id, user); flash('success', `Route ${p.route.code} deleted.`); go('/admin/routes'); });
    },
  };
}

// ------------------------------------------------------------------ stops (UC-10)
function stopsList() {
  const rows = S.listStopsForAdmin();
  return {
    title: 'Stops', active: 'stops',
    html: `<div class="card-head"><h1>Stops</h1><a class="btn green" href="#/admin/stops/new">+ Add stop</a></div>
    <div class="table-wrap"><table><thead><tr><th>Name</th><th>Landmarks</th><th>Location</th><th>Used by routes</th><th>Actions</th></tr></thead><tbody>
    ${rows.map(({ stop: s, route_codes }) => `<tr><td><strong>${esc(s.name)}</strong><div class="small muted">${esc(s.description || '')}</div></td>
      <td>${esc(s.landmark_tags.join(', ')) || '—'}</td>
      <td class="small">${s.latitude !== null && s.latitude !== undefined ? `${s.latitude.toFixed(4)}, ${s.longitude.toFixed(4)}` : '—'}</td>
      <td>${esc(route_codes.join(', ')) || '—'}</td>
      <td class="actions"><a class="btn link" href="#/admin/stops/${s.id}/edit">Edit</a><a class="btn link danger" href="#/admin/stops/${s.id}/delete">Delete</a></td></tr>`).join('')}
    </tbody></table></div>`,
  };
}

function stopForm({ params, state, user }) {
  const stop = params.id ? S.stopById(params.id) : null;
  if (params.id && !stop) throw new S.NotFoundError('Stop');
  const { errors = {}, message = null } = state || {};
  const values = state?.values || (stop ? { ...stop, latitude: stop.latitude ?? '', longitude: stop.longitude ?? '', landmark_tags: stop.landmark_tags.join(', ') } : {});
  return {
    title: stop ? 'Edit stop' : 'Add stop', active: 'stops',
    html: `<p class="small"><a href="#/admin/stops">‹ Stops</a></p>
    <div class="card" style="max-width:640px"><h1>${stop ? 'Edit stop' : 'Add stop'}</h1>${formError(message)}
      <form id="stop-form" novalidate>
        ${field('name', 'Stop name', { errors, value: values.name, attrs: 'maxlength="80" required' })}
        ${field('description', 'Description', { errors, value: values.description, attrs: 'maxlength="255"' })}
        <div class="inline-fields">
          ${field('latitude', 'Latitude (optional)', { errors, value: values.latitude, hint: '−90 to 90', attrs: 'inputmode="decimal"' })}
          ${field('longitude', 'Longitude (optional)', { errors, value: values.longitude, hint: '−180 to 180', attrs: 'inputmode="decimal"' })}
        </div>
        ${field('landmark_tags', 'Landmark tags (optional)', { errors, value: values.landmark_tags, hint: 'Comma separated, e.g. Walmart – these become Route Finder destinations.' })}
        <div class="btn-row"><button class="btn green" type="submit">Save</button><a class="btn secondary" href="#/admin/stops">Cancel</a></div>
      </form></div>`,
    mount(el, ctx) {
      el.querySelector('#stop-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        attempt(ctx, f, () => { const s = stop ? S.updateStop(stop.id, f, user) : S.createStop(f, user); flash('success', `Stop “${s.name}” saved.`); go('/admin/stops'); });
      });
    },
  };
}

function stopDelete({ params, user }) {
  const stop = S.stopById(params.id);
  if (!stop) throw new S.NotFoundError('Stop');
  const usedBy = S.routesUsingStop(stop.id);
  return {
    title: 'Delete stop', active: 'stops',
    html: `<div class="card confirm" role="alertdialog" aria-labelledby="t"><h1 id="t">Delete stop “${esc(stop.name)}”?</h1>
      ${usedBy.length ? `<p><strong>This stop cannot be deleted</strong> because these routes use it. Remove it from them first:</p>
        <ul>${usedBy.map(r => `<li><a href="#/admin/routes/${r.id}/edit">Route ${esc(r.code)} – ${esc(r.name)}</a></li>`).join('')}</ul>
        <a class="btn secondary" href="#/admin/stops">Back to stops</a>`
      : `<p>The stop is not used by any route. This cannot be undone.</p>
        <div class="btn-row"><a class="btn secondary" href="#/admin/stops">Cancel</a><button class="btn danger" type="button" data-delete>Delete stop</button></div>`}</div>`,
    mount(el) {
      const b = el.querySelector('[data-delete]');
      if (b) b.addEventListener('click', () => {
        try { S.deleteStop(stop.id, user); flash('success', `Stop “${stop.name}” deleted.`); } catch (e) { flash('error', e.message); }
        go('/admin/stops');
      });
    },
  };
}

// ------------------------------------------------------------------ schedules (UC-11)
function schedulesList({ query }) {
  const routes = S.allRoutes(), routeId = query.route ? +query.route : null;
  const schedules = S.listSchedules(routeId);
  return {
    title: 'Schedules', active: 'schedules',
    html: `<div class="card-head"><h1>Schedules</h1><a class="btn green" href="#/admin/schedules/new${routeId ? `?route=${routeId}` : ''}">+ New schedule</a></div>
    <form id="filter" class="row" style="margin-bottom:1rem"><label for="route" class="sr-only">Filter by route</label>
      <select id="route" name="route" style="max-width:260px"><option value="">All routes</option>${options(routes, routeId, r => r.id, r => `${r.code} – ${r.name}`)}</select>
      <button class="btn secondary" type="submit">Filter</button></form>
    <div class="table-wrap"><table><thead><tr><th>#</th><th>Route</th><th>Days</th><th>Effective</th><th>Trips</th><th>Status</th><th></th></tr></thead><tbody>
    ${schedules.map(s => { const r = S.routeById(s.route_id); return `<tr><td>${s.id}</td><td><div class="row">${code(r.code, r.color, 'sm')}${esc(r.name)}</div></td>
      <td>${days(s)}</td><td class="small">${fmtDate(s.effective_from)} – ${fmtDate(s.effective_to)}</td>
      <td>${s.trips.length}${s.trips.length ? ` <span class="small muted">(${s.trips[0]}–${s.trips[s.trips.length - 1]})</span>` : ''}</td>
      <td>${badge(s.status, capitalize(s.status))}${s.replaces_schedule_id ? `<div class="small muted">replaces #${s.replaces_schedule_id}</div>` : ''}</td>
      <td class="actions"><a class="btn link" href="#/admin/schedules/${s.id}">Open</a></td></tr>`; }).join('') || '<tr><td colspan="7" class="empty">No schedules yet.</td></tr>'}
    </tbody></table></div>`,
    mount(el) {
      el.querySelector('#filter').addEventListener('submit', ev => { ev.preventDefault(); const r = readForm(ev.target).route; go(`/admin/schedules${r ? `?route=${r}` : ''}`); });
    },
  };
}

function scheduleForm({ params, query, state, user }) {
  const existing = params.id ? S.scheduleById(params.id) : null;
  const { errors = {}, message = null, preview = null } = state || {};
  const t = S.today();
  const values = state?.values || (existing
    ? { route_id: String(existing.route_id), days_of_week: existing.days_of_week.map(String), effective_from: existing.effective_from,
        effective_to: existing.effective_to, mode: 'list', trips: existing.trips.join(' ') }
    : { route_id: query.route || '', days_of_week: ['1', '2', '3', '4', '5'], effective_from: t.date, effective_to: '', mode: 'generate', first: '07:00', last: '22:00', frequency: '30' });
  const dayList = [].concat(values.days_of_week || []).map(String);
  return {
    title: existing ? 'Edit schedule' : 'New schedule', active: 'schedules',
    html: `<p class="small"><a href="#/admin/schedules">‹ Schedules</a></p>
    <div class="card" style="max-width:760px"><h1>${existing ? `Edit schedule #${existing.id}` : 'New schedule'}</h1>
      ${existing && existing.status === 'PUBLISHED' ? '<div class="flash info">This schedule is published. Your changes are saved as a new draft; students keep seeing the current version until you publish the new one.</div>' : ''}
      ${formError(message)}
      <form id="schedule-form" novalidate>
        <div class="field"><label for="route_id">Route</label><select id="route_id" name="route_id" ${existing ? 'disabled' : ''} ${invalid('route_id', errors)}>
          <option value="">Choose a route…</option>${options(S.allRoutes(), values.route_id, r => r.id, r => `${r.code} – ${r.name}`)}</select>${errorFor('route_id', errors)}</div>
        <fieldset><legend>Days of operation</legend>
          <div class="days">${[1, 2, 3, 4, 5, 6, 0].map(d => `<label><input type="checkbox" name="days_of_week" value="${d}" ${dayList.includes(String(d)) ? 'checked' : ''}><span>${WEEKDAYS_SHORT[d]}</span></label>`).join('')}</div>
          ${errorFor('days_of_week', errors)}</fieldset>
        <div class="inline-fields">${field('effective_from', 'Effective from', { errors, value: values.effective_from, type: 'date' })}${field('effective_to', 'Effective to', { errors, value: values.effective_to, type: 'date' })}</div>
        <fieldset><legend>Trips</legend>
          <div class="row" style="margin-bottom:.6rem">
            <label class="check"><input type="radio" name="mode" value="generate" ${values.mode !== 'list' ? 'checked' : ''}> Generate from frequency</label>
            <label class="check"><input type="radio" name="mode" value="list" ${values.mode === 'list' ? 'checked' : ''}> Enter departure times</label></div>
          <div data-mode="generate" class="inline-fields">
            ${field('first', 'First departure', { errors, value: values.first, type: 'time' })}${field('last', 'Last departure', { errors, value: values.last, type: 'time' })}
            ${field('frequency', 'Every (minutes)', { errors, value: values.frequency, type: 'number', hint: '5–240', attrs: 'min="5" max="240"' })}</div>
          <div data-mode="list"><div class="field"><label for="trips">Departure times from the first stop</label>
            <textarea id="trips" name="trips" ${invalid('trips', errors)} placeholder="07:00 07:30 08:00">${esc(values.trips || '')}</textarea>
            <div class="hint">24-hour HH:MM, separated by spaces or commas.</div>${errorFor('trips', errors)}</div></div>
        </fieldset>
        <div class="btn-row"><button class="btn secondary" type="submit" name="action" value="preview">Preview</button><button class="btn green" type="submit" name="action" value="save">Save draft</button></div>
      </form></div>
    ${preview ? `<div class="card"><h2>Preview · ${preview.trip_count} trips on Route ${esc(preview.route.code)}</h2>${timetable(preview.grid)}</div>` : ''}`,
    mount(el, ctx) {
      const sync = () => {
        const mode = el.querySelector('input[name="mode"]:checked').value;
        el.querySelectorAll('[data-mode]').forEach(d => { d.hidden = d.dataset.mode !== mode; });
      };
      el.querySelectorAll('input[name="mode"]').forEach(m => m.addEventListener('change', sync)); sync();
      el.querySelector('#schedule-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        f.days_of_week = [].concat(f.days_of_week || []);
        if (existing) f.route_id = String(existing.route_id);
        const action = ev.submitter?.value || 'save';
        attempt(ctx, f, () => {
          if (action === 'preview') { ctx.rerender({ values: f, preview: S.previewSchedule(f) }); return; }
          if (existing) {
            const [s, isNew] = S.updateSchedule(existing.id, f, user);
            flash('success', isNew ? `Saved as new draft #${s.id}. Publish it to replace schedule #${existing.id}.` : 'Draft saved.');
            go(`/admin/schedules/${s.id}`);
          } else {
            const s = S.createDraft(f, user);
            flash('success', `Draft schedule #${s.id} saved. Review it and publish when ready.`);
            go(`/admin/schedules/${s.id}`);
          }
        });
      });
    },
  };
}

function scheduleDetail({ params, user }) {
  const s = S.scheduleById(params.id), route = S.routeById(s.route_id);
  return {
    title: `Schedule #${s.id}`, active: 'schedules',
    html: `<p class="small"><a href="#/admin/schedules">‹ Schedules</a></p>
    <div class="card"><div class="card-head"><div class="row">${code(route.code, route.color)}<div><h1>Schedule #${s.id} · Route ${esc(route.code)}</h1>
      <div class="muted small">${days(s)} · ${fmtDate(s.effective_from)} – ${fmtDate(s.effective_to)} · ${s.trips.length} trips</div></div></div>${badge(s.status, capitalize(s.status))}</div>
      ${s.replaces_schedule_id ? `<p class="small">Replaces published schedule #${s.replaces_schedule_id} when published.</p>` : ''}
      <div class="btn-row" style="margin-bottom:1rem">
        ${s.status === 'DRAFT' ? `<button class="btn green" type="button" data-publish>Publish</button><a class="btn secondary" href="#/admin/schedules/${s.id}/edit">Edit draft</a><button class="btn secondary" type="button" data-delete>Delete draft</button>`
          : s.status === 'PUBLISHED' ? `<a class="btn secondary" href="#/admin/schedules/${s.id}/edit">Edit (creates new draft)</a>` : ''}</div>
      ${timetable(S.grid(route, s))}</div>`,
    mount(el) {
      el.querySelector('[data-publish]')?.addEventListener('click', () => {
        try {
          const [, warning] = S.publishSchedule(s.id, user);
          flash('success', `Schedule #${s.id} published.`);
          if (warning) flash('warning', warning);
        } catch (e) { flash('error', e.message); }
        go(`/admin/schedules/${s.id}`);
      });
      confirmClick(el, '[data-delete]', () => 'Delete this draft schedule?', () => {
        try { S.deleteSchedule(s.id, user); flash('success', `Draft #${s.id} deleted.`); go('/admin/schedules'); }
        catch (e) { flash('error', e.message); go(`/admin/schedules/${s.id}`); }
      });
    },
  };
}

// ------------------------------------------------------------------ fleet (UC-12)
function fleet({ query, state, user }) {
  const day = query.date || S.today().date;
  const { errors = {}, message = null, values = {}, form = null } = state || {};
  const e = k => (form === k ? errors : {});
  const v = form === 'assignment' ? values : { service_date: day };
  const routes = S.allRoutes(), shuttles = S.listShuttles(), drivers = S.listDrivers(), assignments = S.assignmentsOn(day);
  return {
    title: 'Shuttles & Drivers', active: 'fleet',
    html: `<h1>Shuttles &amp; Drivers</h1>${formError(message)}
    <div class="grid-2">
      <div class="card"><div class="card-head"><h2>Assignments · ${fmtDate(day)}</h2>
        <form id="date-form" class="row"><label for="date" class="sr-only">Date</label><input id="date" type="date" name="date" value="${esc(day)}" style="width:auto"><button class="btn small secondary" type="submit">Show</button></form></div>
        <div class="table-wrap"><table><thead><tr><th>Time</th><th>Route</th><th>Shuttle</th><th>Driver</th><th></th></tr></thead><tbody>
        ${assignments.map(a => `<tr><td>${a.start_time}–${a.end_time}</td><td>${esc(a.route_code)}</td><td>${esc(a.vehicle_no)}</td><td>${esc(a.driver_name)}</td>
          <td class="actions"><button class="btn link danger" type="button" data-remove-assignment="${a.id}">Remove</button></td></tr>`).join('') || '<tr><td colspan="5" class="empty">No assignments for this day.</td></tr>'}
        </tbody></table></div></div>
      <div class="card"><h2>New assignment</h2>
        <form id="assignment-form" novalidate><div class="inline-fields">
          <div class="field"><label for="route_id">Route</label><select id="route_id" name="route_id" ${invalid('route_id', e('assignment'))}><option value="">Choose…</option>${options(routes, v.route_id, r => r.id, r => `${r.code} – ${r.name}`)}</select>${errorFor('route_id', e('assignment'))}</div>
          ${field('service_date', 'Date', { errors: e('assignment'), value: v.service_date, type: 'date' })}
          ${field('start_time', 'Start', { errors: e('assignment'), value: v.start_time, type: 'time' })}
          ${field('end_time', 'End', { errors: e('assignment'), value: v.end_time, type: 'time' })}
          <div class="field"><label for="shuttle_id">Shuttle</label><select id="shuttle_id" name="shuttle_id" ${invalid('shuttle_id', e('assignment'))}><option value="">Choose…</option>${options(shuttles.filter(s => s.in_service), v.shuttle_id, s => s.id, s => `${s.vehicle_no} (${s.capacity} seats)`)}</select>${errorFor('shuttle_id', e('assignment'))}</div>
          <div class="field"><label for="driver_id">Driver</label><select id="driver_id" name="driver_id" ${invalid('driver_id', e('assignment'))}><option value="">Choose…</option>${options(drivers.filter(d => d.is_active), v.driver_id, d => d.id, d => d.full_name)}</select>${errorFor('driver_id', e('assignment'))}</div>
        </div><button class="btn green" type="submit">Save assignment</button></form></div>
    </div>
    <div class="grid-2">
      <div class="card"><h2>Shuttles</h2>
        <div class="table-wrap"><table><thead><tr><th>Vehicle</th><th>Seats</th><th>Status</th><th></th></tr></thead><tbody>
        ${shuttles.map(s => `<tr><td>${esc(s.vehicle_no)}</td><td>${s.capacity}</td><td>${badge(s.in_service ? 'ACTIVE' : 'DISABLED', s.in_service ? 'In service' : 'Out of service')}</td>
          <td class="actions"><button class="btn link" type="button" data-toggle-shuttle="${s.id}">${s.in_service ? 'Mark out of service' : 'Return to service'}</button></td></tr>`).join('')}
        </tbody></table></div>
        <form id="shuttle-form" class="inline-fields" style="margin-top:.75rem" novalidate>
          ${field('vehicle_no', 'Vehicle number', { errors: e('shuttle'), value: form === 'shuttle' ? values.vehicle_no : '' })}
          ${field('capacity', 'Capacity', { errors: e('shuttle'), value: form === 'shuttle' ? values.capacity : '', type: 'number', attrs: 'min="1" max="100"' })}
          <div class="field" style="align-self:end"><button class="btn secondary" type="submit">+ Add shuttle</button></div></form></div>
      <div class="card"><h2>Drivers</h2>
        <div class="table-wrap"><table><thead><tr><th>Name</th><th>Phone</th><th>Status</th><th></th></tr></thead><tbody>
        ${drivers.map(d => `<tr><td>${esc(d.full_name)}</td><td>${esc(d.phone)}</td><td>${badge(d.is_active ? 'ACTIVE' : 'DISABLED', d.is_active ? 'Active' : 'Inactive')}</td>
          <td class="actions"><button class="btn link" type="button" data-toggle-driver="${d.id}">${d.is_active ? 'Deactivate' : 'Reactivate'}</button></td></tr>`).join('')}
        </tbody></table></div>
        <form id="driver-form" class="inline-fields" style="margin-top:.75rem" novalidate>
          ${field('full_name', 'Driver name', { errors: e('driver'), value: form === 'driver' ? values.full_name : '' })}
          ${field('phone', 'Phone', { errors: e('driver'), value: form === 'driver' ? values.phone : '', type: 'tel' })}
          <div class="field" style="align-self:end"><button class="btn secondary" type="submit">+ Add driver</button></div></form></div>
    </div>`,
    mount(el, ctx) {
      const here = `/admin/fleet${query.date ? `?date=${query.date}` : ''}`;
      el.querySelector('#date-form').addEventListener('submit', ev => { ev.preventDefault(); go(`/admin/fleet?date=${readForm(ev.target).date}`); });
      const submit = (id, kind, fn, msg) => el.querySelector(id).addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        try { fn(f); flash('success', msg(f)); go(kind === 'assignment' ? `/admin/fleet?date=${f.service_date}` : here); }
        catch (err) { ctx.rerender({ form: kind, values: f, errors: err.fields || {}, message: err.message }); }
      });
      submit('#assignment-form', 'assignment', f => S.createAssignment(f, user), () => 'Assignment saved.');
      submit('#shuttle-form', 'shuttle', f => S.createShuttle(f, user), f => `Shuttle ${f.vehicle_no.trim().toUpperCase()} added.`);
      submit('#driver-form', 'driver', f => S.createDriver(f, user), f => `Driver ${f.full_name.trim()} added.`);
      confirmClick(el, '[data-remove-assignment]', () => 'Remove this assignment?', b => { S.deleteAssignment(b.dataset.removeAssignment, user); flash('success', 'Assignment removed.'); go(here); });
      el.querySelectorAll('[data-toggle-shuttle]').forEach(b => b.addEventListener('click', () => { S.toggleShuttle(b.dataset.toggleShuttle, user); go(here); }));
      el.querySelectorAll('[data-toggle-driver]').forEach(b => b.addEventListener('click', () => { S.toggleDriver(b.dataset.toggleDriver, user); go(here); }));
    },
  };
}

// ------------------------------------------------------------------ alerts (UC-13)
function alertsAdmin({ state, user }) {
  const { errors = {}, message = null, values = {}, form = null, details = {} } = state || {};
  const e = k => (form === k ? errors : {});
  const v = k => (form === k ? values : {});
  const routes = S.allRoutes(), recent = S.recentAlerts();
  return {
    title: 'Alerts / Delays', active: 'alerts',
    html: `<h1>Alerts / Delays</h1>
    ${message ? `<div class="form-error" role="alert">${esc(message)}${details.existing_alert_id ? '<div style="margin-top:.5rem"><button class="btn small" type="button" data-replace>Update the existing delay</button></div>' : ''}</div>` : ''}
    <div class="grid-2">
      <div class="card"><h2>Report delay</h2>
        <form id="delay-form" novalidate>
          <div class="field"><label for="route_id">Route</label><select id="route_id" name="route_id" ${invalid('route_id', e('delay'))}><option value="">Choose a route…</option>${options(routes, v('delay').route_id, r => r.id, r => `${r.code} – ${r.name}`)}</select>${errorFor('route_id', e('delay'))}</div>
          ${field('delay_minutes', 'Delay (minutes)', { errors: e('delay'), value: v('delay').delay_minutes, type: 'number', hint: '1–180', attrs: 'min="1" max="180"' })}
          ${field('message', 'Reason', { errors: e('delay'), value: v('delay').message, attrs: 'maxlength="500" placeholder="e.g. Traffic on Prospect Rd"' })}
          ${field('expires_at', 'Expires (optional)', { errors: e('delay'), value: v('delay').expires_at, type: 'datetime-local', hint: "Default: end of today's service (11:00 PM)." })}
          <button class="btn green" type="submit">Broadcast</button></form></div>
      <div class="card"><h2>New announcement</h2>
        <form id="announce-form" novalidate>
          <div class="field"><label for="a_route">Route (optional)</label><select id="a_route" name="route_id"><option value="">All routes / general</option>${options(routes, v('announcement').route_id, r => r.id, r => `${r.code} – ${r.name}`)}</select></div>
          <div class="field"><label for="a_message">Message</label><textarea id="a_message" name="message" maxlength="500" ${invalid('message', e('announcement'))}>${esc(v('announcement').message || '')}</textarea>${errorFor('message', e('announcement'))}</div>
          ${field('expires_at', 'Expires (optional)', { errors: e('announcement'), value: v('announcement').expires_at, type: 'datetime-local', id: 'a_expires' })}
          <button class="btn green" type="submit">Post announcement</button></form></div>
    </div>
    <div class="card"><h2>Recent alerts</h2>
      <div class="table-wrap"><table><thead><tr><th>Posted</th><th>Route</th><th>Type</th><th>Message</th><th>Ends</th><th>Status</th><th></th></tr></thead><tbody>
      ${recent.map(a => { const live = S.isActiveAlert(a); const ends = a.ended_at || a.expires_at; return `<tr>
        <td class="small">${fmtInstant(a.starts_at)}</td><td>${esc(a.route_code || 'General')}</td><td>${capitalize(a.type)}${a.delay_minutes ? ` +${a.delay_minutes}` : ''}</td><td>${esc(a.message)}</td>
        <td class="small">${ends ? fmtInstant(ends) : 'Until re-enabled'}</td><td>${badge(live ? 'ACTIVE' : 'ARCHIVED', live ? 'Active' : 'Ended')}</td>
        <td class="actions">${live && a.type !== 'DISRUPTION' ? `<a class="btn link" href="#/admin/alerts/${a.id}/edit">Edit</a><button class="btn link danger" type="button" data-end="${a.id}">End now</button>` : ''}</td></tr>`; }).join('')
        || '<tr><td colspan="7" class="empty">No alerts yet.</td></tr>'}</tbody></table></div></div>`,
    mount(el, ctx) {
      const send = (f, kind) => {
        try {
          if (kind === 'delay') { S.reportDelay(f, user); flash('success', 'Delay broadcast to students.'); }
          else { S.announce(f, user); flash('success', 'Announcement posted.'); }
          go('/admin/alerts');
        } catch (err) { ctx.rerender({ form: kind, values: f, errors: err.fields || {}, message: err.message, details: err.details || {} }); }
      };
      el.querySelector('#delay-form').addEventListener('submit', ev => { ev.preventDefault(); send(readForm(ev.target), 'delay'); });
      el.querySelector('#announce-form').addEventListener('submit', ev => { ev.preventDefault(); send(readForm(ev.target), 'announcement'); });
      el.querySelector('[data-replace]')?.addEventListener('click', () => send({ ...values, replace_existing: '1' }, 'delay'));
      confirmClick(el, '[data-end]', () => 'End this alert now?', b => {
        try { S.endAlert(b.dataset.end, user); flash('success', 'Alert ended.'); } catch (err) { flash('error', err.message); }
        go('/admin/alerts');
      });
    },
  };
}

function alertEdit({ params, state, user }) {
  const alert = S.alertById(params.id);
  if (!alert) throw new S.NotFoundError('Alert');
  const { errors = {}, message = null, values = {} } = state || {};
  return {
    title: 'Edit alert', active: 'alerts',
    html: `<p class="small"><a href="#/admin/alerts">‹ Alerts</a></p>
    <div class="card" style="max-width:560px"><h1>Edit alert${alert.route_code ? ` · Route ${esc(alert.route_code)}` : ''}</h1>${formError(message)}
      <form id="alert-form" novalidate>
        ${alert.type === 'DELAY' ? field('delay_minutes', 'Delay (minutes)', { errors, value: values.delay_minutes ?? alert.delay_minutes, type: 'number', attrs: 'min="1" max="180"' }) : ''}
        ${field('message', 'Message', { errors, value: values.message ?? alert.message, attrs: 'maxlength="500"' })}
        ${field('expires_at', 'New expiry (optional)', { errors, value: values.expires_at, type: 'datetime-local', hint: `Currently ${fmtInstant(alert.expires_at)}` })}
        <div class="btn-row"><button class="btn green" type="submit">Save</button><a class="btn secondary" href="#/admin/alerts">Cancel</a></div>
      </form></div>`,
    mount(el, ctx) {
      el.querySelector('#alert-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        attempt(ctx, f, () => { S.updateAlert(alert.id, f, user); flash('success', 'Alert updated.'); go('/admin/alerts'); });
      });
    },
  };
}

// ------------------------------------------------------------------ statistics (UC-15) and audit
function statisticsView({ query }) {
  let s, errors = {}, message = null;
  try { s = S.statistics(query.period || '7d', query.start || null, query.end || null); }
  catch (e) { errors = e.fields || {}; message = e.message; s = S.statistics('7d'); }
  const bars = (items, key, label) => {
    const top = Math.max(1, ...items.map(i => i[key]));
    return items.map(i => `<div class="bar-row"><span>${esc(label(i))}</span><span class="bar-track"><span class="bar-fill" style="display:block;width:${(100 * i[key] / top).toFixed(1)}%"></span></span><span class="n">${i[key]}</span></div>`).join('');
  };
  const period = errors && Object.keys(errors).length ? query.period : s.period.key;
  return {
    title: 'Statistics', active: 'statistics',
    html: `<div class="card-head"><h1>Usage statistics</h1><button class="btn secondary small" type="button" data-csv>Export CSV</button></div>
    <form id="period-form" class="card inline-fields">
      <div class="field"><label for="period">Period</label><select id="period" name="period">${[['7d', 'Last 7 days'], ['30d', 'Last 30 days'], ['custom', 'Custom range']].map(([k, l]) => `<option value="${k}" ${period === k ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
      <div class="field"><label for="start">From</label><input id="start" type="date" name="start" value="${esc(query.start || '')}" ${invalid('start', errors)}>${errorFor('start', errors)}</div>
      <div class="field"><label for="end">To</label><input id="end" type="date" name="end" value="${esc(query.end || '')}" ${invalid('end', errors)}>${errorFor('end', errors)}</div>
      <div class="field" style="align-self:end"><button class="btn" type="submit">Update</button></div></form>
    ${formError(message)}
    <p class="muted small">${esc(s.period.label)}</p>
    <div class="grid-stats"><div class="stat"><div class="value">${s.searches}</div><div class="label">Route Finder searches</div></div>
      <div class="stat"><div class="value">${s.registered_students}</div><div class="label">Registered students</div></div>
      <div class="stat"><div class="value">${s.active_users}</div><div class="label">Active users (last 15 min)</div></div></div>
    ${!s.has_data ? `<div class="card"><p class="empty">${esc(s.message)}</p></div>` : `<div class="grid-2">
      <div class="card"><h2>Most-viewed routes</h2><div class="bars">${bars(s.top_routes, 'views', r => `${r.code} – ${r.name}`) || '<p class="muted">No route views.</p>'}</div></div>
      <div class="card"><h2>Most-searched destinations</h2><div class="bars">${bars(s.top_destinations, 'searches', d => d.destination) || '<p class="muted">No searches.</p>'}</div></div></div>`}
    <p class="note">Statistics are aggregates only; no individual student's activity is shown.</p>`,
    mount(el) {
      el.querySelector('#period-form').addEventListener('submit', ev => {
        ev.preventDefault();
        const f = readForm(ev.target);
        go(`/admin/statistics?${new URLSearchParams(f.period === 'custom' ? f : { period: f.period })}`);
      });
      el.querySelector('[data-csv]').addEventListener('click', () => {
        const blob = new Blob([S.statisticsCsv(s)], { type: 'text/csv' });
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob); a.download = `shuttletrack-statistics-${s.period.start}-to-${s.period.end}.csv`;
        document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
      });
    },
  };
}

function audit() {
  const entries = S.auditEntries();
  return {
    title: 'Audit log', active: 'audit',
    html: `<h1>Audit log</h1><p class="muted small">Every administrator change is recorded and kept for 90 days.</p>
    <div class="table-wrap"><table><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Record</th><th>Details</th></tr></thead><tbody>
    ${entries.map(e => `<tr><td class="small">${fmtInstant(e.created_at)}</td><td>${esc(e.user_name || '—')}</td><td>${esc(e.action)}</td><td>${esc(e.entity_type)} #${e.entity_id}</td><td class="small"><code>${esc(e.details || '')}</code></td></tr>`).join('')
      || '<tr><td colspan="5" class="empty">No changes recorded yet.</td></tr>'}</tbody></table></div>`,
  };
}

export const adminRoutes = [
  ['/admin', dashboard],
  ['/admin/routes', routesList],
  ['/admin/routes/new', routeForm],
  ['/admin/routes/:id/edit', routeForm],
  ['/admin/routes/:id/disable', routeDisable],
  ['/admin/routes/:id/delete', routeDelete],
  ['/admin/stops', stopsList],
  ['/admin/stops/new', stopForm],
  ['/admin/stops/:id/edit', stopForm],
  ['/admin/stops/:id/delete', stopDelete],
  ['/admin/schedules', schedulesList],
  ['/admin/schedules/new', scheduleForm],
  ['/admin/schedules/:id', scheduleDetail],
  ['/admin/schedules/:id/edit', scheduleForm],
  ['/admin/fleet', fleet],
  ['/admin/alerts', alertsAdmin],
  ['/admin/alerts/:id/edit', alertEdit],
  ['/admin/statistics', statisticsView],
  ['/admin/audit', audit],
];
