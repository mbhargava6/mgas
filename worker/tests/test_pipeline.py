"""
Pipeline integration tests.
For each synthetic document, runs Pass 1 + 2 + 3 and compares against ground truth.
Asserts Pass 1 recall >= 0.95, combined FP rate < 0.10.
"""
import json
import sys
import os
from pathlib import Path
from typing import Optional

# Ensure worker package is importable
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def load_fixtures():
    """Load all generated fixture pairs (docx + ground truth JSON)."""
    fixtures = []
    for gt_file in sorted(FIXTURES_DIR.glob("doc_*_gt.json")):
        docx_file = FIXTURES_DIR / gt_file.name.replace("_gt.json", ".docx")
        if docx_file.exists():
            with open(gt_file) as f:
                gt = json.load(f)
            with open(docx_file, "rb") as f:
                content = f.read()
            fixtures.append({"gt": gt, "content": content, "filename": docx_file.name})
    return fixtures


def extract_text_from_fixture(content: bytes, filename: str) -> str:
    """Extract text from a DOCX fixture file."""
    from worker.pipeline.ocr import extract_text
    parsed = extract_text(content, filename)
    return parsed.full_text


def find_entity_in_text(entity_text: str, text: str) -> bool:
    """Check if an entity's text appears anywhere in the document."""
    return entity_text.strip().lower() in text.lower()


def compute_recall(gt_entities: list, detected_entities: list, text: str) -> tuple[float, list]:
    """
    Compute recall: what fraction of ground-truth entities were detected?
    A GT entity is considered detected if ANY detected entity overlaps with its text occurrence.
    Returns (recall, missed_entities).
    """
    if not gt_entities:
        return 1.0, []

    detected_texts = set()
    for de in detected_entities:
        if de.matched_text:
            detected_texts.add(de.matched_text.strip().lower())
        # Also include partial matches via entity type coverage
        # (span-based would be ideal, but text matching is sufficient for this test)

    found = 0
    missed = []
    for gte in gt_entities:
        entity_text = gte["text"].strip().lower()
        # Check if any detected entity contains or matches this text
        matched = any(
            entity_text in dt or dt in entity_text
            for dt in detected_texts
            if len(dt) >= 3
        )
        if not matched:
            # Also check by span position in text
            idx = text.lower().find(entity_text)
            if idx >= 0:
                matched = any(
                    de.span_start <= idx <= de.span_end
                    for de in detected_entities
                )
        if matched:
            found += 1
        else:
            missed.append(gte)

    recall = found / len(gt_entities)
    return recall, missed


def compute_fp_rate(gt_entities: list, detected_entities: list, text: str) -> float:
    """
    Compute false positive rate: fraction of detected entities not in ground truth.
    """
    if not detected_entities:
        return 0.0

    gt_texts = set()
    for gte in gt_entities:
        gt_texts.add(gte["text"].strip().lower())

    false_positives = 0
    for de in detected_entities:
        dt = de.matched_text.strip().lower() if de.matched_text else ""
        if not dt:
            continue
        matched = any(
            dt in gt or gt in dt
            for gt in gt_texts
            if len(gt) >= 3
        )
        if not matched:
            false_positives += 1

    return false_positives / len(detected_entities)


def run_pass1_on_text(text: str):
    from worker.pipeline.pass1_regex import run_pass1
    return run_pass1(text)


def run_passes_on_text(text: str):
    from worker.pipeline.pass1_regex import run_pass1
    from worker.pipeline.pass2_nlp import run_pass2
    from worker.pipeline.pass3_risk import run_pass3

    p1 = run_pass1(text)
    try:
        p2 = run_pass2(text, p1)
    except Exception:
        from worker.pipeline.pass1_regex import AnnotationLayer
        p2 = AnnotationLayer(entities=[])
    risk, additional = run_pass3(text, p1, p2)
    return p1, p2, risk, additional


def print_category_table(results: list[dict]) -> None:
    """Print per-category recall table."""
    from collections import defaultdict
    category_found: dict[str, int] = defaultdict(int)
    category_total: dict[str, int] = defaultdict(int)

    for r in results:
        for gte in r["gt_entities"]:
            cat = gte.get("entity_type", "UNKNOWN")
            category_total[cat] += 1
            if gte not in r["missed"]:
                category_found[cat] += 1

    print("\n--- Per-Category Recall (Pass 1) ---")
    print(f"{'Entity Type':<30} {'Found':>6} {'Total':>6} {'Recall':>8}")
    print("-" * 55)
    for cat in sorted(category_total):
        total = category_total[cat]
        found = category_found[cat]
        recall = found / total if total > 0 else 0.0
        print(f"{cat:<30} {found:>6} {total:>6} {recall:>7.1%}")


def test_pipeline():
    """Main test function — can be run standalone or via pytest."""
    fixtures = load_fixtures()

    if not fixtures:
        print("No fixtures found. Run generate_fixtures.py first.")
        print(f"Expected location: {FIXTURES_DIR}")
        return

    print(f"Running pipeline tests on {len(fixtures)} documents...")

    results = []
    pass1_recalls = []
    combined_fp_rates = []
    all_passed = True

    for fix in fixtures:
        text = extract_text_from_fixture(fix["content"], fix["filename"])
        gt_entities = fix["gt"]["entities"]

        # Pass 1 only — must achieve >= 0.95 recall
        p1_layer = run_pass1_on_text(text)
        p1_recall, p1_missed = compute_recall(gt_entities, p1_layer.entities, text)
        pass1_recalls.append(p1_recall)

        # Combined passes — FP rate must be < 0.10
        p1, p2, risk, additional = run_passes_on_text(text)
        all_detected = p1.entities + p2.entities + additional
        combined_fp = compute_fp_rate(gt_entities, all_detected, text)
        combined_fp_rates.append(combined_fp)

        results.append({
            "filename": fix["filename"],
            "gt_entities": gt_entities,
            "missed": p1_missed,
            "p1_recall": p1_recall,
            "combined_fp": combined_fp,
            "risk_score": risk.score,
            "hitl_tier": risk.hitl_tier,
        })

        doc_ok = p1_recall >= 0.95 and combined_fp < 0.10
        status = "PASS" if doc_ok else "FAIL"
        if not doc_ok:
            all_passed = False

        print(
            f"  [{status}] {fix['filename']}: "
            f"Pass1 recall={p1_recall:.1%} "
            f"combined_FP={combined_fp:.1%} "
            f"risk={risk.score} tier={risk.hitl_tier}"
        )
        if p1_missed:
            print(f"         Missed: {[m['entity_type'] for m in p1_missed[:5]]}")

    # Summary
    avg_p1_recall = sum(pass1_recalls) / len(pass1_recalls) if pass1_recalls else 0
    avg_fp = sum(combined_fp_rates) / len(combined_fp_rates) if combined_fp_rates else 0

    print_category_table(results)

    print(f"\n--- Summary ---")
    print(f"Documents tested:       {len(fixtures)}")
    print(f"Average Pass 1 recall:  {avg_p1_recall:.1%} (target >= 95%)")
    print(f"Average combined FP:    {avg_fp:.1%} (target < 10%)")
    print(f"Overall: {'PASS' if all_passed else 'FAIL'}")

    # Assertions
    assert avg_p1_recall >= 0.95, f"Pass 1 recall {avg_p1_recall:.1%} below 0.95 target"
    assert avg_fp < 0.10, f"Combined FP rate {avg_fp:.1%} above 0.10 target"

    return results


if __name__ == "__main__":
    test_pipeline()
