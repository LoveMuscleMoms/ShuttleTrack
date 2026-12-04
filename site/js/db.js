// In-browser database. Replaces SQLite: every table is an array of plain objects saved in
// localStorage, so each browser keeps its own copy. seed() mirrors shuttletrack/seed.py.
import { addDays, campusDay, toHHMM, toMinutes } from './time.js';

const KEY = 'shuttletrack.db.v1';

// Demo passwords are stored as SHA-256(salt + password); Admin2026! and Shuttle2026.
const ADMIN = { full_name: 'Transportation Admin', email: 'admin@uncp.edu', salt: 'a1f9c2e7b4d8',
  hash: '16f495189cd94b50760d01cf27b88ea9cdad41cbfa9c4679c1cb75fe848c031b' };
const STUDENT = { full_name: 'Sample Student', email: 'student@uncp.edu', salt: '5e3b7a9c1d2f',
  hash: 'e8ccb39d112eeac7f780b16e881e8f48edf4adbe6599894e4d772c76462f0679' };

const STOPS = [ // name, description, latitude, longitude, landmark tags
  ['Student Center', 'Main campus hub, front entrance', 34.6889, -79.2003, []],
  ['Library', 'Mary Livermore Library', 34.6896, -79.2018, []],
  ['Main Gate', 'University entrance at Prospect Rd', 34.6862, -79.1981, []],
  ['Residence Hall Quad', 'Between the North and South halls', 34.6912, -79.1995, []],
  ['Science Building', 'Oxendine Science Building', 34.6901, -79.2031, []],
  ['Athletics Complex', 'Stadium and field house', 34.6935, -79.2042, ['Stadium']],
  ['Health Center', 'Student Health Services', 34.6879, -79.2040, []],
  ['Fine Arts Center', 'Givens Performing Arts Center', 34.6871, -79.2024, []],
  ['Downtown Pembroke', 'Main St at Union Chapel Rd', 34.6827, -79.1951, ['Downtown']],
  ['Hwy 711 Plaza', 'Shopping plaza on NC-711', 34.6763, -79.1812, []],
  ['Medical Plaza', 'Clinics on Third St', 34.6721, -79.1770, ['Pharmacy']],
  ['Walmart Supercenter', 'Walmart, front entrance', 34.6685, -79.1702, ['Walmart']],
  ['Pembroke Town Hall', 'Town Hall bus shelter', 34.6809, -79.1934, []],
  ['Food Lion', 'Food Lion grocery store', 34.6741, -79.1856, ['Food Lion', 'Groceries']],
  ['Park & Ride Lot', 'I-95 / US-74 park-and-ride', 34.6523, -79.1302, []],
  ['Regional Airport', 'Lumberton Regional Airport terminal', 34.6100, -79.0594, ['Airport']],
];

const ROUTES = [ // code, name, color, description, is_loop, [[stop, minutes_from_prev]]
  ['A', 'Campus Loop', '#1D4ED8', 'Circulates around the main campus every 30 minutes', true,
    [['Student Center', 4], ['Library', 4], ['Main Gate', 4], ['Residence Hall Quad', 5], ['Science Building', 3],
     ['Athletics Complex', 4], ['Health Center', 3], ['Fine Arts Center', 3]]],
  ['B', 'Walmart', '#B45309', 'Library to Walmart via downtown and Hwy 711', false,
    [['Library', 0], ['Downtown Pembroke', 9], ['Hwy 711 Plaza', 8], ['Medical Plaza', 4], ['Walmart Supercenter', 6]]],
  ['C', 'Food Lion', '#047857', 'Main Gate to Food Lion and Walmart', false,
    [['Main Gate', 0], ['Pembroke Town Hall', 6], ['Food Lion', 7], ['Walmart Supercenter', 5]]],
  ['D', 'Airport', '#7C3AED', 'Main Gate to the regional airport', false,
    [['Main Gate', 0], ['Park & Ride Lot', 12], ['Regional Airport', 25]]],
];

const SCHEDULES = [ // route, days (0 = Sunday), first, last, frequency
  ['A', [1, 2, 3, 4, 5], '07:00', '22:00', 30],
  ['A', [6], '10:00', '18:00', 60],
  ['B', [1, 2, 3, 4, 5, 6], '08:00', '20:00', 60],
  ['C', [1, 2, 3, 4, 5], '08:15', '20:15', 45],
  ['D', [0, 1, 2, 3, 4, 5], '06:30', '18:30', 240],
];

