import pymupdf  # type: ignore
import os
import re

def create_pdf(filepath: str, title: str, content: str):
    """Create a formatted PDF with title and content."""
    doc = pymupdf.open()
    
    # Split content into pages if too long
    lines = content.strip().split("\n")
    lines_per_page = 50
    page_chunks = [lines[i:i + lines_per_page] for i in range(0, len(lines), lines_per_page)]
    
    for chunk_idx, chunk in enumerate(page_chunks):
        page = doc.new_page(width=612, height=792)  # US Letter
        y_offset = 50
        
        if chunk_idx == 0:
            # Title
            page.insert_text(
                pymupdf.Point(50, y_offset),
                title,
                fontsize=16,
                fontname="hebo",
                color=(0.1, 0.2, 0.5),
            )
            y_offset += 30
            # Divider
            page.draw_line(pymupdf.Point(50, y_offset), pymupdf.Point(562, y_offset),
                           color=(0.3, 0.3, 0.3), width=1)
            y_offset += 20

        for line in chunk:
            stripped = line.strip()
            
            # Simple header detection
            if stripped.isupper() and len(stripped) < 50:
                y_offset += 10
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=11, fontname="hebo", color=(0.1, 0.1, 0.3))
                y_offset += 5
            elif (stripped.startswith("Line ") or stripped.startswith("1 ") or stripped.startswith("Line: ")) and "|" in line:
                # Table-like line
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=9, fontname="cour", color=(0, 0, 0))
            else:
                page.insert_text(pymupdf.Point(50, y_offset), stripped, fontsize=9, fontname="helv", color=(0.1, 0.1, 0.1))
            
            y_offset += 13
            if y_offset > 750: # Fail safe for page overflow
                break
                
    doc.save(filepath)
    doc.close()
    print(f"  Created: {filepath}")

# Master mapping for component names
COMPONENT_MAP = {
    "ESP32-WROOM-32U": "ESP32-WROOM-32U (16MB)",
    "SX1276IMLTRT": "Semtech SX1276 Transceiver",
    "Semtech SX1276": "Semtech SX1276 Transceiver",
    "NHD-0.96-12864OLED": "0.96\" OLED Display",
    "TTP223-BA6": "TTP223 Capacitive Touch Module",
    "LM358DR": "LM358 Operational Amplifier",
    "NTCLE100E3103JB0": "10k NTC Thermistor",
    "IRF540NPBF": "IRF540N Power MOSFET",
    "BC547BBU": "BC547 NPN Transistor",
    "BC547": "BC547 NPN Transistor",
    "IRF540N": "IRF540N Power MOSFET",
    "ESP32-S3": "ESP32-WROOM-32U (16MB)", # Standardization fallback
    "RFM95W": "Semtech SX1276 Transceiver", # Substitution fallback
    "0.96 SSD1306": "0.96\" OLED Display",
}

def fix_content(text):
    for old, new in COMPONENT_MAP.items():
        text = text.replace(old, new)
    return text

# Vendor A
VENDOR_A = """
COMMERCIAL AND TECHNICAL PROPOSAL
From: Global Electro Components Ltd.
Reference: GEC-2026-PC01-REV0

1. EXECUTIVE SUMMARY
Global Electro Components Ltd. (GEC) is pleased to submit this quotation for the "PocketComm" manufacturing batch.

2. TECHNICAL PROPOSAL & BILL OF MATERIALS (BOM)
Line | Part Number | Manufacturer | Qty | Unit Price | Total
1 | MCU-01: ESP32-WROOM-32U (16MB) | Espressif Systems | 1,000 | $3.45 | $3,450.00
2 | RF-02: Semtech SX1276 Transceiver | Semtech Corp. | 1,000 | $4.15 | $4,150.00
3 | DISP-03: 0.96" OLED Display | Newhaven Display | 1,000 | $2.10 | $2,100.00
4 | SENS-04: TTP223 Capacitive Touch Module | TonTouch | 1,000 | $0.35 | $350.00
5 | ANA-05: LM358 Operational Amplifier | Texas Instruments | 1,000 | $0.18 | $180.00
6 | ANA-06: 10k NTC Thermistor | Vishay | 1,000 | $0.14 | $140.00
7 | PWR-07: IRF540N Power MOSFET | Infineon Tech | 1,000 | $0.48 | $480.00
8 | PWR-08: BC547 NPN Transistor | onsemi | 1,000 | $0.06 | $60.00

3. COMPLIANCE & LOGISTICS
- All components are RoHS 3 compliant.
- Delivery: DDP Chennai Facility via DHL Express.
- Transit: 4-6 business days from Singapore.
"""

# Vendor B
VENDOR_B = """
OFFICIAL QUOTATION
From: Shenzhen FastParts Manufacturing & Trading Co., Ltd.
Project: PocketComm Components

1. BILL OF MATERIALS (BOM)
Item | Description | Manufacturer | Qty | Unit Price | Ext. Price
1 | ESP32-WROOM-32U (16MB) | Espressif | 1,000 | $3.10 | $3,100.00
2 | Semtech SX1276 Transceiver (Standard) | Semtech | 1,000 | $3.90 | $3,900.00
3 | 0.96" OLED Display (I2C) | Generic | 1,000 | $1.85 | $1,850.00
4 | TTP223 Capacitive Touch Module | Generic | 1,000 | $0.28 | $280.00
5 | LM358 Operational Amplifier (SOP-8) | ST Micro | 1,000 | $0.12 | $120.00
6 | 10k NTC Thermistor (1%) | Murata | 1,000 | $0.09 | $90.00
7 | IRF540N Power MOSFET | ST Micro | 1,000 | $0.42 | $420.00
8 | BC547 NPN Transistor | Fairchild | 1,000 | $0.04 | $40.00

TOTAL: $9,800.00

2. TERMS
- Incoterms: CIF Chennai Port.
- Lead Time: 2 weeks for manufacturing + 10 days shipping.
- Compliance: ISO 9001:2015 Certified.
"""

