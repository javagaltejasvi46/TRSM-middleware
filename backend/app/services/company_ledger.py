"""Single-machine company workspace. SQLite mutations are scoped to one ticket."""
from contextlib import closing
import sqlite3

from ..config import settings
from ..runtime.tool_registry import ToolRegistry


class CompanyLedger(ToolRegistry):
    async def execute(self, resource_name, operation, arguments):
        if resource_name != "company_ledger":
            raise ValueError("Unknown company resource")
        with closing(sqlite3.connect(settings.DATABASE_PATH)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS company_tickets (
                id TEXT PRIMARY KEY, prompt TEXT NOT NULL, parent_id TEXT,
                workflow_id TEXT, status TEXT NOT NULL, result TEXT DEFAULT '', review TEXT DEFAULT '')""")
            if "workflow_id" not in {col[1] for col in db.execute("PRAGMA table_info(company_tickets)")}:
                db.execute("ALTER TABLE company_tickets ADD COLUMN workflow_id TEXT")
            if operation == "list":
                return [dict(row) for row in db.execute("SELECT * FROM company_tickets ORDER BY rowid DESC")]
            if operation == "get":
                row = db.execute("SELECT * FROM company_tickets WHERE id=?", (arguments["id"],)).fetchone()
                return dict(row) if row else None
            if operation == "open":
                db.execute("""INSERT INTO company_tickets(id,prompt,parent_id,workflow_id,status)
                    VALUES (:id,:prompt,:parent_id,:workflow_id,'queued')""", arguments)
            elif operation == "update":
                db.execute("""UPDATE company_tickets SET status=:status,result=:result,review=:review
                    WHERE id=:id""", arguments)
            else:
                raise ValueError("Unknown ledger operation")
            return {"saved": True}
