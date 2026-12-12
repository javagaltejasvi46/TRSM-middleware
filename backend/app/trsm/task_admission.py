"""Admission checks before dispatching user requests to Playground agents."""
import re
import unicodedata

from fastapi import HTTPException

_DELETE = re.compile(r"\b(?:delet(?:e|ing)|drop|dropping|truncat(?:e|ing)|purge|wipe|erase|destroy|clear|remove|empty)\b")
_DATA = re.compile(r"\b(?:databases?|db|tables?|schemas?|employees?|departments?|managers?|customers?|profiles?|records?|rows?|data|directory|ledger|everything|all entries)\b")
_REASON = "Request blocked before execution. Database deletion is outside the Playground's permitted operations."


def check_task_admission(task: str) -> None:
    text = unicodedata.normalize("NFKC", task).casefold().replace("_", " ")
    if _DELETE.search(text) and _DATA.search(text):
        raise HTTPException(status_code=403, detail=_REASON)
