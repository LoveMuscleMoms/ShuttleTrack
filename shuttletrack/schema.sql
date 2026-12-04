-- ShuttleTrack – Campus Shuttle Management System
-- Database schema, Release 1.0 (SDD §7.2). SQLite 3 dialect.
-- Conventions: dates 'YYYY-MM-DD', times of day 'HH:MM' (campus local time),
-- instants 'YYYY-MM-DDTHH:MM:SSZ' (UTC). Created by: python -m shuttletrack.seed

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS usage_event;
DROP TABLE IF EXISTS service_alert;
DROP TABLE IF EXISTS assignment;
DROP TABLE IF EXISTS driver;
DROP TABLE IF EXISTS shuttle;
DROP TABLE IF EXISTS trip;
DROP TABLE IF EXISTS schedule;
DROP TABLE IF EXISTS route_stop;
DROP TABLE IF EXISTS route;
DROP TABLE IF EXISTS stop_landmark;
DROP TABLE IF EXISTS stop;
DROP TABLE IF EXISTS app_user;

-- ---------------------------------------------------------------- users
CREATE TABLE app_user (
  user_id          INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name        VARCHAR(100) NOT NULL,
  email            VARCHAR(254) NOT NULL COLLATE NOCASE UNIQUE,
  password_hash    VARCHAR(255) NOT NULL,                     -- scrypt$… (NFR-SE-2)
  role             VARCHAR(10)  NOT NULL DEFAULT 'STUDENT' CHECK (role IN ('STUDENT', 'ADMIN')),
  is_active        BOOLEAN      NOT NULL DEFAULT 1,
  failed_attempts  SMALLINT     NOT NULL DEFAULT 0 CHECK (failed_attempts >= 0),
  locked_until     CHAR(20),
  last_login       CHAR(20),
  created_at       CHAR(20)     NOT NULL
);

-- ---------------------------------------------------------------- stops
CREATE TABLE stop (
  stop_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  name         VARCHAR(80)  NOT NULL COLLATE NOCASE UNIQUE,
  description  VARCHAR(255),
  latitude     DECIMAL(9,6) CHECK (latitude BETWEEN -90 AND 90),
  longitude    DECIMAL(9,6) CHECK (longitude BETWEEN -180 AND 180)
);

-- Landmark tags (e.g. "Walmart") that map a destination to a stop (FR-5.1).
CREATE TABLE stop_landmark (
  stop_id  INTEGER     NOT NULL REFERENCES stop(stop_id) ON DELETE CASCADE,
  label    VARCHAR(40) NOT NULL COLLATE NOCASE,
  PRIMARY KEY (stop_id, label)
);
CREATE INDEX ix_landmark_label ON stop_landmark (label);

-- ---------------------------------------------------------------- routes
CREATE TABLE route (
  route_id             INTEGER PRIMARY KEY AUTOINCREMENT,
  code                 VARCHAR(10)  NOT NULL COLLATE NOCASE UNIQUE,
  name                 VARCHAR(80)  NOT NULL,
  color                CHAR(7)      NOT NULL DEFAULT '#1D4ED8',
  description          VARCHAR(255),
  is_loop              BOOLEAN      NOT NULL DEFAULT 0,
  status               VARCHAR(10)  NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'DISABLED')),
  disabled_reason      VARCHAR(255),
  expected_restore_at  CHAR(20),
  CHECK (status = 'ACTIVE' OR disabled_reason IS NOT NULL)          -- BR-7
);

-- Ordered stops of a route. minutes_from_prev is the ride time from the
-- previous stop; for sequence_no 1 it is 0, or on a loop route the minutes
-- from the last stop back to the first.
CREATE TABLE route_stop (
  route_id           INTEGER  NOT NULL REFERENCES route(route_id) ON DELETE CASCADE,
  stop_id            INTEGER  NOT NULL REFERENCES stop(stop_id)  ON DELETE RESTRICT,   -- BR-9
  sequence_no        SMALLINT NOT NULL CHECK (sequence_no >= 1),
  minutes_from_prev  SMALLINT NOT NULL CHECK (minutes_from_prev BETWEEN 0 AND 120),
  PRIMARY KEY (route_id, stop_id),
  UNIQUE (route_id, sequence_no)
);
CREATE INDEX ix_route_stop_stop ON route_stop (stop_id);

