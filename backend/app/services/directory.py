"""Seeded local directory and read-only staffing operations."""
from contextlib import closing
import sqlite3

from ..config import settings

EMPLOYEES = [
    (101, "Mira Shah", "Protocol engineer", "blockchain,solidity", 1, 1),
    (102, "Arun Sen", "Smart contract developer", "blockchain,solidity", 1, 1),
    (103, "Isha Rao", "Distributed systems engineer", "blockchain,python", 1, 1),
    (104, "Leah Park", "QA engineer", "blockchain,testing", 2, 1),
    (105, "Noah Bell", "Product analyst", "blockchain,analytics", 3, 1),
    (106, "Samir Das", "Infrastructure engineer", "blockchain,cloud", 1, 0),
    (107, "Eva Lin", "Data analyst", "analytics,python", 3, 1),
    (108, "Ana Cruz", "Automation engineer", "testing,python", 2, 1),
]


def initialize_directory():
    with closing(sqlite3.connect(settings.DATABASE_PATH)) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE IF NOT EXISTS departments(id INTEGER PRIMARY KEY, name TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS managers(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    department_id INTEGER REFERENCES departments(id))""")
        db.execute("""CREATE TABLE IF NOT EXISTS employees(id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                    title TEXT, skills TEXT, manager_id INTEGER REFERENCES managers(id), available INTEGER)""")
        db.executemany("INSERT OR IGNORE INTO departments VALUES (?,?)", enumerate(["Engineering","Quality","Product"],1))
        db.executemany("INSERT OR IGNORE INTO managers VALUES (?,?,?)", [(1,"Alex Roy",1),(2,"Kim Lee",2),(3,"Jo Diaz",3)])
        db.executemany("INSERT OR IGNORE INTO employees VALUES (?,?,?,?,?,?)", EMPLOYEES)


def directory_action(operation, arguments):
    skill = arguments["skill"].strip().lower()
    count = arguments["count"]
    if not skill or "," in skill or type(count) is not int or not 1 <= count <= 100:
        raise ValueError("Specify one skill and a team size between 1 and 100.")
    with closing(sqlite3.connect(settings.DATABASE_PATH)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(row) for row in db.execute("""
            SELECT e.id, e.name, e.title, e.skills, m.name AS manager, d.name AS department
            FROM employees e JOIN managers m ON m.id=e.manager_id
            JOIN departments d ON d.id=m.department_id
            WHERE e.available=1 AND instr(',' || lower(e.skills) || ',', ',' || ? || ',')>0
            ORDER BY e.id LIMIT ?""", (skill, count))]
    if operation == "shortlist":
        return rows
    if operation == "verify" and rows == arguments.get("rows"):
        return {"members": rows, "requested": count}
    raise ValueError("Staffing verification failed.")
