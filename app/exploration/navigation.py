"""Maintain the confirmed navigation stack for one app run."""
from dataclasses import dataclass

import cv2


@dataclass(frozen=True)
class Evidence:
    location: tuple
    titles: frozenset
    tabs: tuple
    labels: frozenset

    @classmethod
    def from_screen(cls, screen):
        nodes = {n.id: n for n in screen.controls}
        titles, tabs, labels = set(), [], set()
        for n in screen.controls:
            label = n.selector.get("description") or n.value
            if not label:
                continue
            labels.add((n.role, label))
            resource = n.selector.get("resourceId", "").rsplit("/", 1)[-1].lower()
            if "title" in resource and n.bounds[1] < screen.size[1] // 4:
                titles.add(label)
            if "已选择" in n.states:
                siblings = frozenset((s.selector.get("description") or s.value)
                                     for s in nodes.values() if s.parent == n.parent
                                     and (n.parent or (s.role == n.role and abs(s.bounds[1] - n.bounds[1]) < 8))
                                     and (s.value or s.selector.get("description")))
                if len(siblings) > 1:
                    tabs.append((siblings, label))
        return cls((screen.package, screen.activity), frozenset(titles), tuple(tabs), frozenset(labels))

    def matches(self, other):
        if self.location != other.location or self.titles != other.titles or self.tabs != other.tabs:
            return False
        if self.labels and self.labels == other.labels:
            return True
        common = self.labels & other.labels
        return bool((self.titles or self.tabs) and len(common) >= 2
                    and len(common) / len(self.labels | other.labels) >= 0.65)


@dataclass
class Page:
    name: str
    evidence: Evidence


class Navigation:
    def __init__(self):
        self.stack = []
        self.record = {}
        self.evidence = None
        self.before = []
        self.action = ""
        self.preview = None
        self.size = None
        self.same_page = False

    def observe(self, screen, action="", frame=None):
        evidence = Evidence.from_screen(screen)
        preview = cv2.resize(frame, (96, 96), interpolation=cv2.INTER_AREA) if frame is not None else None
        self.same_page = False
        if (preview is not None and self.preview is not None and screen.size == self.size
                and screen.available and self.record.get("path_status") == "confirmed"
                and evidence.matches(self.evidence)):
            changed = cv2.absdiff(preview, self.preview).max(axis=2) > 12
            self.same_page = changed.mean() < 0.01
        self.preview = preview
        self.size = screen.size
        # A fresh look can clarify the outcome of the preceding device action.
        if action or self.record.get("path_status") != "pending":
            self.action = action
            self.before = self.stack.copy()
        self.evidence = evidence
        self.record = {"page_name": "", "page_path": [p.name for p in self.before],
                       "path_status": "pending"}
        self.record["arrival_action"] = action
        self._resolve("")
        return self.record

    def name_page(self, name):
        if name:
            self._resolve(name.strip())

    def _resolve(self, name):
        pages = self.before.copy()
        self.stack = pages.copy()
        current = self.evidence
        if self.same_page:
            self._confirm(pages[:-1] + [Page(pages[-1].name, current)])
            return
        for i in reversed(range(len(pages))):
            page = pages[i]
            if not current.matches(page.evidence):
                continue
            if name and name != page.name:
                # A visually identical shell can host distinct pages. Accept aliases
                # when a known page name remains visible, or it is a read-only look.
                visible = {label for _, label in current.labels}
                if self.action not in ("", "swipe", "swipe_at") and (
                        page.name not in visible or (i == len(pages) - 1 and page.evidence != current)):
                    continue
            self._confirm(pages[:i] + [Page(page.name, current)])
            return
        if pages and self.action in ("swipe", "swipe_at", "input_text"):
            top = pages[-1]
            if current.location == top.evidence.location and current.tabs == top.evidence.tabs and (
                    current.titles and current.titles == top.evidence.titles) and (not name or top.name == name):
                self._confirm(pages[:-1] + [Page(top.name, current)])
                return
        if not name:
            return
        if pages:
            top = pages[-1]
            if top.name == name and top.evidence.location == current.location and (
                    self.action in ("", "swipe", "swipe_at", "input_text") or
                    (top.evidence.titles == current.titles and bool(top.evidence.labels & current.labels)
                     and top.evidence.tabs == current.tabs and self.action == "back")):
                self._confirm(pages[:-1] + [Page(name, current)])
                return
            if top.name == name and top.evidence.location == current.location and (
                    top.evidence.titles == current.titles and top.evidence.tabs == current.tabs):
                # An unchanged generic page name cannot establish a new child by itself.
                self.record["page_name"] = name
                return
            # Sibling tabs replace the branch starting at that tab level.
            for group, selected in current.tabs:
                for i, page in enumerate(pages):
                    if i == 0 and page.name in ("首页", "应用首页"):
                        continue
                    if page.evidence.location == current.location and any(
                            old_group == group and old_label != selected for old_group, old_label in page.evidence.tabs):
                        self._confirm(pages[:i] + [Page(name, current)])
                        return
            if self.action not in ("click", "click_at", "long_click", "open_app"):
                self.record["page_name"] = name
                return
        self._confirm(pages + [Page(name, current)])

    def _confirm(self, pages):
        self.stack = pages
        self.record.update(page_name=pages[-1].name, page_path=[p.name for p in pages], path_status="confirmed")
