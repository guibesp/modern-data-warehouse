"""Day-by-day simulation of the store.

The simulation is a pure function of ``(seed, start, day)``: replaying it always yields the same
operational state, which is what makes the demo, the failure scenarios and the tests reproducible.
Nothing in this module performs I/O.
"""

from __future__ import annotations

import heapq
import random
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from source_simulator import catalog

CENT = Decimal("0.01")
INITIAL_CUSTOMERS = 800
BASE_ORDERS_PER_DAY = 48
BROWSING_SESSIONS_PER_DAY = 420
# Relative demand per UTC hour. The store trades in UTC-3, so the evening peak crosses UTC midnight.
HOUR_WEIGHTS = [9, 9, 6, 4, 2, 1, 1, 1, 1, 1, 2, 3, 5, 6, 7, 8, 7, 7, 7, 7, 7, 8, 9, 10]
WEEKDAY_FACTOR = [1.05, 1.0, 0.98, 1.0, 1.1, 0.95, 0.92]


def money(value: float | Decimal) -> Decimal:
    return Decimal(str(value)).quantize(CENT)


def midnight(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC)


@dataclass
class DayChanges:
    """Rows created or modified in each source system during one UTC day."""

    day: date
    customers: dict[int, dict] = field(default_factory=dict)
    products: dict[int, dict] = field(default_factory=dict)
    deleted_products: list[int] = field(default_factory=list)
    orders: dict[int, dict] = field(default_factory=dict)
    order_items: list[dict] = field(default_factory=list)
    payments: dict[str, dict] = field(default_factory=dict)
    campaigns: dict[str, dict] = field(default_factory=dict)
    campaign_spend: dict[tuple[str, date], dict] = field(default_factory=dict)
    inventory: list[dict] = field(default_factory=list)


