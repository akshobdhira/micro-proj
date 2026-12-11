"""Streamlit front end for the Courier Tracking System (logic lives in project4.py).
Run:  streamlit run courier_app.py
"""
import io

import pandas as pd
import streamlit as st

from project4 import TARIFFS, CourierSystem, simulate

st.set_page_config(page_title="Courier Tracking", page_icon="📦")


@st.cache_resource
def get_cs():
    return CourierSystem()


cs = get_cs()
hubs = {city: hid for hid, city in cs.hubs()}
custs = {f"{n} ({p})": cid for cid, n, p in cs.customers()}

st.title("📦 Courier Tracking System")
page = st.sidebar.radio("Menu", ["Track parcel", "Book shipment", "Update status", "All shipments",
                                 "Dashboard", "Route planner", "Customers",
                                 "Bulk import / export", "Concurrency demo",
                                 "🔍 Data structure (graph)", "🔍 Database tables"])
city = {v: k for k, v in hubs.items()}  # hub_id -> city name


def raw(title, table):
    """Show raw DB rows exactly as stored (ids, not names)."""
    cols, rows = table
    st.markdown(f"**{title}**")
    st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width="stretch")


def route_line(path, here=None):
    return " → ".join(f"**[{city[h]}]**" if h == here else city[h] for h in path)


def show(rows, cols):
    if rows:
        st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width="stretch")
    else:
        st.info("Nothing here yet.")


def tracking_picker():
    rows = cs.q("SELECT tracking_no FROM shipments ORDER BY shipment_id DESC")
    return st.selectbox("Tracking number", [r[0] for r in rows]) if rows else None


if page == "Track parcel":
    tn = st.text_input("Enter tracking number (e.g. CT000001)").strip().upper()
    if tn:
        info = cs.shipment(tn)
        if not info:
            st.error("No shipment with that tracking number.")
        else:
            (_, sender, receiver, origin, dest, service, kg, cost, status, _, city, _) = info[0]
            st.subheader(f"{origin} → {dest}  ·  {status}")
            st.caption(f"{sender} → {receiver} · {service} · {kg} kg · ₹{cost} · now at {city}")
            show(cs.timeline(tn), ["Time", "Hub", "Status"])

elif page == "Book shipment":
    if not custs:
        st.warning("Add customers first.")
    else:
        with st.form("book"):
            c1, c2 = st.columns(2)
            sender = c1.selectbox("Sender", list(custs))
            receiver = c2.selectbox("Receiver", list(custs), index=min(1, len(custs) - 1))
            origin = c1.selectbox("Origin hub", list(hubs))
            dest = c2.selectbox("Destination hub", list(hubs), index=len(hubs) - 1)
            kg = c1.number_input("Weight (kg)", min_value=0.1, value=1.0, step=0.5)
            service = c2.radio("Service", list(TARIFFS), horizontal=True)
            go = st.form_submit_button("Book")
        km = 0 if origin == dest else cs.route(hubs[origin], hubs[dest])[0]
        if km is not None:
            st.caption(f"Route {km} km · estimated price ₹{TARIFFS[service].price(kg, km)}")
        if go:
            try:
                tn = cs.book(custs[sender], custs[receiver], hubs[origin], hubs[dest], kg, service)
                st.success(f"Booked! Tracking number: **{tn}**")
                st.markdown("#### What happened in the database (one transaction → `COMMIT`)")
                ship, events = cs.rows_of(tn)
                st.code("BEGIN;\nINSERT INTO shipments(...) VALUES(...);          -- 1 row\n"
                        "INSERT INTO tracking_events(...) VALUES(..., 'Booked'); -- 1 row\nCOMMIT;", "sql")
                raw("New row in `shipments`", ship)
                raw("New row in `tracking_events`", events)
            except ValueError as e:
                st.error(str(e))

