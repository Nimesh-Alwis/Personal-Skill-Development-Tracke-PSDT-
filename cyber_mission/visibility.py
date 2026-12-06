"""One visibility rule for the active workspace and its reminder queue."""
def hidden_ids(store):
    return {row["task_id"] for row in store.rows(
        "SELECT task_id FROM hidden_tasks WHERE muted OR project_archived"
    )}


def hidden_phase_ids(store):
    return {row["id"] for row in store.rows("""
        SELECT DISTINCT f.id FROM phases f LEFT JOIN roadmaps r ON r.id=f.roadmap_id
        JOIN projects p ON p.id=f.project_id OR p.id=r.project_id
        WHERE p.is_muted OR p.archived
    """)}


def project_ids(store, task_id):
    return {row["project_id"] for row in store.rows(
        "SELECT project_id FROM effective_projects WHERE task_id=?", (task_id,)
    )}


def active_projects(store):
    return store.rows("SELECT * FROM projects WHERE is_muted=0 AND archived=0 ORDER BY position,id")


def set_muted(store, identifier, muted, reason=None):
    now = store.now().replace(tzinfo=None).isoformat(timespec="seconds")
    with store.conn:
        store.conn.execute("BEGIN IMMEDIATE")
        before = store.row("projects", identifier)
        if bool(before["is_muted"]) == bool(muted):
            return before
        record = dict(is_muted=int(muted), muted_at=now if muted else "",
                      reminders_since=now, updated_at=store.stamp())
        if reason is not None:
            record["mute_reason"] = reason.strip()
        store._update("projects", identifier, record)
        if muted:
            store.conn.execute(
                """UPDATE notifications SET state='Dismissed',snoozed_until=''
                   WHERE reminder_id IN (SELECT r.id FROM reminders r JOIN effective_projects e
                       ON e.task_id=r.task_id WHERE e.project_id=?) AND state<>'Dismissed'""",
                (identifier,),
            )
    return before


def planned_blocks(store, first, last):
    return store.rows("""
        SELECT s.* FROM planned_study s LEFT JOIN hidden_tasks h ON h.task_id=s.task_id
        LEFT JOIN tasks t ON t.id=s.task_id
        WHERE s.day BETWEEN ? AND ? AND COALESCE(h.muted,0)=0 AND COALESCE(h.project_archived,0)=0
          AND COALESCE(t.archived,0)=0 ORDER BY s.day,s.clock
    """, (first, last))


def quiet_hours(settings, now):
    start, finish = settings.get("quiet_start"), settings.get("quiet_end")
    if not start or not finish or start == finish:
        return False
    current = now.strftime("%H:%M")
    return start <= current < finish if start < finish else current >= start or current < finish
