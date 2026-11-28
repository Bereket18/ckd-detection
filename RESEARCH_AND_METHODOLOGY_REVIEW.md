# RESEARCH AND METHODOLOGY REVIEW — EthioCKD-Agent

**Date:** 2026-11-28
**Scope:** datasets, preprocessing, model selection, evaluation, explainability, imaging, text, multimodal fusion, federated learning, reproducibility, ethics, and novelty.
**Stance:** adversarial review. The goal is to find what the evidence cannot support, not to defend the project.

**Labels:** VERIFIED (reproduced or read from the generating artifact), PROVISIONAL (reported earlier, not reproducible now), SIMULATION (local simulation), NOT VERIFIED (no evidence), PLANNED (future).

---

## Evidence pipeline

```mermaid
flowchart LR
    Q["Claim / research question"] --> D["Dataset and sampling frame"]
    D --> P["Preprocessing and split"]
    P --> S["Model selection and tuning"]
    S --> E["Evaluation: discrimination,<br/>calibration, subgroups"]
    E --> X["Explanation and human factors"]
    X --> V{"Does the evidence<br/>support the claim?"}
    V -->|"yes"| K["Supported, with stated scope"]
    V -->|"no"| N["Not supported / negative result"]
    V -->|"unknown"| U["NOT VERIFIED — say so"]
```

## 1. Research claim audit

| Claim in project material | Evidence | Verdict |
|---|---|---|
| "97.50% accuracy, 100% recall on held-out test" | Saved random forest reproduces exactly on the 80-row split | **VERIFIED for this split**; not a population estimate |
| "Explainable: every prediction includes top-3 drivers and direction" | API and CLI return signed SHAP drivers; sign tests exist | **VERIFIED as implemented** |
| "Federated learning 98.75% vs 100% centralized" | Script compares logistic regression on the same split, 3 simulated clients | **VERIFIED as a simulation**; not multi-site evidence |
| "Imaging classifier 83.9%" | Earlier run, pre-fix; current script defaults to 8 epochs, dataset not present in CI | **PROVISIONAL** |
| "Multimodal fusion 88.75%" | Earlier run; synthetic label-consistent pairing | **PROVISIONAL and not clinical multimodal evidence** |
| "Built for Ethiopian CKD screening" | No Ethiopian data; `ethiopian` spec is an empty placeholder | **NOT VERIFIED** |
| "Leakage bug fixed" | Preprocessor fit after split; tests guard the order | **VERIFIED** |
| "SHAP sign bug fixed" | Regression tests assert sign fidelity | **VERIFIED** |
| "Calibrated probability" | No calibration; score is tree-vote fraction; model card discloses | **NOT CLAIMED but often misread** |
| "Clinically validated" | No prospective study, no clinician review, no regulatory review | **NOT VERIFIED — must not be claimed** |

**Bottom line:** the engineering claims are largely verifiable. The clinical and multimodal claims are not. The project is honest about most of this in its own documents, but the headline framing ("Ethiopian", "multimodal", "federated") invites over-reading.

---

## 2. Dataset review

### 2.1 UCI CKD

**VERIFIED facts**
- 400 rows, 26 columns including `id` and `class`; 24 model features.
- Class balance: 250 `ckd`, 150 `notckd`.
- Missingness: 0% to 38% depending on column; `rbc` 38.0%, `rc` 32.5%, `wc` 26.2%, `pot` 22.0%, `sod` 21.8%, `pcv` 17.5%.
- Public, anonymised, CC BY 4.0, committed as `data/raw/uci_ckd.csv`.
- Source: Rubini, Soundarapandian & Eswaran (2015), UCI ML Repository.

**Strengths**
- Real clinical/lab features, not toy data.
- Missingness is realistic enough to force an explicit imputation policy.
- Small enough to inspect and reproduce on a laptop.
- The leakage fix is meaningful because the dataset is small enough for leakage to inflate results dramatically.

