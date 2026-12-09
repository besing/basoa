"""Recover a licensed CNIG alignment using the FFE viewer as a reference only."""

from collections import defaultdict
from heapq import heappop, heappush
from itertools import pairwise

from pyproj import Transformer
from shapely.geometry import LineString, MultiLineString, Point
from shapely.strtree import STRtree


METRES = Transformer.from_crs(4326, 3035, always_xy=True)
REFERENCE_TOLERANCE = 35
JOIN_TOLERANCE = 30


def recover_track(segments, reference, expected):
    """Trace original CNIG edges that follow the independently mapped itinerary."""
    ref_lines = [LineString([METRES.transform(*p[:2]) for p in line]) for line in reference]
    ref = MultiLineString(ref_lines)
    if abs(ref.length - expected) > max(150, expected * 0.1):
        return None
    if len(ref_lines) != 1:
        return None
    corridor = ref.buffer(100)
    graph = defaultdict(dict)
    points = {}
    endpoints = set()
    for line in segments:
        nodes = [tuple(round(x, 6) for x in point[:2]) for point in line]
        endpoints.update((nodes[0], nodes[-1]))
        for node, point in zip(nodes, line):
            points.setdefault(node, point)
        for a, b in pairwise(nodes):
            if a == b or b in graph[a]:
                continue
            edge = LineString([METRES.transform(*a), METRES.transform(*b)])
            if corridor.covers(edge):
                graph[a][b] = graph[b][a] = (edge.length, False)
    active = [node for node, edges in graph.items() if edges]
    if not active:
        return None

    # Permit small discrepancies at original section boundaries. Preserve
    # such gaps as separate output parts rather than drawing connector lines.
    node_points = [Point(METRES.transform(*node)) for node in active]
    tree = STRtree(node_points)
    boundary_indexes = [i for i, node in enumerate(active) if node in endpoints or len(graph[node]) == 1]
    for i in boundary_indexes:
        node = active[i]
        for j in tree.query(node_points[i], predicate="dwithin", distance=JOIN_TOLERANCE):
            other = active[j]
            if other != node and other not in graph[node]:
                gap = node_points[i].distance(node_points[j])
                graph[node][other] = graph[other][node] = (gap, True)

    ends = [Point(ref_lines[0].coords[i]) for i in (0, -1)]
    indexes = [tree.nearest(point) for point in ends]
    if any(point.distance(node_points[i]) > 100 for point, i in zip(ends, indexes)):
        return None
    source, target = (active[i] for i in indexes)
    if source == target:
        return None
    queue = [(0, source, None, False)]
    previous = {}
    while queue:
        cost, node, parent, gap = heappop(queue)
        if node in previous:
            continue
        previous[node] = (parent, gap)
        if node == target:
            break
        for neighbour, (distance, is_gap) in graph[node].items():
            if neighbour not in previous:
                heappush(queue, (cost + distance * (20 if is_gap else 1), neighbour, node, is_gap))
    if target not in previous:
        return None
    parts = [[points[target]]]
    total_gap = 0
    node = target
    while node != source:
        parent, is_gap = previous[node]
        if is_gap:
            total_gap += graph[node][parent][0]
            parts.append([])
        parts[-1].append(points[parent])
        node = parent
    if total_gap > max(12, expected * 0.005):
        return None
    result = [part[::-1] for part in reversed(parts) if len(part) >= 2]
    if not result:
        return None
    path = MultiLineString([[METRES.transform(*p[:2]) for p in line] for line in result])
    if abs(path.length - ref.length) > max(30, ref.length * 0.05):
        return None
    if ref.intersection(path.buffer(REFERENCE_TOLERANCE)).length < ref.length * 0.98:
        return None
    return result
