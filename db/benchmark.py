"""Reproduce Phase 5 plans on a large, seeded database WITHOUT performance indexes."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import statistics
import sys

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.repositories.db_repo import THREAD_SQL


QUERIES = {
    "keyword_substring": (
        "SELECT event_id, message FROM message_event WHERE message ILIKE %s",
        ("%clutch%",),
    ),
    "channel_type_time": (
        """SELECT event_id, user_id, occurred_at FROM event
           WHERE broadcaster_id = %s AND event_type = %s
             AND occurred_at >= %s::timestamptz AND occurred_at < %s::timestamptz
           ORDER BY occurred_at DESC""",
        ("u_shroud", "cheer", "2026-11-04T00:00:00Z", "2026-11-05T00:00:00Z"),
    ),
    "recursive_thread": (THREAD_SQL, ("ev_msg_4", "u_viewer1")),
}


def measure(conn, query, params, runs):
    conn.execute("EXPLAIN (ANALYZE, BUFFERS) " + query, params).fetchall()
    samples = []
    for _ in range(runs):
        plan = "\n".join(row[0] for row in conn.execute(
            "EXPLAIN (ANALYZE, BUFFERS) " + query, params
        ).fetchall())
        milliseconds = float(re.search(r"Execution Time: ([\d.]+) ms", plan).group(1))
        samples.append({"execution_ms": milliseconds, "plan": plan})
    median = statistics.median(sample["execution_ms"] for sample in samples)
    representative = min(samples, key=lambda sample: abs(sample["execution_ms"] - median))
    return {"median_ms": median, "samples_ms": [sample["execution_ms"] for sample in samples],
            "plan": representative["plan"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pg-url", required=True)
    parser.add_argument("--output", type=Path, default=Path("docs/performance-plans.json"))
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    with psycopg.connect(args.pg_url, autocommit=True) as conn:
        existing = conn.execute("""
            SELECT indexname FROM pg_indexes WHERE schemaname = 'public'
            AND indexname IN ('idx_message_event_trgm', 'idx_event_broadcaster_type_occurred',
                              'idx_message_reply_to')
        """).fetchall()
        if existing:
            parser.error("Use a fresh seeded database without performance indexes")
        count = conn.execute("SELECT COUNT(*) FROM event").fetchone()[0]
        if count < 120_000:
            parser.error("Seed --scale large first (requires 120,000+ events)")
        result = {
            "measured_at": datetime.now(timezone.utc).isoformat(),
            "postgres": conn.execute("SELECT version()").fetchone()[0],
            "host": platform.platform(), "event_count": count,
            "message_count": conn.execute("SELECT COUNT(*) FROM message_event").fetchone()[0],
            "method": "One warm-up then median of repeated EXPLAIN (ANALYZE, BUFFERS); planner defaults",
            "runs": args.runs, "queries": {},
        }
        conn.execute("ANALYZE")
        for name, (query, params) in QUERIES.items():
            result["queries"][name] = {
                "sql": query, "params": params, "before": measure(conn, query, params, args.runs),
            }
        with conn.transaction():
            conn.execute(Path(__file__).with_name("indexes.sql").read_text(encoding="utf-8"))
        conn.execute("ANALYZE")
        for name, (query, params) in QUERIES.items():
            entry = result["queries"][name]
            entry["after"] = measure(conn, query, params, args.runs)
            entry["speedup"] = round(entry["before"]["median_ms"] / entry["after"]["median_ms"], 2)
        args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        for name, entry in result["queries"].items():
            print(f"{name}: {entry['before']['median_ms']:.3f} -> "
                  f"{entry['after']['median_ms']:.3f} ms ({entry['speedup']:.2f}x)")


if __name__ == "__main__":
    main()
