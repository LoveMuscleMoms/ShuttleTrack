// Small HTML helpers shared by the views (ports of templates/macros.html).

export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

export const logo = (size = 26) => `<svg width="${size}" height="${size}" viewBox="0 0 32 32" aria-hidden="true"><rect x="7" y="7" width="18" height="14" rx="3" fill="#fff"/><rect x="9" y="9.5" width="14" height="5" rx="1" fill="currentColor" opacity=".35"/><circle cx="11" cy="23.5" r="2" fill="#fff"/><circle cx="21" cy="23.5" r="2" fill="#fff"/></svg>`;

const BADGE = { ACTIVE: 'ok', ON_SCHEDULE: 'ok', PUBLISHED: 'ok', DELAYED: 'warn', DRAFT: 'neutral', ARCHIVED: 'neutral',
  NOT_IN_SERVICE: 'off', DISABLED: 'off', NO_SERVICE_TODAY: 'neutral', NO_MORE_TODAY: 'neutral' };

/** Status shown with colour AND a text label, never colour alone (UI-5). */
export const badge = (status, label) => `<span class="badge ${BADGE[status] || 'neutral'}">${esc(label)}</span>`;

export const code = (c, color, size = '') => `<span class="route-code ${size}" style="background:${esc(color)}" aria-hidden="true">${esc(c)}</span>`;

export const capitalize = s => s.charAt(0).toUpperCase() + s.slice(1).toLowerCase();

export function errorFor(name, errors = {}) {
  return errors[name] ? `<div class="field-error" id="${name}-error">${esc(errors[name])}</div>` : '';
}

export function invalid(name, errors = {}) {
  return errors[name] ? `aria-invalid="true" aria-describedby="${name}-error"` : '';
}

/** Form field with label, hint and inline error (UI-6). */
export function field(name, label, { errors = {}, value = '', type = 'text', hint = null, attrs = '', id = name } = {}) {
  const described = errors[name] ? `aria-invalid="true" aria-describedby="${name}-error"` : hint ? `aria-describedby="${id}-hint"` : '';
  return `<div class="field"><label for="${id}">${esc(label)}</label>
    <input id="${id}" name="${name}" type="${type}" value="${esc(value)}" ${described} ${attrs}>
    ${hint ? `<div class="hint" id="${id}-hint">${esc(hint)}</div>` : ''}${errorFor(name, errors)}</div>`;
}

export const options = (items, selected, valueOf, labelOf) =>
  items.map(i => `<option value="${esc(valueOf(i))}" ${String(valueOf(i)) === String(selected ?? '') ? 'selected' : ''}>${esc(labelOf(i))}</option>`).join('');

export function formError(message) { return message ? `<div class="form-error" role="alert">${esc(message)}</div>` : ''; }

/** FormData → plain object; repeated names (checkboxes) become arrays. */
export function readForm(form) {
  const out = {};
  for (const [k, v] of new FormData(form)) {
    if (k in out) out[k] = [].concat(out[k], v);
    else out[k] = v;
  }
  return out;
}

export function icon(name) {
  const paths = {
    routes: '<path d="M4 6h10a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h12"/><circle cx="4" cy="6" r="1.5"/><circle cx="20" cy="18" r="1.5"/>',
    schedules: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    finder: '<circle cx="11" cy="11" r="6"/><path d="m20 20-4.5-4.5"/>',
    alerts: '<path d="M12 4 3 20h18L12 4z"/><path d="M12 10v4M12 17v.01"/>',
  };
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]}</svg>`;
}
