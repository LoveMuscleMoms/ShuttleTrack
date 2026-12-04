"""RouteFinder – the self-contained Route Finder module (SRS §6.4, Appendix B.2).

It knows nothing about HTTP or the database. Callers pass plain route
descriptions and receive an itinerary skeleton of legs and transfers:

    finder = RouteFinder(transfer_penalty=5).build(routes)
    plan = finder.find_path(origin_stop_id, [destination_stop_ids])

where each route is a dict:
    {"id", "code", "name", "color", "is_loop",
     "stops": [{"stop_id", "stop_name", "minutes_from_prev"}, ...]}
"""
from dataclasses import dataclass, field
from typing import List, Optional

from .dijkstra import shortest_path
from .graph import EdgeKind, Graph

SOURCE = ("SOURCE",)
TARGET = ("TARGET",)


@dataclass
class Leg:
    route_id: int
    route_code: str
    route_name: str
    color: str
    from_stop_id: int
    from_stop_name: str
    to_stop_id: Optional[int] = None
    to_stop_name: Optional[str] = None
    ride_minutes: int = 0
    stop_ids: List[int] = field(default_factory=list)


@dataclass
class Plan:
    cost: int
    transfers: int
    legs: List[Leg]


class RouteFinder:
    def __init__(self, transfer_penalty=5):
        self.transfer_penalty = transfer_penalty
        self.graph = None
        self.routes = {}
        self.stop_names = {}
        self.stop_routes = {}        # stop_id -> set(route_id)

    def build(self, routes):
        """Builds the (stop, route) graph from the eligible routes (FR-5.4)."""
        g = Graph()
        self.routes = {r["id"]: r for r in routes}
        self.stop_routes = {}
        for route in routes:
            stops = route["stops"]
            if len(stops) < 2:
                continue
            rid = route["id"]
            for s in stops:
                self.stop_names[s["stop_id"]] = s["stop_name"]
                g.add_node((s["stop_id"], rid))
                self.stop_routes.setdefault(s["stop_id"], set()).add(rid)
            # Ride edges between consecutive stops, weighted by travel minutes.
            for a, b in zip(stops, stops[1:]):
                g.add_edge((a["stop_id"], rid), (b["stop_id"], rid), b["minutes_from_prev"], EdgeKind.RIDE)
            # Loop routes connect the last stop back to the first.
            if route.get("is_loop") and stops[0]["minutes_from_prev"] > 0:
                g.add_edge((stops[-1]["stop_id"], rid), (stops[0]["stop_id"], rid), stops[0]["minutes_from_prev"], EdgeKind.RIDE)
        # Transfer edges between every pair of routes sharing a stop.
        for stop_id, route_ids in self.stop_routes.items():
            for a in route_ids:
                for b in route_ids:
                    if a != b:
                        g.add_edge((stop_id, a), (stop_id, b), self.transfer_penalty, EdgeKind.TRANSFER)
        self.graph = g
        return self

    def find_path(self, origin_stop_id, destination_stop_ids):
        """Lowest-cost plan from the origin to any destination stop, or None (FR-5.6)."""
        if self.graph is None:
            raise RuntimeError("build() must be called first")
        g = self.graph
        g.add_node(SOURCE)
        g.add_node(TARGET)
        added = []
        try:
            for rid in self.stop_routes.get(origin_stop_id, ()):
                g.add_edge(SOURCE, (origin_stop_id, rid), 0, EdgeKind.VIRTUAL)
            for dest in destination_stop_ids:
                for rid in self.stop_routes.get(dest, ()):
                    g.add_edge((dest, rid), TARGET, 0, EdgeKind.VIRTUAL)
                    added.append((dest, rid))
            result = shortest_path(g, SOURCE, TARGET)
            return self._to_plan(result) if result else None
        finally:
            # Remove the virtual nodes again so the base graph can be reused.
            g.adjacency.pop(SOURCE, None)
            g.adjacency.pop(TARGET, None)
            for node in added:
                g.adjacency[node] = [e for e in g.adjacency[node] if e.to != TARGET]

    def _to_plan(self, result):
        """Groups consecutive nodes on the same route into legs (SRS B.2)."""
        legs, leg = [], None
        for i, edge in enumerate(result.edges):
            if edge.kind != EdgeKind.RIDE:
                leg = None
                continue
            (from_stop, rid), (to_stop, _) = result.nodes[i], result.nodes[i + 1]
            if leg is None:
                r = self.routes[rid]
                leg = Leg(rid, r["code"], r["name"], r.get("color", "#1D4ED8"), from_stop, self.stop_names[from_stop],
                          stop_ids=[from_stop])
                legs.append(leg)
            leg.to_stop_id, leg.to_stop_name = to_stop, self.stop_names[to_stop]
            leg.stop_ids.append(to_stop)
            leg.ride_minutes += edge.weight
        return Plan(result.cost, result.transfers, legs)
