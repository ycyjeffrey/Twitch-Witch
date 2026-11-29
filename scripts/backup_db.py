#!/usr/bin/env python3
"""Cross-platform PostgreSQL + MongoDB Docker backup & restore utility.

Works identically on Windows (PowerShell / CMD), macOS, and Linux using only
the Python 3.10+ standard library, avoiding shell redirection pitfalls such as
PowerShell 5.1 UTF-16LE re-encoding of binary gzip streams.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

GZIP_MAGIC = b"\x1f\x8b"
PG_BACKUP_FILENAME = "postgres_backup.sql"
MONGO_BACKUP_FILENAME = "mongo_backup.archive.gz"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export or restore Twitch Witch PostgreSQL and MongoDB Docker backups."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("export", "restore"),
        default="export",
        help="Operation mode: 'export' (default) or 'restore'.",
    )
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=Path(os.getenv("BACKUP_DIR", "backups")),
        help="Directory for backup artifacts (default: $BACKUP_DIR or 'backups').",
    )
    parser.add_argument(
        "--pg-container",
        default=os.getenv("PG_CONTAINER", "twitch_witch_pg"),
        help="PostgreSQL Docker container name (default: $PG_CONTAINER or 'twitch_witch_pg').",
    )
    parser.add_argument(
        "--mongo-container",
        default=os.getenv("MONGO_CONTAINER", "twitch_witch_mongo"),
        help="MongoDB Docker container name (default: $MONGO_CONTAINER or 'twitch_witch_mongo').",
    )
    parser.add_argument(
        "--pg-user",
        default=os.getenv("POSTGRES_USER", "twitch"),
        help="PostgreSQL username (default: $POSTGRES_USER or 'twitch').",
    )
    parser.add_argument(
        "--pg-db",
        default=os.getenv("POSTGRES_DB", "twitch_witch"),
        help="PostgreSQL database name (default: $POSTGRES_DB or 'twitch_witch').",
    )
    parser.add_argument(
        "--mongo-db",
        default=os.getenv("MONGO_DB", "twitch_witch"),
        help="MongoDB database name (default: $MONGO_DB or 'twitch_witch').",
    )
    return parser.parse_args(argv)


def require_docker() -> str:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        print(
            "Error: 'docker' CLI was not found in PATH. Please install Docker Desktop / Docker Engine and ensure 'docker' is available.",
            file=sys.stderr,
        )
        sys.exit(1)
    return docker_bin


def has_gzip_magic(path: Path) -> bool:
    try:
        with open(path, "rb") as fh:
            return fh.read(2) == GZIP_MAGIC
    except OSError:
        return False


def configure_utf8_stdio() -> None:
    """Ensure UTF-8 text output even when piped/redirected on cp950/cp1252 Windows."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="backslashreplace")


