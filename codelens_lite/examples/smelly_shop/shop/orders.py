"""Order processing with a long, complex method and duplicated code."""


def process_order(order, inventory, customer_type, coupon):
    total = 0
    lines = []
    problems = []
    for item in order:
        name = item["name"]
        qty = item["qty"]
        if not inventory.has_item(name):
            problems.append("unknown item " + name)
            continue
        if qty <= 0:
            problems.append("bad quantity for " + name)
            continue
        if inventory.get_qty(name) < qty:
            problems.append("not enough " + name)
            continue
        price = inventory.get_price(name)
        line = price * qty
        if customer_type == "gold":
            line = line * 0.8
        elif customer_type == "silver":
            line = line * 0.9
        elif customer_type == "bronze" and qty > 3:
            line = line * 0.95
        if coupon == "SAVE10" and line > 100:
            line = line - 10
        total += line
        lines.append((name, qty, round(line, 2)))
    for name, qty, _ in lines:
        inventory.remove_item(name, qty)
    if total > 500:
        total = total * 0.97
    return {"lines": lines, "total": round(total, 2), "problems": problems}


def print_invoice(result):
    out = []
    out.append("INVOICE")
    out.append("-------")
    for name, qty, line in result["lines"]:
        out.append(f"{name:<10} {qty:>3} {line:>8.2f}")
    out.append("-------")
    out.append(f"ITEMS {len(result['lines'])}")
    out.append(f"TOTAL {result['total']:.2f}")
    return "\n".join(out)


def print_receipt(result):
    out = []
    out.append("RECEIPT")
    out.append("-------")
    for name, qty, line in result["lines"]:
        out.append(f"{name:<10} {qty:>3} {line:>8.2f}")
    out.append("-------")
    out.append(f"ITEMS {len(result['lines'])}")
    out.append(f"PAID {result['total']:.2f}")
    return "\n".join(out)
