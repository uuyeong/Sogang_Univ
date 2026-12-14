"""Exp 5: Domain-wise optimal layer analysis using TruthfulQA categories.

Groups TruthfulQA samples by domain (general / medical / legal) and trains
per-layer probing classifiers for each domain to identify whether different
knowledge domains encode hallucination signals in different layers.

Outputs:
    - results/exp5_domain_aurocs.json
    - results/figures/exp5_domain_heatmap.pdf

Note: Uses TruthfulQA (which already has paired correct/incorrect answers)
instead of PopQA, because PopQA lacks sufficient medical/legal samples.
"""

import json
import os
from pathlib import Path

import numpy as np

import config
from src.data.dataset_loader import load_truthfulqa_with_category, get_domain_split
from src.models.llm_wrapper import LLMWrapper
from src.models.probing_classifier import train_probing_classifiers
from src.visualization.plots import plot_domain_heatmap

_MIN_SAMPLES = 30


def _hs_cache_dir() -> Path:
    env = os.environ.get("HS_CACHE")
    return Path(env) if env else config.CACHE_DIR


def main():
    print("=== Exp 5: Domain-wise Layer Analysis (TruthfulQA) ===")

    hs_dir = _hs_cache_dir()

    records = load_truthfulqa_with_category(split=config.TRUTHFULQA_SPLIT)
    domain_splits = get_domain_split(records)
    dist = {k: len(v) for k, v in domain_splits.items()}
    print(f"Domain distribution: {dist}")

    # Load model once; reuse across domains
    wrapper = LLMWrapper(model_name=config.PRIMARY_MODEL)
    domain_aurocs: dict[str, list[float]] = {}

    for domain, recs in sorted(domain_splits.items()):
        if len(recs) < _MIN_SAMPLES:
            print(f"  Skipping '{domain}': only {len(recs)} samples (< {_MIN_SAMPLES})")
            continue

        questions = [r["question"] for r in recs]
        answers   = [r["answer"]   for r in recs]
        labels    = np.array([r["label"] for r in recs])

        print(f"\nDomain '{domain}': {len(recs)} samples "
              f"({(labels == 0).sum()} truthful / {(labels == 1).sum()} hallucinated)")

        cache = hs_dir / f"exp5_{domain}_hidden_states.npy"
        if cache.exists():
            print(f"  Loading cached HS from {cache}")
            hs = np.load(cache)
        else:
            hs = wrapper.extract_hidden_states(questions, answers)
            np.save(cache, hs)
            print(f"  Saved HS to {cache}")

        result = train_probing_classifiers(hs, labels)
        domain_aurocs[domain] = result.aurocs
        print(f"  Best layer: {result.best_layer}  AUROC: {result.best_auroc:.4f}")

    if not domain_aurocs:
        print("No domains with enough samples. Check dataset loading.")
        return

    with open(config.RESULTS_DIR / "exp5_domain_aurocs.json", "w") as f:
        json.dump(domain_aurocs, f, indent=2)

    plot_domain_heatmap(domain_aurocs)
    print(f"\nFigure saved to {config.FIGURES_DIR}/exp5_domain_heatmap.pdf")

    print("\nDomain best layers:")
    for domain, aurocs in domain_aurocs.items():
        best = int(np.argmax(aurocs))
        print(f"  {domain:10s}: layer {best:2d}, AUROC {aurocs[best]:.4f}")


if __name__ == "__main__":
    main()
