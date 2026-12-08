"""
Verify that saved_models/ is the bundle its manifest describes.

Usage:
    python scripts/verify_bundle.py
    python scripts/verify_bundle.py --suffix combined
    python scripts/verify_bundle.py --allow-code-drift
    python scripts/verify_bundle.py --json

Exit code is 0 only when every artifact, data file, schema and recorded metric
matches. Artifact tampering and missing files are errors; code drift is an error
unless --allow-code-drift, because a bundle built from another revision is not
reproducible. Warnings (a dirty tree, or a bundle built from one) do not fail
the check but are printed so they cannot be missed.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from src.models import artifact_manifest  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify a saved tabular bundle against its manifest.",
    )
    parser.add_argument(
        "--suffix", default="",
        help="Which bundle to verify, matching train_baseline.py --out-suffix. "
             "Default is the bundle the agent loads.",
    )
    parser.add_argument(
        "--manifest", default=None,
        help="Verify this manifest instead of the default location for --suffix.",
    )
    parser.add_argument(
        "--allow-code-drift", action="store_true",
        help="Do not fail when the current commit differs from the recorded one. "
             "Use only when non-artifact files changed; the artifact hashes are "
             "still checked.",
    )
    parser.add_argument(
        "--skip-data", action="store_true",
        help="Do not check the training data files. Use for a copied bundle whose "
             "source CSV is intentionally not shipped; artifact and schema checks "
             "still run.",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Print the verification report as JSON.",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    manifest_path = (
        Path(args.manifest) if args.manifest else config.manifest_path(args.suffix)
    )
    result = artifact_manifest.verify_manifest(
        manifest_path,
        allow_code_drift=args.allow_code_drift,
        check_data=not args.skip_data,
    )

    if args.json:
        print(json.dumps(result.as_dict(), indent=2))
    else:
        print(result.summary())
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
