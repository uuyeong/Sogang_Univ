---
title: Self-Correcting LLM Demo
emoji: 🧠
colorFrom: indigo
colorTo: pink
sdk: gradio
sdk_version: 6.15.0
python_version: '3.13'
app_file: app.py
pinned: false
license: mit
---

# Self-Correcting LLM Demo

**Hallucination Detection and Reliability-Controlled Re-generation via Internal Activation Analysis**

LLaMA-3.1-8B 모델의 내부 hidden states를 분석하여 환각(hallucination)을 탐지하고,
신호 강도에 따라 3단계 재생성 전략을 차등 적용합니다.

## 전략

| 신호 강도 | 조건 | 동작 |
|----------|------|------|
| 🟢 LOW  | score < 0.25 | 그대로 출력 (Pass-through) |
| 🟡 MID  | 0.25 ≤ score < 0.70 | 보수적 재샘플링 (top-p=0.7) |
| 🔴 HIGH | score ≥ 0.70 | 완전 재생성 (Full Regeneration) |

## 본 데모

HF Spaces 무료 CPU 플랜으로 운영되므로, 8B 모델 실시간 추론 대신
**사전 계산된 결과** (HaluEval 200 샘플)를 시각화합니다.

전체 코드: [GitHub](https://github.com/uuyeong/self-correcting-llm)