**Weaknesses**
- **n=400.** The test set is 80 rows; 95% Wilson intervals are wide (accuracy 91.3–99.3, specificity 78.7–98.2).
- **Single source, single era, unclear sampling frame.** No information on how patients were selected, comorbidity mix, or setting.
- **No ethnicity, region, language, or socioeconomic variables.** Cannot support an Ethiopian-specific claim.
- **No patient identifiers or longitudinal structure.** Cannot study progression or repeat measurements.
- **Label provenance is not documented in this repo.** "ckd" vs "notckd" is treated as ground truth; adjudication is unknown.
- **Missingness is not random by construction.** Imputing with the training median/mode assumes a mechanism that is not tested.
- **UCI is a saturated benchmark.** High 90s accuracy is common; it is not evidence of a useful screening system.

### 2.2 St. Paul's / Ethiopian data

- The source paper (Debal & Sitote, 2022, *Journal of Big Data*) reports 1,718 records and 19 features collected 2018–2019.
- The repository says a request was sent; **no data is present**.
- `src/data/datasets.py` has an `ethiopian` `DatasetSpec` with an empty `column_map`; it is a placeholder, not an ingestion path.
- **Verdict: NOT VERIFIED.** No Ethiopian result exists. The intended-use statement must say UCI-only until this changes.

### 2.3 Kaggle CT kidney dataset

- ~12,446 images across Cyst (3,709), Normal (5,077), Stone (1,377), Tumor (2,283).
- **These are kidney CT abnormality classes, not CKD stages or CKD labels.** A model that distinguishes cyst/stone/tumour/normal is not a CKD screening model.
- The split is random **by image**, not by patient. If a patient contributes multiple images, train/test leakage is possible. The dataset metadata needed to group by patient is not used.
- The current script defaults to 8 epochs; the README describes 3 epochs for the 83.9% run. The exact run is **PROVISIONAL** and not reproducible from the committed state.
- **Verdict: unsuitable as evidence for CKD detection.** It can support a separate "kidney abnormality classification" experiment with patient-level splitting.

### 2.4 Text data

- `generate_synthetic_notes` builds a sentence from the raw tabular values for each row, skipping missing values.
- It is explicitly documented as a proxy, not a real note.
- A TF-IDF model trained on labels/values can learn the label directly; performance would be circular.
- **Verdict: not clinical text evidence.** Keep it as a pipeline test or remove it from the research narrative.

---

## 3. Preprocessing and leakage

**VERIFIED**
- Stage 1 (`encode_tabular`) is row-independent: target cleaning and binary mapping.
- Stage 2 (`TabularPreprocessor`) learns numeric medians, binary modes, and scaler mean/std.
- `prepare_tabular` performs encode → stratified split (80/20, seed 42) → fit on train only → transform both.
- The preprocessor is saved with the model, so inference cannot silently re-implement a different transform.
- A regression test asserts the fit/split order.

**Strengths**
- The leakage bug (AUDIT P0-3) is genuinely fixed, and the fix is structural, not a one-off patch.
- Binary mapping handles the messy `appet` vocabulary and whitespace artifacts.
- `keep_empty_features=True` prevents a fully-missing column from changing the feature count.

**Remaining methodological issues**
1. **Single split.** No repeated splits or nested CV; the reported test metrics have no split-to-split variance estimate beyond the binomial Wilson interval.
2. **Imputation is deterministic and population-level.** No multiple imputation, no missingness indicator, no sensitivity analysis. The all-null HIGH bug is the extreme case.
3. **Scaling after median imputation** is reasonable, but the scaler's mean/std are influenced by imputed values; this is documented, not validated.
4. **No missingness mechanism analysis.** If missingness correlates with CKD severity, median imputation can bias both directions.
5. **Binary imputation with the mode** can create a false "normal" answer; the service reports imputation count, but the model does not know the value was imputed.
6. **No feature selection or collinearity analysis.** 24 features on 320 training rows is a high-dimensional setting for some model families.
7. **No data versioning beyond the committed CSV.** A changed CSV would silently change metrics.

---

## 4. Model selection and tuning

