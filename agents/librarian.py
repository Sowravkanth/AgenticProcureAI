import json
import time
import os
import re
from langchain_core.messages import SystemMessage, HumanMessage  # type: ignore
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore
from tools.llm_utils import (
    safe_llm_call, extract_content_string, clean_json_string,
    DEFAULT_MODEL, get_api_key
)


def _get_llm():
    return ChatGoogleGenerativeAI(
        model=DEFAULT_MODEL,
        google_api_key=get_api_key(),
        temperature=0.1,
        timeout=120,
        max_retries=2,
    )


def _invoke_and_parse_json(llm, messages: list) -> dict:
    """Invoke LLM and parse the response as JSON with robust error handling."""
    time.sleep(0.5)  # minimal rate-limit guard

    response = safe_llm_call(lambda: llm.invoke(messages))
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


def parse_requirements(raw_text: str) -> dict:
    llm = _get_llm()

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
        result = _invoke_and_parse_json(llm, messages)

        # ─── MATERIAL SAFETY NET ───
        # If AI failed to find materials, let's use a regex fallback
        mats = result.get("required_materials", []) if isinstance(result, dict) else []
        if not mats or len(mats) == 0:
            print("   ⚠️ [Librarian] AI found no materials — running regex fallback...")
            # Industrial material keywords for specific project grades
            keywords = ["ESP32", "SX1276", "OLED", "TTP223", "PCB", "UNITS", "COMPONENTS"]
            text_upper = raw_text.upper()
            found = []
            for word in keywords:
                if word in text_upper:
                    # Look for number either BEFORE or AFTER the keyword
                    # Case 1: 1000 ESP32
                    pattern_before = r'(\d+,?\d*)\s*(?:UNITS|PCS)?\s*' + word
                    # Case 2: ESP32 ... 1000
                    pattern_after = word + r'.*?(\d+,?\d*)\s*(?:UNITS|PCS|QUANTITY|QTY)?'
                    
                    match_b = re.search(pattern_before, text_upper)
                    match_a = re.search(pattern_after, text_upper)
                    
                    qty = 0
                    if match_b:
                        qty_str = match_b.group(1).replace(",", "")
                        try: qty = float(qty_str)
                        except: qty = 0
                    elif match_a:
                        qty_str = match_a.group(1).replace(",", "")
                        try: qty = float(qty_str)
                        except: qty = 0
                        
                    found.append({"material": word.capitalize(), "grade": "Extracted", "quantity_tons": qty})
            
            if found and isinstance(result, dict):
                result["required_materials"] = found

        if isinstance(result, dict):
            print(f"   -> [Librarian] ✓ Parsed: {result.get('project_name', 'Unknown')}, "
                  f"{len(result.get('required_materials', []))} materials, "
                  f"{len(result.get('compliance_clauses', []))} compliance clauses")
        return result
    except Exception as e:
        print(f"   [Librarian] Error parsing requirements: {e}")
        # Final emergency fallback if even regex fails
        return {
            "project_name": "Project Evaluation",
            "required_materials": [{"material": "General Supplies", "grade": "Unknown", "quantity_tons": 0}],
            "compliance_clauses": [],
            "budget_limit_usd": None,
        }


def parse_vendor_proposal(raw_text: str, company_requirements: dict) -> dict:
    llm = _get_llm()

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
        result = _invoke_and_parse_json(llm, messages)

        # Validate offered_materials
        materials = result.get("offered_materials") or []
        if (
            not materials
            or not isinstance(materials, list)
            or all(not isinstance(m, dict) or not m.get("material") for m in materials)
        ):
            print("   ⚠️ [Librarian] Weak material extraction — applying fallback scan")
            text_lower = raw_text.lower()
            extracted = []

            # General industrial material keywords
            common_materials = [
                ("steel", "Steel"), ("aluminum", "Aluminum"), ("aluminium", "Aluminum"),
                ("copper", "Copper"), ("silicon", "Silicon"), ("titanium", "Titanium"),
                ("cobalt", "Cobalt"), ("nickel", "Nickel"), ("zinc", "Zinc"),
                ("iron", "Iron"), ("brass", "Brass"), ("bronze", "Bronze"),
                ("stainless", "Stainless Steel"), ("carbon steel", "Carbon Steel"),
                ("alloy", "Metal Alloy"), ("polymer", "Polymer"),
                # Electronics
                ("esp32", "ESP32"), ("sx1276", "SX1276"), ("oled", "OLED Display"),
                ("ttp223", "TTP223"), ("lm358", "LM358"), ("thermistor", "Thermistor"),
                ("mosfet", "MOSFET"), ("transistor", "Transistor"),
                ("resistor", "Resistor"), ("capacitor", "Capacitor"),
                ("pcb", "PCB Board"), ("sensor", "Sensor Module"),
            ]

            seen = set()
            for key, name in common_materials:
                if key in text_lower and name not in seen:
                    extracted.append({
                        "material": name,
                        "grade": "Not Specified",
                        "quantity_tons": 0,
                        "unit_price_usd": 0
                    })
                    seen.add(name)

            if extracted:
                result["offered_materials"] = extracted

        # Final safety net
        if not result.get("offered_materials"):
            result["offered_materials"] = [{
                "material": "Unspecified Material",
                "grade": "Not Specified",
                "quantity_tons": 0,
                "unit_price_usd": 0
            }]

        # Ensure all required fields exist
        result.setdefault("vendor_name", "Unknown Vendor")
        result.setdefault("proposed_price_usd", 0)
        result.setdefault("delivery_timeline", "Not specified")
        result.setdefault("certifications", [])
        result.setdefault("key_strengths", [])
        result.setdefault("key_gaps", [])

        print(f"   -> [Librarian] ✓ Parsed vendor: {result['vendor_name']}, "
              f"{len(result['offered_materials'])} materials, "
              f"{len(result['certifications'])} certs")
        return result

    except Exception as e:
        print(f"   [Librarian] Error parsing vendor proposal: {e}")
        return {
            "vendor_name": "Unknown",
            "offered_materials": [{
                "material": "Fallback Component",
                "grade": "Unknown",
                "quantity_tons": 0,
                "unit_price_usd": 0
            }],
            "proposed_price_usd": 0,
            "certifications": [],
            "key_strengths": [],
            "key_gaps": ["Parsing failed"],
        }


if __name__ == "__main__":
    sample = "PROJECT NAME: Test. REQUIRED MATERIALS: Steel 100 tons."
    print(parse_requirements(sample))
