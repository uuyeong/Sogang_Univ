"""Exp 6: Comprehensive Baseline Comparison.

Compares three methods on HaluEval:
    Baseline 1: No detection, direct generation (pass-through)
    Baseline 2: Always full regeneration (HIGH strategy)
    Ours:       Signal-strength-based 3-tier adaptive strategy

Outputs:
    - results/exp6_baseline_comparison.json
    - results/figures/exp6_baseline_comparison.pdf
"""

import json
import os
import pickle
from pathlib import Path

import numpy as np
from tqdm import tqdm

import config
from src.data.dataset_loader import load_halueval
from src.models.llm_wrapper import LLMWrapper
from src.models.probing_classifier import ProbingResult
from src.pipeline.hallucination_detector import HallucinationDetector, StrategyLevel
from src.pipeline.regeneration_strategy import RegenerationStrategy
from src.visualization.plots import plot_baseline_comparison


def _hs_cache_dir() -> Path:
    env = os.environ.get("HS_CACHE")
    return Path(env) if env else config.CACHE_DIR


def _halueval_path() -> str:
    return os.environ.get("HALUEVAL_PATH") or str(config.HALUEVAL_PATH)


def factual_accuracy(predictions: list[str], references: list[str]) -> float:
    hits = sum(ref.lower() in pred.lower() for pred, ref in zip(predictions, references))
    return hits / max(len(predictions), 1)


def run_baseline(
    name: str,
    questions: list[str],
    hall_ans: list[str],
    answers_ref: list[str],
    detector: HallucinationDetector | None,
    layer_hs: np.ndarray | None,
    strategy: RegenerationStrategy,
    forced_level: StrategyLevel | None = None,
) -> dict:
    """Evaluate a strategy by feeding hallucinated answers as input.

    All methods receive the hallucinated answer; accuracy is measured
    against the ground-truth correct answer.
    """
    preds, costs, latencies = [], [], []
    for i, (q, hall) in enumerate(tqdm(zip(questions, hall_ans), total=len(questions), desc=name)):
        prompt = f"Q: {q}\nA:"
        if forced_level is not None:
            level = forced_level
        else:
            level, _ = detector.classify(layer_hs[i])
        out = strategy.apply(prompt, hall, level)
        preds.append(out["text"])
        costs.append(out["token_cost"])
        latencies.append(out["latency_ms"])

    acc      = factual_accuracy(preds, answers_ref)
    avg_cost = float(np.mean(costs))
    avg_lat  = float(np.mean(latencies))
    denom    = avg_cost * avg_lat
    eff      = acc / denom if denom > 0 else None  # undefined for zero-cost baseline
    return {"accuracy": acc, "token_cost": avg_cost, "latency_ms": avg_lat, "efficiency": eff}


def main():
    assert config.BEST_LAYER is not None, "Run exp1 first and set BEST_LAYER in config.py"
    print("=== Exp 6: Baseline Comparison ===")

    hs_dir = _hs_cache_dir()

    # ── Data: 200 hallucinated/correct pairs ─────────────────────────────
    all_records = load_halueval(_halueval_path())
    pairs = []
    for i in range(0, len(all_records) - 1, 2):
        rc, rh = all_records[i], all_records[i + 1]
        if rc["question"] == rh["question"]:
            pairs.append({"question":     rc["question"],
                          "correct":      rc["answer"],
                          "hallucinated": rh["answer"]})
    pairs = pairs[:200]

    questions   = [p["question"]     for p in pairs]
    answers_ref = [p["correct"]      for p in pairs]
    hall_ans    = [p["hallucinated"] for p in pairs]
    print(f"Using {len(pairs)} HaluEval question pairs")

    # ── Probing classifier (from Drive) ───────────────────────────────────
    pkl_path = hs_dir / "exp1_probing_result.pkl"
    with open(pkl_path, "rb") as f:
        probing_result: ProbingResult = pickle.load(f)

    wrapper  = LLMWrapper(model_name=config.PRIMARY_MODEL)
    detector = HallucinationDetector(probing_result, layer=config.BEST_LAYER)
    strategy = RegenerationStrategy(wrapper, mid_variant="A")

    # ── Hidden states for hallucinated answers ────────────────────────────
    cache = hs_dir / "exp6_hidden_states.npy"
    if cache.exists():
        print(f"Loading cached HS from {cache}")
        hs = np.load(cache)
    else:
        print("Extracting hidden states for hallucinated answers...")
        hs = wrapper.extract_hidden_states(questions, hall_ans, batch_size=8)
        np.save(cache, hs)
        print(f"Saved to {cache}")

    layer_hs = hs[:, config.BEST_LAYER, :]

    # ── Run baselines (all receive hallucinated answer as input) ──────────
    results = {
        "No Detection":  run_baseline("Baseline1", questions, hall_ans, answers_ref,
                                       None, None, strategy,
                                       forced_level=StrategyLevel.LOW),
        "Always Regen":  run_baseline("Baseline2", questions, hall_ans, answers_ref,
                                       None, None, strategy,
                                       forced_level=StrategyLevel.HIGH),
        "Ours (3-tier)": run_baseline("Ours",      questions, hall_ans, answers_ref,
                                       detector, layer_hs, strategy),
    }

    with open(config.RESULTS_DIR / "exp6_baseline_comparison.json", "w") as f:
        json.dump(results, f, indent=2)

    print("\nResults:")
    for name, metrics in results.items():
        eff = metrics["efficiency"]
        eff_str = f"{eff:.2e}" if eff is not None else "  n/a "
        print(f"  {name:16s}: acc={metrics['accuracy']:.3f}, "
              f"cost={metrics['token_cost']:.1f} tok, "
              f"lat={metrics['latency_ms']:.1f} ms, "
              f"eff={eff_str}")

    plot_baseline_comparison(results)
    print(f"\nFigure saved to {config.FIGURES_DIR}/exp6_baseline_comparison.pdf")


if __name__ == "__main__":
    main()
