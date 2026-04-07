import json
from agents.librarian import parse_requirements, parse_vendor_proposal
from agents.engineer import run_engineer
from agents.compliance import run_compliance
from agents.scorer import run_scorer
from agents.negotiator import run_negotiator
from tools.pdf_parser import extract_text_from_pdf

# 1. Parse Requirements
req_text = extract_text_from_pdf('data/requirements/Company_Requirements.pdf')
print("--- Parsing Requirements ---")
req_data = parse_requirements(req_text)
print(json.dumps(req_data, indent=2))

# 2. Parse Vendor
print("\n--- Parsing Vendor A ---")
vendor_text = extract_text_from_pdf('vendor_proposals/QUOTE_VendorA_GlobalElectro.md.pdf')
vendor_data = parse_vendor_proposal(vendor_text, req_data)
print(json.dumps(vendor_data, indent=2))

# 3. Engineer
print("\n--- Engineer ---")
eng_data = run_engineer(vendor_data, req_data)
print(json.dumps(eng_data, indent=2))

# 4. Compliance
print("\n--- Compliance ---")
comp_data = run_compliance(vendor_data, req_data)
print(json.dumps(comp_data, indent=2))

# 5. Scorer
print("\n--- Scorer ---")
score_data = run_scorer(vendor_data, req_data, eng_data, comp_data)
print(json.dumps(score_data, indent=2))

# 6. Negotiator
print("\n--- Negotiator ---")
neg_data = run_negotiator(vendor_data, req_data, eng_data, comp_data, score_data)
print(json.dumps(neg_data, indent=2))
