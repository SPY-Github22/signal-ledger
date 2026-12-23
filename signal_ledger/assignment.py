"""One-to-one attribution with maximum cardinality and minimum total delay."""

from dataclasses import dataclass
from heapq import heappop, heappush


@dataclass
class Edge:
    to: int
    reverse: int
    remaining: int
    cost: int


def attribute(options: list[list[tuple[str, int]]]) -> dict[int, str]:
    alerts = sorted({alert for row in options for alert, _ in row})
    if not alerts:
        return {}

    source = 0
    alert_start = len(options) + 1
    sink = alert_start + len(alerts)
    graph: list[list[Edge]] = [[] for _ in range(sink + 1)]
    alert_nodes = {alert: alert_start + index for index, alert in enumerate(alerts)}

    def connect(a: int, b: int, cost: int) -> Edge:
        forward = Edge(b, len(graph[b]), 1, cost)
        graph[b].append(Edge(a, len(graph[a]), 0, -cost))
        graph[a].append(forward)
        return forward

    choices = []
    for index, row in enumerate(options, start=1):
        connect(source, index, 0)
        choices.append([(alert, connect(index, alert_nodes[alert], delay)) for alert, delay in row])
    for node in alert_nodes.values():
        connect(node, sink, 0)

    # Reduced costs keep Dijkstra valid after reverse edges open. A reverse
    # edge can reassign an alert if that makes another check match.
    potential = [0] * len(graph)
    while True:
        distance: list[int | None] = [None] * len(graph)
        parent: list[tuple[int, int] | None] = [None] * len(graph)
        distance[source] = 0
        heap = [(0, source)]
        while heap:
            time, node = heappop(heap)
            if distance[node] != time:
                continue
            for number, edge in enumerate(graph[node]):
                if not edge.remaining:
                    continue
                candidate = time + edge.cost + potential[node] - potential[edge.to]
                prior = distance[edge.to]
                if prior is None or candidate < prior:
                    distance[edge.to] = candidate
                    parent[edge.to] = (node, number)
                    heappush(heap, (candidate, edge.to))

        if distance[sink] is None:
            break
        for node, cost in enumerate(distance):
            if cost is not None:
                potential[node] += cost
        node = sink
        while node != source:
            previous = parent[node]
            assert previous is not None
            origin, number = previous
            edge = graph[origin][number]
            edge.remaining -= 1
            graph[node][edge.reverse].remaining += 1
            node = origin

    return {index: alert for index, row in enumerate(choices) for alert, edge in row if edge.remaining == 0}
