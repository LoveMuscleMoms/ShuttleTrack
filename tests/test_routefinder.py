"""Unit tests for the Route Finder module (NFR-QA-7: every branch of the module)."""
import time
import unittest

from shuttletrack.routefinder.dijkstra import shortest_path
from shuttletrack.routefinder.graph import EdgeKind, Graph
from shuttletrack.routefinder.min_heap import MinHeap
from shuttletrack.routefinder.route_finder import RouteFinder


def S(stop_id, minutes, name=None):
    return {"stop_id": stop_id, "stop_name": name or f"Stop {stop_id}", "minutes_from_prev": minutes}


# SRS Table 3 network: 1 Student Center, 2 Library, 3 Main Gate, 4 Walmart
ROUTE_A = {"id": 1, "code": "A", "name": "Campus Loop", "is_loop": False,
           "stops": [S(1, 0, "Student Center"), S(2, 4, "Library"), S(3, 4, "Main Gate")]}
ROUTE_B = {"id": 2, "code": "B", "name": "Walmart", "is_loop": False, "stops": [S(2, 0, "Library"), S(4, 27, "Walmart")]}
ROUTE_C = {"id": 3, "code": "C", "name": "Food Lion", "is_loop": False, "stops": [S(3, 0, "Main Gate"), S(4, 18, "Walmart")]}


class MinHeapTest(unittest.TestCase):
    def test_pops_in_ascending_order(self):
        h = MinHeap()
        for n in [5, 3, 8, 1, 9, 2, 7]:
            h.push(n)
        self.assertEqual(h.peek(), 1)
        self.assertEqual(len(h), 7)
        self.assertEqual([h.pop() for _ in range(7)], [1, 2, 3, 5, 7, 8, 9])
        self.assertIsNone(h.pop())
        self.assertIsNone(h.peek())


class DijkstraTest(unittest.TestCase):
    def test_negative_weights_rejected(self):
        with self.assertRaises(ValueError):
            Graph().add_edge("a", "b", -1, EdgeKind.RIDE)

    def test_known_shortest_path(self):  # TC-07-5
        g = Graph()
        g.add_edge("s", "a", 7, EdgeKind.RIDE); g.add_edge("s", "b", 2, EdgeKind.RIDE)
        g.add_edge("b", "a", 3, EdgeKind.RIDE); g.add_edge("a", "t", 1, EdgeKind.RIDE)
        g.add_edge("b", "t", 8, EdgeKind.RIDE)
        r = shortest_path(g, "s", "t")
        self.assertEqual(r.cost, 6)
        self.assertEqual(r.nodes, ["s", "b", "a", "t"])

    def test_unreachable_and_unknown(self):
        g = Graph(); g.add_node("x"); g.add_node("y")
        self.assertIsNone(shortest_path(g, "x", "y"))
        self.assertIsNone(shortest_path(g, "x", "missing"))

    def test_ties_prefer_fewer_transfers(self):  # FR-5.8
        g = Graph()
        g.add_edge("s", "p", 5, EdgeKind.TRANSFER); g.add_edge("p", "t", 5, EdgeKind.RIDE)
        g.add_edge("s", "q", 5, EdgeKind.RIDE); g.add_edge("q", "t", 5, EdgeKind.RIDE)
        r = shortest_path(g, "s", "t")
        self.assertEqual((r.cost, r.transfers, r.nodes), (10, 0, ["s", "q", "t"]))

    def test_remove_node(self):
        g = Graph(); g.add_edge("a", "b", 1, EdgeKind.RIDE); g.remove_node("b")
        self.assertEqual(g.edge_count, 0)


class RouteFinderTest(unittest.TestCase):
    def test_table3_example_a_then_c(self):  # TC-07-1
        plan = RouteFinder(5).build([ROUTE_A, ROUTE_B, ROUTE_C]).find_path(1, [4])
        self.assertEqual((plan.cost, plan.transfers), (31, 1))
        self.assertEqual([(l.route_code, l.from_stop_name, l.to_stop_name, l.ride_minutes) for l in plan.legs],
                         [("A", "Student Center", "Main Gate", 8), ("C", "Main Gate", "Walmart", 18)])

    def test_excluded_route_falls_back_to_b(self):  # TC-07-2
        plan = RouteFinder(5).build([ROUTE_A, ROUTE_B]).find_path(1, [4])
        self.assertEqual(plan.cost, 36)
        self.assertEqual([l.route_code for l in plan.legs], ["A", "B"])

    def test_no_path(self):  # TC-07-3
        self.assertIsNone(RouteFinder().build([ROUTE_A]).find_path(1, [4]))

    def test_direct_ride_and_multiple_destinations(self):
        f = RouteFinder().build([ROUTE_A, ROUTE_B, ROUTE_C])
        direct = f.find_path(1, [3])
        self.assertEqual((direct.cost, direct.transfers, len(direct.legs)), (8, 0, 1))
        multi = f.find_path(1, [4, 2])
        self.assertEqual((multi.cost, multi.legs[0].to_stop_id), (4, 2))

    def test_loop_route_wraps_to_first_stop(self):
        loop = {"id": 9, "code": "L", "name": "Loop", "is_loop": True, "stops": [S(10, 6), S(11, 5), S(12, 5)]}
        plan = RouteFinder().build([loop]).find_path(12, [10])
        self.assertEqual((plan.cost, plan.legs[0].ride_minutes), (6, 6))

    def test_repeated_searches_keep_graph_unchanged(self):
        f = RouteFinder().build([ROUTE_A, ROUTE_B, ROUTE_C])
        before = (f.graph.node_count, f.graph.edge_count)
        f.find_path(1, [4]); f.find_path(2, [3])
        self.assertEqual((f.graph.node_count, f.graph.edge_count), before)

    def test_requires_build_and_ignores_short_routes(self):
        with self.assertRaises(RuntimeError):
            RouteFinder().find_path(1, [2])
        f = RouteFinder().build([{"id": 5, "code": "X", "name": "X", "is_loop": False, "stops": [S(1, 0)]}])
        self.assertIsNone(f.find_path(1, [2]))

    def test_performance_200_stops_20_routes(self):  # TC-07-4, NFR-PE-3
        routes = []
        for r in range(20):
            seen, stops = set(), []
            for i in range(20):
                sid = (r * 9 + i * 7) % 200 + 1
                if sid not in seen:
                    seen.add(sid)
                    stops.append(S(sid, 0 if not stops else 1 + (r + i) % 9))
            routes.append({"id": r + 1, "code": f"R{r}", "name": f"R{r}", "is_loop": r % 2 == 0, "stops": stops})
        t0 = time.perf_counter()
        f = RouteFinder().build(routes)
        for i in range(1, 51):
            f.find_path(i, [201 - i])
        self.assertLess(time.perf_counter() - t0, 2.0)


if __name__ == "__main__":
    unittest.main()
