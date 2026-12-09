# Model card — CaptionGuard

Numbers come from `metrics/metrics.json` and the MLflow runs named below. Requirements and their evidence:
[requirements.md](requirements.md).

## 1. Model details

| | |
|---|---|
| Name | `captionguard` (MLflow registered model), served by alias `@champion` |
| Task | Binary text classification: is an English music description `human`- or `ai`-written? |
| Current model (v1) | Character n-gram (2–5) + word n-gram (1–2) TF-IDF, max 200k features, `min_df` 2 → logistic regression (C = 4) |
| Output | `p_ai` ∈ [0, 1] and `label`; the threshold (0.503) lives inside the model, chosen on a validation split so that FPR(human) ≤ 0.04 |
| Packaging | MLflow pyfunc (DataFrame with `text` → `p_ai`, `label`), so any version runs in the same API image |
| Lineage tags | `git_commit`, `dvc_data_md5`, `model_type`, `threshold`, test metrics, seed 42 |
| Owners | CaptionGuard team (3 students), MLOps course project, 2026 |

## 2. Intended use

- Help **dataset curators** and **catalogue operators** find music descriptions that are likely AI-written, so a
  person reviews them before they enter a training set or a catalogue.
- Input: one English description of a music clip, ≥ 15 words. Shorter texts are refused (`422`).
- The output is a **flag for review**. A human makes the decision; the review result goes back through `/feedback`.

## 3. Out-of-scope use

- Deciding alone: deleting content, banning accounts, or any penalty for a writer.
- Judging whether a person cheated (school work, competitions, contracts).
- Non-English text, lyrics, audio, or descriptions of things other than music.
- Naming which generator wrote a text.
- Texts under 15 words (refused by the API).

## 4. Training data

| Set | Source | License | Use |
|---|---|---|---|
| LP-MusicCaps-MC | `seungheondoh/LP-MusicCaps-MC` (HF, pinned revision) | MIT | Train / test. Human = `caption_ground_truth`; AI = one of `caption_writing`, `caption_summary`, `caption_paraphrase` per clip (seeded). `caption_attribute_prediction` is never used |
| Song Describer, train tracks | `seungheondoh/eval-song_describer` | CC BY-SA 4.0 (upstream) | **Only** in the S4 retrain (`train.extra_sets: [s4_sdd_train]`) |

- Train split: 5,303 texts (2,641 human, 2,662 ai) from 2,663 clips. Split **by clip (`ytid`)**, never by row: the
  same clip has a human and an AI caption, so a row split would leak.
- One AI caption per clip keeps the classes balanced. Texts under 15 words are dropped.
- No personal data. Sources, revisions and licenses: `data/MANIFEST.yaml`. Data is DVC-tracked, not in git.

## 5. Evaluation data

| Set | Size | Label | What it tests |
|---|---|---|---|
| LP-MC test split | 5,712 (2,854 human, 2,858 ai) | both | In-distribution quality, quality gate |
| S2: LP-MusicCaps-MSD sample | 5,000 | ai | Same generator, new music (topic drift) |
| S3: ConceptCaps test | 3,215 | ai | A new generator (Llama-3.1-8B tuned on MusicCaps style) |
| S4: Song Describer held-out tracks | 131 | human | New human writers (crowdsourced) |

No clip of the test split is in the train split (`ytid_overlap` = 0, checked by the gate and the contract tests).

## 6. Metrics, including slices

Primary metrics: F1 of the `ai` class, **false-positive rate on human text** (FPR, the main harm), ROC-AUC.

| | v1 (champion) | v1 + S4 retrain | Length-only baseline |
|---|---|---|---|
| F1(ai), LP-MC test | **0.991** | 0.989 | 0.659 |
| FPR(human), LP-MC test | **0.017** | 0.005 | — |
| ROC-AUC | 0.9997 | 0.9997 | 0.690 |
| FPR, 15–29 words (n = 187) | **0.112** | 0.027 | — |
| FPR, 30–49 words (n = 1,338) | 0.019 | 0.007 | — |
| FPR, 50+ words (n = 1,329) | 0.002 | 0.001 | — |
| Recall, `caption_writing` / `summary` / `paraphrase` | 0.999 / 0.996 / 1.000 | 0.996 / 0.956 / 0.993 | — |
| S2 recall (new music) | 0.996 | 0.878 | — |
| S3 recall (new generator) | 1.000 | 0.997 | — |
| **S4 FPR (new human writers)** | **0.695** | **0.046** | — |

Quality gate (CD and retrain stop if any fails): F1(ai) ≥ 0.90, FPR(human) ≤ 0.05, F1 ≥ baseline + 0.10, no clip
overlap. v1 passes. The v1 metrics were reproduced exactly by a fresh training run (NFR-07).

