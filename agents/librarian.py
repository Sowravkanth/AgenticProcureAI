import json
import time
import os
import re
from langchain_core.messages import SystemMessage, HumanMessage  # type: ignore
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
from tools.llm_utils import (
    safe_llm_call, extract_content_string, clean_json_string,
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


def _invoke_and_parse_json(messages: list) -> dict:
    """Invoke LLM and parse the response as JSON with robust error handling."""
    time.sleep(0.5)  # minimal rate-limit guard

    response = safe_llm_call(lambda: _get_llm().invoke(messages))
    content = extract_content_string(response)
    content = clean_json_string(content)

    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Try to find JSON within the response
        start = content.find("{")
        end = content.rfind("}") + 1
        if start != -1 and end > start:
            try:
                return json.loads(content[start:end])
            except json.JSONDecodeError:
                pass
        print(f"⚠️ JSON parse failed. Raw content:\n{content[:500]}")
        return {}


# ─── REGEX-BASED FALLBACK PARSERS ────────────────────────
# These work WITHOUT the AI and extract real data from the PDF text.

def _extract_requirements_from_text(raw_text: str) -> dict:
    """Parse company requirements directly from PDF text using regex."""
    text = raw_text
    text_upper = text.upper()

    # Project name
    project_name = "Project Evaluation"
    pn_match = re.search(r'Project[:\s]+(.+?)(?:\n|RFQ|Date|Issued)', text, re.IGNORECASE)
    if pn_match:
        project_name = pn_match.group(1).strip().rstrip('.')

    # Materials — Advanced Multi-Line Parser
    materials = []
    
    # Target IDs we are looking for
    target_ids = ["MCU-01", "RF-02", "DISP-03", "SENS-04", "ANA-05", "ANA-06", "PWR-07", "PWR-08"]
    
    for tid in target_ids:
        # Find the ID in text
        pos = text_upper.find(tid)
        if pos != -1:
            # Capture ~120 characters after the ID to find the description and quantity
            snippet = text[pos : pos + 120]
            # Look for quantity (often a standalone number, or a number > 99 with commas)
            qty_match = re.search(r'(?m)^([\d,]+)$', snippet)
            if not qty_match:
                qty_match = re.search(r'(?<!-)\b([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{2,})\b', snippet)
            
            qty = int(qty_match.group(1).replace(",", "")) if qty_match else 1000
            
            # Clean up the name/description
            lines = snippet.split('\n')
            desc = "Component"
            if len(lines) > 0:
                # Try the line containing the ID or the one after it
                for line in lines:
                    line_clean = line.replace(tid, "").strip()
                    if len(line_clean) > 5:
                        desc = line_clean
                        break
            
            materials.append({
                "material": desc[:60].strip(),
                "grade": tid,
                "quantity_tons": qty
            })

    # Fallback to keyword matching if ID search missed everything
    if not materials:
        component_keywords = [
            ("ESP32", "MCU-01"), ("SX1276", "RF-02"), ("OLED", "DISP-03"),
            ("TTP223", "SENS-04"), ("LM358", "ANA-05"), ("Thermistor", "ANA-06"),
            ("MOSFET", "PWR-07"), ("BC547", "PWR-08")
        ]
        for kw, grade in component_keywords:
            if kw.upper() in text_upper:
                qty_match = re.search(kw + r'.*?(?<!-)\b([1-9]\d{0,2}(?:,\d{3})+|[1-9]\d{2,})\b', text, re.IGNORECASE | re.DOTALL)
                qty = int(qty_match.group(1).replace(",", "")) if qty_match else 1000
                materials.append({"material": kw, "grade": grade, "quantity_tons": qty})

    # Budget
    budget = None
    budget_is_per_unit = False
    budget_match = re.search(r'\$\s*([\d,]+(?:\.\d{2})?)\s*(per unit|total|USD)?', text, re.IGNORECASE)
    if budget_match:
        budget = float(budget_match.group(1).replace(",", ""))
        if budget_match.group(2) and "per unit" in budget_match.group(2).lower():
            budget_is_per_unit = True
    
    # Also try "not exceed $X"
    budget_match2 = re.search(r'not exceed\s*\$\s*([\d,]+(?:\.\d{2})?)\s*(per unit)?', text, re.IGNORECASE)
    if budget_match2:
        budget = float(budget_match2.group(1).replace(",", ""))
        if budget_match2.group(2) and "per unit" in budget_match2.group(2).lower():
            budget_is_per_unit = True

    # Final sweep for "per unit" keyword near any dollar amount
    if budget is not None and not budget_is_per_unit:
        if re.search(r'\$\s*[\d,.]+\s*per unit', text, re.IGNORECASE):
            budget_is_per_unit = True

    # Compliance clauses
    clauses = []
    compliance_keywords = [
        "ISO 9001", "ISO 14001", "RoHS", "REACH", "UL", "CE",
        "IPC", "IATF", "AS9100", "ESD", "Dodd-Frank", "conflict mineral",
        "WEEE", "SOC2", "ANSI", "ASTM"
    ]
    for kw in compliance_keywords:
        if kw.lower() in text.lower():
            clauses.append(kw)

    # Also check for explicit compliance section text
    comp_section = re.search(r'(?:Compliance|Certification|Quality).*?(?:\n(?:[-•*]\s*.+\n?)+)', text, re.IGNORECASE)
    if comp_section:
        items = re.findall(r'[-•*]\s*(.+)', comp_section.group(0))
        for item in items:
            clean = item.strip()[:100]
            if clean and clean not in clauses:
                clauses.append(clean)

    return {
        "project_name": project_name,
        "required_materials": materials if materials else [{"material": "Electronic Components", "grade": "Mixed", "quantity_tons": 1000}],
        "compliance_clauses": clauses if clauses else ["Industry Standard Compliance Required"],
        "budget_limit_usd": budget,
        "budget_is_per_unit": budget_is_per_unit,
        "deadline": None,
        "priorities": ["Cost optimization", "Quality assurance", "Timely delivery"]
    }


def _clean_vendor_name(raw_name: str) -> str:
    """Remove boilerplate phrases from a vendor name to leave a clean company name."""
    # Strip common boilerplate suffixes/phrases
    boilerplate_patterns = [
        r'\s*Quote\s*Ref[:\s].*$',
        r'\s*Document\s*Ref[:\s].*$',
        r'\s*Ref[:\s]*[A-Z0-9\-]+\s*$',
        r'\s*\(A\s+subsidiary\s+of.*?\)',
        r'\s*A\s+subsidiary\s+of.*$',
        r'\s*Registered\s+Address[:\s].*$',
        r'\s*Corporate\s+Headquarters.*$',
        r'\s*This\s+proposal\s+outlines.*$',
        r'\s*the\s+silicon\s+foundries.*$',
        r'\s*\(Manchester.*?\)',
        r'\s*\(Corporate.*?\)',
    ]
    name = raw_name.strip()
    for pattern in boilerplate_patterns:
        name = re.sub(pattern, '', name, flags=re.IGNORECASE).strip()

    # Remove trailing punctuation
    name = name.rstrip('.,;:-')
    # Collapse multiple spaces
    name = re.sub(r'\s+', ' ', name).strip()
    return name


# Canonical vendor name map: filename key -> clean display name
_VENDOR_NAME_MAP = {
    "GlobalElectro": "Global Electro Components Ltd.",
    "ShenzhenFast": "Shenzhen FastParts Manufacturing & Trading Co., Ltd.",
    "DigiPrime": "DigiPrime Electronics India Pvt. Ltd.",
    "ArrowTech": "Arrow-Tech Solutions UK Ltd.",
    "GulfNexus": "Gulf-Nexus General Trading LLC",
    "ApexGlobal": "Apex Global Components",
}


def _extract_vendor_from_text(raw_text: str, filename_hint: str = "") -> dict:
    """Parse vendor proposal directly from PDF text using regex."""
    text = raw_text
    text_upper = text.upper()

    # ─── Vendor Name ───
    vendor_name = "Unknown Vendor"

    # Priority 1: Use the canonical filename map (most reliable)
    if filename_hint:
        fname_clean = filename_hint.replace(".pdf", "").replace(".md", "").replace("QUOTE_", "")
        parts = fname_clean.split("_")
        if len(parts) >= 2:
            key = parts[-1]  # e.g. "GlobalElectro"
            if key in _VENDOR_NAME_MAP:
                vendor_name = _VENDOR_NAME_MAP[key]

    # Priority 2: Try "From:" line
    if vendor_name == "Unknown Vendor":
        from_match = re.search(r'From[:\s]+(.+?)(?:\n|Reference|Date)', text, re.IGNORECASE)
        if from_match:
            vendor_name = _clean_vendor_name(from_match.group(1))

    # Priority 3: Try company profile section
    if vendor_name == "Unknown Vendor":
        co_match = re.search(r'(?:Company|Vendor|Supplier)[:\s]+(.+?)(?:\n|$)', text, re.IGNORECASE)
        if co_match:
            vendor_name = _clean_vendor_name(co_match.group(1))

    # Priority 4: Fallback to filename CamelCase split
    if vendor_name == "Unknown Vendor" and filename_hint:
        fname_clean = filename_hint.replace(".pdf", "").replace(".md", "").replace("QUOTE_", "")
        parts = fname_clean.split("_")
        if len(parts) >= 2:
            vendor_name = re.sub(r'([a-z])([A-Z])', r'\1 \2', parts[-1])

    # ─── Materials / Components (Robust ID-based) ───
    materials = []
    target_ids = ["MCU-01", "RF-02", "DISP-03", "SENS-04", "ANA-05", "ANA-06", "PWR-07", "PWR-08"]
    
    for tid in target_ids:
        pos = text_upper.find(tid)
        if pos != -1:
            snippet = text[pos : pos + 150] # Slightly larger window for vendor data
            
            # Find Price (unit price often precedes total in table)
            prices = re.findall(r'\$\s*([\d,]+\.\d{2})', snippet)
            unit_price = 0
            if prices:
                # Usually unit price is the smaller one or the first one in simple lists
                # For our table: unit_price total_price. So prices[0] is unit.
                try:
                    unit_price = float(prices[0].replace(",", ""))
                except: pass
            
            # Find Description
            lines = snippet.split('\n')
            desc = "Component"
            for line in lines:
                # Clean line relative to TID
                clean = re.sub(r'^[|\s\d]*' + tid + r'[:\s|]*', '', line, flags=re.IGNORECASE).strip()
                if len(clean) > 5 and not clean.startswith("$"):
                    # Check for pipe separator
                    if "|" in clean:
                        clean = clean.split("|")[0].strip()
                    desc = clean
                    break
            
            materials.append({
                "material": desc[:80],
                "grade": tid,
                "quantity_tons": 1000,
                "unit_price_usd": unit_price
            })

    # Fallback to keyword matching if ID search missed everything (for older docs)
    if not materials:
        for kw in ["ESP32", "SX1276", "OLED", "TTP223", "LM358", "Thermistor", "MOSFET", "BC547"]:
            if kw.upper() in text_upper:
                match = re.search(kw + r'.*?(\d{1,3}(?:,\d{3})*)', text, re.IGNORECASE | re.DOTALL)
                price_match = re.search(kw + r'.*?\$\s*([\d,.]+)', text, re.IGNORECASE | re.DOTALL)
                materials.append({
                    "material": kw, "grade": "Found in proposal",
                    "quantity_tons": 1000,
                    "unit_price_usd": float(price_match.group(1).replace(",", "")) if price_match else 0
                })

    # ─── Total Price ───
    proposed_price = 0
    # Try explicit total
    total_match = re.search(
        r'(?:Grand\s*Total|Total\s*(?:Price|Cost|Amount|Quote))[:\s]*\$?\s*([\d,]+(?:\.\d{2})?)',
        text, re.IGNORECASE
    )
    if total_match:
        proposed_price = float(total_match.group(1).replace(",", ""))

    # Try "Total: $X" pattern
    if proposed_price == 0:
        total_match2 = re.search(r'Total[:\s]*\$\s*([\d,]+(?:\.\d{2})?)', text, re.IGNORECASE)
        if total_match2:
            proposed_price = float(total_match2.group(1).replace(",", ""))

    # Sum up extended prices if no total found
    if proposed_price == 0:
        ext_prices = re.findall(r'\$\s*([\d,]+\.\d{2})', text)
        if ext_prices:
            prices = [float(p.replace(",", "")) for p in ext_prices]
            # The largest price is likely the total, or sum of mid-range prices
            if prices:
                proposed_price = max(prices)

    # ─── Certifications ───
    certifications = []
    cert_keywords = [
        "ISO 9001", "ISO 14001", "AS9120", "IATF 16949", "RoHS", "REACH",
        "UL", "CE", "IPC", "ESD S20.20", "SOC 2", "Dodd-Frank",
        "ANSI/ESD", "AS9100", "WEEE", "conflict-free", "factory-direct"
    ]
    for kw in cert_keywords:
        if kw.lower() in text.lower():
            certifications.append(kw)

    # ─── Delivery ───
    delivery = "Not specified"
    del_match = re.search(
        r'(?:Delivery|Lead\s*Time|Shipping|Dispatch)[:\s]*(.+?)(?:\n|$)',
        text, re.IGNORECASE
    )
    if del_match:
        delivery = del_match.group(1).strip()[:100]

    # ─── Strengths & Gaps ───
    strengths = []
    gaps = []
    if certifications:
        strengths.append(f"Holds {len(certifications)} relevant certifications")
    if proposed_price > 0:
        strengths.append(f"Quoted total: ${proposed_price:,.2f}")
    if len(materials) >= 5:
        strengths.append(f"Covers {len(materials)} components from the BoM")
    if not certifications:
        gaps.append("No recognized certifications found in proposal")
    if proposed_price == 0:
        gaps.append("Total price could not be determined from proposal")

    return {
        "vendor_name": vendor_name,
        "offered_materials": materials if materials else [{"material": "Components (see proposal)", "grade": "N/A", "quantity_tons": 0, "unit_price_usd": 0}],
        "proposed_price_usd": proposed_price,
        "delivery_timeline": delivery,
        "certifications": certifications,
        "key_strengths": strengths if strengths else ["Submitted complete proposal"],
        "key_gaps": gaps if gaps else ["Requires detailed review"]
    }


# ─── MAIN FUNCTIONS ──────────────────────────────────────

def parse_requirements(raw_text: str) -> dict:
    """Parse company requirements. Uses AI first, falls back to regex."""

    system_prompt = """
    You are 'The Librarian', an expert data extraction agent for procurement documents.
    Extract structured procurement requirements from the provided document.

    CRITICAL INSTRUCTION: You MUST output ONLY raw JSON. Do NOT wrap the JSON in Markdown formatting (```json ... ```). Do NOT add any conversational text.

    EXPECTED SCHEMA:
    {
        "project_name": "string",
        "required_materials": [
            {"material": "string", "grade": "string", "quantity_tons": 0}
        ],
        "compliance_clauses": ["string list of required certifications and standards"],
        "budget_limit_usd": 0,
        "deadline": "YYYY-MM-DD or null",
        "priorities": ["string list of project priorities"]
    }

    RULES:
    - Extract ALL materials mentioned, even if quantities are unclear (use 0 for unknown).
    - Extract ALL compliance/certification requirements.
    - If budget is not explicitly stated, estimate from context or use null.
    - Do NOT add any text outside the JSON block.
    """

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"Extract requirements from this document:\n\n{raw_text[:8000]}"),
    ]

    try:
        print("   -> [Librarian] Parsing requirements...")
        result = _invoke_and_parse_json(messages)

        # Validate the AI result
        if isinstance(result, dict) and len(result.get("required_materials", [])) > 0:
            print(f"   -> [Librarian] ✓ AI Parsed: {result.get('project_name', 'Unknown')}, "
                  f"{len(result.get('required_materials', []))} materials, "
                  f"{len(result.get('compliance_clauses', []))} compliance clauses")
            return result

    except Exception as e:
        print(f"   [Librarian] AI parsing failed: {e}")

    # ─── FALLBACK: Parse directly from text ───
    print("   ⚠️ [Librarian] Switching to direct text extraction...")
    result = _extract_requirements_from_text(raw_text)
    print(f"   -> [Librarian] ✓ Text-Parsed: {result.get('project_name', 'Unknown')}, "
          f"{len(result.get('required_materials', []))} materials, "
          f"{len(result.get('compliance_clauses', []))} compliance clauses")
    return result


