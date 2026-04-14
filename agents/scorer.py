from typing import Optional
import os
import time
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
from langchain_core.messages import SystemMessage, HumanMessage  # type: ignore
from tools.market_scraper import validate_vendor_prices  # type: ignore
from tools.llm_utils import (
    safe_llm_call, extract_content_string,
    get_active_model, get_api_key
)


def _adjust_weights(feedback: Optional[str] = None, user_priorities: Optional[dict] = None) -> tuple:
    """Calculate normalized scoring weights from user priorities."""
    if user_priorities:
        t = user_priorities.get('technical', 40)
        c = user_priorities.get('compliance', 30)
        p = user_priorities.get('price', 30)
        total = t + c + p
        if total > 0:
            return t / total, c / total, p / total
    return 0.4, 0.3, 0.3


def run_scorer(vendor_proposal: dict, company_requirements: dict,
               engineering_result: dict, compliance_result: dict,
               manager_feedback: Optional[str] = None,
               user_priorities: Optional[dict] = None) -> dict:
    """
    Computes a multidimensional normalized score (0-10) using Technical,
    Compliance, and Pricing weightages.
    """

    # --- Safe Inputs ---
    vendor_proposal = vendor_proposal or {}
    engineering_result = engineering_result or {}
    compliance_result = compliance_result or {}
    company_requirements = company_requirements or {}

    vendor_name = vendor_proposal.get("vendor_name", "Unknown")

    # --- 1. Technical Score ---
    eng_status = engineering_result.get("status", "Flagged")
    tech_score_map = {"Pass": 9.0, "Flagged": 5.5, "Fail": 2.0}
    tech_score = tech_score_map.get(eng_status, 5.0)

    # Material coverage bonus
    required_mats = {str(m.get("material", "")).lower().strip()
                     for m in company_requirements.get("required_materials", [])}
    offered_mats = {str(m.get("material", "")).lower().strip()
                    for m in vendor_proposal.get("offered_materials", [])}

    if required_mats:
        matched = 0
        for r in required_mats:
            for o in offered_mats:
                if r in o or o in r:
                    matched += 1
                    break
        coverage = matched / len(required_mats)
    else:
        coverage = 0.5  # neutral if no requirements specified

    tech_score = min(10.0, round(float(tech_score * (0.5 + 0.5 * coverage)), 1))

    # --- 2. Compliance Score ---
    comp_status = compliance_result.get("status", "Flagged")
    comp_score_map = {"Pass": 9.0, "Flagged": 5.0, "Fail": 1.5}
    comp_score = comp_score_map.get(comp_status, 5.0)

    # Certification bonus scoring
    vendor_certs = vendor_proposal.get("certifications", []) or []
    active_certs = [c for c in vendor_certs if isinstance(c, str)]
    certs_lower = " ".join(c.lower() for c in active_certs)

    cert_bonus = 0.0
    if "9001" in certs_lower:
        cert_bonus += 2.5
    if "14001" in certs_lower:
        cert_bonus += 2.5
    if any(kw in certs_lower for kw in ["dodd-frank", "conflict"]):
        cert_bonus += 1.5
    if any(kw in certs_lower for kw in ["mtr", "10204"]):
        cert_bonus += 1.5
    if any(kw in certs_lower for kw in ["soc2", "soc 2"]):
        cert_bonus += 2.0

    # Use the better of LLM-assessed score or cert-based score
    comp_score = min(10.0, round(float(max(comp_score, cert_bonus)), 1))

    # --- 3. Price Score ---
    budget = company_requirements.get("budget_limit_usd") or 1_000_000
    proposed_price = vendor_proposal.get("proposed_price_usd") or 0

    # NOTE: Budget is already normalized to project total by api.py
    # Only apply a safety net if budget still looks like a per-unit value
    if 0 < budget < 100:
        budget = budget * 1000

    if proposed_price <= 0:
        price_score = 3.0  # low-ish neutral when price is unknown
    elif proposed_price <= budget:
        # Under budget is good — scale from 6 (at budget) to 10 (free)
        savings_ratio = 1 - (proposed_price / budget)
        price_score = min(10.0, round(6.0 + savings_ratio * 4.0, 1))
    else:
        # Over budget — gentler penalty: 5 at budget, down to 0 at 2x budget
        over_ratio = proposed_price / budget
        price_score = max(0.0, round(10.0 - over_ratio * 5.0, 1))

    # Market validation adjustment
    offered_materials = vendor_proposal.get("offered_materials", []) or []
    market_validation = validate_vendor_prices(offered_materials)

    overpriced_count = sum(1 for m in market_validation if m.get("verdict") == "OVERPRICED")
    if overpriced_count > 0:
        price_score = max(0.0, round(float(price_score - overpriced_count * 0.5), 1))

    # --- 4. Overall Weighted Score ---
    tech_score = max(0.0, tech_score or 0.0)
    comp_score = max(0.0, comp_score or 0.0)
    price_score = max(0.0, price_score or 0.0)

    tech_w, comp_w, price_w = _adjust_weights(manager_feedback, user_priorities)
    overall = round(float(tech_score * tech_w + comp_score * comp_w + price_score * price_w), 1)

    # --- 5. LLM Justification (non-blocking with timeout) ---
    justification = ""
    try:
        def _get_scorer_llm():
            return ChatGoogleGenerativeAI(
                model=get_active_model(),
                google_api_key=get_api_key(),
                temperature=0.3,
                timeout=60,
                max_retries=1,
            )

        prompt = f"""
You are a procurement scoring analyst. Provide a concise 2-3 sentence justification
for the following vendor score. Focus on the key factors that drove the rating.

Vendor: {vendor_name}
Overall Score: {overall}/10
Technical Score: {tech_score}/10 (Engineer Status: {eng_status})
Compliance Score: {comp_score}/10 (Compliance Status: {comp_status})
Price Score: {price_score}/10 (Proposed: ${proposed_price:,.0f}, Budget: ${budget:,.0f})
Certifications: {', '.join(active_certs) if active_certs else 'None listed'}

Write the justification now (2-3 sentences only):
"""
        time.sleep(0.5)
        dt = safe_llm_call(lambda: _get_scorer_llm().invoke([HumanMessage(content=prompt)]))
        justification = extract_content_string(dt)

    except Exception as e:
        print(f"   [Scorer] Justification generation skipped: {str(e)[:100]}")
        justification = (
            f"{vendor_name} scored {overall}/10 overall. "
            f"Technical: {tech_score}/10 ({eng_status}), "
            f"Compliance: {comp_score}/10 ({comp_status}), "
            f"Price: {price_score}/10 (${proposed_price:,.0f} vs ${budget:,.0f} budget)."
        )

    print(f"   -> [Scorer] ✓ {vendor_name}: Overall={overall}/10 "
          f"(T={tech_score}, C={comp_score}, P={price_score})")

    return {
        "vendor_name": vendor_name,
        "technical_score": tech_score,
        "compliance_score": comp_score,
        "price_score": price_score,
        "overall_score": overall,
        "proposed_price_usd": proposed_price,
        "budget_limit_usd": budget,
        "engineering_notes": engineering_result.get("notes", ""),
        "compliance_notes": compliance_result.get("notes", ""),
        "market_validation": market_validation,
        "justification": justification,
    }
