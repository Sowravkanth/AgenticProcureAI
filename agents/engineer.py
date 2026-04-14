import os
import re
import time
import json
from langchain_core.messages import SystemMessage, HumanMessage  # type: ignore
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
from memory.project_memory import get_vector_store  # type: ignore
from tools.llm_utils import (
    safe_llm_call, extract_content_string,
    get_active_model, get_api_key
)


def _get_llm():
    return ChatGoogleGenerativeAI(
        model=get_active_model(),
        google_api_key=get_api_key(),
        temperature=0.2,
        timeout=120,
        max_retries=2,
    )


def run_engineer(vendor_proposal: dict, company_requirements: dict) -> dict:
    """
    Evaluates a vendor's proposal for TECHNICAL FEASIBILITY.
    Returns: {"status": "Pass|Flagged|Fail", "notes": "..."}
    """
    llm = _get_llm()

    # Extract materials safely
    offered = vendor_proposal.get("offered_materials", []) or []
    offered_names = [m.get("material", "") for m in offered if isinstance(m, dict)]
    required_mats = company_requirements.get("required_materials", []) or []

    # If no materials at all, return a soft flag (don't crash)
    if not offered_names or all(not m for m in offered_names):
        return {
            "status": "Flagged",
            "notes": "No materials could be extracted from the vendor proposal for technical review."
        }

    # RAG search for historical context
    context = ""
    try:
        store = get_vector_store()
        query = f"Technical issues or recommendations for: {', '.join(offered_names[:5])}"
        print("   -> [Engineer] RAG similarity search...")
        t0 = time.time()
        retrieved_docs = store.similarity_search(query, k=2)
        context = "\n".join([doc.page_content for doc in retrieved_docs])
        print(f"   -> [Engineer] RAG search done in {time.time()-t0:.1f}s")
    except Exception as e:
        print(f"   -> [Engineer] RAG search failed (non-critical): {e}")
        context = "No historical data available."

    system_prompt = """
You are 'The Lead Engineer', a senior technical evaluator for procurement.

Your job is to assess whether a vendor's offered materials and capabilities
meet the company's technical requirements.

EVALUATION CRITERIA:
1. Material Coverage: Does the vendor offer all required materials?
2. Grade/Quality: Do offered grades meet specifications?
3. Quantity Capacity: Can the vendor supply the required quantities?
4. Delivery Feasibility: Is the timeline realistic?
5. Historical Context: Any past issues with similar vendors/materials?

You MUST output EXACTLY this format (two lines only):
STATUS: Pass
NOTES: explanation here

STATUS must be exactly one of: Pass, Flagged, Fail
- Pass = Vendor meets or exceeds all technical requirements
- Flagged = Vendor meets most requirements but has gaps that need attention
- Fail = Vendor has critical technical deficiencies

NOTES must be a single detailed sentence (50-150 words) explaining your assessment.
Do NOT output anything else.
"""

    human_msg = f"""
COMPANY REQUIRED MATERIALS:
{json.dumps(required_mats, indent=2)}

VENDOR OFFERED MATERIALS:
{json.dumps(offered, indent=2)}

VENDOR NAME: {vendor_proposal.get('vendor_name', 'Unknown')}
VENDOR DELIVERY TIMELINE: {vendor_proposal.get('delivery_timeline', 'Not specified')}
VENDOR STRENGTHS: {vendor_proposal.get('key_strengths', [])}
VENDOR GAPS: {vendor_proposal.get('key_gaps', [])}

HISTORICAL CONTEXT FROM COMPANY DATABASE:
{context[:2000]}

Provide your technical assessment now.
"""

    try:
        print("   -> [Engineer] Calling Gemini for technical assessment...")
        time.sleep(0.5)

        t0 = time.time()
        response = safe_llm_call(
            lambda: _get_llm().invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=human_msg),
            ])
        )
        elapsed = time.time() - t0
        print(f"   -> [Engineer] Response received in {elapsed:.1f}s")

        output = extract_content_string(response)

        # Robust parsing — try regex first
        status_match = re.search(r'STATUS:\s*(Pass|Flagged|Fail)', output, re.IGNORECASE)
        notes_match = re.search(r'NOTES:\s*(.+)', output, re.DOTALL)

        if status_match:
            status = status_match.group(1).capitalize()
            if status not in ["Pass", "Flagged", "Fail"]:
                status = "Flagged"
        else:
            # Infer from content
            lower = output.lower()
            if "fail" in lower:
                status = "Fail"
            elif "pass" in lower:
                status = "Pass"
            else:
                status = "Flagged"

        if notes_match:
            notes = notes_match.group(1).strip()
            # Clean up any trailing whitespace/newlines
            notes = " ".join(notes.split())
        else:
            notes = output[:300] if output else "Assessment completed but notes could not be parsed."

        print(f"   -> [Engineer] ✓ Result: {status} — {notes[:80]}...")
        return {"status": status, "notes": notes}

    except Exception as e:
        print(f"   [Engineer] ❌ AI unavailable: {str(e)[:100]}")
        print("   -> [Engineer] Running rule-based technical assessment...")

        # Rule-based fallback: assess material coverage with per-item detail
        req_list = [(str(m.get("material", "")).lower().strip(), m) for m in required_mats if isinstance(m, dict)]
        off_list = [(str(m.get("material", "")).lower().strip(), m) for m in offered if isinstance(m, dict)]
        req_names = {r[0] for r in req_list}
        off_names = {o[0] for o in off_list}

        if req_names and off_names:
            matched_items = []
            missing_items = []
            for r_name, r_mat in req_list:
                found = False
                for o_name, o_mat in off_list:
                    if r_name in o_name or o_name in r_name:
                        price_info = ""
                        up = o_mat.get("unit_price_usd", 0)
                        if up:
                            price_info = f" @ ${up:.2f}/unit"
                        matched_items.append(f"{o_mat.get('material', o_name)}{price_info}")
                        found = True
                        break
                if not found:
                    missing_items.append(r_mat.get("material", r_name))

            matched = len(matched_items)
            total_req = len(req_list)
            coverage_pct = (matched / total_req * 100) if total_req > 0 else 0

            matched_str = ", ".join(matched_items)
            missing_str = ", ".join(missing_items)

            if coverage_pct >= 80:
                status = "Pass"
                notes = (f"Vendor covers {matched}/{total_req} required materials "
                        f"({coverage_pct:.0f}% coverage). Matched: {matched_str}. "
                        + (f"Missing: {missing_str}. " if missing_items else "")
                        + "Meets technical requirements pending detailed engineering verification.")
            elif coverage_pct >= 40:
                status = "Flagged"
                notes = (f"Vendor covers {matched}/{total_req} required materials "
                        f"({coverage_pct:.0f}% coverage). Matched: {matched_str}. "
                        f"Missing: {missing_str}. Recommend sourcing alternatives for missing components.")
            else:
                status = "Fail"
                notes = (f"Vendor only covers {matched}/{total_req} required materials "
                        f"({coverage_pct:.0f}% coverage). Matched: {matched_str}. "
                        f"Missing: {missing_str}. Significant technical gaps.")
        else:
            status = "Flagged"
            coverage_pct = 50
            notes = (f"Vendor offers {len(offered_names)} components: "
                    f"{', '.join(offered_names[:5])}. "
                    f"Unable to compare against requirements — manual technical review recommended.")

        print(f"   -> [Engineer] ✓ Rule-based result: {status} ({coverage_pct:.0f}% coverage)")
        return {"status": status, "notes": notes}


if __name__ == "__main__":
    sample_proposal = {
        "vendor_name": "Test",
        "offered_materials": [
            {"material": "Steel", "grade": "A36", "quantity_tons": 500}
        ]
    }
    sample_reqs = {
        "required_materials": [
            {"material": "Steel", "grade": "A36", "quantity_tons": 500}
        ]
    }
    print(run_engineer(sample_proposal, sample_reqs))
