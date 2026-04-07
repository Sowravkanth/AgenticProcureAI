"""
Market Scraper Tool: Fetches live/simulated commodity & component prices.
Used by the Scorer to validate whether vendor-quoted prices are reasonable.
"""
import random


# Market database with both industrial commodities AND electronics components
MARKET_PRICES = {
    # Industrial metals (USD per metric ton)
    "steel": {"price": 850.00, "unit": "Metric Ton"},
    "aluminum": {"price": 2400.00, "unit": "Metric Ton"},
    "copper": {"price": 8900.00, "unit": "Metric Ton"},
    "silicon": {"price": 1900.00, "unit": "Metric Ton"},
    "titanium": {"price": 4500.00, "unit": "Metric Ton"},
    "cobalt": {"price": 33000.00, "unit": "Metric Ton"},
    "nickel": {"price": 16000.00, "unit": "Metric Ton"},
    "zinc": {"price": 2700.00, "unit": "Metric Ton"},

    # Electronics components (USD per unit)
    "esp32": {"price": 3.20, "unit": "Unit"},
    "esp32-wroom-32u": {"price": 3.50, "unit": "Unit"},
    "sx1276": {"price": 4.00, "unit": "Unit"},
    "sx1276 lora transceiver": {"price": 4.00, "unit": "Unit"},
    "oled": {"price": 2.50, "unit": "Unit"},
    "0.96\" oled display": {"price": 2.50, "unit": "Unit"},
    "oled display": {"price": 2.50, "unit": "Unit"},
    "ttp223": {"price": 0.35, "unit": "Unit"},
    "ttp223 touch sensor": {"price": 0.35, "unit": "Unit"},
    "lm358": {"price": 0.25, "unit": "Unit"},
    "lm358 op-amp": {"price": 0.25, "unit": "Unit"},
    "thermistor": {"price": 0.15, "unit": "Unit"},
    "10k ntc thermistor": {"price": 0.15, "unit": "Unit"},
    "mosfet": {"price": 0.45, "unit": "Unit"},
    "power mosfet": {"price": 0.45, "unit": "Unit"},
    "irf540n": {"price": 0.45, "unit": "Unit"},
    "bc547": {"price": 0.08, "unit": "Unit"},
    "bc547 transistor": {"price": 0.08, "unit": "Unit"},
    "transistor": {"price": 0.08, "unit": "Unit"},
    "resistor": {"price": 0.02, "unit": "Unit"},
    "resistor kit": {"price": 0.02, "unit": "Unit"},
    "capacitor": {"price": 0.03, "unit": "Unit"},
    "capacitor kit": {"price": 0.03, "unit": "Unit"},
    "pcb": {"price": 1.80, "unit": "Unit"},
    "pcb board": {"price": 1.80, "unit": "Unit"},
    "sensor": {"price": 0.50, "unit": "Unit"},
    "sensor module": {"price": 0.50, "unit": "Unit"},
}


def fetch_commodity_price(commodity: str) -> dict:
    """
    Fetches the current market price for a commodity or component.
    Introduces +/-5% volatility to simulate real-time pricing.
    """
    lookup_key = commodity.lower().strip()
    market_data = MARKET_PRICES.get(lookup_key)

    if market_data is None:
        # Try partial match
        for key, data in MARKET_PRICES.items():
            if key in lookup_key or lookup_key in key:
                market_data = data
                break

    if market_data is None:
        return {"error": f"Commodity '{commodity}' not found in market index."}

    base_price = market_data["price"]
    fluctuation = random.uniform(-0.05, 0.05)
    live_price = base_price * (1 + fluctuation)

    return {
        "commodity": commodity,
        "live_price_usd": round(live_price, 2),
        "currency": "USD",
        "unit": market_data["unit"],
        "market_trend": "up" if fluctuation > 0 else "down",
    }


def validate_vendor_prices(offered_materials: list) -> list:
    """
    Cross-checks each vendor-offered material price against market rates.
    Returns a list of dicts with market comparison for each material.
    """
    comparisons = []
    for mat in offered_materials:
        material_name = mat.get("material", "")
        vendor_price = mat.get("unit_price_usd", 0) or 0

        market_info = fetch_commodity_price(material_name)

        if "error" in market_info:
            comparisons.append({
                "material": material_name,
                "vendor_price": vendor_price,
                "market_price": None,
                "markup_pct": None,
                "verdict": "No market data available",
            })
        else:
            market_price = market_info["live_price_usd"]

            # Prevent division by zero
            if market_price > 0 and vendor_price > 0:
                markup_pct = round((vendor_price - market_price) / market_price * 100, 1)
            elif vendor_price == 0:
                markup_pct = 0
                comparisons.append({
                    "material": material_name,
                    "vendor_price": vendor_price,
                    "market_price": market_price,
                    "markup_pct": 0,
                    "verdict": "Price not provided by vendor",
                })
                continue
            else:
                markup_pct = 0

            if markup_pct > 15:
                verdict = "OVERPRICED"
            elif markup_pct > 5:
                verdict = "Above market"
            elif markup_pct < -5:
                verdict = "Below market (good deal)"
            else:
                verdict = "Fair market price"

            comparisons.append({
                "material": material_name,
                "vendor_price": vendor_price,
                "market_price": market_price,
                "markup_pct": markup_pct,
                "verdict": verdict,
            })

    return comparisons


if __name__ == "__main__":
    test_materials = [
        {"material": "ESP32-WROOM-32U", "unit_price_usd": 3.45},
        {"material": "SX1276 LoRa Transceiver", "unit_price_usd": 4.15},
        {"material": "0.96\" OLED Display", "unit_price_usd": 2.80},
    ]
    results = validate_vendor_prices(test_materials)
    for r in results:
        print(f"{r['material']}: Vendor ${r['vendor_price']} vs Market ${r['market_price']} "
              f"({r['markup_pct']:+.1f}%) -> {r['verdict']}")
