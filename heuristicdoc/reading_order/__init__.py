"""CPU-only document reading-order benchmark and Heuristic Learning utilities."""

from .schema import (  # noqa: F401
    COARSE_TYPES, PageObservation, RegionObservation, canonical_json, sha256_json,
    validate_policy_input, validate_policy_output,
)
from .baselines import (  # noqa: F401
    policy_r0, policy_r1, policy_r2_variant, policy_initial,
)
