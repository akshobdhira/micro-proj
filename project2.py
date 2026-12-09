"""First & Last Occurrence Tool - count duplicates with two binary searches.
Run:  streamlit run project2.py
Self-check:  python project2.py
"""
import bisect


# ---------- Data structure: sorted array with Add / Delete / Update / View ----------
class SortedArray:
    def __init__(self):
        self.items = []  # always kept sorted (binary search needs it)
        self.log = []    # operation history, shown in the UI

    def _log(self, op):
        self.log.append(f"{op}   ->   {self.diagram()}")

    def diagram(self):
        return "[ " + " | ".join(map(str, self.items)) + " ]"

    def add(self, x):
        bisect.insort(self.items, x)  # insert at the correct sorted position
        self._log(f"add({x})")

    def delete(self, x):  # removes one occurrence
        if x not in self.items:
            raise ValueError(f"{x} not in array")
        self.items.remove(x)
        self._log(f"delete({x})")

    def update(self, old, new):
        self.delete(old)
        self.add(new)

    def view(self):
        return list(self.items)

    def clear(self):
        self.items = []
        self._log("clear()")


# ---------- Two binary searches ----------
def find_first(a, target, trace=None):
    """Leftmost index of target, or -1. When found, keep searching LEFT."""
    lo, hi, ans = 0, len(a) - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        note = "go left" if a[mid] >= target else "go right"
        if a[mid] == target:
            ans, note = mid, "match -> remember, keep going left"
        if trace is not None:
            trace.append({"Search": "First", "lo": lo, "hi": hi, "mid": mid, "a[mid]": a[mid], "Action": note})
        if a[mid] >= target:
            hi = mid - 1
        else:
            lo = mid + 1
    return ans


def find_last(a, target, trace=None):
    """Rightmost index of target, or -1. When found, keep searching RIGHT."""
    lo, hi, ans = 0, len(a) - 1, -1
    while lo <= hi:
        mid = (lo + hi) // 2
        note = "go right" if a[mid] <= target else "go left"
        if a[mid] == target:
            ans, note = mid, "match -> remember, keep going right"
        if trace is not None:
            trace.append({"Search": "Last", "lo": lo, "hi": hi, "mid": mid, "a[mid]": a[mid], "Action": note})
        if a[mid] <= target:
            lo = mid + 1
        else:
            hi = mid - 1
    return ans


def count_occurrences(a, target, trace=None):
    """Returns (first, last, count). count = last - first + 1, O(log n)."""
    first = find_first(a, target, trace)
    if first == -1:
        return -1, -1, 0
    last = find_last(a, target, trace)
    return first, last, last - first + 1


def demo():
    a = [1, 2, 2, 2, 2, 3, 5, 5, 8]
    assert count_occurrences(a, 2) == (1, 4, 4)
    assert count_occurrences(a, 5) == (6, 7, 2)
    assert count_occurrences(a, 1) == (0, 0, 1)
    assert count_occurrences(a, 8) == (8, 8, 1)
    assert count_occurrences(a, 4) == (-1, -1, 0)
    assert count_occurrences([], 4) == (-1, -1, 0)
    assert count_occurrences([7, 7, 7], 7) == (0, 2, 3)
    s = SortedArray()
    for x in [5, 2, 8, 2]:
        s.add(x)
    assert s.view() == [2, 2, 5, 8]
    s.update(5, 1)
    assert s.view() == [1, 2, 2, 8]
    s.delete(2)
    assert s.view() == [1, 2, 8]
    print("self-check OK")


# ---------- Streamlit UI ----------
def main():
    import pandas as pd
    import streamlit as st

    st.set_page_config(page_title="First & Last Occurrence Tool")
    st.title("First & Last Occurrence Tool")
    st.caption("Count duplicates with two binary searches")
    if "arr" not in st.session_state:
        st.session_state.arr = SortedArray()
    arr = st.session_state.arr

    menu = st.sidebar.radio("Menu", ["Add number", "Delete number", "Modify number",
                                     "View array", "Search & count", "Clear all"])
    items = arr.view()
    uniq = sorted(set(items))

    if menu == "Add number":
        with st.form("add", clear_on_submit=True):
            raw = st.text_input("Number(s), comma separated", "1, 2, 2, 2, 3")
            if st.form_submit_button("Add"):
                try:
                    nums = [int(t) for t in raw.split(",") if t.strip()]
                    for n in nums:
                        arr.add(n)
                    st.success(f"Added {nums}")
                except ValueError:
                    st.error("Enter whole numbers separated by commas")
    elif menu == "Delete number":
        if not uniq:
            st.info("Array is empty")
        else:
            x = st.selectbox("Number (removes one occurrence)", uniq)
            if st.button("Delete"):
                arr.delete(x)
                st.rerun()
    elif menu == "Modify number":
        if not uniq:
            st.info("Array is empty")
        else:
            old = st.selectbox("Number to change", uniq)
            new = st.number_input("New value", value=old, step=1, key=f"n{old}")
            if st.button("Update"):
                arr.update(old, int(new))
                st.success(f"Changed one {old} to {int(new)}")
    elif menu == "View array":
        if items:
            st.dataframe(pd.DataFrame({"Index": range(len(items)), "Value": items}), hide_index=True)
        else:
            st.info("Array is empty")
    elif menu == "Search & count":
        if not items:
            st.info("Add some numbers first")
        else:
            target = int(st.number_input("Number to search", value=items[0], step=1))
            trace = []
            first, last, count = count_occurrences(items, target, trace)
            if count == 0:
                st.warning(f"{target} is not in the array")
            else:
                c1, c2, c3 = st.columns(3)
                c1.metric("First index", first)
                c2.metric("Last index", last)
                c3.metric("Count", count)
                st.success(f"count = last - first + 1 = {last} - {first} + 1 = {count}")
                st.code(" ".join(f"[{v}]" if first <= i <= last else str(v) for i, v in enumerate(items)),
                        language="text")
            st.subheader("Binary search steps")
            st.caption("Search 1 finds the leftmost match, search 2 the rightmost.")
            st.dataframe(pd.DataFrame(trace), hide_index=True)
    elif menu == "Clear all":
        if st.button("Clear array"):
            arr.clear()
            st.rerun()

    # Live view of the data structure, updated after every operation
    st.divider()
    st.subheader("Data structure (live): SortedArray")
    st.code(f"items = {arr.diagram()}\nsize  = {len(arr.items)}", language="text")
    st.caption("Operation log (newest first)")
    st.code("\n".join(reversed(arr.log[-10:])) or "(no operations yet)", language="text")


try:  # streamlit also runs this file as __main__, so detect it explicitly
    from streamlit.runtime.scriptrunner import get_script_run_ctx
    in_streamlit = get_script_run_ctx() is not None
except ImportError:
    in_streamlit = False

if in_streamlit:
    main()
elif __name__ == "__main__":
    demo()
