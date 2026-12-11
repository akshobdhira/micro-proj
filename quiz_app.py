"""Streamlit front end for the Online Quiz Platform (logic lives in project3.py).
Run:  streamlit run quiz_app.py
"""
import csv
import io

import pandas as pd
import streamlit as st

from project3 import NegativeScorer, QuizPlatform, SimpleScorer, simulate

st.set_page_config(page_title="Online Quiz Platform", page_icon="📝")


@st.cache_resource
def get_app():
    return QuizPlatform()


app = get_app()
titles = {f"{qid} - {t}": qid for qid, t, *_ in app.list_quizzes()}

st.title("📝 Online Quiz Platform")
page = st.sidebar.radio("Menu", ["Take quiz", "Leaderboard", "My history", "Analytics",
                                 "Import / Export", "Concurrency & rollback demo"])


def pick(label="Quiz"):
    return titles[st.selectbox(label, list(titles))] if titles else None


def show(rows, cols):
    if rows:
        st.dataframe(pd.DataFrame(rows, columns=cols), hide_index=True, width="stretch")
    else:
        st.info("Nothing here yet.")


if page == "Take quiz":
    name = st.text_input("Your name").strip()
    qid = pick()
    negative = st.checkbox("Negative marking (-25% per wrong answer)")
    if qid:
        questions = app.questions(qid)
        with st.form(f"quiz{qid}"):
            chosen = {}
            for q, text, *opts in questions:
                sel = st.radio(text, list(zip("ABCD", opts)), index=None,
                               format_func=lambda o: f"{o[0]}) {o[1]}", key=f"q{q}")
                if sel:
                    chosen[q] = sel[0]
            submitted = st.form_submit_button("Submit")
        if submitted:
            if not name:
                st.error("Enter your name.")
            elif len(chosen) < len(questions):
                st.warning(f"Answer all questions ({len(chosen)}/{len(questions)} done).")
            else:
                aid, score = app.submit(app.user_id(name), qid, chosen,
                                        NegativeScorer() if negative else SimpleScorer())
                st.success(f"Attempt #{aid} saved. Score: {score}")

elif page == "Leaderboard":
    qid = pick()
    if qid:
        show([(i + 1, *r) for i, r in enumerate(app.leaderboard(qid))], ["Rank", "Name", "Best score", "When"])

elif page == "My history":
    name = st.text_input("Your name").strip()
    if name:
        show(app.history(app.user_id(name)), ["Quiz", "Score", "When"])

elif page == "Analytics":
    st.subheader("Quiz summary")
    show(app.quiz_summary(), ["Quiz", "Attempts", "Students", "Avg score"])
    qid = pick("Question accuracy for")
    if qid:
        show(app.question_stats(qid), ["Question", "Answers", "% correct"])

elif page == "Import / Export":
    st.caption("CSV columns: quiz, text, A, B, C, D, correct (A-D), marks")
    up = st.file_uploader("Import questions", type="csv")
    if up and st.button("Import"):
        rows = [tuple(r) for r in csv.reader(io.StringIO(up.getvalue().decode("utf-8"))) if r and r[0] != "quiz"]
        try:
            app.add_questions(rows)
            st.success(f"{len(rows)} questions imported. Reload the page to see new quizzes.")
        except Exception as e:
            st.error(f"Bad file: {e}")
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["user", "quiz", "score", "taken_at"])
    w.writerows(app.q("SELECT u.name,z.title,a.score,a.taken_at FROM attempts a"
                      " JOIN users u USING(user_id) JOIN quizzes z USING(quiz_id)"))
    st.download_button("Export results CSV", out.getvalue(), "results.csv", "text/csv")

else:
    qid = pick()
    c1, c2 = st.columns(2)
    if c1.button("Run 20 concurrent students") and qid:
        n0 = app.q("SELECT COUNT(*) FROM attempts")[0][0]
        simulate(app, qid, 20)
        st.success(f"20 threads submitted; attempts added: {app.q('SELECT COUNT(*) FROM attempts')[0][0] - n0}")
    if c2.button("Demo rollback") and qid:
        before = app.q("SELECT COUNT(*) FROM attempts")[0][0]
        try:
            app.submit(app.user_id("rollback_demo"), qid, {app.questions(qid)[0][0]: "A", 99999: "A"}, SimpleScorer())
        except ValueError as e:
            st.error(str(e))
        after = app.q("SELECT COUNT(*) FROM attempts")[0][0]
        st.info(f"Attempts before={before}, after={after} → {'ROLLED BACK ✅' if before == after else 'BUG'}")
