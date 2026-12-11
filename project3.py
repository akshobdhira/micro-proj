"""Online Quiz Platform - menu-driven CLI (stdlib only).

Day 1: menu, functions, loops, file handling (CSV import / export)
Day 2: data structure  -> hash map (dict) answer key, O(1) lookup per answer
Day 3: algorithm       -> merge sort for the leaderboard, O(n log n)
Day 4: 3NF SQLite DB   -> 5 tables, 5 join queries, 1 transaction (COMMIT/ROLLBACK)
Day 5: OOP + interface (ABC Scorer) + threads/locks (concurrent submissions)

Run:  python project3.py          (menu)
      python project3.py --test   (self-check)
"""
import csv
import random
import sqlite3
import sys
import threading
from abc import ABC, abstractmethod

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  user_id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS quizzes(
  quiz_id INTEGER PRIMARY KEY, title TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS questions(
  question_id INTEGER PRIMARY KEY,
  quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id),
  text TEXT NOT NULL,
  opt_a TEXT NOT NULL, opt_b TEXT NOT NULL, opt_c TEXT NOT NULL, opt_d TEXT NOT NULL,
  correct TEXT NOT NULL CHECK(correct IN ('A','B','C','D')),
  marks INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS attempts(
  attempt_id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(user_id),
  quiz_id INTEGER NOT NULL REFERENCES quizzes(quiz_id),
  score REAL NOT NULL DEFAULT 0,
  taken_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS answers(
  attempt_id INTEGER NOT NULL REFERENCES attempts(attempt_id),
  question_id INTEGER NOT NULL REFERENCES questions(question_id),
  chosen TEXT NOT NULL CHECK(chosen IN ('A','B','C','D')),
  PRIMARY KEY(attempt_id, question_id));
"""

SEED = [  # quiz, question, A, B, C, D, correct, marks
    ("Python Basics", "Which keyword defines a function?", "func", "def", "fn", "lambda", "B", 1),
    ("Python Basics", "Output of len([1,2,3])?", "2", "3", "4", "error", "B", 1),
    ("Python Basics", "Which type is immutable?", "list", "dict", "tuple", "set", "C", 1),
    ("Data Structures", "Stack order is?", "FIFO", "LIFO", "Random", "Sorted", "B", 1),
    ("Data Structures", "Average lookup in a hash map?", "O(1)", "O(n)", "O(log n)", "O(n^2)", "A", 2),
    ("Data Structures", "BFS uses which structure?", "Stack", "Heap", "Queue", "Tree", "C", 1),
]


# ---------- Day 5: interface + implementations (strategy pattern) ----------
class Scorer(ABC):
    @abstractmethod
    def mark(self, is_correct: bool, marks: int) -> float: ...


class SimpleScorer(Scorer):
    def mark(self, is_correct, marks):
        return marks if is_correct else 0


class NegativeScorer(Scorer):
    """Wrong answer costs a quarter of the question's marks."""
    def mark(self, is_correct, marks):
        return marks if is_correct else -0.25 * marks


# ---------- Day 3: merge sort, O(n log n) time, O(n) space ----------
def merge_sort(items, key):
    if len(items) <= 1:
        return items
    mid = len(items) // 2
    left, right = merge_sort(items[:mid], key), merge_sort(items[mid:], key)
    out, i, j = [], 0, 0
    while i < len(left) and j < len(right):
        if key(left[i]) <= key(right[j]):  # <= keeps it stable
            out.append(left[i]); i += 1
        else:
            out.append(right[j]); j += 1
    return out + left[i:] + right[j:]


# ---------- Day 4 + 5: database and service ----------
class QuizPlatform:
    def __init__(self, path="quiz.db"):
        # autocommit mode: we issue BEGIN/COMMIT/ROLLBACK ourselves
        self.db = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()  # one connection shared by threads -> serialise access
        if not self.db.execute("SELECT 1 FROM quizzes").fetchone():
            self.add_questions(SEED)

    def q(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def user_id(self, name):
        with self.lock:
            self.db.execute("INSERT OR IGNORE INTO users(name) VALUES(?)", (name,))
            return self.db.execute("SELECT user_id FROM users WHERE name=?", (name,)).fetchone()[0]

    def add_questions(self, rows):
        with self.lock:
            for title, text, a, b, c, d, correct, marks in rows:
                self.db.execute("INSERT OR IGNORE INTO quizzes(title) VALUES(?)", (title,))
                qid = self.db.execute("SELECT quiz_id FROM quizzes WHERE title=?", (title,)).fetchone()[0]
                self.db.execute(
                    "INSERT INTO questions(quiz_id,text,opt_a,opt_b,opt_c,opt_d,correct,marks)"
                    " VALUES(?,?,?,?,?,?,?,?)", (qid, text, a, b, c, d, correct.upper(), int(marks)))

    def questions(self, quiz_id):
        return self.q("SELECT question_id,text,opt_a,opt_b,opt_c,opt_d FROM questions"
                      " WHERE quiz_id=?", (quiz_id,))

    def submit(self, user_id, quiz_id, chosen, scorer):
        """Transaction: attempt row + all answer rows + score, all or nothing."""
        with self.lock:
            # Day 2: hash map {question_id: (correct, marks)} -> O(1) per answer
            key = {r[0]: (r[1], r[2]) for r in self.db.execute(
                "SELECT question_id,correct,marks FROM questions WHERE quiz_id=?", (quiz_id,))}
            self.db.execute("BEGIN")
            try:
                aid = self.db.execute("INSERT INTO attempts(user_id,quiz_id) VALUES(?,?)",
                                      (user_id, quiz_id)).lastrowid
                score = 0.0
                for qid, ch in chosen.items():
                    if qid not in key:
                        raise ValueError(f"question {qid} is not in quiz {quiz_id}")
                    correct, marks = key[qid]
                    score += scorer.mark(ch == correct, marks)
                    self.db.execute("INSERT INTO answers VALUES(?,?,?)", (aid, qid, ch))
                self.db.execute("UPDATE attempts SET score=? WHERE attempt_id=?", (score, aid))
                self.db.execute("COMMIT")
                return aid, score
            except Exception:
                self.db.execute("ROLLBACK")
                raise

    # ---- 5 join queries ----
    def list_quizzes(self):  # 1
        return self.q("SELECT z.quiz_id,z.title,COUNT(q.question_id),COALESCE(SUM(q.marks),0)"
                      " FROM quizzes z LEFT JOIN questions q USING(quiz_id) GROUP BY z.quiz_id")

    def leaderboard(self, quiz_id):  # 2: best attempt per user, ranked by merge sort
        rows = self.q("SELECT u.name,a.score,a.taken_at FROM attempts a"
                      " JOIN users u USING(user_id) WHERE a.quiz_id=?", (quiz_id,))
        best = {}
        for name, score, ts in rows:  # dict keeps best score per user
            if name not in best or score > best[name][1]:
                best[name] = (name, score, ts)
        return merge_sort(list(best.values()), key=lambda r: (-r[1], r[2]))

    def history(self, user_id):  # 3
        return self.q("SELECT z.title,a.score,a.taken_at FROM attempts a"
                      " JOIN quizzes z USING(quiz_id) WHERE a.user_id=? ORDER BY a.taken_at", (user_id,))

    def question_stats(self, quiz_id):  # 4: % correct per question
        return self.q("SELECT q.text,COUNT(an.attempt_id),"
                      " ROUND(100.0*SUM(an.chosen=q.correct)/COUNT(an.attempt_id),1)"
                      " FROM questions q JOIN answers an USING(question_id)"
                      " WHERE q.quiz_id=? GROUP BY q.question_id", (quiz_id,))

    def quiz_summary(self):  # 5
        return self.q("SELECT z.title,COUNT(a.attempt_id),COUNT(DISTINCT a.user_id),ROUND(AVG(a.score),2)"
                      " FROM quizzes z JOIN attempts a USING(quiz_id) GROUP BY z.quiz_id")

    # ---- Day 1: file handling ----
    def import_csv(self, path):
        with open(path, newline="", encoding="utf-8") as f:
            rows = [tuple(r) for r in csv.reader(f) if r and r[0] != "quiz"]
        self.add_questions(rows)
        return len(rows)

    def export_csv(self, path):
        rows = self.q("SELECT u.name,z.title,a.score,a.taken_at FROM attempts a"
                      " JOIN users u USING(user_id) JOIN quizzes z USING(quiz_id)")
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["user", "quiz", "score", "taken_at"])
            w.writerows(rows)
        return len(rows)


# ---------- Day 5: threads ----------
def simulate(app, quiz_id, n):
    qs = app.questions(quiz_id)

    def student(i):
        uid = app.user_id(f"bot{i}")
        app.submit(uid, quiz_id, {q[0]: random.choice("ABCD") for q in qs}, SimpleScorer())

    threads = [threading.Thread(target=student, args=(i,)) for i in range(n)]
    for t in threads: t.start()
    for t in threads: t.join()


# ---------- Day 1: menu ----------
def table(rows, head):
    print(" | ".join(head))
    for r in rows:
        print(" | ".join(str(x) for x in r))
    if not rows:
        print("(nothing yet)")


def pick_quiz(app):
    table(app.list_quizzes(), ["id", "title", "questions", "total marks"])
    try:
        return int(input("Quiz id: "))
    except ValueError:
        print("Enter a number."); return None


def take_quiz(app):
    name = input("Your name: ").strip()
    qid = pick_quiz(app)
    if not name or qid is None:
        return
    qs = app.questions(qid)
    if not qs:
        print("No such quiz."); return
    chosen = {}
    for q, text, *opts in qs:
        print(f"\n{text}")
        for l, o in zip("ABCD", opts): print(f"  {l}) {o}")
        ans = ""
        while ans not in list("ABCD"):
            ans = input("Answer (A-D): ").strip().upper()
        chosen[q] = ans
    mode = NegativeScorer() if input("Negative marking? (y/N): ").lower() == "y" else SimpleScorer()
    aid, score = app.submit(app.user_id(name), qid, chosen, mode)
    print(f"\nAttempt #{aid} saved. Score: {score}")


def demo_rollback(app):
    qid = pick_quiz(app)
    if qid is None: return
    before = app.q("SELECT COUNT(*) FROM attempts")[0][0]
    try:
        app.submit(app.user_id("rollback_demo"), qid, {app.questions(qid)[0][0]: "A", 99999: "A"}, SimpleScorer())
    except Exception as e:
        print("Error:", e)
    after = app.q("SELECT COUNT(*) FROM attempts")[0][0]
    print(f"Attempts before={before} after={after} -> {'ROLLED BACK' if before == after else 'BUG'}")


def menu(app):
    while True:
        print("\n=== Online Quiz Platform ===\n1 Quizzes  2 Take quiz  3 Leaderboard  4 My history\n"
              "5 Question stats  6 Quiz summary  7 Import CSV  8 Export CSV\n"
              "9 Simulate concurrent students  10 Demo rollback  0 Exit")
        try:
            c = input("> ").strip()
        except EOFError:
            return
        try:
            if c == "1": table(app.list_quizzes(), ["id", "title", "questions", "total marks"])
            elif c == "2": take_quiz(app)
            elif c == "3":
                qid = pick_quiz(app)
                if qid: table([(i + 1, *r) for i, r in enumerate(app.leaderboard(qid))], ["rank", "name", "best", "when"])
            elif c == "4": table(app.history(app.user_id(input("Your name: ").strip())), ["quiz", "score", "when"])
            elif c == "5":
                qid = pick_quiz(app)
                if qid: table(app.question_stats(qid), ["question", "answers", "% correct"])
            elif c == "6": table(app.quiz_summary(), ["quiz", "attempts", "students", "avg score"])
            elif c == "7": print(app.import_csv(input("CSV path: ").strip()), "questions imported")
            elif c == "8": print(app.export_csv(input("Output path [results.csv]: ").strip() or "results.csv"), "rows exported")
            elif c == "9":
                qid = pick_quiz(app)
                if qid:
                    n0 = app.q("SELECT COUNT(*) FROM attempts")[0][0]
                    simulate(app, qid, 20)
                    print("20 threads submitted; attempts added:", app.q("SELECT COUNT(*) FROM attempts")[0][0] - n0)
            elif c == "10": demo_rollback(app)
            elif c == "0": return
            else: print("Pick 0-10.")
        except (OSError, sqlite3.Error, ValueError) as e:
            print("Error:", e)


def self_test():
    app = QuizPlatform(":memory:")
    assert merge_sort([3, 1, 2, 5, 4], key=lambda x: x) == [1, 2, 3, 4, 5]
    u = app.user_id("t")
    ids = [q[0] for q in app.questions(1)]
    _, s = app.submit(u, 1, {ids[0]: "B", ids[1]: "B", ids[2]: "A"}, SimpleScorer())
    assert s == 2
    _, s = app.submit(u, 1, {ids[0]: "A"}, NegativeScorer())
    assert s == -0.25
    try:  # bad question id must roll back the whole attempt
        app.submit(u, 1, {ids[0]: "B", 999: "A"}, SimpleScorer()); assert False
    except ValueError:
        assert app.q("SELECT COUNT(*) FROM attempts")[0][0] == 2
    simulate(app, 1, 20)
    assert app.q("SELECT COUNT(*) FROM attempts")[0][0] == 22  # no lost writes
    lb = app.leaderboard(1)
    assert all(lb[i][1] >= lb[i + 1][1] for i in range(len(lb) - 1))
    assert app.quiz_summary() and app.question_stats(1) and app.history(u)
    print("all checks passed")


if __name__ == "__main__":
    self_test() if "--test" in sys.argv else menu(QuizPlatform())
