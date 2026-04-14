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
        temperature=0.1,
        timeout=120,
        max_retries=2,
    )


def run_compliance(vendor_proposal: dict, company_requirements: dict) -> dict:
    """
    Evaluates regulatory and certification compliance.
    Returns: {"status": "Pass|Flagged|Fail", "notes": "..."}
    """
    llm = _get_llm()

    # Safe input handling
    certs = vendor_proposal.get("certifications", []) or []
    if not isinstance(certs, list):
        certs = [str(certs)]

    our_clauses = company_requirements.get("compliance_clauses", []) or []
    if not isinstance(our_clauses, list):
        our_clauses = [str(our_clauses)]

    # RAG search for company policy context
    context = ""
    try:
        store = get_vector_store()
        query = f"Company compliance policies for: {', '.join(our_clauses[:5])}"
        print("   -> [Compliance] RAG similarity search...")
        t0 = time.time()
        retrieved_docs = store.similarity_search(query, k=2)
        context = "\n".join([doc.page_content for doc in retrieved_docs])
        print(f"   -> [Compliance] RAG search done in {time.time()-t0:.1f}s")
    except Exception as e:
        print(f"   -> [Compliance] RAG search failed (non-critical): {e}")
        context = "No historical compliance data available."

    system_prompt = """
You are 'The Compliance Officer', a regulatory and certification auditor for procurement.

Your job is to verify whether a vendor holds the certifications and meets the
compliance standards required by the company.

EVALUATION CRITERIA:
1. Required Certifications: Does the vendor hold ISO, SOC2, or other required certs?
2. SLA Terms: Are delivery/warranty terms acceptable?
3. Regulatory Compliance: Does the vendor meet industry-specific regulations?
4. Risk Assessment: Any red flags in the vendor's compliance profile?
5. Gap Analysis: What specific certifications or standards are missing?

You MUST output EXACTLY this format (two lines only):
STATUS: Pass
NOTES: explanation here

STATUS must be exactly one of: Pass, Flagged, Fail
- Pass = Vendor meets all compliance requirements
- Flagged = Vendor meets some requirements but has notable gaps
- Fail = Vendor has critical compliance deficiencies (missing mandatory certs)

NOTES must be a single detailed sentence (50-150 words) explaining what certifications
the vendor has, what they're missing, and the risk level.
Do NOT output anything else.
"""

    human_msg = f"""
COMPANY REQUIRED COMPLIANCE CLAUSES:
{json.dumps(our_clauses, indent=2)}

VENDOR CERTIFICATIONS CLAIMED:
{json.dumps(certs, indent=2)}

VENDOR NAME: {vendor_proposal.get('vendor_name', 'Unknown')}
VENDOR KEY GAPS: {vendor_proposal.get('key_gaps', [])}

COMPANY POLICY CONTEXT:
{context[:2000]}

Assess compliance status now.
"""

    try:
        print("   -> [Compliance] Calling Gemini for compliance audit...")
        time.sleep(0.5)

        t0 = time.time()
        response = safe_llm_call(
            lambda: _get_llm().invoke([
                SystemMessage(content=system_prompt),
                HumanMessage(content=human_msg),
            ])
        )
        elapsed = time.time() - t0
        print(f"   -> [Compliance] Response received in {elapsed:.1f}s")

        output = extract_content_string(response)

        # Robust parsing with regex
        status_match = re.search(r'STATUS:\s*(Pass|Flagged|Fail)', output, re.IGNORECASE)
        notes_match = re.search(r'NOTES:\s*(.+)', output, re.DOTALL)

        if status_match:
            status = status_match.group(1).capitalize()
            if status not in ["Pass", "Flagged", "Fail"]:
                status = "Flagged"
        else:
            lower = output.lower()
            if "fail" in lower:
                status = "Fail"
            elif "pass" in lower:
                status = "Pass"
            else:
                status = "Flagged"

        if notes_match:
            notes = notes_match.group(1).strip()
            notes = " ".join(notes.split())
        else:
            notes = output[:300] if output else "Compliance assessment completed but notes could not be parsed."

        print(f"   -> [Compliance] ✓ Result: {status} — {notes[:80]}...")
        return {"status": status, "notes": notes}

    except Exception as e:
        print(f"   [Compliance] ❌ AI unavailable: {str(e)[:100]}")
        print("   -> [Compliance] Running rule-based compliance check...")

        # Rule-based fallback: check certifications against requirements
        vendor_certs_lower = " ".join(str(c).lower() for c in certs)

        matched_clauses = []
        missing_clauses = []
        for clause in our_clauses:
            clause_l = str(clause).lower()
            found = False
            for cert in certs:
                cert_l = str(cert).lower()
                # Match on keywords from the clause
                clause_keywords = [kw for kw in clause_l.split() if len(kw) >= 2]
                if any(kw in cert_l for kw in clause_keywords):
                    found = True
                    break
            if found:
                matched_clauses.append(clause)
            else:
                missing_clauses.append(clause)

        cert_count = len(certs)
        total_clauses = len(our_clauses) if our_clauses else 1
        match_ratio = len(matched_clauses) / total_clauses

        matched_str = ", ".join(str(c) for c in matched_clauses) if matched_clauses else "None"
        missing_str = ", ".join(str(c) for c in missing_clauses) if missing_clauses else "None"
        certs_str = ", ".join(str(c) for c in certs) if certs else "None declared"

        if match_ratio >= 0.75 or cert_count >= 4:
            status = "Pass"
            notes = (f"Vendor holds {cert_count} certification(s): {certs_str}. "
                    f"Matches {len(matched_clauses)}/{total_clauses} required compliance clauses "
                    f"({matched_str}). Full compliance verification recommended before award.")
        elif match_ratio >= 0.25 or cert_count >= 2:
            status = "Flagged"
            notes = (f"Vendor holds {cert_count} certification(s): {certs_str}. "
                    f"Matches {len(matched_clauses)}/{total_clauses} required clauses ({matched_str}). "
                    f"Missing: {missing_str}. "
                    f"Partial compliance — vendor must supplement missing certifications before contract.")
        elif cert_count >= 1:
            status = "Flagged"
            notes = (f"Vendor holds only {cert_count} certification: {certs_str}. "
                    f"Missing {len(missing_clauses)} required clauses: {missing_str}. "
                    f"Significant compliance gaps — remediation plan required.")
        else:
            status = "Fail"
            notes = (f"No certifications could be verified from the proposal. "
                    f"Required clauses: {missing_str}. "
                    f"Vendor cannot proceed without proof of compliance.")

        print(f"   -> [Compliance] ✓ Rule-based result: {status} ({len(matched_clauses)}/{total_clauses} matched)")
        return {"status": status, "notes": notes}


if __name__ == "__main__":
    sample_proposal = {
        "vendor_name": "Test",
        "certifications": ["ISO 9001:2015"]
    }
    sample_reqs = {
        "compliance_clauses": ["ISO 9001:2015", "ISO 14001"]
    }
    print(run_compliance(sample_proposal, sample_reqs))
