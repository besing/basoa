from collections import defaultdict

from trails.transport.grouping import distance_m


RETURN_DISTANCE_M = 500


def returns_to_trailhead(geometry):
    sections = [line.coords for line in geometry]
    start = sections[0][0]
    if len(sections) == 1:
        return distance_m(start, sections[0][-1]) < RETURN_DISTANCE_M

    # Follow the connected track from the trailhead. Shared vertices join
    # sections, including branches that meet the middle of another section.
    neighbours = defaultdict(set)
    ends = set()
    for section in sections:
        ends.update((section[0], section[-1]))
        for first, second in zip(section, section[1:]):
            if first != second:
                neighbours[first].add(second)
                neighbours[second].add(first)

    visited = {start}
    for departure in neighbours[start]:
        if departure in visited:
            return True  # Two paths out of the trailhead join to form a loop.
        pending = [departure]
        visited.add(departure)
        while pending:
            point = pending.pop()
            if point in ends and len(neighbours[point]) == 1 and distance_m(start, point) < RETURN_DISTANCE_M:
                return True
            for other in neighbours[point] - visited:
                visited.add(other)
                pending.append(other)
    return False
