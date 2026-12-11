"""Collect observations across goals and resolve their routes once all entrances are known."""
from collections import defaultdict
from dataclasses import dataclass, field
from heapq import heappop, heappush


def entrance(control):
    if control is None or "可点击" not in control.states or "不可用" in control.states:
        return None
    label = (control.selector.get("description") or control.value).strip()
    resource = control.selector.get("resourceId", "")
    if not label and not resource:
        return None
    return (control.role, label, resource)


@dataclass
class View:
    location: tuple
    titles: frozenset
    selected: frozenset
    entrances: frozenset
    record: dict
    trigger: tuple | None
    name: str = ""
    node: int = -1


@dataclass
class Page:
    name: str
    sample: View
    entrances: set = field(default_factory=set)


def affinity(left, right):
    if left.location != right.location or left.selected != right.selected:
        return 0
    if left.titles and right.titles and left.titles != right.titles:
        return 0
    common = left.entrances & right.entrances
    overlap = len(common) / max(1, len(left.entrances | right.entrances))
    if (left.titles and left.titles == right.titles) or left.selected:
        return 1 + overlap
    return overlap if len(common) >= 2 and overlap >= 0.8 else 0


class Navigation:
    def __init__(self):
        self.views = []
        self.record = {}
        self.trigger = None

    def observe(self, screen, action=""):
        titles, selected, entrances = set(), set(), set()
        for control in screen.controls:
            label = control.selector.get("description") or control.value
            if label and "已选择" in control.states:
                selected.add(label)
            resource = control.selector.get("resourceId", "").rsplit("/", 1)[-1].lower()
            if label and "title" in resource and control.bounds[1] < screen.size[1] // 4:
                titles.add(label)
            if key := entrance(control):
                entrances.add(key)
        self.record = {"page_name": "", "arrival_action": action}
        view = View((screen.package, screen.activity), frozenset(titles), frozenset(selected),
                    frozenset(entrances), self.record, self.trigger)
        self.trigger = None
        self.views.append(view)
        return self.record

    def name_page(self, name):
        if self.views and name.strip():
            self.views[-1].name = name.strip()
            self.record["page_name"] = name.strip()

    def finalize(self):
        pages = []
        def assign(view, name):
            candidates = [(i, p) for i, p in enumerate(pages) if p.sample.location == view.location]
            for i, page in candidates:
                if name and page.name == name and not (
                        page.sample.selected and view.selected and page.sample.selected != view.selected):
                    return i
            scores = [(affinity(view, p.sample), i) for i, p in candidates]
            best = max(scores, default=(0, -1))
            if best[0] and sum(score == best[0] for score, _ in scores) == 1:
                return best[1]
            if not name:
                return -1
            pages.append(Page(name, view))
            return len(pages) - 1

        for view in self.views:
            if view.name:
                view.node = assign(view, view.name)
        previous = None
        edges = {}
        observed_paths = {}
        entry_labels = defaultdict(set)
        destinations = defaultdict(set)
        for view in self.views:
            if view.node < 0:
                view.node = assign(view, "")
            if view.node < 0:
                if previous and previous.location == view.location:
                    view.node = previous.node
                else:
                    label = next(iter(sorted(view.titles)), "") or (view.location[1] or "未知页面").split(".")[-1]
                    view.node = assign(view, label)
            pages[view.node].entrances.update(view.entrances)
            if previous and previous.node != view.node:
                action = view.record["arrival_action"]
                if action not in ("back", "home", "open_app"):
                    edges[(previous.node, view.node)] = 0
                    if view.trigger:
                        role, label, resource = view.trigger
                        destinations[(previous.location[0], role, label, resource)].add(view.node)
                        if len(label) >= 2:
                            destinations[(previous.location[0], role, label, "")].add(view.node)
                        entry_labels[(previous.node, view.node)].add(label or resource)
            if view.node not in observed_paths:
                prefix = observed_paths[previous.node] if previous else []
                observed_paths[view.node] = prefix + [view.node]
            previous = view

        for source, page in enumerate(pages):
            for key in page.entrances:
                role, label, resource = key
                if label in ("更多", "确定", "确认", "取消", "返回", "下一步") or not (resource or len(label) >= 2):
                    continue
                package = page.sample.location[0]
                targets = destinations.get((package, role, label, resource))
                if not targets:
                    targets = destinations.get((package, role, label, ""), set())
                if len(targets) == 1:
                    target, = targets
                    if source != target:
                        edges.setdefault((source, target), 1)
                        entry_labels[(source, target)].add(label or resource)
        routes = shortest_routes(self.views[0].node, edges) if self.views else {}
        for view in self.views:
            path = routes.get(view.node, observed_paths[view.node])
            view.record.update(node_id=view.node, page_name=pages[view.node].name,
                               page_path=[pages[i].name for j, i in enumerate(path)
                                          if j == 0 or pages[i].name != pages[path[j-1]].name])
        return {"nodes": [{"id": i, "name": p.name, "activity": p.sample.location[1]} for i, p in enumerate(pages)],
                "edges": [{"from": a, "to": b, "inferred": bool(cost), "controls": sorted(entry_labels[(a, b)])}
                          for (a, b), cost in edges.items()]}


def shortest_routes(root, edges):
    adjacent = defaultdict(list)
    for (source, target), inferred in edges.items():
        adjacent[source].append((target, inferred))
    queue = [(0, 0, root)]
    costs = {root: (0, 0)}
    routes = {root: [root]}
    while queue:
        length, guesses, source = heappop(queue)
        if costs[source] != (length, guesses):
            continue
        for target, inferred in adjacent[source]:
            cost = (length + 1, guesses + inferred)
            if target not in costs or cost < costs[target]:
                costs[target] = cost
                routes[target] = routes[source] + [target]
                heappush(queue, (*cost, target))
    return routes
