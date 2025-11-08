from __future__ import annotations
import argparse
from collections import defaultdict
from rdsdp_common import (
    connect, dba_jobs, stop_job, list_dp_dir, render_files_table,
    panel_ok, panel_info, panel_warn, panel_err, console
)

def killall(args):
    conn = connect(args.dsn, args.user, args.password)
    rows = dba_jobs(conn)
    if not rows:
        panel_info("No Data Pump jobs to stop.")
        return
    for owner, job, op, mode, state, sess in rows:
        try:
            stop_job(conn, owner, job, immediate=args.immediate)
            panel_ok(f"Stopped {owner}.{job} ({op}/{mode}, {state})")
        except Exception as ex:
            panel_err(f"Failed stopping {owner}.{job}: {ex}")

def space(args):
    conn = connect(args.dsn, args.user, args.password)
    files = list_dp_dir(conn, args.dpdir)
    # Summaries
    total_bytes = sum(sz for _, t, sz, _ in files if t == 'file')
    # Group by prefix (before trailing piece digits)
    buckets = defaultdict(int)
    for fname, t, sz, _ in files:
        if t != 'file' or not fname:
            continue
        base = fname.split('.', 1)[0]
        stem = base.rstrip('0123456789')
        buckets[stem or base] += sz

    render_files_table(f"Files in {args.dpdir}", files)

    from rich.table import Table
    tbl = Table(title="Space by Prefix", show_lines=False)
    tbl.add_column("Prefix")
    tbl.add_column("Size (MB)", justify="right")
    for k, v in sorted(buckets.items(), key=lambda kv: kv[0]):
        tbl.add_row(k, f"{v/1024/1024:.1f}")
    console.print(tbl)

    gb = total_bytes/1024/1024/1024
    panel_info(f"Total size in {args.dpdir}: {gb:.2f} GB 💾")

def ls(args):
    conn = connect(args.dsn, args.user, args.password)
    files = list_dp_dir(conn, args.dpdir, like=args.like)
    render_files_table(f"Listing {args.dpdir} (filter={args.like or '—'})", files)

def main():
    p = argparse.ArgumentParser(prog="rdsdp-admin", description="Admin utilities for RDS Data Pump")
    p.add_argument("--dsn", required=True)
    p.add_argument("--user", required=True)
    p.add_argument("--password", required=True)

    sub = p.add_subparsers(dest="cmd", required=True)

    p_kill = sub.add_parser("killall", help="stop all datapump jobs")
    p_kill.add_argument("--immediate", action="store_true")
    p_kill.set_defaults(func=killall)

    p_space = sub.add_parser("space", help="show space usage in DATA_PUMP_DIR")
    p_space.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_space.set_defaults(func=space)

    p_ls = sub.add_parser("ls", help="list files in DATA_PUMP_DIR")
    p_ls.add_argument("--dpdir", default="DATA_PUMP_DIR")
    p_ls.add_argument("--like")
    p_ls.set_defaults(func=ls)

    args = p.parse_args()
    args.func(args)

if __name__ == "__main__":
    main()
