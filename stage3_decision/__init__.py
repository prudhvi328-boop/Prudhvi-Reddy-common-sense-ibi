"""Stage 3 & 4: Trade Plan, 51-Question Investigation, Regime-Gated Decision & Follow-Through."""

from stage3_decision.decision_engine import (
    CandidateDecision,
    evaluate_and_rank_candidates,
    resolve_research_stage,
)
from stage3_decision.follow_through import (
    FollowThroughRecord,
    PriorHypothesis,
    ReassessedHypothesis,
    append_discovery_history,
    evaluate_discovery_rollups,
    evaluate_follow_through,
    load_discovery_history,
    load_prior_hypotheses,
    reassess_prior_hypotheses,
    save_prior_hypotheses,
)
from stage3_decision.questions_engine import (
    InvestigationItem,
    InvestigationSheet,
    evaluate_investigation_checklist,
)
from stage3_decision.trade_planner import TradePlan, build_trade_plan

__all__ = [
    "TradePlan",
    "build_trade_plan",
    "InvestigationItem",
    "InvestigationSheet",
    "evaluate_investigation_checklist",
    "CandidateDecision",
    "evaluate_and_rank_candidates",
    "PriorHypothesis",
    "ReassessedHypothesis",
    "FollowThroughRecord",
    "load_prior_hypotheses",
    "save_prior_hypotheses",
    "reassess_prior_hypotheses",
    "evaluate_follow_through",
]
