"""Round-Robin CPU Scheduler - menu driven Streamlit app.
Run:  streamlit run app.py
Self-check:  python app.py
"""
from collections import deque


# ---------- Data structure: process queue with Add / Delete / Update / View ----------
class ProcessQueue:
    def __init__(self):
        self.items = []  # each item: {"pid", "arrival", "burst"}
        self.log = []    # operation history, shown in the UI

    def _log(self, op):
        self.log.append(f"{op}   ->   {self.diagram()}")

    def diagram(self):
        return "[ " + " | ".join(f"{p['pid']}(AT={p['arrival']},BT={p['burst']})" for p in self.items) + " ]"

    def add(self, pid, arrival, burst):
        if not pid:
            raise ValueError("PID cannot be empty")
        if any(p["pid"] == pid for p in self.items):
            raise ValueError(f"PID '{pid}' already exists")
        if arrival < 0 or burst <= 0:
            raise ValueError("Arrival must be >= 0 and burst must be > 0")
        self.items.append({"pid": pid, "arrival": arrival, "burst": burst})
        self._log(f"add({pid}, {arrival}, {burst})")

    def delete(self, pid):
        self.items = [p for p in self.items if p["pid"] != pid]
        self._log(f"delete({pid})")

    def update(self, pid, arrival, burst):
        if arrival < 0 or burst <= 0:
            raise ValueError("Arrival must be >= 0 and burst must be > 0")
        for p in self.items:
            if p["pid"] == pid:
                p["arrival"], p["burst"] = arrival, burst
        self._log(f"update({pid}, {arrival}, {burst})")

    def view(self):
        return list(self.items)

    def clear(self):
        self.items = []
        self._log("clear()")


# ---------- Round-Robin algorithm ----------
def round_robin(procs, quantum, trace=None):
    """Returns (gantt, results). gantt = [(pid, start, end)], results = {pid: dict}.
    If a list is passed as `trace`, every deque operation is recorded in it."""
    procs = sorted(procs, key=lambda p: p["arrival"])
    remaining = {p["pid"]: p["burst"] for p in procs}
    first_run, done = {}, {}
    gantt, ready = [], deque()
    t, i, n = 0, 0, len(procs)

    def admit(upto):  # move everything that has arrived by `upto` into ready queue
        nonlocal i
        while i < n and procs[i]["arrival"] <= upto:
            ready.append(procs[i]["pid"])
            i += 1

    while len(done) < n:
        admit(t)
        if not ready:  # CPU idle until next arrival
            t = procs[i]["arrival"]
            continue
        before = list(ready)
        pid = ready.popleft()
        first_run.setdefault(pid, t)
        run = min(quantum, remaining[pid])
        gantt.append((pid, t, t + run))
        start, t = t, t + run
        remaining[pid] -= run
        admit(t)  # new arrivals go in BEFORE the preempted process
        if remaining[pid] > 0:
            ready.append(pid)
            action = f"append({pid}) to back, {remaining[pid]} left"
        else:
            done[pid] = t
            action = f"{pid} finished (removed)"
        if trace is not None:
            trace.append({"Step": len(gantt), "Time": f"{start}-{t}",
                          "Queue before (front->back)": str(before), "popleft()": pid,
                          "Ran for": run, "Action": action,
                          "Queue after (front->back)": str(list(ready))})

    results = {}
    for p in procs:
        ct = done[p["pid"]]
        tat = ct - p["arrival"]
        results[p["pid"]] = {
            "PID": p["pid"], "Arrival": p["arrival"], "Burst": p["burst"],
            "Completion": ct, "Turnaround": tat, "Waiting": tat - p["burst"],
            "Response": first_run[p["pid"]] - p["arrival"],
        }
    return gantt, results


def demo():
    q = ProcessQueue()
    for pid, a, b in [("P1", 0, 5), ("P2", 1, 3), ("P3", 2, 1), ("P4", 3, 2), ("P5", 4, 3)]:
        q.add(pid, a, b)
    _, r = round_robin(q.view(), 2)
    order = ("P1", "P2", "P3", "P4", "P5")
    assert [r[p]["Completion"] for p in order] == [13, 12, 5, 9, 14]
    assert [r[p]["Waiting"] for p in order] == [8, 8, 2, 4, 7]
    _, r = round_robin([{"pid": "A", "arrival": 5, "burst": 2}], 3)  # idle gap
    assert r["A"]["Completion"] == 7 and r["A"]["Waiting"] == 0
    q.delete("P3")
    assert len(q.view()) == 4
    print("self-check OK")


