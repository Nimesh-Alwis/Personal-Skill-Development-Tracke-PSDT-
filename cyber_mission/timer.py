"""Pauseable focus timing. A checkpoint saves study time without completing tasks."""

from collections import Counter
from datetime import date, datetime, time, timezone
import os
from uuid import uuid4

from .visibility import hidden_ids, project_ids
from time import monotonic, time as wall_time


class StudyTimer:
    def __init__(self, store, clock=monotonic, wall=wall_time, *, skip_gaps=None):
        self.store = store
        self.clock = clock
        self.wall = wall
        self.skip_gaps = clock is monotonic if skip_gaps is None else skip_gaps
        self.owner = uuid4().hex
        self.project_id = None
        self.category = ""
        self.kind = "Work"
        self.ranges = {}
        self.interrupted = False
        self.state = "idle"
        self.task_id = None
        self.limit = 0
        self.elapsed = 0
        self.pending = Counter()
        self.fraction = 0.0

    def start(self, task_id=None, focus_minutes=0, *, project_id=None, category="", kind="Work"):
        if self.state != "idle":
            raise ValueError("Stop the current session first.")
        if task_id in hidden_ids(self.store):
            raise ValueError("Unmute or restore this project to track new time.")
        if task_id is not None and project_id is None:
            task = self.store.row("tasks", task_id)
            project_id = task["project_id"] or min(project_ids(self.store, task_id), default=None)
        if project_id is not None:
            project = self.store.row("projects", project_id)
            if project["is_muted"] or project["archived"]:
                raise ValueError("Unmute or restore this project to track new time.")
        if kind not in ("Work", "Break"):
            raise ValueError("Choose Work or Break.")
        with self.store.conn:
            self.store.conn.execute("BEGIN IMMEDIATE")
            row = self.store.conn.execute("SELECT state FROM timer_checkpoint WHERE id=1").fetchone()
            if row:
                raise ValueError("A timer is already active or has a saved session to recover.")
            self.store.conn.execute(
                """INSERT INTO timer_checkpoint(id,token,task_id,project_id,category,kind,
                   elapsed,state,limit_seconds,heartbeat,pid) VALUES(1,?,?,?,?,?,0,'running',?,?,?)""",
                (self.owner, task_id, project_id, category, kind, focus_minutes * 60, self.wall(), os.getpid()),
            )
        self.task_id, self.project_id, self.category, self.kind = task_id, project_id, category, kind
        self.limit = focus_minutes * 60
        self.elapsed = 0
        self.fraction = 0.0
        self.interrupted = False
        self.resume()

    def resume(self):
        if self.state == "idle" and not self.store.conn.execute(
            "SELECT 1 FROM timer_checkpoint WHERE token=?", (self.owner,)
        ).fetchone():
            raise ValueError("Start a session first.")
        self.anchor = self.clock()
        self.wall_anchor = self.wall()
        self.state = "running"
        self._persist()

    def _persist(self):
        with self.store.conn:
            self.store.conn.execute(
                "UPDATE timer_checkpoint SET state=?,elapsed=?,heartbeat=? WHERE token=?",
                (self.state, self.elapsed, self.wall(), self.owner),
            )

    def recovery(self):
        rows = self.store.rows("SELECT * FROM timer_checkpoint WHERE id=1")
        if rows and rows[0]["token"] != self.owner and not process_exists(rows[0]["pid"]):
            return rows[0]
        return None

    def recover(self, resume=False):
        with self.store.conn:
            self.store.conn.execute("BEGIN IMMEDIATE")
            row = self.recovery()
            if row is None:
                raise ValueError("No interrupted session is ready to recover.")
            if not resume:
                self.store.conn.execute("DELETE FROM timer_checkpoint WHERE id=1")
                return row["elapsed"]
            if row["task_id"] in hidden_ids(self.store):
                raise ValueError("Restore the session's project or keep the saved time and end the session.")
            self.store.conn.execute("UPDATE timer_checkpoint SET token=?,pid=? WHERE id=1", (self.owner, os.getpid()))
        self.task_id, self.project_id = row["task_id"], row["project_id"]
        self.category, self.kind, self.elapsed = row["category"], row["kind"], row["elapsed"]
        self.limit = row["limit_seconds"]
        self.state = "paused"
        self.interrupted = False
        self.resume()
        return self.elapsed

    def _add_seconds(self, day, seconds, start, end):
        if seconds:
            self.pending[day] += seconds
            current = self.ranges.get(day, (start, end))
            self.ranges[day] = min(current[0], start), max(current[1], end)
            self.elapsed += seconds

    def _record(self):
        if self.state != "running":
            return
        now = self.clock()
        wall_now = self.wall()
        gap = now - self.anchor
        if self.skip_gaps and (gap > 12 or wall_now - self.wall_anchor > gap + 12):
            self.state = "paused"
            self.interrupted = True
            return
        elapsed = gap + self.fraction
        seconds = int(elapsed)
        if self.limit:
            seconds = min(seconds, self.limit - self.elapsed)
        self.fraction = elapsed - int(elapsed)
        cursor = self.wall_anchor
        if seconds and wall_now >= self.wall_anchor:
            start_day = datetime.fromtimestamp(self.wall_anchor, self.store._zone).date()
            end_day = datetime.fromtimestamp(wall_now, self.store._zone).date()
            cursor = self.wall_anchor
            while start_day < end_day and seconds:
                next_day = date.fromordinal(start_day.toordinal() + 1)
                midnight = datetime.combine(next_day, time(), self.store._zone).timestamp()
                before_midnight = min(seconds, max(0, round(midnight - cursor)))
                self._add_seconds(start_day.isoformat(), before_midnight, cursor, cursor + before_midnight)
                seconds -= before_midnight
                start_day = next_day
                cursor = midnight
        if seconds:
            actual_end = min(wall_now, cursor + seconds) if wall_now >= cursor else wall_now
            self._add_seconds(datetime.fromtimestamp(actual_end - .001, self.store._zone).date().isoformat(),
                              seconds, actual_end - seconds, actual_end)
        self.anchor = now
        self.wall_anchor = wall_now

    def checkpoint(self):
        self._record()
        if self.pending:
            ranges = {day: tuple(datetime.fromtimestamp(point, timezone.utc).isoformat(timespec="seconds")
                                  for point in bounds) for day, bounds in self.ranges.items()}
            self.store.add_sessions(self.task_id, self.pending, project_id=self.project_id,
                                    category=self.category, kind=self.kind, ranges=ranges)
            self.pending.clear()
            self.ranges.clear()
        if self.state != "idle":
            self._persist()

    def pause(self):
        if self.state == "running":
            self.checkpoint()
            self.state = "paused"
            self._persist()

    def stop(self):
        if self.state == "idle":
            return
        self.checkpoint()
        with self.store.conn:
            self.store.conn.execute("DELETE FROM timer_checkpoint WHERE token=?", (self.owner,))
        self.state = "idle"
        self.task_id = self.project_id = None
        self.interrupted = False

    def tick(self):
        was_running = self.state == "running"
        self._record()
        if was_running and self.interrupted:
            self.checkpoint()
        if self.state == "running" and self.limit and self.elapsed >= self.limit:
            self.stop()
            return True
        return False


def process_exists(pid):
    if pid == os.getpid():
        return True
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