elif page == "Update status":
    tn = tracking_picker()
    if tn:
        if st.button("Move to next step"):
            try:
                st.success(f"New status: {cs.advance(tn)}")
                st.code("BEGIN;\nINSERT INTO tracking_events(shipment_id, hub_id, status) VALUES(...);  -- 1 new row\n"
                        "COMMIT;   -- shipments row is NOT changed; 'current status' = latest event", "sql")
            except ValueError as e:
                st.error(str(e))
        ship, events = cs.rows_of(tn)
        info = cs.shipment(tn)[0]
        path = cs.route(ship[1][0][4], ship[1][0][5])[1] or [ship[1][0][4]]
        st.markdown("**Shortest route (Dijkstra) and where the parcel is now:**  " + route_line(path, info[9]))
        st.write("Status:", info[8], "· at", info[10])
        raw("`tracking_events` rows for this parcel (newest = last)", events)

elif page == "All shipments":
    f = st.selectbox("Status", ["All", "Booked", "In Transit", "Out for Delivery", "Delivered"])
    show(cs.shipments(None if f == "All" else f),
         ["Tracking", "Sender", "Receiver", "From", "To", "Service", "Cost", "Status", "Now at"])

elif page == "Dashboard":
    counts = cs.status_counts()
    cols = st.columns(4)
    d = dict(counts)
    for col, s in zip(cols, ["Booked", "In Transit", "Out for Delivery", "Delivered"]):
        col.metric(s, d.get(s, 0))
    st.subheader("Parcels waiting at each hub")
    load = cs.hub_load()
    st.bar_chart(pd.DataFrame(load, columns=["Hub", "Parcels"]).set_index("Hub"))

elif page == "Route planner":
    c1, c2 = st.columns(2)
    a = c1.selectbox("From", list(hubs))
    b = c2.selectbox("To", list(hubs), index=len(hubs) - 1)
    km, path = cs.route(hubs[a], hubs[b])
    inv = {v: k for k, v in hubs.items()}
    if km is None:
        st.error("No route.")
    else:
        st.success(" → ".join(inv[h] for h in path) + f"  ({km} km, Dijkstra)")

elif page == "Customers":
    with st.form("cust", clear_on_submit=True):
        name = st.text_input("Name")
        phone = st.text_input("Phone (10 digits)")
        if st.form_submit_button("Add customer"):
            try:
                cs.add_customer(name, phone)
                st.success("Added. Reload the page to use them in bookings.")
            except ValueError as e:
                st.error(str(e))
    show(cs.customer_summary(), ["Name", "Phone", "Shipments sent", "Total spent (₹)"])

elif page == "Bulk import / export":
    st.caption("CSV columns: sender_phone, receiver_phone, origin, destination, weight, service. "
               "All rows are booked in ONE transaction - a bad row rolls back the whole file.")
    up = st.file_uploader("Bulk bookings", type="csv")
    if up and st.button("Import"):
        try:
            nums = cs.import_bookings(up.getvalue().decode("utf-8"))
            st.success(f"Booked {len(nums)}: {', '.join(nums)}")
        except ValueError as e:
            st.error(str(e))
    buf = io.StringIO()
    pd.DataFrame(cs.shipments(), columns=["tracking_no", "sender", "receiver", "origin", "destination",
                                          "service", "cost", "status", "current_city"]).to_csv(buf, index=False)
    st.download_button("Export shipments CSV", buf.getvalue(), "shipments.csv", "text/csv")