**VERIFIED**
- Candidates: logistic regression, random forest, XGBoost.
- Selection: 5-fold cross-validated accuracy on the training split.
- Tuning: `GridSearchCV` with `scoring="recall"` on the selected candidate.
- Winner: random forest, 100 trees, `max_depth=3`.
- Recall gate: `MIN_ACCEPTABLE_RECALL = 0.90`; training refuses to overwrite the saved model below it.

**Strengths**
- Recall-oriented tuning matches a screening use case where false negatives are costly.
- The gate prevents a silent regression on retrain.
- The candidate comparison is documented and reproducible.

**Weaknesses**
1. **Selection metric mismatch.** Candidates are selected on accuracy, then tuned on recall. A model with slightly lower accuracy but better recall could be missed. The choice is defensible for a prototype but should be justified or changed to a clinically weighted metric.
2. **No nested CV.** The same 5-fold CV is used for selection and tuning; the CV score is optimistically biased. The held-out test is untouched, which limits the damage, but the selection process is not unbiased.
3. **No repeated CV or seed sweep.** One seed (42) gives no sense of model-selection stability.
4. **Hyperparameter grid is small.** `max_depth=3` wins; deeper trees may not be explored enough to know whether the constraint is real or an artifact of the grid.
5. **Class imbalance is handled by the default classifier weighting, not explicitly.** The dataset is 62.5% CKD; the test set is 50/30. No class-weight or threshold optimization was performed beyond the recall scorer.
6. **No cost-sensitive analysis.** A false negative and a false positive are not assigned utilities; the 0.5 threshold is arbitrary.
7. **No model comparison on the test set.** Only the winner is evaluated on test; the other candidates' test performance is unknown, so "the winner is best" is a CV claim, not a test claim.

---

## 5. Evaluation

**VERIFIED**
- Accuracy, precision, recall, specificity, F1, AUC-ROC, Brier score, confusion matrix.
- Wilson 95% intervals for accuracy, recall, precision, specificity.
- Threshold sweep at 0.1–0.9, with false-negative/false-positive counts.
- Metrics written to `tabular_metrics.json` and appended to `metrics_history.jsonl` with provenance.
- `MODEL_CARD.md` is generated from the metrics file.

**Strengths**
- Reporting confidence intervals at n=80 is the right instinct.
- Brier score is a better small-sample calibration summary than a 10-bin reliability diagram.
- The threshold sweep makes the recall/specificity trade-off visible.
- Provenance records dataset list, feature mode, row counts, and feature columns.

**Weaknesses**
1. **No calibration curve or calibration intercept/slope.** Brier conflates calibration and discrimination; the model card says so, but a reader still cannot see whether high scores are overconfident.
2. **No decision-curve analysis.** The clinical utility of the band is unquantified.
3. **No net reclassification or benefit analysis** against a simple baseline (e.g., "refer everyone with hypertension/diabetes").
4. **No external test.** All intervals are internal.
5. **Threshold sweep is exploratory and measured on the test set.** It is not used for deployment, but repeated looks at the test set can bias informal conclusions.
6. **Risk-band bounds are a judgement call**, not fitted or validated; they are documented as such.
7. **No subgroup metrics.** Sex, age bands, and comorbidity subgroups are not reported.
8. **No repeated evaluation across seeds/splits.** The confusion matrix is one draw.
9. **No comparison to a simple clinical rule.** A screening tool must beat "refer if diabetic/hypertensive" to be interesting; that comparison is absent.
10. **Test prevalence (62.5%) may not match the target population.** Positive predictive value is prevalence-dependent; the reported precision will not transfer.

---

## 6. Explainability review

**VERIFIED**
- Explainer dispatch: `LinearExplainer` for linear models, `TreeExplainer` for tree models, `KernelExplainer` otherwise.
- Sign fidelity: positive impact = raises CKD risk; negative = lowers; tests assert the sentence matches the sign.
- Top-3 drivers returned by API and CLI.
- SHAP background saved as an artifact.
- SHAP calls serialised by a lock.

**Strengths**
- The original catastrophic bug (explaining the wrong direction) is fixed and tested.
- The explainer/model compatibility bug is fixed by capability dispatch.
- Explanations are part of the product, not an afterthought.

