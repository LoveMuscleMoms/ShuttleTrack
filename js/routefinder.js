// Route Finder – port of shuttletrack/routefinder (Graph, MinHeap, Dijkstra, RouteFinder).
// Nodes are (stop, route) pairs plus virtual SOURCE / TARGET nodes. Labels are compared as
// (cost, transfers), so among equally fast paths the one with fewer transfers wins (FR-5.8).

export const RIDE = 'RIDE', TRANSFER = 'TRANSFER', VIRTUAL = 'VIRTUAL';
const SOURCE = 'SOURCE', TARGET = 'TARGET';
const node = (stopId, routeId) => `${stopId}|${routeId}`;
const unpack = n => n.split('|').map(Number);

export class MinHeap {
  constructor() { this.a = []; }
  isEmpty() { return this.a.length === 0; }
  static less(x, y) { // tuples compared lexicographically
    for (let i = 0; i < x.length - 1; i++) if (x[i] !== y[i]) return x[i] < y[i];
    return false;
  }
  push(item) {
    const a = this.a; a.push(item);
    let i = a.length - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (!MinHeap.less(a[i], a[p])) break;
      [a[i], a[p]] = [a[p], a[i]]; i = p;
    }
  }
  pop() {
    const a = this.a, top = a[0], last = a.pop();
    if (a.length) {
      a[0] = last;
      let i = 0;
      for (;;) {
        const l = 2 * i + 1, r = l + 1;
        let m = i;
        if (l < a.length && MinHeap.less(a[l], a[m])) m = l;
        if (r < a.length && MinHeap.less(a[r], a[m])) m = r;
        if (m === i) break;
        [a[i], a[m]] = [a[m], a[i]]; i = m;
      }
    }
    return top;
  }
}

export class Graph {
  constructor() { this.adj = new Map(); }
  addNode(n) { if (!this.adj.has(n)) this.adj.set(n, []); return n; }
  hasNode(n) { return this.adj.has(n); }
  addEdge(src, dst, weight, kind) {
    if (weight < 0) throw new Error('Dijkstra requires non-negative edge weights');
    this.addNode(src); this.addNode(dst);
    this.adj.get(src).push({ to: dst, weight, kind });
  }
  neighbors(n) { return this.adj.get(n) || []; }
}

export function shortestPath(graph, source, target) {
  if (!graph.hasNode(source) || !graph.hasNode(target)) return null;
  const best = new Map([[source, [0, 0]]]);
  const prev = new Map();
  const done = new Set();
  let seq = 0;
  const heap = new MinHeap();
  heap.push([0, 0, seq++, source]);
  while (!heap.isEmpty()) {
    const [cost, transfers, , n] = heap.pop();
    if (done.has(n)) continue;
    done.add(n);
    if (n === target) break;
    for (const e of graph.neighbors(n)) {
      if (done.has(e.to)) continue;
      const label = [cost + e.weight, transfers + (e.kind === TRANSFER ? 1 : 0)];
      const cur = best.get(e.to);
      if (!cur || label[0] < cur[0] || (label[0] === cur[0] && label[1] < cur[1])) {
        best.set(e.to, label);
        prev.set(e.to, [n, e]);
        heap.push([label[0], label[1], seq++, e.to]);
      }
    }
  }
  if (!done.has(target)) return null;
  const nodes = [target], edges = [];
  let n = target;
  while (n !== source) {
    const [p, e] = prev.get(n);
    nodes.unshift(p); edges.unshift(e); n = p;
  }
  const [cost, transfers] = best.get(target);
  return { cost, transfers, nodes, edges };
}

export class RouteFinder {
  constructor(transferPenalty = 5) {
    this.transferPenalty = transferPenalty;
    this.graph = null; this.routes = new Map(); this.stopNames = new Map(); this.stopRoutes = new Map();
  }

  /** routes: [{id, code, name, color, is_loop, stops: [{stop_id, stop_name, minutes_from_prev}]}] */
  build(routes) {
    const g = new Graph();
    this.routes = new Map(routes.map(r => [r.id, r]));
    this.stopRoutes = new Map();
    for (const route of routes) {
      const stops = route.stops;
      if (stops.length < 2) continue;
      for (const s of stops) {
        this.stopNames.set(s.stop_id, s.stop_name);
        g.addNode(node(s.stop_id, route.id));
        if (!this.stopRoutes.has(s.stop_id)) this.stopRoutes.set(s.stop_id, new Set());
        this.stopRoutes.get(s.stop_id).add(route.id);
      }
      for (let i = 0; i + 1 < stops.length; i++) {
        g.addEdge(node(stops[i].stop_id, route.id), node(stops[i + 1].stop_id, route.id), stops[i + 1].minutes_from_prev, RIDE);
      }
      if (route.is_loop && stops[0].minutes_from_prev > 0) {
        g.addEdge(node(stops[stops.length - 1].stop_id, route.id), node(stops[0].stop_id, route.id), stops[0].minutes_from_prev, RIDE);
      }
    }
    for (const [stopId, ids] of this.stopRoutes) {
      for (const a of ids) for (const b of ids) if (a !== b) g.addEdge(node(stopId, a), node(stopId, b), this.transferPenalty, TRANSFER);
    }
    this.graph = g;
    return this;
  }

  findPath(originStopId, destinationStopIds) {
    const g = this.graph;
    g.addNode(SOURCE); g.addNode(TARGET);
    const added = [];
    try {
      for (const rid of this.stopRoutes.get(originStopId) || []) g.addEdge(SOURCE, node(originStopId, rid), 0, VIRTUAL);
      for (const dest of destinationStopIds) {
        for (const rid of this.stopRoutes.get(dest) || []) {
          g.addEdge(node(dest, rid), TARGET, 0, VIRTUAL);
          added.push(node(dest, rid));
        }
      }
      const result = shortestPath(g, SOURCE, TARGET);
      return result ? this.toPlan(result) : null;
    } finally {
      g.adj.delete(SOURCE); g.adj.delete(TARGET);
      for (const n of added) g.adj.set(n, g.adj.get(n).filter(e => e.to !== TARGET));
    }
  }

  toPlan(result) {
    const legs = [];
    let leg = null;
    result.edges.forEach((edge, i) => {
      if (edge.kind !== RIDE) { leg = null; return; }
      const [fromStop, rid] = unpack(result.nodes[i]);
      const [toStop] = unpack(result.nodes[i + 1]);
      if (!leg) {
        const r = this.routes.get(rid);
        leg = { route_id: rid, route_code: r.code, route_name: r.name, color: r.color || '#1D4ED8',
                from_stop_id: fromStop, from_stop_name: this.stopNames.get(fromStop), ride_minutes: 0, stop_ids: [fromStop] };
        legs.push(leg);
      }
      leg.to_stop_id = toStop; leg.to_stop_name = this.stopNames.get(toStop);
      leg.stop_ids.push(toStop);
      leg.ride_minutes += edge.weight;
    });
    return { cost: result.cost, transfers: result.transfers, legs };
  }
}
