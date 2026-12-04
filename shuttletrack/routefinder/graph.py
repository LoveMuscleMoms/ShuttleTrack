"""Graph – weighted directed graph stored as an adjacency list.

Nodes of the shuttle network are (stop_id, route_id) pairs – one per stop on
each route (SRS Appendix B.2) – plus the virtual SOURCE and TARGET nodes.
Memory is O(V + E).
"""
from dataclasses import dataclass
from enum import Enum


class EdgeKind(str, Enum):
    RIDE = "RIDE"
    TRANSFER = "TRANSFER"
    VIRTUAL = "VIRTUAL"


@dataclass(frozen=True)
class Edge:
    to: object
    weight: int
    kind: EdgeKind


class Graph:
    def __init__(self):
        self.adjacency = {}

    def add_node(self, node):
        self.adjacency.setdefault(node, [])
        return node

    def has_node(self, node):
        return node in self.adjacency

    def add_edge(self, src, dst, weight, kind):
        if weight < 0:
            raise ValueError("Dijkstra requires non-negative edge weights")
        self.add_node(src)
        self.add_node(dst)
        self.adjacency[src].append(Edge(dst, weight, kind))

    def remove_node(self, node):
        self.adjacency.pop(node, None)
        for src, edges in self.adjacency.items():
            self.adjacency[src] = [e for e in edges if e.to != node]

    def neighbors(self, node):
        return self.adjacency.get(node, [])

    @property
    def node_count(self):
        return len(self.adjacency)

    @property
    def edge_count(self):
        return sum(len(e) for e in self.adjacency.values())