**Weaknesses**
1. **No faithfulness evaluation.** SHAP values are assumed to reflect model behaviour; deletion/insertion or permutation tests are absent.
2. **No global explanation.** A patient sees local drivers; a clinician cannot see model-wide behaviour.
3. **No human-comprehension study.** We do not know whether "haemoglobin raises risk by 0.08" means anything to a patient.
4. **Imputed features can dominate.** If a value was imputed, its SHAP contribution is still shown; this can mislead.
5. **Scaled-space values.** Drivers are computed on the transformed row; the API returns the impact, not the raw value, which is correct but easy to misread.
6. **Correlated features.** SHAP attributions split credit among correlated features; the top-3 can be unstable.
7. **No uncertainty on the explanation.** A single background sample and one model produce one attribution.
8. **Causality.** The documentation should say plainly: SHAP is associative, not causal, and does not tell a patient what will happen if they change a value.
9. **KernelExplainer cost.** If a non-tree model wins later, latency and variance become a problem; there is no performance budget.

---

## 7. Imaging review

**VERIFIED**
- ResNet-18 transfer learning, class-weighted loss, train/val/test ImageFolder loaders.
- A class-imbalance bug was found and fixed (tumour recall improved).
- The model is not used by the API.

**Weaknesses**
1. **Wrong clinical target.** CT cyst/stone/tumour/normal is not CKD. The result cannot be presented as CKD detection.
2. **Image-level split, not patient-level.** Potential leakage if multiple images per patient; the loader does not group by patient.
3. **No external validation.** Same dataset, random split.
4. **Provisional number.** 83.9% is from a pre-fix run; the current 8-epoch default differs from the README's 3-epoch description.
5. **No lesion-level or slice-level analysis.** A whole-image label is a weak proxy for a radiological finding.
6. **No calibration, subgroup, or failure analysis.**
7. **No radiologist review** of errors or dataset labels.

**Verdict:** a useful engineering exercise, not evidence for the CKD product.

---

## 8. Text review

**VERIFIED**
- Synthetic notes are generated from raw tabular values, skipping missing values.
- TF-IDF encoding; a small model is trained.
- 3 tests cover the text module.

**Weaknesses**
1. **Circularity.** The note is generated from the same features used to predict the label; the text model can recover the label from the note without learning clinical language.
2. **No real clinical text.** No de-identification, no Amharic, no note structure, no negation, no temporality.
3. **No clinical NLP evaluation.** No entity extraction, no readability, no clinician review.
4. **Privacy risk if real notes are added later.** The current code has no de-identification pipeline.

**Verdict:** remove from the clinical narrative. It is a plumbing test.

---

## 9. Multimodal fusion review

**VERIFIED**
- Fusion combines a tabular MLP, a ResNet-18 image encoder, and TF-IDF text.
- Pairing is label-consistent synthetic: a tabular row is matched to an image of a compatible class, not the same patient.
- Train pairing seed 42; test pairing seed 43 (independent).
- Fusion accuracy 88.75%, below the 97.5% tabular baseline.
- The negative result is documented.

**Strengths**
- The project does not hide that fusion loses.
- The independent test pairing is a thoughtful attempt to avoid pairing leakage.

**Weaknesses**
1. **The pairing is not patient-level.** The experiment tests whether a model can combine a tabular signal with a class-correlated image; it cannot estimate multimodal clinical benefit.
2. **The image label space is not CKD.** The fused label is CKD, but the image classes are cyst/stone/tumour/normal. The mapping is a proxy at best.
3. **Text is synthetic and label-derived.** Another circular channel.
4. **No ablation by modality.** The 88.75% number does not isolate what each modality contributes.
5. **No missing-modality evaluation.** Real multimodal systems must handle a missing image or note; this one assumes all three.
6. **No patient-level split.** Same concern as imaging.
7. **The negative result is expected** under synthetic pairing; repeating it without changing the design would add no knowledge.

**Verdict:** a negative engineering result. Do not call it multimodal CKD detection.

---

## 10. Federated learning review