# Vendor C
VENDOR_C = """
PROPOSAL FOR POCKETCOMM PROJECT
From: DigiPrime Electronics India Pvt. Ltd.

COMPONENT LISTING
- MCU-01: ESP32-WROOM-32U (16MB) - $4.20/pc (1,000 units)
- RF-02: Semtech SX1276 Transceiver - $5.50/pc (1,000 units)
- DISP-03: 0.96" OLED Display - $3.20/pc (1,000 units)
- SENS-04: TTP223 Capacitive Touch Module - $0.45/pc (1,000 units)
- ANA-05: LM358 Operational Amplifier - $0.25/pc (1,000 units)
- ANA-06: 10k NTC Thermistor - $0.18/pc (1,000 units)
- PWR-07: IRF540N Power MOSFET - $0.65/pc (1,000 units)
- PWR-08: BC547 NPN Transistor - $0.09/pc (1,000 units)

Total Project Cost: $14,520.00 (Excluding GST)

NOTES
- Location: Bengaluru, India. 2-day delivery to Chennai.
- Certifications: ISO 9001, RoHS, REACH. Conflict-free sourcing.
"""

# Vendor D
VENDOR_D = """
TECHNICAL QUOTATION: REF ARW-2026-009
From: Arrow-Tech Solutions UK Ltd.

PRIMARY COMPONENTS
Line | Material | Grade | Qty | Unit Price (USD)
1 | ESP32-WROOM-32U (16MB) | Industrial | 1,000 | $4.50
2 | Semtech SX1276 Transceiver | 868/915MHz | 1,000 | $5.10
3 | 0.96" OLED Display | SSD1306 | 1,000 | $2.40
4 | TTP223 Capacitive Touch Module | Standard | 1,000 | $0.38
5 | LM358 Operational Amplifier | Dual Op-Amp | 1,000 | $0.20
6 | 10k NTC Thermistor | 3950K | 1,000 | $0.15
7 | IRF540N Power MOSFET | 100V N-Ch | 1,000 | $0.55
8 | BC547 NPN Transistor | TO-92 | 1,000 | $0.07

FREIGHT & LOGISTICS
- Delivery: DDP Chennai (4 weeks lead time).
- Standards: AS9100D Certified, Full Traceability.
"""

# Vendor E
VENDOR_E = """
PROCUREMENT RESPONSE: GULF-NEXUS-0044
From: Gulf-Nexus General Trading LLC (Dubai)

QUOTED ITEMS
- ESP32-WROOM-32U (16MB) @ $3.80
- Semtech SX1276 Transceiver @ $4.45
- 0.96" OLED Display @ $2.15
- TTP223 Capacitive Touch Module @ $0.32
- LM358 Operational Amplifier @ $0.16
- 10k NTC Thermistor @ $0.12
- IRF540N Power MOSFET @ $0.50
- BC547 NPN Transistor @ $0.05

SUBTOTAL: $11,550.00
INCOTERMS: DDP Chennai Facility.
"""

# Vendor F
VENDOR_F = """
MASTER SERVICE AGREEMENT & QUOTATION
From: Apex Global Components

1. SCOPE OF SUPPLY
Apex shall deliver the following components for the PocketComm project:
- MCU: ESP32-WROOM-32U (16MB) (qty 1,000)
- RF: Semtech SX1276 Transceiver (qty 1,000)
- DISPLAY: 0.96" OLED Display (qty 1,000)
- TOUCH: TTP223 Capacitive Touch Module (qty 1,000)
- OPAMP: LM358 Operational Amplifier (qty 1,000)
- THERMAL: 10k NTC Thermistor (qty 1,000)
- FET: IRF540N Power MOSFET (qty 1,000)
- BJT: BC547 NPN Transistor (qty 1,000)

2. COMMERCIAL PROPOSAL
Fixed price per unit: $12.45 (Total: $12,450.00)
Delivery: 3 weeks ARO. 
Certification: RoHS, ISO 14001, conflict-mineral compliant.
"""

def main():
    os.makedirs("vendor_proposals", exist_ok=True)
    
    vendors = [
        ("vendor_proposals/QUOTE_VendorA_GlobalElectro.md.pdf", "GLOBAL ELECTRO - VENDOR PROPOSAL", VENDOR_A),
        ("vendor_proposals/QUOTE_VendorB_ShenzhenFast.md.pdf", "SHENZHEN FASTPARTS - QUOTATION", VENDOR_B),
        ("vendor_proposals/QUOTE_VendorC_DigiPrime.md.pdf", "DIGIPRIME ELECTRONICS - PROPOSAL", VENDOR_C),
        ("vendor_proposals/QUOTE_VendorD_ArrowTech.md.pdf", "ARROW-TECH SOLUTIONS - QUOTE", VENDOR_D),
        ("vendor_proposals/QUOTE_VendorE_GulfNexus.md.pdf", "GULF-NEXUS GENERAL TRADING - RESPONSE", VENDOR_E),
        ("vendor_proposals/QUOTE_VendorF_ApexGlobal.md.pdf", "APEX GLOBAL COMPONENTS - MSA/QUOTE", VENDOR_F),
    ]
    
    for path, title, raw_content in vendors:
        create_pdf(path, title, raw_content)

if __name__ == "__main__":
    main()
