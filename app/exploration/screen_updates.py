"""Assign goal-local node ids and present bounded updates to the model."""

from collections import defaultdict
from dataclasses import replace
from itertools import count

from .targets import TargetIndex

MAX_OBSERVATION_BYTES = 256 * 1024
INPUT_LIMIT = 64000
INSTRUCTION_RESERVE = 4096
# Conservative headroom for the 768 px model preview.
IMAGE_RESERVE = 2048


class ScreenUpdates:
    def __init__(self, fixed_bytes=0):
        self.fixed_bytes = fixed_bytes
        self.ids = count(1)
        self.current = None
        self.full = {}
        self.listed = {}

    def bind(self, screen):
        candidates = defaultdict(list)
        if self.current and self.current.location == screen.location:
            old = TargetIndex(self.current)
            fresh = TargetIndex(screen)
            for target in old.nodes:
                found, _ = old.match(target, fresh)
                if found is not None:
                    candidates[found.id].append(target)
        parents = {"": ""}
        nodes = []
        for item in screen.controls:
            matches = candidates[item.id]
            identifier = matches[0] if len(matches) == 1 else f"n{next(self.ids)}"
            nodes.append(replace(item, id=identifier, parent=parents[item.parent]))
            parents[item.id] = identifier
        return replace(screen, controls=tuple(nodes))

    def present(self, screen, *, pixels=False):
        overhead = self.fixed_bytes + INSTRUCTION_RESERVE + (IMAGE_RESERVE if pixels else 0)
        limit = min(MAX_OBSERVATION_BYTES, max(1024, INPUT_LIMIT - overhead))
        previous = self.current
        self.current = screen
        listing = {}
        size = 0
        for node in screen.controls:
            line = node.describe()
            size += len(line.encode("utf-8")) + 1
            if size > limit:
                break
            listing[node.id] = line
        cut = len(listing) < len(screen.controls)
        base = dict(observation_id=screen.id, package=screen.package, activity=screen.activity,
                    tree_available=screen.available, truncated=cut)
        full = dict(base, tree="full", controls=list(listing.values()))
        added = [v for k, v in listing.items() if k not in self.listed]
        changed = [v for k, v in listing.items() if k in self.listed and self.listed[k] != v]
        removed = sorted(self.listed.keys() - listing.keys())
        reset = (not previous or previous.location != screen.location or not previous.available
                 or not screen.available or cut or self.full.get("truncated")
                 or len(added) + len(changed) + len(removed) >= 60
                 or len(added) + len(changed) + len(removed) > len(listing) / 2)
        self.full, self.listed = full, listing
        if reset:
            return full
        return dict(base, tree="changes", added=added, changed=changed, removed=removed)