def parse_vendor_proposal(raw_text: str, company_requirements: dict, filename_hint: str = "") -> dict:
    """Parse vendor proposal. Uses AI first, falls back to regex."""

    req_materials = json.dumps(company_requirements.get("required_materials", []), indent=2)
    req_clauses = json.dumps(company_requirements.get("compliance_clauses", []), indent=2)

    system_prompt = f"""
You are 'The Librarian', a STRICT structured data extraction agent for vendor proposals.

COMPANY REQUIREMENTS FOR CONTEXT:
Required Materials: {req_materials}
Compliance Clauses: {req_clauses}

STRICT RULES:
1. Extract the vendor's ACTUAL company name.
2. Materials may appear in tables, Bill of Materials (BoM), line items, or body text.
3. DO NOT miss any material. If quantity/grade is unclear, use 0 / "Not Specified".
4. Extract ALL certifications the vendor claims to hold.
5. Identify key strengths AND gaps relative to company requirements.
6. YOU MUST OUTPUT RAW JSON ONLY. No markdown formatting (```json), no conversational text.

OUTPUT FORMAT (RAW JSON ONLY):
{{
    "vendor_name": "string",
    "offered_materials": [
        {{
            "material": "string",
            "grade": "string or Not Specified",
            "quantity_tons": 0,
            "unit_price_usd": 0
        }}
    ],
    "proposed_price_usd": 0,
    "delivery_timeline": "string",
    "certifications": ["list of certification strings"],
    "key_strengths": ["string list"],
    "key_gaps": ["string list relative to requirements"]
}}
"""

    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"Vendor Proposal Document:\n\n{raw_text[:8000]}"),
    ]

    try:
        print("   -> [Librarian] Parsing vendor proposal...")
        result = _invoke_and_parse_json(messages)

        # Validate the AI result has real data
        if isinstance(result, dict) and result.get("vendor_name") and result.get("vendor_name") != "Unknown":
            materials = result.get("offered_materials") or []
            if materials and len(materials) > 0:
                # Ensure all required fields exist
                result.setdefault("proposed_price_usd", 0)
                result.setdefault("delivery_timeline", "Not specified")
                result.setdefault("certifications", [])
                result.setdefault("key_strengths", [])
                result.setdefault("key_gaps", [])
                print(f"   -> [Librarian] ✓ AI Parsed vendor: {result['vendor_name']}, "
                      f"{len(materials)} materials, "
                      f"{len(result.get('certifications', []))} certs")
                return result

    except Exception as e:
        print(f"   [Librarian] AI vendor parsing failed: {e}")

    # ─── FALLBACK: Parse directly from text ───
    print("   ⚠️ [Librarian] Switching to direct text extraction for vendor...")
    result = _extract_vendor_from_text(raw_text, filename_hint)
    print(f"   -> [Librarian] ✓ Text-Parsed vendor: {result['vendor_name']}, "
          f"{len(result.get('offered_materials', []))} materials, "
          f"{len(result.get('certifications', []))} certs, "
          f"price=${result.get('proposed_price_usd', 0):,.2f}")
    return result


if __name__ == "__main__":
    sample = "PROJECT NAME: Test. REQUIRED MATERIALS: Steel 100 tons."
    print(parse_requirements(sample))
