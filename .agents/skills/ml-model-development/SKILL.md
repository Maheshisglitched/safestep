---
name: ml-model-development
description: >-
  Build reproducible baseline and improved machine learning models with proper validation
  splits, honest metrics, and a clean inference interface for backend integration.
  Use when training, evaluating, or packaging ML/AI models.
---

# ML Model Development

## Steps
1. **Choose Split & Metric First**: Match split strategy to the data (stratified K-fold, group split, or time-based split). Pick 1 primary metric aligned with the problem (F1, ROC-AUC, RMSE, MAE).
2. **Establish a Baseline**: Train a simple, fast baseline first (e.g., LogisticRegression, Ridge, or dummy predictor) and record its validation score.
3. **Build Leakage-Free Pipelines**: Wrap imputers, scalers, encoders, and models inside `sklearn.pipeline.Pipeline` or equivalent.
4. **Iterate with Fixed Seeds**: Compare 2–3 stronger candidates (e.g., RandomForest, HistGradientBoosting, LightGBM/XGBoost) using the exact same validation split.
5. **Inspect Errors**: Review confusion matrix, residuals, top false positives/negatives, and feature importances.
6. **Export Clean Inference API**: Save artifact locally (git-ignored) and expose a typed `predict(payload) -> dict` function with clear input validation.

## Verification
- Inference function runs end-to-end on a single sample payload and returns valid JSON-serializable types.
- All reported metrics come from actual validation runs — never estimates.
