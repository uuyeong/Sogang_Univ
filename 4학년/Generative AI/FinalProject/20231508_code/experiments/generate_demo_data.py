"""Generate precomputed_results.json for the Gradio demo.

Picks 20 representative HaluEval samples (mix of LOW/MID/HIGH), runs the
full pipeline, and writes demo/precomputed_results.json.

Run in Colab after exp1–6 are complete:
    %run experiments/generate_demo_data.py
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


def _hs_cache_dir() -> Path:
    env = os.environ.get("HS_CACHE")
    return Path(env) if env else config.CACHE_DIR


def _halueval_path() -> str:
    return os.environ.get("HALUEVAL_PATH") or str(config.HALUEVAL_PATH)


def _load_exp6_summary() -> dict:
    """Load exp6 results for the summary chart (fallback: exp2)."""
    exp6_path = config.RESULTS_DIR / "exp6_baseline_comparison.json"
    exp2_path = config.RESULTS_DIR / "exp2_strategy_results.json"

    if exp6_path.exists():
        with open(exp6_path) as f:
            data = json.load(f)
        # Only include the 3 main methods (no _meta)
        return {k: v for k, v in data.items() if not k.startswith("_")}

    # Fallback: build summary from exp2 results
    with open(exp2_path) as f:
        data = json.load(f)
    return {
        "No Detection": data["Baseline"],
        "Always Regen": data["HIGH"],
        "Ours (3-tier)": data["Ours"],
    }


def main():
    print("=== Generate Demo Data ===")
    hs_dir = _hs_cache_dir()

    # ── Load probing classifier ───────────────────────────────────────────
    pkl_path = hs_dir / "exp1_probing_result.pkl"
    with open(pkl_path, "rb") as f:
        probing_result: ProbingResult = pickle.load(f)

    wrapper  = LLMWrapper(model_name=config.PRIMARY_MODEL)
    detector = HallucinationDetector(probing_result, layer=config.BEST_LAYER)
    strategy = RegenerationStrategy(wrapper, mid_variant="A")

    # ── Load HaluEval pairs ───────────────────────────────────────────────
    all_records = load_halueval(_halueval_path())
    pairs = []
    for i in range(0, len(all_records) - 1, 2):
        rc, rh = all_records[i], all_records[i + 1]
        if rc["question"] == rh["question"]:
            pairs.append({
                "question":     rc["question"],
                "correct":      rc["answer"],
                "hallucinated": rh["answer"],
            })

    # ── Get classifier scores for first 300 pairs ─────────────────────────
    N_SCREEN = 300
    screen_pairs = pairs[:N_SCREEN]
    questions = [p["question"]     for p in screen_pairs]
    hall_ans  = [p["hallucinated"] for p in screen_pairs]

    # Reuse exp6 HS cache if available
    hs_cache = hs_dir / "exp6_hidden_states.npy"
    if hs_cache.exists():
        print(f"Loading HS from {hs_cache}")
        hs_all = np.load(hs_cache)[:N_SCREEN]
    else:
        print("Extracting hidden states...")
        hs_all = wrapper.extract_hidden_states(questions, hall_ans, batch_size=8)

    layer_hs      = hs_all[:, config.BEST_LAYER, :]
    classifications = detector.classify_batch(layer_hs)

    # ── Select ~7 samples per level for variety ───────────────────────────
    level_buckets: dict[StrategyLevel, list[int]] = {lv: [] for lv in StrategyLevel}
    for i, (lv, _) in enumerate(classifications):
        level_buckets[lv].append(i)

    selected_idx = []
    for lv in StrategyLevel:
        indices = level_buckets[lv]
        np.random.seed(42)
        chosen = np.random.choice(indices, size=min(7, len(indices)), replace=False)
        selected_idx.extend(chosen.tolist())
        print(f"  {lv.value:5s}: {len(indices)} total, {len(chosen)} selected")

    selected_idx = sorted(selected_idx)[:20]

    # ── Run pipeline on selected samples ──────────────────────────────────
    samples = []
    for rank, i in enumerate(tqdm(selected_idx, desc="Generating corrected answers")):
        q    = screen_pairs[i]["question"]
        hall = screen_pairs[i]["hallucinated"]
        ref  = screen_pairs[i]["correct"]
        lv, score = classifications[i]

        prompt = f"Q: {q}\nA:"
        out    = strategy.apply(prompt, hall, lv)

        samples.append({
            "id":                 rank,
            "question":           q,
            "original_answer":    hall,
            "correct_answer":     ref,
            "hallucination_score": round(score, 4),
            "strategy_applied":   lv.value,
            "corrected_answer":   out["text"],
            "token_cost":         out["token_cost"],
            "latency_ms":         round(out["latency_ms"], 1),
        })

    # ── Build and save demo JSON ──────────────────────────────────────────
    summary = _load_exp6_summary()

    demo_data = {"samples": samples, "summary": summary}
    out_path  = Path("demo/precomputed_results.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(demo_data, f, indent=2, ensure_ascii=False)

    print(f"\nSaved {len(samples)} samples to {out_path}")
    level_dist = {lv.value: sum(1 for s in samples if s["strategy_applied"] == lv.value)
                  for lv in StrategyLevel}
    print(f"Level distribution: {level_dist}")
    print("Summary methods:", list(summary.keys()))


if __name__ == "__main__":
    main()
