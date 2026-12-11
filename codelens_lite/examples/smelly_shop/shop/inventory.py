"""Inventory with far too many responsibilities (God Class)."""


class Inventory:
    def __init__(self):
        self.stock = {}
        self.prices = {}
        self.log = []
        self.low_limit = 5

    def add_item(self, name, qty, price):
        self.stock[name] = self.stock.get(name, 0) + qty
        self.prices[name] = price
        self.log.append(("add", name, qty))

    def remove_item(self, name, qty):
        if name not in self.stock or self.stock[name] < qty:
            raise ValueError("not enough stock for " + name)
        self.stock[name] -= qty
        self.log.append(("remove", name, qty))

    def get_qty(self, name):
        return self.stock.get(name, 0)

    def get_price(self, name):
        return self.prices[name]

    def has_item(self, name):
        return name in self.stock

    def is_low(self, name):
        return self.get_qty(name) < self.low_limit

    def low_items(self):
        return [n for n in self.stock if self.is_low(n)]

    def total_value(self):
        return sum(self.stock[n] * self.prices[n] for n in self.stock)

    def item_names(self):
        return sorted(self.stock)

    def count_items(self):
        return len(self.stock)

    def clear_log(self):
        self.log = []

    def log_size(self):
        return len(self.log)

    def last_log(self):
        return self.log[-1] if self.log else None

    def set_price(self, name, price):
        self.prices[name] = price

    def apply_discount(self, name, percent):
        self.prices[name] = round(self.prices[name] * (1 - percent / 100), 2)

    def restock_low(self, amount):
        for name in self.low_items():
            self.add_item(name, amount, self.prices[name])

    def describe(self):
        return ", ".join(f"{n}x{self.stock[n]}" for n in self.item_names())