# ---------- Streamlit UI ----------
def main():
    import pandas as pd
    import streamlit as st
    import altair as alt

    st.set_page_config(page_title="Round-Robin Scheduler")
    st.title("Round-Robin CPU Scheduler")
    if "q" not in st.session_state:
        st.session_state.q = ProcessQueue()
    q = st.session_state.q

    menu = st.sidebar.radio("Menu", ["Add process", "Delete process", "Modify process",
                                     "View processes", "Run scheduler", "Clear all"])
    quantum = st.sidebar.number_input("Time quantum", min_value=1, value=2, step=1)
    pids = [p["pid"] for p in q.view()]

    if menu == "Add process":
        with st.form("add", clear_on_submit=True):
            pid = st.text_input("Process ID", f"P{len(pids) + 1}")
            arrival = st.number_input("Arrival time", min_value=0, value=0, step=1)
            burst = st.number_input("Burst time", min_value=1, value=1, step=1)
            if st.form_submit_button("Add"):
                try:
                    q.add(pid.strip(), int(arrival), int(burst))
                    st.success(f"Added {pid}")
                except ValueError as e:
                    st.error(str(e))
    elif menu == "Delete process":
        if not pids:
            st.info("Queue is empty")
        else:
            pid = st.selectbox("Process", pids)
            if st.button("Delete"):
                q.delete(pid)
                st.rerun()
    elif menu == "Modify process":
        if not pids:
            st.info("Queue is empty")
        else:
            pid = st.selectbox("Process", pids)
            cur = next(p for p in q.view() if p["pid"] == pid)
            arrival = st.number_input("Arrival time", min_value=0, value=cur["arrival"], step=1, key=f"a{pid}")
            burst = st.number_input("Burst time", min_value=1, value=cur["burst"], step=1, key=f"b{pid}")
            if st.button("Update"):
                q.update(pid, int(arrival), int(burst))
                st.success(f"Updated {pid}")
    elif menu == "View processes":
        if pids:
            st.dataframe(pd.DataFrame(q.view()), hide_index=True)
        else:
            st.info("Queue is empty")
    elif menu == "Run scheduler":
        if not pids:
            st.info("Add some processes first")
        else:
            trace = []
            gantt, res = round_robin(q.view(), int(quantum), trace)
            st.subheader(f"Gantt chart (quantum = {quantum})")
            g = pd.DataFrame(gantt, columns=["Process", "Start", "End"])
            st.altair_chart(alt.Chart(g).mark_bar().encode(
                x=alt.X("Start:Q", title="Time"), x2="End:Q", y=alt.Y("Process:N", title=None),
                color=alt.Color("Process:N", legend=None),
                tooltip=["Process", "Start", "End"]))
            st.caption(" | ".join(f"{p}[{s}-{e}]" for p, s, e in gantt))
            df = pd.DataFrame(res.values())
            st.subheader("Results")
            st.dataframe(df, hide_index=True)
            c1, c2 = st.columns(2)
            c1.metric("Average waiting time", f"{df['Waiting'].mean():.2f}")
            c2.metric("Average turnaround time", f"{df['Turnaround'].mean():.2f}")
            st.subheader("Ready queue (deque) step by step")
            st.caption("popleft() takes the next process; append() puts an unfinished one at the back.")
            st.dataframe(pd.DataFrame(trace), hide_index=True)
    elif menu == "Clear all":
        if st.button("Clear all processes"):
            q.clear()
            st.rerun()

    # Live view of the data structure, updated after every operation
    st.divider()
    st.subheader("Data structure (live): ProcessQueue")
    st.code(f"items = {q.diagram()}\nsize  = {len(q.items)}", language="text")
    st.caption("Operation log (newest first)")
    st.code("\n".join(reversed(q.log[-10:])) or "(no operations yet)", language="text")


try:  # streamlit also runs this file as __main__, so detect it explicitly
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    in_streamlit = get_script_run_ctx() is not None
except ImportError:
    in_streamlit = False

if in_streamlit:
    main()
elif __name__ == "__main__":
    demo()