def run_export(args: argparse.Namespace) -> int:
    docker_bin = require_docker()
    backup_dir: Path = args.backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True)

    pg_target = backup_dir / PG_BACKUP_FILENAME
    pg_part = backup_dir / f"{PG_BACKUP_FILENAME}.part"
    mongo_target = backup_dir / MONGO_BACKUP_FILENAME
    mongo_part = backup_dir / f"{MONGO_BACKUP_FILENAME}.part"

    print(f"[1/2] Exporting PostgreSQL ({args.pg_db}) -> {pg_target} ...", flush=True)
    try:
        with open(pg_part, "wb") as fh:
            pg_res = subprocess.run(
                [
                    docker_bin,
                    "exec",
                    args.pg_container,
                    "pg_dump",
                    "-U",
                    args.pg_user,
                    "-d",
                    args.pg_db,
                    "--clean",
                    "--if-exists",
                    "--encoding=UTF8",
                ],
                stdout=fh,
                check=True,
            )
        if pg_res.returncode != 0 or pg_part.stat().st_size <= 0:
            pg_part.unlink(missing_ok=True)
            print(
                f"Error: PostgreSQL export produced an empty output for database '{args.pg_db}'.",
                file=sys.stderr,
            )
            return 1
    except (subprocess.CalledProcessError, OSError) as exc:
        pg_part.unlink(missing_ok=True)
        print(f"Error: PostgreSQL export failed: {exc}", file=sys.stderr)
        return 1

    print(f"[2/2] Exporting MongoDB ({args.mongo_db}) -> {mongo_target} ...", flush=True)
    try:
        with open(mongo_part, "wb") as fh:
            mongo_res = subprocess.run(
                [
                    docker_bin,
                    "exec",
                    args.mongo_container,
                    "mongodump",
                    f"--db={args.mongo_db}",
                    "--archive",
                    "--gzip",
                ],
                stdout=fh,
                check=True,
            )
        if (
            mongo_res.returncode != 0
            or mongo_part.stat().st_size < 2
            or not has_gzip_magic(mongo_part)
        ):
            pg_part.unlink(missing_ok=True)
            mongo_part.unlink(missing_ok=True)
            print(
                f"Error: MongoDB export did not produce a valid gzip archive for database '{args.mongo_db}'.",
                file=sys.stderr,
            )
            return 1
    except (subprocess.CalledProcessError, OSError) as exc:
        pg_part.unlink(missing_ok=True)
        mongo_part.unlink(missing_ok=True)
        print(f"Error: MongoDB export failed: {exc}", file=sys.stderr)
        return 1

    # Promote both staged files only after both exports succeed so backups stay consistent.
    os.replace(pg_part, pg_target)
    os.replace(mongo_part, mongo_target)
    print(f"Done! Backups saved under {backup_dir}/", flush=True)
    return 0


def validate_restore_inputs(pg_target: Path, mongo_target: Path) -> bool:
    errors: list[str] = []
    if not pg_target.is_file():
        errors.append(f"Missing PostgreSQL backup file: {pg_target}")
    elif pg_target.stat().st_size <= 0:
        errors.append(f"PostgreSQL backup file is empty: {pg_target}")

    if not mongo_target.is_file():
        errors.append(f"Missing MongoDB backup archive: {mongo_target}")
    elif mongo_target.stat().st_size <= 0:
        errors.append(f"MongoDB backup archive is empty: {mongo_target}")
    elif not has_gzip_magic(mongo_target):
        errors.append(
            f"Invalid MongoDB backup archive (missing gzip header 0x1f8b): {mongo_target}"
        )

    if errors:
        for err in errors:
            print(f"Error: {err}", file=sys.stderr)
        print(
            "Aborting restore before modifying databases. Run 'python scripts/backup_db.py export' first.",
            file=sys.stderr,
        )
        return False
    return True


def run_restore(args: argparse.Namespace) -> int:
    backup_dir: Path = args.backup_dir
    pg_target = backup_dir / PG_BACKUP_FILENAME
    mongo_target = backup_dir / MONGO_BACKUP_FILENAME

    if not validate_restore_inputs(pg_target, mongo_target):
        return 1

    docker_bin = require_docker()

    print(f"[1/2] Restoring PostgreSQL ({args.pg_db}) from {pg_target} ...", flush=True)
    try:
        with open(pg_target, "rb") as fh:
            subprocess.run(
                [
                    docker_bin,
                    "exec",
                    "-i",
                    args.pg_container,
                    "psql",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-U",
                    args.pg_user,
                    "-d",
                    args.pg_db,
                ],
                stdin=fh,
                check=True,
            )
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"Error: PostgreSQL restore failed: {exc}", file=sys.stderr)
        return 1

    print(f"[2/2] Restoring MongoDB ({args.mongo_db}) from {mongo_target} ...", flush=True)
    try:
        with open(mongo_target, "rb") as fh:
            subprocess.run(
                [
                    docker_bin,
                    "exec",
                    "-i",
                    args.mongo_container,
                    "mongorestore",
                    "--drop",
                    "--archive",
                    "--gzip",
                ],
                stdin=fh,
                check=True,
            )
    except (subprocess.CalledProcessError, OSError) as exc:
        print(f"Error: MongoDB restore failed: {exc}", file=sys.stderr)
        return 1

    print("Restore complete!", flush=True)
    return 0


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = parse_args(argv)
    if args.mode == "export":
        return run_export(args)
    return run_restore(args)


if __name__ == "__main__":
    sys.exit(main())
