"""Optional end-to-end replay of the technical checks, without a model call."""

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "codeverify-stepcode"))
import portable
import evidence
from replay import papers, DOMAINS
from oracle import needs, conforms


def run(d, g, lot, piece, details):
    import tempfile
    from collections import Counter
    import json

    n = ok = 0
    lookup = Counter()
    data = papers()
    with tempfile.TemporaryDirectory() as td:
        for (i, j), lots in sorted(data.items()):
            if (d and i != d) or (g and j != g):
                continue
            local = 0
            for k, rows in enumerate(lots, 1):
                if lot and k != lot:
                    continue
                for m, row in enumerate(rows, 1):
                    if piece and piece != m:
                        continue
                    state, result = evidence.check_one(portable, i, row, Path(td).resolve())
                    correct = conforms(i, row)
                    lookup[state] += 1
                    n += 1
                    local += 1
                    if details:
                        print(
                            json.dumps(
                                dict(key=[i, j, k, m], input=row, actual=result, conforms=correct),
                                ensure_ascii=False,
                            )
                        )
                    if state == "unresolved" or (state == "fail") == correct:
                        print("check", i, j, k, m, state, result["items"][0]["summary"])
                    else:
                        ok += 1
            print(i, DOMAINS[i - 1][0], j, local, flush=True)
    print("native checks", ok, "/", n, dict(lookup))
    needs(n and n == ok, "check dependencies, handovers and measured fields")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--domain", type=int, choices=range(1, 21))
    parser.add_argument("--group", type=int, choices=range(1, 4))
    parser.add_argument("--lot", type=int, choices=range(1, 9))
    parser.add_argument("--piece", type=int, choices=range(1, 13))
    parser.add_argument("--details", action="store_true")
    args = parser.parse_args()
    run(args.domain, args.group, args.lot, args.piece, args.details)
