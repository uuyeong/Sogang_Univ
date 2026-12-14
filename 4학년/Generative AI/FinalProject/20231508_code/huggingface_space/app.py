"""Gradio demo for Self-Correcting LLM.

사전 계산된 결과만 사용 (GPU 불필요).
HuggingFace Spaces CPU 플랜으로 배포 가능.

Usage:
    python demo/app.py
"""

from __future__ import annotations

import json
from pathlib import Path

import gradio as gr
import matplotlib.pyplot as plt
import numpy as np

# ── 사전 계산된 결과 로드 ───────────────────────────────────────────────────
_DATA_PATH = Path(__file__).parent / "precomputed_results.json"
with open(_DATA_PATH) as f:
    _DATA = json.load(f)

_SAMPLES = _DATA["samples"]
_SUMMARY = _DATA["summary"]

_QUESTION_LIST = [s["question"] for s in _SAMPLES]

# ── 전략 레벨 색상 ────────────────────────────────────────────────────────
_LEVEL_COLOR = {
    "LOW":   "#2ecc71",
    "MID":   "#f39c12",
    "MID-A": "#f39c12",
    "HIGH":  "#e74c3c",
}
_LEVEL_KO = {
    "LOW":  "LOW — 그대로 출력 (환각 위험 낮음)",
    "MID":  "MID — 보수적 재샘플링 (top-p 조정)",
    "HIGH": "HIGH — 완전 재생성",
}
_METHOD_PALETTE = ["#95a5a6", "#3498db", "#2ecc71"]


def lookup_sample(question: str) -> dict | None:
    for s in _SAMPLES:
        if s["question"] == question:
            return s
    return None


def render_gauge(score: float) -> plt.Figure:
    """환각 확률 점수를 반원 게이지로 시각화."""
    fig, ax = plt.subplots(figsize=(4, 2.5), subplot_kw={"projection": "polar"})
    ax.set_theta_zero_location("W")
    ax.set_theta_direction(-1)
    ax.set_thetamin(0)
    ax.set_thetamax(180)
    ax.set_ylim(0, 1)
    ax.set_yticks([])
    ax.set_xticks([])

    theta = np.linspace(0, np.pi, 200)
    ax.plot(theta, [0.85] * 200, color="#ecf0f1", linewidth=20, alpha=0.5)

    score_theta = np.linspace(0, score * np.pi, 200)
    color = "#2ecc71" if score < 0.4 else ("#f39c12" if score < 0.7 else "#e74c3c")
    ax.plot(score_theta, [0.85] * 200, color=color, linewidth=20)
    ax.text(np.pi / 2, 0.3, f"{score:.2f}", ha="center", va="center",
            fontsize=22, fontweight="bold")
    ax.text(np.pi / 2, 0.0, "Hallucination Score",
            ha="center", va="bottom", fontsize=8)
    fig.patch.set_alpha(0)
    return fig


def render_summary_bar() -> plt.Figure:
    methods = list(_SUMMARY.keys())
    accs    = [_SUMMARY[m].get("accuracy",   0.0) or 0.0 for m in methods]
    costs   = [_SUMMARY[m].get("token_cost", 0.0) or 0.0 for m in methods]
    lats    = [_SUMMARY[m].get("latency_ms", 0.0) or 0.0 for m in methods]

    palette = (_METHOD_PALETTE + ["#e67e22"] * len(methods))[:len(methods)]

    fig, axes = plt.subplots(1, 3, figsize=(11, 3.5))
    titles = ["Factual Accuracy", "Avg Token Cost", "Avg Latency (ms)"]
    fmts   = [".0%", ".0f", ".0f"]

    for ax, vals, title, fmt in zip(axes, [accs, costs, lats], titles, fmts):
        bars = ax.bar(methods, vals, color=palette)
        ax.set_title(title, fontsize=9, fontweight="bold")
        ax.set_xticks(range(len(methods)))
        ax.set_xticklabels(methods, rotation=12, ha="right", fontsize=8)
        if "Accuracy" in title:
            ax.yaxis.set_major_formatter(
                plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
        for bar, val in zip(bars, vals):
            if val > 0:
                ax.text(bar.get_x() + bar.get_width() / 2,
                        bar.get_height() * 1.02,
                        f"{val:{fmt}}", ha="center", va="bottom", fontsize=8)

    fig.suptitle("Strategy Comparison Results", fontweight="bold", fontsize=11)
    fig.tight_layout()
    return fig


def on_select(question: str | None):
    if not question:
        return "", "", "", None, None

    s = lookup_sample(question)
    if s is None:
        return "—", "—", "—", None, None

    level = s.get("strategy_applied", "?")
    color = _LEVEL_COLOR.get(level, "#95a5a6")
    badge_md = (
        f'<span style="background:{color};color:white;'
        f'padding:3px 12px;border-radius:8px;font-weight:bold">{level}</span>'
    )

    info_md = (
        f"**환각 점수 (Hallucination Score):** `{s['hallucination_score']:.3f}`\n\n"
        f"**적용 전략:** {badge_md}\n\n"
        f"**토큰 비용:** {s['token_cost']} tokens\n\n"
        f"**지연 시간:** {s['latency_ms']:.1f} ms\n\n"
        f"**정답 (Ground Truth):** {s.get('correct_answer', '—')}"
    )

    return (
        s["original_answer"],
        s["corrected_answer"],
        info_md,
        render_gauge(s["hallucination_score"]),
        render_summary_bar(),
    )


# ── Gradio UI ─────────────────────────────────────────────────────────────
with gr.Blocks(title="Self-Correcting LLM 데모") as demo:
    gr.Markdown(
        "# Self-Correcting LLM 데모\n"
        "### 환각 탐지 및 신뢰도 기반 재생성 (Hallucination Detection & Reliability-Controlled Re-generation)\n\n"
        "LLM이 답변을 생성할 때 내부 hidden states를 분석하여 환각(hallucination) 여부를 탐지하고,\n"
        "탐지 신호 강도에 따라 3단계 재생성 전략을 차등 적용합니다.\n\n"
        "아래 드롭다운에서 샘플 질문을 선택하면 파이프라인 동작을 확인할 수 있습니다.\n\n"
        "🟢 **LOW** — 그대로 출력 (환각 위험 낮음)  \n"
        "🟡 **MID** — 보수적 재샘플링 (top-p=0.7 조정)  \n"
        "🔴 **HIGH** — 완전 재생성 (Full Re-generation)"
    )

    with gr.Row():
        question_dd = gr.Dropdown(
            choices=_QUESTION_LIST,
            label="샘플 질문 선택",
            value=None,
            interactive=True,
            scale=3,
        )

    with gr.Row():
        with gr.Column(scale=1):
            gauge_plot   = gr.Plot(label="환각 점수 게이지")
            info_display = gr.Markdown(label="탐지 결과")
        with gr.Column(scale=2):
            orig_box = gr.Textbox(label="원본 답변 (환각 포함)", lines=4)
            corr_box = gr.Textbox(label="수정된 답변 (Corrected Answer)", lines=4)

    summary_plot = gr.Plot(label="전략별 실험 결과 요약")

    question_dd.change(
        fn=on_select,
        inputs=question_dd,
        outputs=[orig_box, corr_box, info_display, gauge_plot, summary_plot],
    )

    gr.Markdown(
        "---\n"
        "*LLaMA-3.1-8B 모델로 HaluEval QA 데이터셋에서 사전 계산된 결과입니다. "
        "전체 코드: [GitHub](https://github.com/uuyeong/self-correcting-llm)*"
    )


if __name__ == "__main__":
    demo.launch()
