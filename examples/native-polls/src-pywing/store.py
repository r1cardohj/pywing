"""SQLite-backed repository for the Polls example."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

from pywing import Signal
from pywing.plugins.sqlite import SqlitePlugin

SEED_QUESTIONS = [
    ("What's up?", ["Not much", "The sky", "It's a trap!"]),
    (
        "你最喜欢 pywing 的哪个原生组件？",
        ["RadioGroup 单选组", "ProgressBar 进度条", "TextField 输入框"],
    ),
]


class PollsStore:
    """Repository over the optional sqlite plugin, exposing Signal snapshots."""

    def __init__(self, db: SqlitePlugin) -> None:
        self.db = db
        self.questions = Signal(list[dict[str, Any]]([]))
        self.notice = Signal("")
        self._notice_timer: threading.Timer | None = None

    def init(self) -> None:
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_text TEXT NOT NULL,
                pub_date TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS choices (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
                choice_text TEXT NOT NULL,
                votes INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        if int(self.db.scalar("SELECT COUNT(*) FROM questions") or 0) == 0:
            self.seed()
        else:
            self.refresh()

    def seed(self) -> None:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM questions")
            for text, choices in SEED_QUESTIONS:
                cur = conn.execute(
                    "INSERT INTO questions (question_text, pub_date) VALUES (?, ?)",
                    (text, now),
                )
                qid = int(cur.lastrowid or 0)
                for label in choices:
                    conn.execute(
                        "INSERT INTO choices (question_id, choice_text, votes) VALUES (?, ?, 0)",
                        (qid, label),
                    )
        self.refresh()

    def refresh(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            """
            SELECT q.id, q.question_text, q.pub_date,
                   COUNT(c.id) AS choice_count,
                   COALESCE(SUM(c.votes), 0) AS total_votes
            FROM questions q
            LEFT JOIN choices c ON c.question_id = q.id
            GROUP BY q.id
            ORDER BY q.id DESC
            """
        )
        self.questions.set(rows)
        return rows

    def question(self, qid: int) -> dict[str, Any] | None:
        return self.db.query_one(
            "SELECT id, question_text, pub_date FROM questions WHERE id = ?",
            (qid,),
        )

    def choices(self, qid: int) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT id, question_id, choice_text, votes FROM choices WHERE question_id = ? ORDER BY id",
            (qid,),
        )

    def cast_vote(self, choice_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute(
                "UPDATE choices SET votes = votes + 1 WHERE id = ?",
                (choice_id,),
            )
        self.refresh()

    def create_question(self, title: str, choice_labels: list[str]) -> int:
        now = datetime.now().strftime("%Y-%m-%d %H:%M")
        with self.db.transaction() as conn:
            cur = conn.execute(
                "INSERT INTO questions (question_text, pub_date) VALUES (?, ?)",
                (title.strip(), now),
            )
            qid = int(cur.lastrowid or 0)
            for label in choice_labels:
                conn.execute(
                    "INSERT INTO choices (question_id, choice_text, votes) VALUES (?, ?, 0)",
                    (qid, label.strip()),
                )
        self.refresh()
        return qid

    def delete_question(self, qid: int) -> None:
        self.db.execute("DELETE FROM questions WHERE id = ?", (qid,))
        self.refresh()

    def flash(self, message: str) -> None:
        self.notice.set(message)
        if self._notice_timer is not None:
            self._notice_timer.cancel()
        timer = threading.Timer(2.8, lambda: self.notice.set(""))
        timer.daemon = True
        self._notice_timer = timer
        timer.start()
