"""Composition root – creates every repository, service and controller
dependency once and wires them together (constructor injection). Tests build
their own Container with a FixedClock and a temporary database."""
from .db import Database
from .repositories.alert_repository import AlertRepository
from .repositories.fleet_repository import AssignmentRepository, DriverRepository, ShuttleRepository
from .repositories.route_repository import RouteRepository
from .repositories.schedule_repository import ScheduleRepository
from .repositories.stop_repository import StopRepository
from .repositories.usage_repository import AuditLogRepository, UsageEventRepository
from .repositories.user_repository import UserRepository
from .security import PasswordHasher
from .services.alert_service import AlertService
from .services.arrival_service import ArrivalService
from .services.audit_service import AuditService
from .services.auth_service import AuthService
from .services.fleet_service import FleetService
from .services.route_service import RouteService
from .services.schedule_service import ScheduleService
from .services.statistics_service import StatisticsService
from .services.stop_service import StopService
from .services.timetable_service import TimetableService
from .services.trip_planner_service import NetworkCache, TripPlannerService
from .timeutil import SystemClock


class Container:
    def __init__(self, config, clock=None, db=None):
        self.config = config
        self.clock = clock or SystemClock()
        self.db = db or Database(config["DATABASE"])

        # Data access layer
        self.user_repo = UserRepository(self.db)
        self.stop_repo = StopRepository(self.db)
        self.route_repo = RouteRepository(self.db)
        self.schedule_repo = ScheduleRepository(self.db)
        self.shuttle_repo = ShuttleRepository(self.db)
        self.driver_repo = DriverRepository(self.db)
        self.assignment_repo = AssignmentRepository(self.db)
        self.alert_repo = AlertRepository(self.db)
        self.usage_repo = UsageEventRepository(self.db)
        self.audit_repo = AuditLogRepository(self.db)

        # Business layer
        self.network = NetworkCache()
        self.hasher = PasswordHasher()
        self.timetable = TimetableService(self.schedule_repo, self.clock)
        self.audit = AuditService(self.audit_repo, self.usage_repo, self.clock)
        self.auth = AuthService(self.user_repo, self.hasher, self.audit, self.clock, config)
        self.alerts = AlertService(self.alert_repo, self.route_repo, self.audit, self.network, self.clock)
        self.arrivals = ArrivalService(self.route_repo, self.stop_repo, self.alert_repo, self.timetable, self.clock)
        self.routes = RouteService(self.db, self.route_repo, self.stop_repo, self.assignment_repo, self.alerts,
                                   self.arrivals, self.timetable, self.audit, self.network, self.clock)
        self.stops = StopService(self.stop_repo, self.audit, self.network)
        self.schedules = ScheduleService(self.db, self.schedule_repo, self.route_repo, self.timetable, self.audit,
                                         self.network, self.clock)
        self.fleet = FleetService(self.shuttle_repo, self.driver_repo, self.assignment_repo, self.route_repo,
                                  self.timetable, self.audit)
        self.statistics = StatisticsService(self.usage_repo, self.user_repo, self.clock, config["ACTIVE_USER_WINDOW_MINUTES"])
        self.planner = TripPlannerService(self.route_repo, self.stop_repo, self.alerts, self.arrivals, self.timetable,
                                          self.audit, self.network, self.clock, config["TRANSFER_PENALTY_MINUTES"])