elif page == "🔍 Data structure (graph)":
    st.subheader("The data structure: a graph stored as an adjacency list")
    st.caption("Built in memory from the `routes` table. Python dict: hub → list of (neighbour, km). "
               "Dijkstra uses it together with a min-heap (priority queue).")
    adj = cs.adjacency()
    st.code("{\n" + ",\n".join(f"  {city[h]!r}: " + str([(city[n], km) for n, km in sorted(adj[h])])
                               for h in sorted(adj, key=city.get)) + "\n}", "python")

    st.subheader("Dijkstra step by step")
    c1, c2 = st.columns(2)
    a = c1.selectbox("From", list(hubs), key="ds_a")
    b = c2.selectbox("To", list(hubs), index=len(hubs) - 1, key="ds_b")
    trace = []
    km, path = cs.route(hubs[a], hubs[b], trace)
    st.markdown("Each row = one `heappop`. The heap holds `(distance, hub)` pairs; the smallest always comes out first.")
    fmt = lambda pairs: ", ".join(f"({d}, {city[h]})" for d, h in pairs) or "empty"
    st.dataframe(pd.DataFrame([{
        "Step": i + 1,
        "Popped (km, hub)": f"({s['dist']}, {city[s['pop']]})" + (" ← destination" if s["pop"] == hubs[b] else ""),
        "Action": "stale entry, skipped" if s.get("stale") else (
            "relaxed: " + ", ".join(f"{city[v]}={nd}" for v, nd in s["relaxed"]) if s["relaxed"] else "no improvement"),
        "Heap after": fmt(s.get("heap", [])),
        "Best distances so far": ", ".join(f"{city[h]}={d}" for h, d in sorted(s["best"].items(), key=lambda x: x[1])) if "best" in s else "",
    } for i, s in enumerate(trace)]), hide_index=True, width="stretch")
    if km is None:
        st.error("No route.")
    else:
        st.success(route_line(path) + f"  =  {km} km")
        st.caption("Time: O((V+E) log V) - every edge is relaxed at most once, each heap push/pop costs O(log V).")

elif page == "🔍 Database tables":
    st.subheader("The 5 tables (+1 view), exactly as stored")
    st.caption("Ids are foreign keys: e.g. `shipments.origin_hub` points to `hubs.hub_id`. "
               "`current_status` is a VIEW - it is computed from the latest `tracking_events` row, not stored.")
    for t in cs.TABLES:
        cols, rows = cs.dump(t)
        with st.expander(f"{t}  ({len(rows)} rows)", expanded=t in ("shipments", "tracking_events")):
            st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width="stretch")
    st.subheader("Try your own SQL (read-only)")
    sql = st.text_area("SELECT ...", "SELECT h.city, COUNT(*) AS parcels\nFROM tracking_events e JOIN hubs h USING(hub_id)\nGROUP BY h.city")
    if st.button("Run query"):
        if not sql.strip().lower().startswith("select"):
            st.error("Only SELECT statements are allowed.")
        else:
            try:
                with cs.lock:
                    cur = cs.db.execute(sql)
                    st.dataframe(pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description]), hide_index=True, width="stretch")
            except Exception as e:
                st.error(str(e))

else:
    st.write("20 threads book parcels at the same time; the lock must keep tracking numbers unique.")
    if st.button("Run 20 concurrent bookings"):
        nums = simulate(cs, 20, hubs["Delhi"], hubs["Mumbai"])
        st.success(f"{len(nums)} bookings, {len(set(nums))} unique tracking numbers.")
    if st.button("Demo rollback (bad 2nd row)"):
        count = lambda: (cs.q("SELECT COUNT(*) FROM shipments")[0][0], cs.q("SELECT COUNT(*) FROM tracking_events")[0][0])
        before = count()
        st.code("BEGIN;\nINSERT shipment #1 (valid)      -- written inside the transaction\n"
                "INSERT shipment #2 (weight = -5) -- CHECK / validation fails\nROLLBACK;  -- shipment #1 disappears too", "sql")
        try:
            cs.book_many([(1, 2, hubs["Delhi"], hubs["Pune"], 1.0, "Standard"),
                          (1, 2, hubs["Delhi"], hubs["Pune"], -5, "Standard")])
        except ValueError as e:
            st.error(str(e))
        after = count()
        st.table(pd.DataFrame({"table": ["shipments", "tracking_events"], "rows before": before, "rows after": after}))
        st.info("ROLLED BACK ✅ - both tables unchanged" if before == after else "BUG")
