"""Elapsed follow time from recorded transitions, independently per relation."""

from datetime import datetime, timedelta, timezone


def follow_days(history, as_of, start=None, end=None):
    stop = min(as_of, end) if end is not None else as_of
    active = {}
    elapsed = timedelta()

    def timestamp(event):
        value = event["occurred_at"]
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value

    def duration(opened, closed):
        opened = max(opened, start) if start is not None else opened
        return max(timedelta(), closed - opened)

    for event in sorted(history, key=lambda event: (timestamp(event), str(event["event_id"]))):
        occurred = timestamp(event)
        if occurred > stop:
            break
        relation = (event["user_id"], event["broadcaster_id"])
        if event["user_id"] is None:
            continue
        if event["event_type"] == "follow":
            active.setdefault(relation, occurred)
        elif event["event_type"] == "unfollow" and relation in active:
            elapsed += duration(active.pop(relation), occurred)
    elapsed += sum((duration(opened, stop) for opened in active.values()), timedelta())
    return elapsed.days
