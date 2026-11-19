"""Shows what is stored in ELYSIAN's database.

Run from the backend folder:
    python show_data.py   (using the project's virtual environment)
"""

import os
import sqlite3
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent


def database_path() -> Path:
    url = os.getenv("DATABASE_URL", "")
    env_file = BASE / ".env"

    if not url and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("DATABASE_URL="):
                url = line.split("=", 1)[1].strip().strip('"')

    if url.startswith("sqlite:///"):
        raw = url[len("sqlite:///"):]
        path = Path(raw)
        return path if path.is_absolute() else (BASE / path)

    return BASE / "elysian.db"


def main() -> None:
    path = database_path()

    if not path.exists():
        print(f"Database not found at {path}")
        sys.exit(1)

    print(f"\nDATABASE FILE: {path}  ({path.stat().st_size // 1024} KB)\n")

    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row

    tables = [
        row[0]
        for row in db.execute(
            "select name from sqlite_master where type='table' and name not like 'sqlite_%' order by name"
        )
    ]

    print("TABLES AND ROW COUNTS")

    for table in tables:
        count = db.execute(f"select count(*) from {table}").fetchone()[0]
        print(f"  {table:<20} {count}")

    if "viva_sessions" in tables:
        print("\nLATEST VIVA ATTEMPTS")

        sessions = db.execute(
            """select s.id, s.status, s.started_at, u.name as student, v.subject
               from viva_sessions s
               join users u on u.id = s.student_id
               join vivas v on v.id = s.viva_id
               order by s.id desc limit 3"""
        ).fetchall()

        for s in sessions:
            print(f"\n  Session {s['id']} | {s['student']} | {s['subject']} | {s['status']} | {s['started_at']}")

            turns = db.execute(
                "select position, question, answer, score, max_score from session_turns where session_id=? order by position",
                (s["id"],),
            ).fetchall()

            for t in turns:
                answer = (t["answer"] or "(not answered)").replace("\n", " ")
                print(f"    Q{t['position']}: {t['question'][:90]}")
                print(f"       answer: {answer[:140]}")
                print(f"       score: {t['score']}/{t['max_score']}")

            if "turn_audios" in tables:
                audios = db.execute(
                    "select stored_name, size_bytes from turn_audios where session_id=?", (s["id"],)
                ).fetchall()
                print(f"    voice recordings saved: {len(audios)}")

            if "agent_runs" in tables:
                runs = db.execute(
                    "select agent, source, duration_ms, note from agent_runs where session_id=? order by id limit 12",
                    (s["id"],),
                ).fetchall()
                for r in runs:
                    print(f"    agent {r['agent']:<14} {r['source']:<9} {r['duration_ms']:>5} ms  {r['note'][:60]}")

    print("\nFILES ON DISK")
    for name, folder in [
        ("Study material", BASE / "uploads"),
        ("Voice recordings", BASE / "uploads" / "recordings"),
        ("ELYSIAN voice cache", BASE / "uploads" / "tts_cache"),
    ]:
        files = [f for f in folder.rglob("*") if f.is_file()] if folder.exists() else []
        print(f"  {name:<20} {len(files)} file(s)   {folder}")

    db.close()


if __name__ == "__main__":
    main()
