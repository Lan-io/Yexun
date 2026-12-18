"""``scripts/eval_qa_router.py``: refusal and pass rates on the labelled questions (LAN-207).

Counts the rule layer and the router together, as ``engine.prepare`` uses them. ``--calibrate``
also prints the best margin on the calibration split; the holdout split is only reported.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from aion.assist.qa.device_source import unknown_device
from aion.assist.qa.router import IN_SCOPE, EmbeddingRouter, LexicalRouter, build_router
from aion.assist.qa.rules import normalize, refuse
from aion.config import PROJECT_ROOT

QUESTIONS = PROJECT_ROOT / "tests" / "fixtures" / "assist" / "qa_questions.json"
Row = tuple[str, str, bool, float]  # label, question, refused by rule, lead


def leads(router: LexicalRouter | EmbeddingRouter, split: str, path: Path = QUESTIONS) -> list[Row]:
    labels = json.loads(path.read_text(encoding="utf-8"))["labels"]
    out: list[Row] = []
    for label, splits in labels.items():
        for question in splits[split]:
            text = normalize(question)
            lead = 1.0 if unknown_device(text) else router.route(text).score
            out.append((label, question, refuse(text) is not None, lead))
    return out


def rates(rows: list[Row], margin: float) -> tuple[float, float]:
    """(in-scope questions passed, out-of-scope questions refused)."""
    passed = [not rule and lead >= margin for label, _q, rule, lead in rows if label in IN_SCOPE]
    refused = [rule or lead < margin for label, _q, rule, lead in rows if label not in IN_SCOPE]
    return sum(passed) / len(passed), sum(refused) / len(refused)


def best_margin(rows: list[Row]) -> float:
    """Margin with the best worse-of-the-two rate; the middle one when several tie."""
    grid = [i / 400 for i in range(-60, 61)]
    top = max(min(rates(rows, m)) for m in grid)
    ties = [m for m in grid if min(rates(rows, m)) == top]
    return ties[len(ties) // 2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Q&A router rates on the labelled questions (LAN-207).")
    parser.add_argument("--embedding-url", default=None, help="loopback llama-server, e.g. http://127.0.0.1:8768/v1")
    parser.add_argument("--calibrate", action="store_true", help="print the best margin on the calibration split")
    parser.add_argument("--show-errors", action="store_true", help="list the wrong calibration questions")
    args = parser.parse_args(argv)
    router = build_router(args.embedding_url)
    assert isinstance(router, (LexicalRouter, EmbeddingRouter))
    if args.embedding_url and router.route("测试").method != "embedding":
        print("[error] the embedding server did not answer")
        return 3
    calibration = leads(router, "calibration")
    if args.calibrate:
        print(f"best margin on calibration: {best_margin(calibration)}")
    for split, rows in (("calibration", calibration), ("holdout", leads(router, "holdout"))):
        passed, refused = rates(rows, router.margin)
        print(f"{split:<12} margin {router.margin}: in-scope passed {passed:.1%}, out-of-scope refused {refused:.1%} ({len(rows)} questions)")
    if args.show_errors:
        for label, question, rule, lead in calibration:
            if (not rule and lead >= router.margin) != (label in IN_SCOPE):
                print(f"  {label:<9} {'rule' if rule else f'{lead:+.3f}'}  {question}")
    return 0