**VERIFIED**
- Flower FedAvg simulation, 3 clients, 10 rounds, 1 local epoch.
- Training data randomly partitioned into disjoint shards (IID, equal size).
- Same held-out test set for all clients.
- Participation accounting reports client shortfalls.
- Comparison is logistic regression federated vs logistic regression centralized on the same split: 98.75% vs 100%.

**Strengths**
- The like-for-like model comparison fixes an earlier apples-to-oranges claim (federated logistic vs random forest).
- Participation accounting is unusually honest; it catches rounds where clients failed.
- The simulation is clearly labelled.

**Weaknesses**
1. **Not a real federation.** One machine, one process, no network, no site governance.
2. **IID partitions.** Real hospitals are non-IID; the simulation explicitly avoids this because 320 rows are too few.
3. **No privacy mechanism.** No DP, no secure aggregation, no threat model. "Federated" here means "distributed training", not "private".
4. **No client drift, straggler, or adversarial client analysis.**
5. **Single run, no seed sweep.** 98.75% vs 100% is a one-draw difference of one patient; the uncertainty is not reported for the federated side.
6. **No communication or resource accounting.**
7. **Hardcoded `C:\Temp` and `num_cpus=2`** make the run machine-specific.

**Verdict:** a simulation worth keeping as a teaching/engineering artifact, not evidence of federated clinical utility.

---

## 11. Reproducibility review

**Strengths**
- Python 3.11 pinned; direct dependencies pinned with `==`.
- Seed 42; stratified split.
- Metrics and provenance written to disk.
- Model card generated from metrics.
- 242 tests; CI runs on every push/PR.
- UCI CSV committed, so tests and training do not need a download.

**Gaps**
1. **Artifacts are gitignored.** A clean checkout cannot serve the API; it must train first.
2. **No full lockfile or hashes.** Transitive dependencies can drift.
3. **No model manifest** tying code commit, data hash, metrics, and artifact hashes.
4. **Imaging/fusion are not reproducible** without the Kaggle dataset and the exact prior run state.
5. **Text is synthetic but deterministic?** No seed is stated for note generation; check and document.
6. **Federated run is resource-sensitive** (Ray, paging file); the same command can produce different participation.
7. **No CI job for the serving path or API.**
8. **No environment capture** (OS, CPU, library build) beyond Python version.
9. **No artifact checksum verification at load time.** The service computes hashes for `/model` but does not verify them against a manifest.

---

## 12. Ethics and governance review

| Issue | Status | Action |
|---|---|---|
| Informed consent | Not implemented | Plain-language consent before any real patient use |
| Data minimisation | Good by default (no persistence), but not documented as policy | Write it down; enforce in code |
| De-identification | Not applicable to UCI; absent for future text/EHR | Build before ingesting real notes |
| Equity / language | Amharic copy existed in the removed frontend; not in the current product | Restore in the replacement; test comprehension |
| Clinical oversight | No clinician review documented | Establish an advisory review before pilot |
| Regulatory status | Research prototype, not a device | Do not claim diagnostic use; define intended use |
| Security | No auth, no audit, no rate limits | Fix before any real deployment |
| Adverse events | No reporting path | Add to pilot protocol |
| Data retention | No policy | Define and implement |
| Community engagement | Not documented | Involve target users in design and evaluation |

---

## 13. Novelty assessment

**What is not novel**
- Applying random forests/XGBoost to UCI CKD.
- Using SHAP for tabular clinical models.
- Simulating FedAvg with Flower.
- Combining tabular, image, and text embeddings.
- A patient-facing risk band.

**What could be novel, if done rigorously**
1. **Evidence-aware abstention for low-resource CKD screening.** A clinically grounded minimum-data policy, evaluated for safety and utility, is more useful than another accuracy point.
2. **Calibration and fairness under distribution shift from UCI to Ethiopian data.** This is a real, publishable question if the data is obtained.
3. **Comprehension of explainable risk in English and Amharic.** A mixed-methods study of whether SHAP-based explanations change understanding and follow-through.
4. **Federated learning under realistic non-IID and privacy budgets for CKD.** Only with multiple real sites and a DP utility analysis.
5. **Paired multimodal CKD data.** Only with genuinely paired modalities and a clinical question where imaging adds information.

