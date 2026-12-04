"""Dijkstra's single-source shortest path with a binary heap.

Time O((V + E) log V), space O(V). Labels are compared as (cost, transfers),
so among equally fast paths the one with fewer transfers wins (FR-5.8).
"""
from dataclasses import dataclass
from itertools import count
from typing import List

from .graph import EdgeKind
from .min_heap import MinHeap


@dataclass
class PathResult:
    cost: int
    transfers: int
    nodes: List[object]
    edges: List[object]


def shortest_path(graph, source, target):
    if not graph.has_node(source) or not graph.has_node(target):
        return None
    best = {source: (0, 0)}          # node -> (cost, transfers)
    prev = {}                        # node -> (previous node, edge)
    done = set()
    seq = count()                    # tie-breaker so nodes are never compared
    heap = MinHeap()
    heap.push((0, 0, next(seq), source))

    while not heap.is_empty():
        cost, transfers, _, node = heap.pop()
        if node in done:
            continue                 # stale entry
        done.add(node)
        if node == target:
            break                    # target settled: optimal
        for edge in graph.neighbors(node):
            if edge.to in done:
                continue
            label = (cost + edge.weight, transfers + (1 if edge.kind == EdgeKind.TRANSFER else 0))
            if edge.to not in best or label < best[edge.to]:
                best[edge.to] = label
                prev[edge.to] = (node, edge)
                heap.push((label[0], label[1], next(seq), edge.to))

    if target not in done:
        return None
    nodes, edges = [target], []
    node = target
    while node != source:
        p, edge = prev[node]
        nodes.insert(0, p)
        edges.insert(0, edge)
        node = p
    cost, transfers = best[target]
    return PathResult(cost, transfers, nodes, edges)
