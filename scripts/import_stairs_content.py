#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.seeds import DEFAULT_DATA_DIR, run_import


def main() -> None:
    parser = argparse.ArgumentParser(description="import stairs content seeds")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--subject", action="append", choices=["chinese", "math", "english"])
    parser.add_argument("--context-supplement", type=Path)
    args = parser.parse_args()
    subjects = set(args.subject) if args.subject else {"chinese"}
    summary = asyncio.run(run_import(args.data_dir.resolve(), subjects, args.context_supplement))
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
