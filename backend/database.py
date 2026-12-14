"""MongoDB persistence with a transparent in-memory fallback.

Collections used:
  analyses    - full result of one resume analysis (profile, jobs, gap, roadmap)
  interviews  - mock-interview sessions (questions, answers, evaluations)
  job_cache   - cached job-search API results
  users       - accounts for sign-in (email unique, bcrypt password hash)
"""
from __future__ import annotations

import copy
import logging
import threading
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from .config import settings

log = logging.getLogger(__name__)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    def __init__(self) -> None:
        self.backend = "memory"
        self._db = None
        self._mem: dict[str, dict[str, dict]] = defaultdict(dict)
        self._lock = threading.Lock()

        if settings.DB_BACKEND in ("auto", "mongodb"):
            try:
                from pymongo import MongoClient

                client = MongoClient(settings.MONGO_URI, serverSelectionTimeoutMS=1500)
                client.admin.command("ping")
                self._db = client[settings.MONGO_DB]
                self._db["analyses"].create_index("created_at")
                self._db["job_cache"].create_index("key", unique=True)
                self._db["users"].create_index("email", unique=True)
                self._db["analyses"].create_index("user_id")
                self._db["interviews"].create_index("user_id")
                self.backend = "mongodb"
                log.info("Connected to MongoDB at %s", settings.MONGO_URI)
            except Exception as exc:
                if settings.DB_BACKEND == "mongodb":
                    raise
                log.warning("MongoDB not reachable (%s) - using in-memory store", exc)

    # ------------------------------------------------------------------ CRUD
    def insert(self, collection: str, doc: dict) -> str:
        doc = copy.deepcopy(doc)
        doc.setdefault("_id", uuid.uuid4().hex)
        doc.setdefault("created_at", now_iso())
        if self._db is not None:
            self._db[collection].insert_one(doc)
        else:
            with self._lock:
                self._mem[collection][doc["_id"]] = doc
        return doc["_id"]

    def get(self, collection: str, doc_id: str) -> dict | None:
        if self._db is not None:
            return self._db[collection].find_one({"_id": doc_id})
        doc = self._mem[collection].get(doc_id)
        return copy.deepcopy(doc) if doc else None

    def update(self, collection: str, doc_id: str, fields: dict) -> None:
        fields = {**copy.deepcopy(fields), "updated_at": now_iso()}
        if self._db is not None:
            self._db[collection].update_one({"_id": doc_id}, {"$set": fields})
        else:
            with self._lock:
                if doc_id in self._mem[collection]:
                    self._mem[collection][doc_id].update(fields)

    def find_one(self, collection: str, where: dict) -> dict | None:
        """First document whose fields equal all values in ``where``."""
        rows = self.list(collection, limit=1, where=where)
        return rows[0] if rows else None

    def list(
        self,
        collection: str,
        limit: int = 20,
        fields: list[str] | None = None,
        where: dict | None = None,
    ) -> list[dict]:
        """Newest first. ``where`` is an equality filter, e.g. {"user_id": "..."}."""
        where = where or {}
        if self._db is not None:
            projection = {f: 1 for f in fields} if fields else None
            cursor = self._db[collection].find(where, projection).sort("created_at", -1)
            if limit:
                cursor = cursor.limit(limit)
            return list(cursor)
        with self._lock:
            docs = [d for d in self._mem[collection].values() if all(d.get(k) == v for k, v in where.items())]
        docs = sorted(docs, key=lambda d: d.get("created_at", ""), reverse=True)
        if limit:
            docs = docs[:limit]
        if fields:
            docs = [{k: d.get(k) for k in ["_id", *fields] if k in d} for d in docs]
        return copy.deepcopy(docs)

    # --------------------------------------------------------------- cache
    def cache_get(self, key: str, max_age_hours: float) -> Any:
        doc = None
        if self._db is not None:
            doc = self._db["job_cache"].find_one({"key": key})
        else:
            doc = self._mem["job_cache"].get(key)
        if not doc:
            return None
        age = datetime.now(timezone.utc) - datetime.fromisoformat(doc["created_at"])
        if age.total_seconds() > max_age_hours * 3600:
            return None
        return doc["value"]

    def cache_set(self, key: str, value: Any) -> None:
        doc = {"key": key, "value": value, "created_at": now_iso()}
        if self._db is not None:
            self._db["job_cache"].update_one({"key": key}, {"$set": doc}, upsert=True)
        else:
            with self._lock:
                self._mem["job_cache"][key] = doc


_db: Database | None = None


def get_db() -> Database:
    global _db
    if _db is None:
        _db = Database()
    return _db
