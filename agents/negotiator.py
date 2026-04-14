import json
import time
import re
from langchain_core.prompts import ChatPromptTemplate  # type: ignore
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
from tools.llm_utils import (
    safe_llm_call, extract_content_string, clean_json_string,
    get_active_model, get_api_key
)


def run_negotiator(vendor_proposal: dict, company_requirements: dict,
                   engineering_result: dict, compliance_result: dict,
                   score_result: dict) -> dict:
    """
    Acts as the Negotiation Strategist.
    Identifies leverage points from technical gaps and compliance issues
    to generate a counter-offer strategy.
    """
    def _get_negotiator_llm():
        return ChatGoogleGenerativeAI(
            model=get_active_model(),
            google_api_key=get_api_key(),
            temperature=0.2,
            timeout=90,
            max_retries=2,
        )

    prompt = ChatPromptTemplate.from_messages([
        ("system", """
You are an expert Procurement Negotiator and Strategic Buyer.
Your goal is to analyze the vendor's proposal, identify weaknesses
(technical gaps, missing compliance, high price), and create a tactical
negotiation strategy.

Output ONLY valid JSON with EXACTLY these keys:
- action_plan (string, short 1-2 sentence summary of the main negotiation angle)
- leverage_points (list of 2-4 strings, specific facts to use in negotiation)
- suggested_counter_offer_usd (integer, a realistic counter offer price)
- email_draft (string, a professional but firm 3-sentence email snippet requesting concessions)

Do NOT include any text outside the JSON block.
"""),
        ("user", """
COMPANY BUDGET: ${budget:,.0f}
VENDOR PROPOSED PRICE: ${vendor_price:,.0f}
VENDOR OVERALL SCORE: {overall_score}/10
TECHNICAL GAPS: {engineer_notes}
COMPLIANCE ISSUES: {compliance_notes}
VENDOR NAME: {vendor_name}

Provide the negotiation strategy JSON.
""")
    ])

    budget = company_requirements.get("budget_limit_usd", 0) or 0
    vendor_price = vendor_proposal.get("proposed_price_usd", 0) or 0
    vendor_name = vendor_proposal.get("vendor_name", "Unknown")

    try:
        print(f"   -> [Negotiator] Drafting strategy for {vendor_name}...")
        time.sleep(0.5)

        t0 = time.time()
        response = safe_llm_call(lambda: (prompt | _get_negotiator_llm()).invoke({
            "budget": budget,
            "vendor_price": vendor_price,
            "engineer_notes": engineering_result.get("notes", "None identified"),
            "compliance_notes": compliance_result.get("notes", "None identified"),
            "overall_score": score_result.get("overall_score", 0),
            "vendor_name": vendor_name,
        }))
        elapsed = time.time() - t0
        print(f"   -> [Negotiator] Response received in {elapsed:.1f}s")

        content = extract_content_string(response)
        content = clean_json_string(content)

        # Try to parse JSON
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            # Try to find JSON within the response
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                data = json.loads(content[start:end])
            else:
                raise ValueError("No valid JSON found in negotiator response")

        # Validate required keys
        data.setdefault("action_plan", "Request standard discount based on identified gaps.")
        data.setdefault("leverage_points", ["Budget constraints"])
        data.setdefault("suggested_counter_offer_usd", int(budget * 0.9) if budget else 0)
        data.setdefault("email_draft",
                        "We appreciate your proposal. After careful review, we'd like to "
                        "discuss potential adjustments to align with our budget and requirements.")

        print(f"   -> [Negotiator] ✓ Strategy complete for {vendor_name}")
        return data

    except Exception as e:
        print(f"   [Negotiator] ❌ Error: {str(e)[:150]}")
        # Intelligent fallback: If over budget, target the budget. If under, target 5% less.
        if vendor_price > budget and budget > 0:
            counter = int(budget)
        elif vendor_price > 0:
            counter = int(vendor_price * 0.95)
        else:
            counter = int(budget * 0.9) if budget else 0

        # Clean up leverage points — full text, no truncation
        lev_eng = engineering_result.get("notes", "Technical gaps identified")
        lev_eng = re.sub(r'^(?:Rule-based assessment:|Engineer:)\s*', '', lev_eng, flags=re.IGNORECASE)
        lev_comp = compliance_result.get("notes", "Compliance verification recommended")
        lev_comp = re.sub(r'^(?:Rule-based audit:|Compliance:)\s*', '', lev_comp, flags=re.IGNORECASE)

        # Dynamic action plan based on budget position
        if vendor_price > budget and budget > 0:
            gap_pct = round((vendor_price - budget) / budget * 100)
            action = (f"Negotiate {vendor_name} down from ${vendor_price:,.0f} to our "
                      f"${budget:,.0f} target — {gap_pct}% price gap to close.")
        elif vendor_price > 0:
            action = (f"{vendor_name} quoted ${vendor_price:,.0f} (within budget). "
                      f"Leverage volume commitment to negotiate a further 5% discount.")
        else:
            action = f"Request detailed pricing breakdown from {vendor_name}."

        # Build budget context line
        if budget and vendor_price:
            budget_line = (f"Our project budget is ${budget:,.0f}; "
                          f"vendor quoted ${vendor_price:,.0f}.")
        elif budget:
            budget_line = f"Our project budget is ${budget:,.0f}."
        else:
            budget_line = "Competitive pricing is required."

        return {
            "action_plan": action,
            "leverage_points": [
                lev_eng,
                lev_comp,
                budget_line,
            ],
            "suggested_counter_offer_usd": counter,
            "email_draft": (
                f"Dear {vendor_name} team, thank you for your proposal. "
                "While we appreciate the technical detail, our review identifies a price gap. "
                f"We'd like to reach an agreement at ${counter:,.0f} to proceed within our project budget."
            )
        }
