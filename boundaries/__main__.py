import argparse
import json
import sys
from pathlib import Path

from .release import check


def main():
    parser = argparse.ArgumentParser(prog="boundaries", description="Replay scenarios before a release")
    parser.add_argument("policy")
    parser.add_argument("scenarios")
    args = parser.parse_args()
    try:
        load = lambda path: json.loads(Path(path).read_text(encoding="utf-8"))
        rows = check(load(args.policy), load(args.scenarios))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"error: {type(error).__name__}: {error}", file=sys.stderr)
        return 2
    for name, kind, passed, results in rows:
        print(f"{'pass' if passed else 'FAIL'}  {kind:<6}  {name}: {', '.join(results)}")
    failed = sum(not row[2] for row in rows)
    print("Ready to release" if not failed else f"Do not release: {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
