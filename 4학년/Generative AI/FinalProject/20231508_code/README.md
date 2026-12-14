# Self-Correcting LLM
**내부 활성화 기반 환각 탐지와 신뢰도-제어 재생성**
**Self-Correcting LLM: Hallucination Detection and Reliability-Controlled Re-generation via Internal Activation Analysis**

*서강대학교 Generative AI (ANT5010/AATG010) Final Project — 강유영 (20231508)*

---

## 라이브 데모

👉 **https://huggingface.co/spaces/uuyeong/self-correcting-llm-demo**

HuggingFace Spaces 무료 CPU 플랜으로 배포된 Gradio 데모이며, 사전 계산된
LLaMA-3.1-8B 결과를 시각화합니다.

### 데모 실행 화면

![Self-Correcting LLM Demo Screenshot](assets/demo_screenshot.png)

---

## 프로젝트 개요

LLM이 답변을 생성할 때 발생하는 **환각(hallucination)**을 모델 내부 신호로
탐지하고, 신호 강도에 따라 비용을 차등 지출하는 자가 수정(self-correcting)
파이프라인을 제안합니다.

1. 생성 중 layer별 **hidden state** 추출
2. **Probing Classifier**로 환각 신호 탐지 (LogisticRegression)
3. 신호 강도에 따른 **3단계 적응형 재생성 전략** 적용

### 핵심 아이디어 — 3단계 적응형 라우팅

| 신호 강도 | 조건 | 동작 |
|----------|------|------|
| 🟢 **LOW**  | score < 0.25 | 그대로 출력 (Pass-through, 추가 비용 0) |
| 🟡 **MID**  | 0.25 ≤ score < 0.70 | 보수적 재샘플링 (MID-A: top-p=0.7) |
| 🔴 **HIGH** | score ≥ 0.70 | 완전 재생성 (Full Regeneration) |

### 핵심 결과 (HaluEval QA 200쌍 평가)

| 방법 | Accuracy | Tokens | Latency | Efficiency |
|------|---------:|-------:|--------:|-----------:|
| No Detection | 0.140 | 0 | 0 ms | — |
| Always Regen | **0.410** | 128.7 | 10,725 ms | 2.97×10⁻⁷ |
| **Ours (3-tier)** | 0.305 | **79.8** | **6,648 ms** | **5.75×10⁻⁷** |

> 단순 정확도가 아닌 **비용–정확도 Pareto trade-off** 위에서 제안 기법은
> 전체 재생성 대비 토큰 비용·지연을 38% 절감하면서 **효율을 1.94× 개선**합니다.

---

## 사용 모델

| 역할 | 모델 |
|------|------|
| Primary (대형) | `meta-llama/Llama-3.1-8B-Instruct` |
| 비교용 (소형, Exp 4) | `meta-llama/Llama-3.2-3B-Instruct` |

---

## 프로젝트 구조

```
self-correcting-llm/
├── config.py                  # 전역 설정 (모델, 임계값, 경로)
├── requirements.txt
├── src/
│   ├── data/dataset_loader.py        # TruthfulQA / HaluEval / PopQA 로더
│   ├── models/
│   │   ├── llm_wrapper.py            # Hidden states 추출 + 생성
│   │   └── probing_classifier.py     # Per-layer LogisticRegression probe
│   ├── pipeline/
│   │   ├── hallucination_detector.py # Score → LOW/MID/HIGH 라우팅
│   │   └── regeneration_strategy.py  # 3단계 전략 실행
│   └── visualization/plots.py        # 모든 figure (heatmap, t-SNE, bar chart)
├── experiments/
│   ├── exp1_layer_analysis.py        # 실험 1: Layer별 AUROC 분석
│   ├── exp2_strategy_comparison.py   # 실험 2: 3단계 전략 비교
│   ├── exp3_mid_strategy.py          # 실험 3: MID-A vs MID-B (DoLa)
│   ├── exp4_model_size.py            # 실험 4: 3B vs 8B + t-SNE
│   ├── exp5_domain_analysis.py       # 실험 5: 도메인별 분석
│   └── exp6_baseline_comparison.py   # 실험 6: 종합 baseline 비교
├── notebooks/
│   └── full_pipeline_demo.ipynb      # 6개 실험 end-to-end 재현 노트북 (제출용)
├── demo/                             # 로컬 Gradio 데모
├── huggingface_space/                # HF Spaces 배포 패키지
└── results/                          # JSON + figures (사전 계산 결과)
```

---

## 설치 및 실행 (Google Colab Pro, A100 권장)

```python
# 1. 레포 클론
!git clone https://github.com/uuyeong/self-correcting-llm.git
%cd self-correcting-llm

# 2. 의존성 설치
!pip install -r requirements.txt

# 3. HuggingFace 로그인 (LLaMA 가중치 접근용)
from huggingface_hub import login
login(token="YOUR_HF_TOKEN")
```

가장 간단한 재현 방법은 **`notebooks/full_pipeline_demo.ipynb`** 을 Colab에서
처음부터 실행하는 것입니다 (6개 실험 end-to-end).

---

## 실험 개별 실행

```bash
python experiments/exp1_layer_analysis.py        # Layer-wise AUROC 분석
# ⚠️ 위 결과로 config.BEST_LAYER 값을 업데이트 후 다음 단계 진행
python experiments/exp2_strategy_comparison.py   # 3단계 전략 비교
python experiments/exp3_mid_strategy.py          # MID-A vs MID-B
python experiments/exp4_model_size.py            # 3B vs 8B
python experiments/exp5_domain_analysis.py       # 도메인별 분석
python experiments/exp6_baseline_comparison.py   # Baseline 종합 비교
```

모든 결과는 `results/` (JSON), figure는 `results/figures/` (PDF)에 저장됩니다.
Hidden state는 `HS_CACHE` 환경변수로 지정한 디렉토리(권장: Google Drive)에 캐싱되어,
재실행 시 추출 단계를 생략합니다.

---

## 데이터셋

| 데이터셋 | 크기 | 용도 | 출처 |
|---------|------|------|------|
| TruthfulQA | 817 | Probing classifier 학습·평가 | HuggingFace |
| HaluEval QA | 10,000 (200 사용) | 환각 탐지 평가 | GitHub |
| PopQA | 2,000 subset | 도메인 분석 (Exp 5) | HuggingFace |

**HaluEval**은 [공식 GitHub](https://github.com/RUCAIBox/HaluEval)에서 수동
다운로드 후, `config.py`의 `HALUEVAL_PATH` 또는 `HALUEVAL_PATH` 환경변수로
경로를 지정해야 합니다.
