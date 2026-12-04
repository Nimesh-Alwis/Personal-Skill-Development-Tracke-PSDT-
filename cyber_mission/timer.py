"""Pauseable focus timing. A checkpoint saves study time without completing tasks."""

from collections import Counter
from datetime import date, datetime, time
from time import monotonic, time as wall_time


class StudyTimer:
    def __init__(self, store, clock=monotonic, wall=wall_time):
        self.store = store
        self.clock = clock
        self.wall = wall
        self.state = "idle"
        self.task_id = None
        self.limit = 0
        self.elapsed = 0
        self.pending = Counter()
        self.fraction = 0.0

    def start(self, task_id=None, focus_minutes=0):
        if self.state != "idle":
            raise ValueError("Stop the current session first.")
        self.task_id = task_id
        self.limit = focus_minutes * 60
        self.elapsed = 0
        self.fraction = 0.0
        self.resume()

    def resume(self):
        self.anchor = self.clock()
        self.wall_anchor = self.wall()
        self.state = "running"

    def _record(self):
        if self.state != "running":
            return
        now = self.clock()
        wall_now = self.wall()
        elapsed = now - self.anchor + self.fraction
        seconds = int(elapsed)
        if self.limit:
            seconds = min(seconds, self.limit - self.elapsed)
        self.fraction = elapsed - int(elapsed)
        if seconds and wall_now >= self.wall_anchor:
            start_day = date.fromtimestamp(self.wall_anchor)
            end_day = date.fromtimestamp(wall_now)
            cursor = self.wall_anchor
            while start_day < end_day and seconds:
                next_day = date.fromordinal(start_day.toordinal() + 1)
                midnight = datetime.combine(next_day, time()).timestamp()
                before_midnight = min(seconds, max(0, round(midnight - cursor)))
                self.pending[start_day.isoformat()] += before_midnight
                self.elapsed += before_midnight
                seconds -= before_midnight
                start_day = next_day
                cursor = midnight
        if seconds:
            self.pending[date.fromtimestamp(wall_now).isoformat()] += seconds
            self.elapsed += seconds
        self.anchor = now
        self.wall_anchor = wall_now

    def checkpoint(self):
        self._record()
        if self.pending:
            self.store.add_sessions(self.task_id, self.pending)
            self.pending.clear()

    def pause(self):
        if self.state == "running":
            self.checkpoint()
            self.state = "paused"

    def stop(self):
        self.checkpoint()
        self.state = "idle"
        self.task_id = None

    def tick(self):
        self._record()
        if self.state == "running" and self.limit and self.elapsed >= self.limit:
            self.stop()
            return True
        return False
