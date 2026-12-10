def apply_discount(price, discount_pct):
    return price * (1 - discount_pct / 100)

def cart_total(items, discount_pct=0):
    total = sum(p * q for p, q in items)
    return apply_discount(total, discount_pct)
