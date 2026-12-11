"""
Prezzo e guadagno (royalty) dei libri cartacei KDP.

Royalty KDP per il cartaceo = prezzo di listino (senza IVA nei mercati europei) × percentuale
di royalty − costo di stampa. Il COSTO DI STAMPA qui è solo una STIMA di partenza: KDP mostra
quello esatto nella pagina "Prezzi" dopo il caricamento degli interni; inseriscilo nella
scheda Amazon e il calcolo diventa preciso. Anche la percentuale di royalty è modificabile.
"""

MARKETPLACES = {
    "amazon.it": {"label": "Amazon.it", "currency": "EUR", "symbol": "€", "vat": 0.04},
    "amazon.de": {"label": "Amazon.de", "currency": "EUR", "symbol": "€", "vat": 0.07},
    "amazon.fr": {"label": "Amazon.fr", "currency": "EUR", "symbol": "€", "vat": 0.055},
    "amazon.es": {"label": "Amazon.es", "currency": "EUR", "symbol": "€", "vat": 0.04},
    "amazon.nl": {"label": "Amazon.nl", "currency": "EUR", "symbol": "€", "vat": 0.09},
    "amazon.co.uk": {"label": "Amazon.co.uk", "currency": "GBP", "symbol": "£", "vat": 0.0},
    "amazon.com": {"label": "Amazon.com", "currency": "USD", "symbol": "$", "vat": 0.0},
}

# Stima del costo di stampa, interni in bianco e nero: (prezzo fisso fino a 108 pagine,
# quota fissa + quota per pagina da 110 pagine in su). DA VERIFICARE su KDP.
_ESTIMATE = {
    "EUR": (2.05, 0.75, 0.012),
    "GBP": (1.80, 0.85, 0.010),
    "USD": (2.30, 1.00, 0.012),
}


def estimated_cost(marketplace: str, page_count: int) -> float:
    flat, fixed, per_page = _ESTIMATE[MARKETPLACES[marketplace]["currency"]]
    return round(flat if page_count <= 108 else fixed + per_page * page_count, 2)


def royalty(marketplace: str, price: float, cost: float, rate_percent: float) -> float:
    net = price / (1 + MARKETPLACES[marketplace]["vat"])
    return round(net * rate_percent / 100 - cost, 2)


def minimum_price(marketplace: str, cost: float, rate_percent: float) -> float:
    """Prezzo sotto il quale la royalty sarebbe negativa (KDP non lo accetta)."""
    if rate_percent <= 0:
        return 0.0
    return round(cost / (rate_percent / 100) * (1 + MARKETPLACES[marketplace]["vat"]) + 0.005, 2)


def table(publishing: dict, page_count: int) -> list[dict]:
    rate = float(publishing.get("royalty_rate") or 60)
    rows = []
    for key, mk in MARKETPLACES.items():
        saved = publishing.get("prices", {}).get(key, {})
        estimate = estimated_cost(key, page_count)
        cost = float(saved["cost"]) if saved.get("cost") not in (None, "") else estimate
        price = float(saved["price"]) if saved.get("price") not in (None, "") else None
        rows.append({
            "marketplace": key, **mk,
            "cost": cost, "cost_is_estimate": saved.get("cost") in (None, ""),
            "price": price,
            "minimum": minimum_price(key, cost, rate),
            "royalty": royalty(key, price, cost, rate) if price else None,
        })
    return rows
