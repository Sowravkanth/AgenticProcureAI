import json
from agents.engineer import run_engineer
from agents.compliance import run_compliance

proposal = {"vendor_name": "Test", "offered_materials": [{"material": "ESP32", "grade": "v1", "quantity_tons": 1}]}
reqs = {"required_materials": [{"material": "ESP32", "grade": "v1", "quantity_tons": 1}], "compliance_clauses": ["ISO"]}

print("Testing Engineer...")
e = run_engineer(proposal, reqs)
print("Engineer Output:", e)

print("\nTesting Compliance...")
c = run_compliance(proposal, reqs)
print("Compliance Output:", c)
