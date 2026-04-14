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

# Vendor A: 8/8 components — UL + CE certs only
VENDOR_A = """
COMMERCIAL AND TECHNICAL PROPOSAL
From: Global Electro Components Ltd.
Reference: GEC-2026-PC01-REV0

1. BILL OF MATERIALS (BOM)
Line | Part Number | Manufacturer | Qty | Unit Price | Total
1 | MCU-01: ESP32-WROOM-32U (16MB) | Espressif Systems | 1,000 | $3.50 | $3,500.00
2 | RF-02: Semtech SX1276 Transceiver | Semtech Corp. | 1,000 | $4.20 | $4,200.00
3 | DISP-03: 0.96" OLED Display | Newhaven Display | 1,000 | $2.15 | $2,150.00
4 | SENS-04: TTP223 Capacitive Touch Module | TonTouch | 1,000 | $0.35 | $350.00
5 | ANA-05: LM358 Operational Amplifier | Texas Instruments | 1,000 | $0.20 | $200.00
6 | ANA-06: 10k NTC Thermistor | Vishay | 1,000 | $0.15 | $150.00
7 | PWR-07: IRF540N Power MOSFET | Infineon Tech | 1,000 | $0.50 | $500.00
8 | PWR-08: BC547 NPN Transistor | onsemi | 1,000 | $0.08 | $80.00

TOTAL QUOTED PRICE: $11,130.00

CERTIFICATIONS HELD: UL, CE
Delivery: 4-6 weeks from PO confirmation. FOB Manchester.
"""

# Vendor B: 7/8 components (Missing BC547) — RoHS + CE + UL certs
VENDOR_B = """
OFFICIAL QUOTATION
From: Shenzhen FastParts Manufacturing & Trading Co., Ltd.

1. BILL OF MATERIALS (BOM)
Item | Description | Manufacturer | Qty | Unit Price | Ext. Price
1 | ESP32-WROOM-32U (16MB) | Espressif | 1,000 | $3.15 | $3,150.00
2 | Semtech SX1276 Transceiver | Semtech | 1,000 | $3.95 | $3,950.00
3 | 0.96" OLED Display | Generic | 1,000 | $1.90 | $1,900.00
4 | TTP223 Capacitive Touch Module | Generic | 1,000 | $0.30 | $300.00
5 | LM358 Operational Amplifier | ST Micro | 1,000 | $0.14 | $140.00
6 | 10k NTC Thermistor | Murata | 1,000 | $0.10 | $100.00
7 | IRF540N Power MOSFET | ST Micro | 1,000 | $0.45 | $450.00

TOTAL QUOTED PRICE: $9,990.00
(Note: BC547 Transistors currently out of stock. Expected restock Q3 2026.)

CERTIFICATIONS HELD: RoHS, CE, UL
Delivery: 2-3 weeks ex-works Shenzhen. Air freight available at extra cost.
"""

# Vendor C: 6/8 components (Missing LM358, BC547) — CE only
VENDOR_C = """
PROPOSAL FOR POCKETCOMM PROJECT
From: DigiPrime Electronics India Pvt. Ltd.

COMPONENT LISTING
- MCU-01: ESP32-WROOM-32U (16MB) - $4.10/pc (1,000 units)
- RF-02: Semtech SX1276 Transceiver - $5.20/pc (1,000 units)
- DISP-03: 0.96" OLED Display - $3.00/pc (1,000 units)
- SENS-04: TTP223 Capacitive Touch Module - $0.40/pc (1,000 units)
- ANA-06: 10k NTC Thermistor - $0.20/pc (1,000 units)
- PWR-07: IRF540N Power MOSFET - $0.60/pc (1,000 units)

TOTAL QUOTED PRICE: $13,500.00
(Note: LM358 and BC547 not available in current inventory.)

CERTIFICATIONS HELD: CE
Delivery: 5-7 weeks. Ex-works Mumbai.
"""

# Vendor D: 8/8 components (Full industrial grade) — UL + ANSI + CE
VENDOR_D = """
TECHNICAL QUOTATION: REF ARW-2026-009
From: Arrow-Tech Solutions UK Ltd.

PRIMARY COMPONENTS
Line | Material | Grade | Qty | Unit Price | Total
1 | ESP32-WROOM-32U (16MB) | Industrial | 1,000 | $4.60 | $4,600.00
2 | Semtech SX1276 Transceiver | 868MHz | 1,000 | $5.10 | $5,100.00
3 | 0.96" OLED Display | SSD1306 | 1,000 | $2.50 | $2,500.00
4 | TTP223 Capacitive Touch Module | Standard | 1,000 | $0.40 | $400.00
5 | LM358 Operational Amplifier | Dual Op-Amp| 1,000 | $0.22 | $220.00
6 | 10k NTC Thermistor | 3950K | 1,000 | $0.18 | $180.00
7 | IRF540N Power MOSFET | 100V N-Ch | 1,000 | $0.56 | $560.00
8 | BC547 NPN Transistor | TO-92 | 1,000 | $0.09 | $90.00

TOTAL QUOTED PRICE: $13,650.00

CERTIFICATIONS HELD: UL, ANSI, CE
Delivery: 3-5 weeks. DDP UK warehouse.
"""

# Vendor E: 7/8 components (Missing OLED) — RoHS + UL
VENDOR_E = """
PROCUREMENT RESPONSE: GULF-NEXUS-0044
From: Gulf-Nexus General Trading LLC (Dubai)

QUOTED ITEMS
- ESP32-WROOM-32U (16MB) @ $3.85 (qty 1,000)
- Semtech SX1276 Transceiver @ $4.40 (qty 1,000)
- TTP223 Capacitive Touch Module @ $0.35 (qty 1,000)
- LM358 Operational Amplifier @ $0.18 (qty 1,000)
- 10k NTC Thermistor @ $0.14 (qty 1,000)
- IRF540N Power MOSFET @ $0.52 (qty 1,000)
- BC547 NPN Transistor @ $0.07 (qty 1,000)

TOTAL QUOTED PRICE: $9,510.00
(Note: 0.96" OLED Display not currently available. Will be quoted separately.)

CERTIFICATIONS HELD: RoHS, UL
Delivery: 2-4 weeks. FOB Jebel Ali, Dubai.
"""

# Vendor F: 8/8 components (High quality) — ISO 14001 + RoHS + UL + CE
VENDOR_F = """
MASTER SERVICE AGREEMENT & QUOTATION
From: Apex Global Components

1. BILL OF MATERIALS (BOM)
- MCU-01: ESP32-WROOM-32U (16MB) - $3.30/pc (qty 1,000) - $3,300.00
- RF-02: Semtech SX1276 Transceiver - $4.00/pc (qty 1,000) - $4,000.00
- DISP-03: 0.96" OLED Display - $2.10/pc (qty 1,000) - $2,100.00
- SENS-04: TTP223 Capacitive Touch Module - $0.32/pc (qty 1,000) - $320.00
- ANA-05: LM358 Operational Amplifier - $0.18/pc (qty 1,000) - $180.00
- ANA-06: 10k NTC Thermistor - $0.12/pc (qty 1,000) - $120.00
- PWR-07: IRF540N Power MOSFET - $0.48/pc (qty 1,000) - $480.00
- PWR-08: BC547 NPN Transistor - $0.07/pc (qty 1,000) - $70.00

TOTAL QUOTED PRICE: $10,570.00

CERTIFICATIONS HELD: ISO 14001, RoHS, UL, CE
All components are conflict-mineral compliant per Dodd-Frank Act.
Delivery: 3-4 weeks. DDP to your specified warehouse.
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
