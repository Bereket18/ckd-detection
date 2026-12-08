# Artifact promotion checklist

Use this before treating a `saved_models/` bundle as a release or quoting its
metrics outside the local machine. The bundle is not committed; the manifest is
what makes a regenerated bundle identifiable.

## 1. Build from a clean checkout

```bash
git clone https://github.com/Bereket18/ckd-detection.git
cd ckd-detection
make setup
python scripts/bootstrap_artifacts.py
```

`--suffix <name>` builds an isolated experimental bundle instead of the default
one the agent loads. `--retrain` forces a rebuild even when the existing bundle
verifies. Do not pass `--force` to training; a bundle below the recall gate
should not be promoted.

## 2. Verify

```bash
python scripts/verify_bundle.py
python scripts/make_model_card.py --check
```

Verification must pass with no errors. Warnings about a dirty tree mean the
bundle is not tied to a clean source revision; rebuild from a clean checkout
before publishing it.

What the verifier checks:

- artifact, data and schema hashes;
- preprocessor and model feature counts against the manifest;
- the manifest metric summary against the metrics file;
- calibration metadata against the calibrator artifact;
- the recorded commit against the current checkout.

## 3. Record the identity

Copy these into the release note or deployment ticket:

```bash
git rev-parse HEAD
python scripts/verify_bundle.py --json
```

The JSON report includes the manifest SHA-256. Record it with the commit, the
calibration method, and the headline metrics from `MODEL_CARD.md`. Quote the
metrics from the generated model card, not from memory or an old slide.

## 4. State what the bundle does not establish

- Calibration is fitted on UCI data; it does not transfer to Ethiopian patients
  or another care setting.
- The test split is 80 rows; confidence intervals are wide (TD-11).
- Risk-band bounds are a judgement call (TD-19).
- The manifest is not a signature; it does not prove who built the bundle.
- Clinical sign-off on the core evidence panel, probability display and
  thresholds is still outstanding.

## 5. Rollback

Keep the previous verified bundle directory and its manifest. To roll back,
restore that directory and run `python scripts/verify_bundle.py` against the
restored manifest. If only the source revision is available, check out the
recorded commit and rebuild with `python scripts/bootstrap_artifacts.py`.

Never edit `manifest.json` by hand to make verification pass. A mismatch is
information; rewriting the hash hides it.