**What the current repository contributes**
- A carefully engineered, honest prototype.
- A documented negative result for synthetic fusion.
- A reproducible baseline and a model card.
- A case study in fixing leakage and explanation-sign bugs.

That is a legitimate engineering portfolio contribution. It is **not** a novel clinical method, and it should not be presented as one.

---

## 14. Recommended studies

### Study 1 — External validation (highest priority)
- **Question:** Does the frozen UCI model discriminate and calibrate CKD in the St. Paul's population?
- **Design:** Prospective or retrospective external validation; pre-registered primary metric (e.g., AUC and calibration slope); report sensitivity at a fixed threshold, specificity, PPV/NPV at local prevalence, subgroups, decision curve.
- **Data:** St. Paul's 1,718 records, 19 features.
- **Analysis:** No tuning on external data; bootstrap CIs; calibration plot; sensitivity analyses for missing features.
- **Output:** A standalone external-validation report, positive or negative.

### Study 2 — Evidence policy and abstention
- **Question:** What is the minimum data set for a clinically useful and safe screen?
- **Design:** Simulate missingness patterns on UCI; measure band stability and error rates as a function of provided fields; elicit clinician thresholds; pre-register the policy; test on external data.
- **Output:** A documented policy with performance curves, not a single arbitrary cutoff.

### Study 3 — Calibration and decision curves
- **Question:** Does calibration improve net benefit over the uncalibrated tree vote?
- **Design:** Nested CV; isotonic vs Platt vs uncalibrated; decision-curve analysis across threshold probabilities; report Brier decomposition.
- **Output:** A model card section with calibration and net benefit.

### Study 4 — Fairness and distribution shift
- **Question:** Are there subgroup or prevalence-related harms?
- **Design:** Subgroup metrics where variables exist; simulated prevalence shift; missingness shift; report harms and mitigations.
- **Output:** Fairness report; explicit "unknown" where data is absent.

### Study 5 — Explanation comprehension
- **Question:** Do patients understand the result and the explanation, and does it change intended follow-up appropriately?
- **Design:** Mixed-methods, pre-registered; English and Amharic; compare band-only vs band+SHAP vs band+plain-language; measure comprehension, trust, false reassurance, and follow-through intention.
- **Output:** A human-centred evaluation, including negative findings.

### Study 6 — Federated privacy-utility
- **Question:** What utility is lost under a stated DP budget and non-IID partitions?
- **Design:** Multi-site or realistic simulation; DP-SGD; secure aggregation; report ε, utility, communication, and failure modes.
- **Output:** A privacy-utility frontier, not a single accuracy.

### Study 7 — Paired multimodal
- **Question:** Does imaging add information beyond tabular data for a defined clinical task?
- **Design:** Patient-level paired data; ablation; missing-modality analysis; pre-registered endpoint.
- **Output:** A credible multimodal result or a clear negative.

---

## 15. Reporting guidance

Until the studies above exist:

- Say **"UCI-only, 80-row held-out test"** in the same sentence as any metric.
- Say **"tree-vote fraction, not a calibrated probability"** wherever the score appears.
- Say **"simulation"** for federated results, every time.
- Say **"synthetic pairing; negative result"** for fusion, every time.
- Say **"kidney CT abnormality classification, not CKD"** for imaging.
- Never say **"clinically validated"**, **"diagnoses CKD"**, **"works in Ethiopia"**, or **"multimodal AI"** without qualification.
- Publish negative results alongside positive ones.

---

## 16. Conclusion

The project's methodological core is better than its headline. The leakage fix, sign-fidelity fix, confidence intervals, provenance, and negative-result reporting are genuine. But the evidence base is one small public dataset, the clinical claim is unvalidated, the imaging/text/fusion work does not measure what the headline implies, and the federated work is a simulation.

The most valuable next research step is not a bigger model. It is **external validation plus an evidence policy plus calibration**, reported honestly. If those fail, the project should say so.