class World:
    def __init__(self, seed: int, start: date) -> None:
        self.seed = seed
        self.start = start
        self.next_day = start
        self.customers: dict[int, dict] = {}
        self.products: dict[int, dict] = {}
        self.orders: dict[int, dict] = {}
        self.items_by_order: dict[int, list[dict]] = {}
        self.payments: dict[str, dict] = {}
        self.stock: dict[tuple[str, int], int] = {}
        self.spend: dict[tuple[str, date], dict] = {}
        self._agenda: list[tuple[datetime, int, str, int]] = []
        self._agenda_sequence = 0
        self._item_sequence = 0
        self._bootstrap = DayChanges(start)
        self._seed_reference_data()

    # -- public API ---------------------------------------------------------------------------

    def advance(self) -> DayChanges:
        """Simulate the next day and return what changed in the operational systems."""
        day = self.next_day
        rng = random.Random(f"{self.seed}:{day}")
        changes = self._bootstrap if day == self.start else DayChanges(day)
        self._change_customers(day, rng, changes)
        self._change_catalog(day, rng, changes)
        self._place_orders(day, rng, changes)
        self._run_agenda(day, rng, changes)
        self._report_campaigns(day, rng, changes)
        self._count_inventory(day, rng, changes)
        self.next_day = day + timedelta(days=1)
        return changes

    def run_until(self, last_day: date) -> Iterator[DayChanges]:
        while self.next_day <= last_day:
            yield self.advance()

    def active_campaigns(self, day: date) -> list[tuple]:
        offset = (day - self.start).days
        return [c for c in catalog.CAMPAIGNS if c[3] <= offset < c[3] + c[4]]

    # -- reference data -----------------------------------------------------------------------

    def _seed_reference_data(self) -> None:
        rng = random.Random(f"{self.seed}:reference")
        product_id = 0
        for category, (nouns, low, high, cost_share) in catalog.CATEGORIES.items():
            for noun in nouns:
                for line in catalog.PRODUCT_LINES:
                    product_id += 1
                    price = money(rng.uniform(low, high))
                    self.products[product_id] = {
                        "product_id": product_id,
                        "sku": f"SKU-{product_id:04d}",
                        "product_name": f"{line} {noun}",
                        "category": category,
                        "list_price": price,
                        "unit_cost": money(price * Decimal(str(cost_share))),
                    }
                    for warehouse, share in catalog.WAREHOUSES:
                        self.stock[warehouse, product_id] = int(rng.randint(60, 200) * share)
        for _ in range(INITIAL_CUSTOMERS):
            created = midnight(self.start) - timedelta(seconds=rng.randint(3600, 400 * 86400))
            self._new_customer(created, rng, self._bootstrap)
        self._bootstrap.products = {key: dict(row) for key, row in self.products.items()}

    def _new_customer(self, created: datetime, rng: random.Random, changes: DayChanges) -> int:
        customer_id = len(self.customers) + 1
        first, last = rng.choice(catalog.FIRST_NAMES), rng.choice(catalog.LAST_NAMES)
        city, state = self._pick_city(rng)
        email = f"customer{customer_id}@example.com"
        self.customers[customer_id] = {
            "customer_id": customer_id,
            "full_name": f"{first} {last}",
            # Free-text entry: casing and padding are not reliable in the source.
            "email": f" {email.upper()}" if rng.random() < 0.05 else email,
            "city": city,
            "state": state.lower() if rng.random() < 0.04 else state,
            "loyalty_tier": "bronze",
            "created_at": created,
            "updated_at": created,
        }
        changes.customers[customer_id] = dict(self.customers[customer_id])
        return customer_id

    @staticmethod
    def _pick_city(rng: random.Random) -> tuple[str, str]:
        city, state, _ = rng.choices(catalog.CITIES, weights=[c[2] for c in catalog.CITIES])[0]
        return city, state

    # -- daily processes ----------------------------------------------------------------------

    def _change_customers(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        for customer_id in rng.sample(sorted(self.customers), k=len(self.customers) // 200):
            customer = self.customers[customer_id]
            customer["city"], customer["state"] = self._pick_city(rng)
            customer["updated_at"] = self._moment(day, rng)
            changes.customers[customer_id] = dict(customer)

    def _change_catalog(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        if day == self.start:
            return
        for product_id in rng.sample(sorted(self.products), k=1):
            product = self.products[product_id]
            factor = Decimal(str(round(rng.uniform(0.9, 1.12), 3)))
            product["list_price"] = money(product["list_price"] * factor)
            if rng.random() < 0.4:
                product["unit_cost"] = money(product["unit_cost"] * Decimal("1.04"))
            changes.products[product_id] = dict(product)
        # The catalogue service purges retired products instead of flagging them.
        if (day - self.start).days % 24 == 0:
            product_id = rng.choice(sorted(self.products))
            del self.products[product_id]
            changes.products.pop(product_id, None)
            changes.deleted_products.append(product_id)

    def _place_orders(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        growth = 1 + (day - self.start).days * 0.002
        expected = BASE_ORDERS_PER_DAY * WEEKDAY_FACTOR[day.weekday()] * growth
        moments = sorted(
            self._moment(day, rng) for _ in range(max(1, round(rng.gauss(expected, 5))))
        )
        campaigns = self.active_campaigns(day)
        for placed_at in moments:
            if rng.random() < 0.22:
                signed_up = max(placed_at - timedelta(minutes=9), midnight(day))
                customer_id = self._new_customer(signed_up, rng, changes)
            else:
                # Skewed towards low ids, so a minority of customers drives repeat purchases.
                customer_id = 1 + int(len(self.customers) * rng.random() ** 1.7)
            order_id = len(self.orders) + 1
            tracked = rng.random() < 0.9
            campaign = rng.choice(campaigns)[0] if rng.random() < 0.45 else None
            items = self._order_lines(order_id, placed_at, rng)
            self.items_by_order[order_id] = items
            self.orders[order_id] = {
                "order_id": order_id,
                "customer_id": customer_id,
                "session_id": f"s-{day:%Y%m%d}-o{order_id}" if tracked else None,
                "sales_channel": "app" if rng.random() < 0.38 else "web",
                "status": "pending",
                "shipping_fee": money(rng.choice([0, 0, 12.9, 19.9, 29.9])),
                "placed_at": placed_at,
                "shipped_at": None,
                "delivered_at": None,
                "cancelled_at": None,
                "updated_at": placed_at,
                "_campaign": campaign,
            }
            changes.orders[order_id] = dict(self.orders[order_id])
            changes.order_items.extend(items)
            self._schedule(placed_at + timedelta(seconds=rng.randint(20, 90)), "pay", order_id)

    def _order_lines(self, order_id: int, placed_at: datetime, rng: random.Random) -> list[dict]:
        count = rng.choices([1, 2, 3, 4], weights=[52, 28, 14, 6])[0]
        lines = []
        for number, product_id in enumerate(rng.sample(sorted(self.products), k=count), start=1):
            product = self.products[product_id]
            quantity = rng.choices([1, 2, 3], weights=[78, 17, 5])[0]
            gross = product["list_price"] * quantity
            discount = money(gross * Decimal("0.1")) if rng.random() < 0.2 else Decimal("0.00")
            self._item_sequence += 1
            lines.append(
                {
                    "order_item_id": self._item_sequence,
                    "order_id": order_id,
                    "line_number": number,
                    "product_id": product_id,
                    "quantity": quantity,
                    "unit_price": product["list_price"],
                    "discount_amount": discount,
                    "updated_at": placed_at,
                }
            )
        return lines

    # -- order and payment lifecycle ----------------------------------------------------------

    def _run_agenda(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        handlers = {
            "pay": self._attempt_payment,
            "capture": self._capture_payment,
            "ship": self._ship,
            "deliver": self._deliver,
            "return": self._return,
            "expire": self._expire,
        }
        end = midnight(day + timedelta(days=1))
        while self._agenda and self._agenda[0][0] < end:
            moment, _, action, order_id = heapq.heappop(self._agenda)
            handlers[action](moment, order_id, rng, changes)

    def _schedule(self, moment: datetime, action: str, order_id: int) -> None:
        self._agenda_sequence += 1
        heapq.heappush(self._agenda, (moment, self._agenda_sequence, action, order_id))

    def _attempt_payment(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        attempt = 1 + sum(1 for n in (1, 2) if f"pay-{order_id}-{n}" in self.payments)
        method = rng.choices(["pix", "credit_card", "boleto"], weights=[44, 46, 10])[0]
        total = self.orders[order_id]["shipping_fee"] + sum(
            item["unit_price"] * item["quantity"] - item["discount_amount"]
            for item in self.items_by_order[order_id]
        )
        payment = {
            "payment_id": f"pay-{order_id}-{attempt}",
            "order_id": order_id,
            "attempt": attempt,
            "method": method,
            "status": "PENDING",
            "amount_cents": int(total * 100),
            "created_at": moment,
            "updated_at": moment,
        }
        self.payments[payment["payment_id"]] = payment
        if method == "credit_card" and rng.random() < 0.12:
            payment["status"] = "FAILED"
            if attempt == 1 and rng.random() < 0.7:
                self._schedule(moment + timedelta(minutes=rng.randint(2, 30)), "pay", order_id)
            else:
                self._schedule(moment + timedelta(days=3), "expire", order_id)
        elif method == "boleto" and rng.random() < 0.25:
            self._schedule(moment + timedelta(days=3), "expire", order_id)
        else:
            delay = {
                "pix": timedelta(minutes=rng.randint(1, 20)),
                "credit_card": timedelta(seconds=rng.randint(2, 30)),
                "boleto": timedelta(hours=rng.randint(12, 60)),
            }[method]
            self._schedule(moment + delay, "capture", order_id)
        self._publish_payment(payment, rng, changes)

    def _publish_payment(self, payment: dict, rng: random.Random, changes: DayChanges) -> None:
        # The provider publishes ~3% of updates one day late while keeping the original updated_at.
        late = timedelta(days=1) if rng.random() < 0.03 else timedelta()
        changes.payments[payment["payment_id"]] = {
            **payment,
            "visible_at": payment["updated_at"] + late,
        }

    def _latest_payment(self, order_id: int) -> dict:
        second = self.payments.get(f"pay-{order_id}-2")
        return second or self.payments[f"pay-{order_id}-1"]

    def _capture_payment(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        payment = self._latest_payment(order_id)
        payment.update(status="CAPTURED", updated_at=moment)
        self._publish_payment(payment, rng, changes)
        self._update_order(order_id, moment, changes, status="paid")
        self._schedule(moment + timedelta(hours=rng.randint(10, 48)), "ship", order_id)

    def _ship(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        self._update_order(order_id, moment, changes, status="shipped", shipped_at=moment)
        self._schedule(moment + timedelta(hours=rng.randint(24, 168)), "deliver", order_id)

    def _deliver(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        self._update_order(order_id, moment, changes, status="delivered", delivered_at=moment)
        customer = self.customers[self.orders[order_id]["customer_id"]]
        upgrade = {"bronze": ("silver", 0.05), "silver": ("gold", 0.08)}.get(
            customer["loyalty_tier"]
        )
        if upgrade and rng.random() < upgrade[1]:
            customer.update(loyalty_tier=upgrade[0], updated_at=max(moment, customer["updated_at"]))
            changes.customers[customer["customer_id"]] = dict(customer)
        if rng.random() < 0.04:
            self._schedule(moment + timedelta(days=rng.randint(2, 9)), "return", order_id)

    def _return(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        self._update_order(order_id, moment, changes, status="returned")
        payment = self._latest_payment(order_id)
        payment.update(status="REFUNDED", updated_at=moment)
        self._publish_payment(payment, rng, changes)

    def _expire(
        self, moment: datetime, order_id: int, rng: random.Random, changes: DayChanges
    ) -> None:
        self._update_order(order_id, moment, changes, status="cancelled", cancelled_at=moment)

    def _update_order(
        self, order_id: int, moment: datetime, changes: DayChanges, **values: object
    ) -> None:
        self.orders[order_id].update(updated_at=moment, **values)
        changes.orders[order_id] = dict(self.orders[order_id])

    # -- marketing and inventory --------------------------------------------------------------

    def _report_campaigns(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        reported_at = midnight(day) + timedelta(hours=23)
        if day == self.start:
            for code, name, channel, offset, days, budget in catalog.CAMPAIGNS:
                first = self.start + timedelta(days=offset)
                changes.campaigns[code] = {
                    "campaign_code": code,
                    "campaign_name": name,
                    "channel": channel,
                    "starts_on": first,
                    "ends_on": first + timedelta(days=days - 1) if days < 3650 else None,
                    "daily_budget_cents": int(budget * 100),
                    "updated_at": midnight(day),
                }
        for code, _, channel, _, _, budget in self.active_campaigns(day):
            spend = budget * rng.uniform(0.82, 1.0)
            clicks = int(spend / {"email": 0.15, "affiliate": 1.1}.get(channel, 1.9))
            row = {
                "campaign_code": code,
                "spend_date": day,
                "impressions": clicks * rng.randint(28, 70),
                "clicks": clicks,
                "spend_cents": int(spend * 100),
                "updated_at": reported_at,
            }
            self.spend[code, day] = row
            changes.campaign_spend[code, day] = dict(row)
        # Ad platforms restate the previous day after filtering invalid traffic.
        yesterday = day - timedelta(days=1)
        for (code, spend_date), row in self.spend.items():
            if spend_date == yesterday and rng.random() < 0.5:
                row["clicks"] = int(row["clicks"] * 0.97)
                row["spend_cents"] = int(row["spend_cents"] * 0.97)
                row["updated_at"] = reported_at
                changes.campaign_spend[code, spend_date] = dict(row)

    def _count_inventory(self, day: date, rng: random.Random, changes: DayChanges) -> None:
        for item in changes.order_items:
            warehouse = rng.choices(*zip(*catalog.WAREHOUSES, strict=True))[0]
            key = (warehouse, item["product_id"])
            self.stock[key] = max(0, self.stock[key] - item["quantity"])
        for product_id, product in sorted(self.products.items()):
            for warehouse, _ in catalog.WAREHOUSES:
                key = (warehouse, product_id)
                if self.stock[key] < 12 and rng.random() < 0.25:
                    self.stock[key] += rng.randint(40, 90)
                on_hand = self.stock[key]
                changes.inventory.append(
                    {
                        "snapshot_date": day,
                        "warehouse_code": warehouse,
                        "sku": product["sku"],
                        "on_hand_qty": on_hand,
                        "reserved_qty": min(on_hand, rng.randint(0, 4)),
                    }
                )

    @staticmethod
    def _moment(day: date, rng: random.Random) -> datetime:
        hour = rng.choices(range(24), weights=HOUR_WEIGHTS)[0]
        return midnight(day) + timedelta(hours=hour, seconds=rng.randint(0, 3599))