const SHUTTLES = [['S-01', 24], ['S-02', 24], ['S-03', 16], ['S-04', 16]];
const DRIVERS = [['J. Smith', '910-555-0101'], ['R. Lee', '910-555-0102'], ['K. Diaz', '910-555-0103'], ['M. Locklear', '910-555-0104']];
const ASSIGNMENTS = [['A', 1, 1, '07:00', '15:00'], ['B', 2, 2, '08:00', '16:00'], ['D', 4, 3, '06:30', '14:30'], ['A', 1, 4, '15:00', '23:00']];

export function generateTrips(first, last, frequency) {
  const out = [];
  for (let m = toMinutes(first); m <= toMinutes(last); m += frequency) out.push(toHHMM(m));
  return out;
}

function mulberry32(a) {
  return function () {
    a |= 0; a = (a + 0x6D2B79F5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function seed() {
  const nowDate = new Date();
  const stamp = nowDate.toISOString();
  const today = campusDay(nowDate).date;
  const db = { version: 1, seq: {}, users: [], stops: [], routes: [], schedules: [], shuttles: [], drivers: [],
               assignments: [], alerts: [], usage: [], audit: [] };
  const id = t => (db.seq[t] = (db.seq[t] || 0) + 1);
  const user = (u, role) => ({ id: id('users'), full_name: u.full_name, email: u.email, salt: u.salt, password_hash: u.hash,
    role, is_active: true, failed_attempts: 0, locked_until: null, last_login: null, created_at: stamp });
  const admin = user(ADMIN, 'ADMIN'), student = user(STUDENT, 'STUDENT');
  db.users.push(admin, student);

  const stopIds = {};
  for (const [name, description, latitude, longitude, tags] of STOPS) {
    const s = { id: id('stops'), name, description, latitude, longitude, landmark_tags: [...tags] };
    db.stops.push(s); stopIds[name] = s.id;
  }
  const routeIds = {};
  for (const [code, name, color, description, is_loop, stops] of ROUTES) {
    const r = { id: id('routes'), code, name, color, description, is_loop, status: 'ACTIVE', disabled_reason: null,
                expected_restore_at: null, stops: stops.map(([s, m]) => ({ stop_id: stopIds[s], minutes_from_prev: m })) };
    db.routes.push(r); routeIds[code] = r.id;
  }
  for (const [code, days, first, last, freq] of SCHEDULES) {
    db.schedules.push({ id: id('schedules'), route_id: routeIds[code], days_of_week: days, effective_from: addDays(today, -60),
      effective_to: addDays(today, 120), status: 'PUBLISHED', replaces_schedule_id: null, created_by: admin.id,
      created_at: stamp, published_at: stamp, trips: generateTrips(first, last, freq) });
  }
  for (const [vehicle_no, capacity] of SHUTTLES) db.shuttles.push({ id: id('shuttles'), vehicle_no, capacity, in_service: true });
  for (const [full_name, phone] of DRIVERS) db.drivers.push({ id: id('drivers'), full_name, phone, is_active: true });
  for (const [code, shuttle_id, driver_id, start_time, end_time] of ASSIGNMENTS) {
    db.assignments.push({ id: id('assignments'), route_id: routeIds[code], shuttle_id, driver_id, service_date: today,
      start_time, end_time, created_by: admin.id });
  }
  // A week of sample usage so the Statistics page has data to show.
  const rnd = mulberry32(2920);
  const ago = () => new Date(nowDate.getTime() - (30 + Math.floor(rnd() * (6 * 24 * 60 - 30))) * 60000).toISOString();
  for (const [code, n] of [['A', 50], ['B', 30], ['C', 18], ['D', 9]]) {
    for (let i = 0; i < n; i++) db.usage.push({ id: id('usage'), user_id: student.id, event_type: 'ROUTE_VIEW', route_id: routeIds[code], created_at: ago() });
  }
  for (const [label, n] of [['Walmart', 22], ['Food Lion', 12], ['Airport', 6], ['Library', 4]]) {
    for (let i = 0; i < n; i++) db.usage.push({ id: id('usage'), user_id: student.id, event_type: 'ROUTE_SEARCH',
      origin_stop_id: stopIds['Student Center'], destination_label: label, path_found: true, created_at: ago() });
  }
  return db;
}

function storage() {
  try { const s = window.localStorage; s.getItem(KEY); return s; } catch { return null; }
}

function load() {
  const s = storage();
  if (!s) return null;
  try {
    const data = JSON.parse(s.getItem(KEY));
    return data && data.version === 1 ? data : null;
  } catch { return null; }
}

export let db = load() || seed();

export function save() {
  const s = storage();
  if (!s) return;
  try { s.setItem(KEY, JSON.stringify(db)); } catch { /* storage full or blocked: keep working in memory */ }
}

export function resetDemo() {
  db = seed();
  save();
}

export function nextId(table) {
  db.seq[table] = (db.seq[table] || 0) + 1;
  return db.seq[table];
}

save();