MLflow runs: v1 `4a0f5344…` (registered v4, same metrics as `b2e6f1a2…`), v1 + S4 `d30baf73…` (v3) and `1e351cf7…`
(v5, the prod retrain of 2026-12-09, same metrics as v3).

## 7. Limitations

- **Short texts.** FPR on 15–29-word human texts is 0.112, six times the overall rate. Short human captions are
  flagged more often. The gate only checks the overall FPR.
- **New human writing styles.** Song Describer captions (crowdsourced, more casual) are flagged as AI 69.5 % of the
  time. The model learned "LP-MC human style" more than "human". The S4 retrain fixes this (0.046) but costs S2 recall
  (0.996 → 0.878).
- **Style, not origin.** TF-IDF n-grams capture wording and punctuation habits. A generator prompted to imitate
  human captions, or a human who writes like the LLM captions, can fool it.
- **English music descriptions only**, from a small number of sources. The AI captions come mostly from one
  generator family (the LP-MusicCaps LLM pipeline); S3 shows one other generator is caught, which does not prove
  that every generator is.
- `p_ai` is a model score, not a calibrated probability of authorship.

## 8. Ethical considerations and harms

- **False accusation of human writers** is the main harm: a person's work is flagged as machine-written. This is
  why FPR(human) is a gate, why the threshold keeps validation FPR ≤ 0.04, why FPR is reported per slice, and why the
  system only flags for review.
- Groups that write differently from the training data (non-native English writers, short or informal
  descriptions, crowdsourced writers as in S4) are flagged more often. The S4 scenario measures exactly this.
- **Stored inputs.** Every text sent to the API is stored in the prediction store (Postgres) for feedback and drift
  checks, and is included in backups. Texts are never written to logs. Users must not send personal data; there is
  no automatic deletion yet.
- Training data is public, licensed and contains no personal data.

## 9. Monitoring and retraining

- **Live metrics** (Prometheus, Grafana dashboard *CaptionGuard*): latency, errors, throughput, label distribution,
  `p_ai` and input length distributions, pods, model version.
- **Live accuracy:** curators send true labels to `/feedback`; accuracy over the last 200 labelled predictions of
  the served version (needs ≥ 50 labels). Alert **LowLiveAccuracy** below 0.85.
- **Drift:** a CronJob compares 6 style features of the last 500 texts with the training data (Evidently, K-S test).
  Alert **DataDrift** when more than half of the features drift. Reports in MLflow experiment `captionguard-drift`.
- **Policy** ([runbook](runbook.md)): drift alone (S2, S3) → do not retrain. Accuracy drops on human text (S4) →
  `retrain.yml` with `s4_sdd_train` → gate → a team member approves the `production` environment → `@candidate`
  becomes `@champion`, the old one `@previous`. Rollback: alias back to `@previous`, or `kubectl rollout undo`.

## 10. Version history

| Model | PR | What changed | Status |
|---|---|---|---|
| baseline | #3 | Logistic regression on word count only | Trained with every run, reference for the gate |
| v1 | #3, re-run in #15 | TF-IDF + logistic regression on LP-MC | Champion; the re-run gave identical metrics |
| v1 + S4 | #7 | v1 + Song Describer train tracks | Passes the gate. Promoted on prod by the retrain workflow on 2026-12-09 (MLflow v5), then rolled back to v4 so the demo starts from v1 |
| v3 (weak) | branch `demo/red-gate` | 20 character features, 5 % of the clips | Shows a red gate; never registered |
| v2 (transformer) | — | DistilBERT / MiniLM | Not built (optional) |

## 11. EU AI Act and risk summary

Our reasoned assessment; we are not lawyers.

- **Not prohibited** (Article 5) and **not high-risk**: detecting AI-written music descriptions for dataset and
  catalogue curation is not in Annex III (no employment, education, credit, law enforcement or similar decisions
  about people) and is not a safety component of a product under Annex I. → **Minimal risk**; no mandatory
  obligations beyond AI literacy (Article 4).
- **Context, Article 50** (transparency, applicable since 2 August 2026): providers of generative AI systems must
  mark synthetic content in a machine-readable way. CaptionGuard is not a generative system and has no Article 50
  duty; it helps curators where content arrives without such marking.
- **It would become high-risk** if used to make decisions about people, for example grading students' writing
  (Annex III, education). That use is out of scope (section 3).
- **Mitigations:** a human reviews every flag; no automatic penalties; FPR(human) is a release gate and is monitored
  live; per-slice FPR is reported; drift and accuracy alerts with a runbook; every model version is traceable to
  code, data and metrics; rollback in under 2 minutes.