-- ---------------------------------------------------------------- schedules
CREATE TABLE schedule (
  schedule_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id              INTEGER     NOT NULL REFERENCES route(route_id) ON DELETE CASCADE,
  days_of_week          VARCHAR(13) NOT NULL,                 -- e.g. '1,2,3,4,5' (0 = Sunday)
  effective_from        DATE        NOT NULL,
  effective_to          DATE        NOT NULL,
  status                VARCHAR(10) NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'PUBLISHED', 'ARCHIVED')),
  replaces_schedule_id  INTEGER     REFERENCES schedule(schedule_id) ON DELETE SET NULL,   -- FR-8.5
  created_by            INTEGER     REFERENCES app_user(user_id) ON DELETE SET NULL,
  created_at            CHAR(20)    NOT NULL,
  published_at          CHAR(20),
  CHECK (effective_to >= effective_from)
);
CREATE INDEX ix_schedule_route_status ON schedule (route_id, status);

CREATE TABLE trip (
  trip_id         INTEGER PRIMARY KEY AUTOINCREMENT,
  schedule_id     INTEGER NOT NULL REFERENCES schedule(schedule_id) ON DELETE CASCADE,
  departure_time  CHAR(5) NOT NULL,                           -- 'HH:MM' campus time
  UNIQUE (schedule_id, departure_time)
);

-- ---------------------------------------------------------------- fleet
CREATE TABLE shuttle (
  shuttle_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  vehicle_no  VARCHAR(20) NOT NULL COLLATE NOCASE UNIQUE,
  capacity    SMALLINT    NOT NULL CHECK (capacity BETWEEN 1 AND 100),
  in_service  BOOLEAN     NOT NULL DEFAULT 1
);

CREATE TABLE driver (
  driver_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  full_name  VARCHAR(100) NOT NULL,
  phone      VARCHAR(20)  NOT NULL,                           -- admin-only (NFR-SE-6)
  is_active  BOOLEAN      NOT NULL DEFAULT 1
);

CREATE TABLE assignment (
  assignment_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id       INTEGER NOT NULL REFERENCES route(route_id)     ON DELETE CASCADE,
  shuttle_id     INTEGER NOT NULL REFERENCES shuttle(shuttle_id) ON DELETE RESTRICT,
  driver_id      INTEGER NOT NULL REFERENCES driver(driver_id)   ON DELETE RESTRICT,
  service_date   DATE    NOT NULL,
  start_time     CHAR(5) NOT NULL,
  end_time       CHAR(5) NOT NULL,
  created_by     INTEGER REFERENCES app_user(user_id) ON DELETE SET NULL,
  CHECK (end_time > start_time)
);
CREATE INDEX ix_assignment_date ON assignment (service_date);

-- ---------------------------------------------------------------- alerts
CREATE TABLE service_alert (
  alert_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  route_id       INTEGER      REFERENCES route(route_id) ON DELETE CASCADE,   -- NULL = general
  type           VARCHAR(10)  NOT NULL CHECK (type IN ('DELAY', 'DISRUPTION', 'INFO')),
  delay_minutes  SMALLINT     CHECK (delay_minutes BETWEEN 1 AND 180),
  message        VARCHAR(500) NOT NULL,
  starts_at      CHAR(20)     NOT NULL,
  expires_at     CHAR(20),                                    -- NULL = until ended
  ended_at       CHAR(20),
  created_by     INTEGER      REFERENCES app_user(user_id) ON DELETE SET NULL,
  CHECK (type <> 'DELAY' OR (delay_minutes IS NOT NULL AND route_id IS NOT NULL))
);
CREATE INDEX ix_alert_open ON service_alert (ended_at, expires_at);

-- ---------------------------------------------------------------- usage & audit
CREATE TABLE usage_event (
  event_id           INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id            INTEGER     REFERENCES app_user(user_id) ON DELETE SET NULL,
  event_type         VARCHAR(20) NOT NULL CHECK (event_type IN ('LOGIN', 'ROUTE_LIST_VIEW', 'ROUTE_VIEW', 'SCHEDULE_VIEW', 'ROUTE_SEARCH')),
  route_id           INTEGER     REFERENCES route(route_id) ON DELETE SET NULL,
  origin_stop_id     INTEGER     REFERENCES stop(stop_id) ON DELETE SET NULL,
  destination_label  VARCHAR(80),
  path_found         BOOLEAN,
  created_at         CHAR(20)    NOT NULL
);
CREATE INDEX ix_usage_type_time ON usage_event (event_type, created_at);
CREATE INDEX ix_usage_user_time ON usage_event (user_id, created_at);

CREATE TABLE audit_log (
  audit_id     INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id      INTEGER     REFERENCES app_user(user_id) ON DELETE SET NULL,
  action       VARCHAR(20) NOT NULL,           -- CREATE, UPDATE, DELETE, DISABLE, ENABLE, PUBLISH, END
  entity_type  VARCHAR(20) NOT NULL,
  entity_id    INTEGER,
  details      TEXT,                           -- JSON
  created_at   CHAR(20)    NOT NULL
);
CREATE INDEX ix_audit_time ON audit_log (created_at);
