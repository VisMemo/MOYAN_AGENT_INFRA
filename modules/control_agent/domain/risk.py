from __future__ import annotations

"""Risk assessment (configuration-driven, pure function)."""

from typing import Dict, Optional

from control_agent.domain.models import ExecutionPlan, RiskAssessment
from control_agent.prompts import get_registry


async def assess(
    plan: ExecutionPlan,
    context: Dict[str, object],
    domain: str = "home"
) -> RiskAssessment:
    """Assess risk based on domain-specific policy rules.

    Args:
        plan: Execution plan to assess
        context: Context including optional risk_policy override
        domain: Domain identifier for risk pattern lookup (default: "home")

    Returns:
        RiskAssessment with level, confirmation requirement, and factors
    """
    # 1. Get risk patterns from domain configuration
    registry = get_registry()
    risk_patterns = registry.get_risk_patterns(domain)

    # 2. Allow context to override with custom policy (backward compatibility)
    policy = (context or {}).get("risk_policy") if isinstance(context, dict) else None
    pattern: Optional[str] = None

    if isinstance(policy, dict) and "security_devices_pattern" in policy:
        # Use custom pattern from context (for testing or special cases)
        pattern = policy.get("security_devices_pattern")
    elif "high_risk_devices" in risk_patterns:
        # Use domain's default high-risk device pattern
        pattern = risk_patterns.get("high_risk_devices")

    # 3. Evaluate actions against risk patterns
    requires = False
    factors = []
    for a in plan.actions:
        target = a.target.lower()
        action_name = a.name.lower()

        # Check if target or action name matches high-risk pattern
        if pattern and any(p in target for p in pattern.split("|")):
            requires = True
            factors.append({
                "code": "SECURITY_DEVICE",
                "message": f"涉及安全设备: {a.target}",
                "severity": "high",
                "action_id": a.action_id
            })

        # Check confirmation_required rules from domain config
        confirmation_rules = risk_patterns.get("confirmation_required", [])
        for rule in confirmation_rules:
            rule_device = rule.get("device", "")
            rule_actions = rule.get("actions", [])
            rule_reason = rule.get("reason", "需要确认")

            if rule_device in target and (not rule_actions or action_name in rule_actions):
                requires = True
                factors.append({
                    "code": "POLICY_REQUIRED",
                    "message": f"{rule_reason}: {a.target}",
                    "severity": "high",
                    "action_id": a.action_id
                })

    # 4. Return assessment result
    if requires:
        return RiskAssessment(
            level="high",
            requires_confirmation=True,
            factors=factors,
            policy_notes=f"domain={domain}, pattern matched or policy rule triggered"
        )
    return RiskAssessment(level="low", requires_confirmation=False)
