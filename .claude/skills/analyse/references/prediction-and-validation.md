# Prediction and validation

> **If you read nothing else:** split along the axis the deployed model must generalise
> across; calibrate nothing on evaluation periods; use only inputs known at decision
> time; give baselines the same calibration as candidates; and set monitoring thresholds
> from the deployed model's own out-of-sample errors.

1. **Match the split to deployment.** Use forward chronological splits when predicting
   future outcomes, and entity/profile-grouped splits when scoring unseen units
   cross-sectionally (never let duplicate or identical profiles cross folds). On
   multi-step temporal targets, purge evaluation rows whose label horizon overlaps the
   training window; between non-chronological CV blocks where a test fold can precede a
   training fold, insert an embargo at least as long as the longest feature lag.
2. **Zero leakage into evaluation.** Fit feature encoders, imputers, hyperparameter picks,
   conformal/residual envelopes, and decision thresholds strictly on training/calibration
   folds — never compute weights, quantiles, or scaling constants over test periods.
3. **Decision-time inputs only.** Verify every predictor in a deployable model is
   available at the decision clock when the prediction runs. Realized target-period
   covariates (actual weather, post-entry activity) are diagnostic upper-bound comparators
   only; for forecasted exogenous inputs, perturb them or measure performance without
   them.
4. **Fair baselines.** Apply the candidate's exact filtering, lag window, and calibration
   recipe to simple historical baselines (such as recent averages or seasonal profiles). A
   degenerate or uncalibrated baseline row is an implementation bug, not a model win.
5. **Calibrate alerts from out-of-sample noise.** Size drift triggers and error buffers
   from the deployed model's own held-out residual distribution — not from training fit or
   an arbitrary round percentage.
