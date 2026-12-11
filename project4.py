"""Courier Tracking System - logic layer (stdlib only). UI: courier_app.py (Streamlit).

Day 1: file handling (bulk-booking CSV import, shipments CSV export)
Day 2: data structure -> graph as adjacency list (dict of lists) + min-heap
Day 3: algorithm      -> Dijkstra shortest route, O((V+E) log V)
Day 4: 3NF SQLite DB  -> 5 tables + 1 view, 6 join queries, transactions (COMMIT/ROLLBACK)
Day 5: OOP + interface (ABC Tariff) + threads/locks (concurrent bookings)

Self-check:  python project4.py
"""
import csv
import heapq
import sqlite3
import threading
from abc import ABC, abstractmethod

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers(
  customer_id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS hubs(
  hub_id INTEGER PRIMARY KEY, city TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS routes(
  hub_a INTEGER NOT NULL REFERENCES hubs(hub_id),
  hub_b INTEGER NOT NULL REFERENCES hubs(hub_id),
  km INTEGER NOT NULL CHECK(km > 0),
  PRIMARY KEY(hub_a, hub_b));
CREATE TABLE IF NOT EXISTS shipments(
  shipment_id INTEGER PRIMARY KEY,
  tracking_no TEXT UNIQUE NOT NULL,
  sender_id INTEGER NOT NULL REFERENCES customers(customer_id),
  receiver_id INTEGER NOT NULL REFERENCES customers(customer_id),
  origin_hub INTEGER NOT NULL REFERENCES hubs(hub_id),
  dest_hub INTEGER NOT NULL REFERENCES hubs(hub_id),
  weight_kg REAL NOT NULL CHECK(weight_kg > 0),
  service TEXT NOT NULL CHECK(service IN ('Standard','Express')),
  cost REAL NOT NULL,                      -- price fixed at booking time
  booked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tracking_events(
  event_id INTEGER PRIMARY KEY,
  shipment_id INTEGER NOT NULL REFERENCES shipments(shipment_id),
  hub_id INTEGER NOT NULL REFERENCES hubs(hub_id),
  status TEXT NOT NULL CHECK(status IN ('Booked','In Transit','Out for Delivery','Delivered')),
  ts TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
-- current status = the shipment's latest event
CREATE VIEW IF NOT EXISTS current_status AS
SELECT s.tracking_no, cs.name AS sender, cr.name AS receiver, ho.city AS origin,
       hd.city AS destination, s.service, s.weight_kg, s.cost,
       e.status, e.hub_id AS current_hub, hc.city AS current_city, e.ts AS updated_at
FROM shipments s
JOIN customers cs ON cs.customer_id = s.sender_id
JOIN customers cr ON cr.customer_id = s.receiver_id
JOIN hubs ho ON ho.hub_id = s.origin_hub
JOIN hubs hd ON hd.hub_id = s.dest_hub
JOIN tracking_events e ON e.shipment_id = s.shipment_id
 AND e.event_id = (SELECT MAX(event_id) FROM tracking_events WHERE shipment_id = s.shipment_id)
JOIN hubs hc ON hc.hub_id = e.hub_id;
"""

CITIES = ["Delhi", "Jaipur", "Mumbai", "Pune", "Hyderabad", "Bangalore", "Chennai", "Kolkata"]
ROUTES = [("Delhi", "Jaipur", 280), ("Delhi", "Mumbai", 1400), ("Delhi", "Kolkata", 1500),
          ("Delhi", "Hyderabad", 1550), ("Jaipur", "Mumbai", 1150), ("Mumbai", "Pune", 150),
          ("Pune", "Bangalore", 840), ("Pune", "Hyderabad", 560), ("Hyderabad", "Bangalore", 570),
          ("Hyderabad", "Chennai", 630), ("Bangalore", "Chennai", 350), ("Kolkata", "Chennai", 1670),
          ("Kolkata", "Hyderabad", 1500)]
CUSTOMERS = [("Asha Rao", "9000000001"), ("Ravi Kumar", "9000000002"), ("Meena Iyer", "9000000003")]


# ---------- Day 5: interface + implementations ----------
class Tariff(ABC):
    @abstractmethod
    def price(self, weight_kg: float, km: int) -> float: ...


class StandardTariff(Tariff):
    def price(self, weight_kg, km):
        return round(40 + 12 * weight_kg + 0.05 * km, 2)


class ExpressTariff(Tariff):
    def price(self, weight_kg, km):
        return round(1.8 * StandardTariff().price(weight_kg, km) + 60, 2)


TARIFFS = {"Standard": StandardTariff(), "Express": ExpressTariff()}


# ---------- Day 2 + 3: graph (dict adjacency list) and Dijkstra with a min-heap ----------
def dijkstra(graph, src, dst, trace=None):
    """graph: {hub: [(neighbour, km), ...]}. Returns (km, [hub ids]) or (None, []).
    If `trace` is a list, one dict per heap pop is appended (used by the UI to show the algorithm)."""
    dist, prev, heap = {src: 0}, {}, [(0, src)]
    while heap:
        d, u = heapq.heappop(heap)
        step = {"pop": u, "dist": d, "relaxed": []}
        if trace is not None:
            trace.append(step)
        if u == dst:
            step["heap"], step["best"] = sorted(heap), dict(dist)
            path = [u]
            while path[-1] != src:
                path.append(prev[path[-1]])
            return d, path[::-1]
        if d > dist.get(u, float("inf")):
            step["stale"] = True
            step["heap"], step["best"] = sorted(heap), dict(dist)
            continue  # stale heap entry
        for v, km in graph.get(u, []):
            nd = d + km
            if nd < dist.get(v, float("inf")):
                dist[v], prev[v] = nd, u
                heapq.heappush(heap, (nd, v))
                step["relaxed"].append((v, nd))
        step["heap"], step["best"] = sorted(heap), dict(dist)
    return None, []


class CourierSystem:
    def __init__(self, path="courier.db"):
        # autocommit mode: BEGIN/COMMIT/ROLLBACK are issued explicitly
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()  # one shared connection -> serialise access
        if not self.db.execute("SELECT 1 FROM hubs").fetchone():
            self._seed()

    def _seed(self):
        self.db.executemany("INSERT INTO hubs(city) VALUES(?)", [(c,) for c in CITIES])
        ids = {c: i for i, c in self.db.execute("SELECT hub_id, city FROM hubs")}
        self.db.executemany("INSERT INTO routes VALUES(?,?,?)", [(ids[a], ids[b], km) for a, b, km in ROUTES])
        self.db.executemany("INSERT INTO customers(name,phone) VALUES(?,?)", CUSTOMERS)

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    # ---- master data ----
    def hubs(self):
        return self.q("SELECT hub_id, city FROM hubs ORDER BY city")

    def customers(self):
        return self.q("SELECT customer_id, name, phone FROM customers ORDER BY name")

    def add_customer(self, name, phone):
        name, phone = name.strip(), phone.strip()
        if not name or not phone.isdigit() or len(phone) != 10:
            raise ValueError("Name required and phone must be 10 digits")
        with self.lock:
            try:
                return self.db.execute("INSERT INTO customers(name,phone) VALUES(?,?)", (name, phone)).lastrowid
            except sqlite3.IntegrityError:
                raise ValueError("Phone already registered")

    def _graph(self):  # build adjacency list from the routes table (undirected)
        g = {}
        for a, b, km in self.db.execute("SELECT hub_a, hub_b, km FROM routes"):
            g.setdefault(a, []).append((b, km))
            g.setdefault(b, []).append((a, km))
        return g

    def route(self, origin, dest, trace=None):
        with self.lock:
            return dijkstra(self._graph(), origin, dest, trace)

    def adjacency(self):
        """The in-memory graph exactly as the algorithm sees it: {hub_id: [(neighbour_id, km)]}."""
        with self.lock:
            return self._graph()

    TABLES = ("customers", "hubs", "routes", "shipments", "tracking_events", "current_status")

    def dump(self, table):
        """(column names, rows) of a whole table/view, for the DB explorer."""
        if table not in self.TABLES:
            raise ValueError("Unknown table")
        with self.lock:
            cur = self.db.execute(f"SELECT * FROM {table}")
            return [c[0] for c in cur.description], cur.fetchall()

    def rows_of(self, tracking_no):
        """The raw shipments row and tracking_events rows behind one tracking number."""
        with self.lock:
            a = self.db.execute("SELECT * FROM shipments WHERE tracking_no=?", (tracking_no,))
            ship = ([c[0] for c in a.description], a.fetchall())
            b = self.db.execute("SELECT e.* FROM tracking_events e JOIN shipments s USING(shipment_id)"
                                " WHERE s.tracking_no=? ORDER BY e.event_id", (tracking_no,))
            return ship, ([c[0] for c in b.description], b.fetchall())

    # ---- booking (transaction) ----
    def _book(self, sender, receiver, origin, dest, weight, service):
        """Caller must hold the lock and own the transaction."""
        if service not in TARIFFS:
            raise ValueError(f"Unknown service {service!r}")
        if weight <= 0:
            raise ValueError("Weight must be positive")
        if sender == receiver:
            raise ValueError("Sender and receiver must differ")
        km = 0 if origin == dest else dijkstra(self._graph(), origin, dest)[0]
        if km is None:
            raise ValueError("No route between these hubs")
        nxt = self.db.execute("SELECT COALESCE(MAX(shipment_id),0)+1 FROM shipments").fetchone()[0]
        tn = f"CT{nxt:06d}"
        sid = self.db.execute(
            "INSERT INTO shipments(tracking_no,sender_id,receiver_id,origin_hub,dest_hub,weight_kg,service,cost)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (tn, sender, receiver, origin, dest, weight, service, TARIFFS[service].price(weight, km))).lastrowid
        self.db.execute("INSERT INTO tracking_events(shipment_id,hub_id,status) VALUES(?,?,'Booked')", (sid, origin))
        return tn

    def book(self, sender, receiver, origin, dest, weight, service):
        with self.lock:
            self.db.execute("BEGIN")
            try:
                tn = self._book(sender, receiver, origin, dest, weight, service)
                self.db.execute("COMMIT")
                return tn
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    def book_many(self, rows):
        """All-or-nothing bulk booking: one bad row rolls back every earlier row."""
        with self.lock:
            self.db.execute("BEGIN")
            try:
                out = [self._book(*r) for r in rows]
                self.db.execute("COMMIT")
                return out
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    # ---- movement (transaction) ----
    def advance(self, tracking_no):
        """One step: next hub on the shortest route -> Out for Delivery -> Delivered."""
        with self.lock:
            row = self.db.execute(
                "SELECT s.shipment_id, s.dest_hub, v.current_hub, v.status FROM shipments s"
                " JOIN current_status v USING(tracking_no) WHERE tracking_no=?", (tracking_no,)).fetchone()
            if not row:
                raise ValueError("Unknown tracking number")
            sid, dest, hub, status = row
            if status == "Delivered":
                raise ValueError("Already delivered")
            if status == "Out for Delivery":
                new_hub, new_status = hub, "Delivered"
            elif hub == dest:
                new_hub, new_status = hub, "Out for Delivery"
            else:
                new_hub = dijkstra(self._graph(), hub, dest)[1][1]
                new_status = "Out for Delivery" if new_hub == dest else "In Transit"
            self.db.execute("BEGIN")
            try:
                self.db.execute("INSERT INTO tracking_events(shipment_id,hub_id,status) VALUES(?,?,?)",
                                (sid, new_hub, new_status))
                self.db.execute("COMMIT")
            except Exception:
                self.db.execute("ROLLBACK")
                raise
            return new_status

    # ---- 6 join queries ----
    def timeline(self, tracking_no):  # 1
        return self.q("SELECT e.ts, h.city, e.status FROM tracking_events e"
                      " JOIN shipments s USING(shipment_id) JOIN hubs h ON h.hub_id=e.hub_id"
                      " WHERE s.tracking_no=? ORDER BY e.event_id", (tracking_no,))

    def shipment(self, tracking_no):  # 2 (the view joins 6 tables)
        return self.q("SELECT * FROM current_status WHERE tracking_no=?", (tracking_no,))

    def shipments(self, status=None):  # 3
        sql = ("SELECT tracking_no,sender,receiver,origin,destination,service,cost,status,current_city"
               " FROM current_status")
        return self.q(sql + (" WHERE status=?" if status else "") + " ORDER BY tracking_no",
                      (status,) if status else ())

    def hub_load(self):  # 4: parcels currently sitting at each hub
        return self.q("SELECT h.city, COUNT(v.tracking_no) FROM hubs h"
                      " LEFT JOIN current_status v ON v.current_hub=h.hub_id AND v.status!='Delivered'"
                      " GROUP BY h.hub_id ORDER BY 2 DESC, h.city")

    def customer_summary(self):  # 5
        return self.q("SELECT c.name, c.phone, COUNT(s.shipment_id), COALESCE(ROUND(SUM(s.cost),2),0)"
                      " FROM customers c LEFT JOIN shipments s ON s.sender_id=c.customer_id"
                      " GROUP BY c.customer_id ORDER BY 3 DESC, c.name")

    def status_counts(self):  # 6
        return self.q("SELECT status, COUNT(*) FROM current_status GROUP BY status")

    # ---- Day 1: file handling ----
    def import_bookings(self, text):
        """CSV text: sender_phone,receiver_phone,origin,destination,weight,service (cities by name)."""
        rows = [r for r in csv.reader(text.splitlines()) if r and r[0] != "sender_phone"]
        cust = {p: i for i, p in self.q("SELECT customer_id, phone FROM customers")}
        hub = {c: i for i, c in self.q("SELECT hub_id, city FROM hubs")}
        try:
            parsed = [(cust[s.strip()], cust[r.strip()], hub[o.strip().title()], hub[d.strip().title()],
                       float(w), sv.strip().title()) for s, r, o, d, w, sv in rows]
        except (KeyError, ValueError) as e:
            raise ValueError(f"Bad CSV row ({e!r}); nothing imported")
        return self.book_many(parsed)

    def export_csv(self, path):
        rows = self.shipments()
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["tracking_no", "sender", "receiver", "origin", "destination",
                        "service", "cost", "status", "current_city"])
            w.writerows(rows)
        return len(rows)


def simulate(cs, n, origin, dest):
    """n threads book at once; the lock must keep tracking numbers unique."""
    out = []
    ts = [threading.Thread(target=lambda: out.append(cs.book(1, 2, origin, dest, 1.0, "Standard")))
          for _ in range(n)]
    for t in ts: t.start()
    for t in ts: t.join()
    return out


def self_test():
    cs = CourierSystem(":memory:")
    hub = {c: i for i, c in cs.q("SELECT hub_id, city FROM hubs")}
    inv = {i: c for c, i in hub.items()}
    km, path = cs.route(hub["Delhi"], hub["Chennai"])
    assert km == 2180 and [inv[p] for p in path] == ["Delhi", "Hyderabad", "Chennai"], (km, path)
    assert cs.route(hub["Delhi"], hub["Delhi"])[0] == 0

    tn = cs.book(1, 2, hub["Delhi"], hub["Chennai"], 2.0, "Express")
    assert tn == "CT000001"
    assert TARIFFS["Express"].price(2, 2180) > TARIFFS["Standard"].price(2, 2180)
    assert [cs.advance(tn) for _ in range(4 - 1)] == ["In Transit", "Out for Delivery", "Delivered"]
    assert [t[2] for t in cs.timeline(tn)] == ["Booked", "In Transit", "Out for Delivery", "Delivered"]
    try:
        cs.advance(tn); assert False
    except ValueError:
        pass

    before = cs.q("SELECT COUNT(*) FROM shipments")[0][0]
    try:  # 2nd row has a bad weight -> first row must roll back too
        cs.book_many([(1, 2, hub["Delhi"], hub["Pune"], 1.0, "Standard"),
                      (1, 2, hub["Delhi"], hub["Pune"], -5, "Standard")])
        assert False
    except ValueError:
        assert cs.q("SELECT COUNT(*) FROM shipments")[0][0] == before

    assert len(cs.import_bookings("9000000001,9000000002,delhi,pune,1.5,express")) == 1
    try:
        cs.import_bookings("9000000001,9999999999,delhi,pune,1,standard"); assert False
    except ValueError:
        pass

    nums = simulate(cs, 20, hub["Delhi"], hub["Mumbai"])
    assert len(set(nums)) == 20 and cs.q("SELECT COUNT(*) FROM shipments")[0][0] == before + 1 + 20
    assert cs.hub_load() and cs.customer_summary() and cs.status_counts() and cs.shipment(tn)
    print("all checks passed")


if __name__ == "__main__":
    self_test()
