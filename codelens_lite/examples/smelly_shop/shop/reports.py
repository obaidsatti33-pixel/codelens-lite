"""Report helpers that import many modules (High Coupling)."""

import collections
import csv
import datetime
import io
import json
import math
import os
import random
import re
import sys

from shop.inventory import Inventory


def stock_report(inventory: Inventory) -> str:
    rows = [(n, inventory.get_qty(n)) for n in inventory.item_names()]
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["item", "qty"])
    writer.writerows(rows)
    stamp = datetime.date(2026, 1, 1).isoformat()
    counts = collections.Counter(q for _, q in rows)
    summary = {"date": stamp, "distinct": len(counts), "root": math.sqrt(len(rows))}
    clean = re.sub(r"\s+", " ", buffer.getvalue())
    return json.dumps(summary) + clean + os.sep + str(random.Random(1).randint(1, 1)) + sys.platform[:0]
