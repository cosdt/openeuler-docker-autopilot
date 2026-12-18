"""Common Issue intake layer: models, registry, fast parsing and routing.

The package deliberately has no write side effects.  Recognition, approval,
claim storage and workflow dispatch are composed around the pure contracts in
this package by later stages.
"""

from scripts.lib.intake.models import (
    ClaimPlan,
    ClaimRecord,
    IntakeContractError,
    IssueComment,
    IssueEnvelope,
    RecognizedRequest,
    RequestTarget,
    RouteDecision,
)
from scripts.lib.intake.registry import (
    DomainRegistry,
    RegistrySnapshot,
    normalize_domain,
    normalize_os_version,
)
from scripts.lib.intake.router import RoutePolicy, route_request

__all__ = [
    "ClaimPlan",
    "ClaimRecord",
    "DomainRegistry",
    "IntakeContractError",
    "IssueComment",
    "IssueEnvelope",
    "RecognizedRequest",
    "RegistrySnapshot",
    "RequestTarget",
    "RouteDecision",
    "RoutePolicy",
    "normalize_domain",
    "normalize_os_version",
    "route_request",
]
