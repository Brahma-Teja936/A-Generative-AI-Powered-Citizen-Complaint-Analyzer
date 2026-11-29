import copy
import datetime
import os
import re
import sys
import pytest
from bson import ObjectId
from pymongo.errors import DuplicateKeyError

# Ensure workspace root is in path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend.app import create_app
from backend.app.db.indexes import create_indexes
from backend.app.extensions import Database, hash_password, generate_jwt_token
from backend.init_superadmin import initialize_superadmin, initialize_departments


def _get_nested(doc, path):
    parts = path.split(".")
    cur = doc
    for p in parts:
        if not isinstance(cur, dict) or p not in cur:
            return None
        cur = cur[p]
    return cur


def _set_nested(doc, path, value):
    parts = path.split(".")
    cur = doc
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value


def _unset_nested(doc, path):
    parts = path.split(".")
    cur = doc
    for p in parts[:-1]:
        if not isinstance(cur, dict) or p not in cur:
            return
        cur = cur[p]
    if isinstance(cur, dict):
        cur.pop(parts[-1], None)


def _match_condition(val, cond):
    if isinstance(cond, dict):
        for op, expected in cond.items():
            if op == "$in":
                if val not in expected:
                    return False
            elif op == "$nin":
                if val in expected:
                    return False
            elif op == "$ne":
                if val == expected:
                    return False
            elif op == "$gte":
                if val is None or val < expected:
                    return False
            elif op == "$lt":
                if val is None or val >= expected:
                    return False
            elif op == "$regex":
                flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
                if val is None or not re.search(expected, str(val), flags):
                    return False
            elif op == "$options":
                continue
        return True
    return val == cond


def _matches(doc, query):
    if not query:
        return True
    for k, v in query.items():
        if k == "$or":
            if not any(_matches(doc, sub) for sub in v):
                return False
        else:
            val = _get_nested(doc, k)
            if not _match_condition(val, v):
                return False
    return True


class _InsertResult:
    def __init__(self, inserted_id):
        self.inserted_id = inserted_id


class _UpdateResult:
    def __init__(self, matched_count, modified_count):
        self.matched_count = matched_count
        self.modified_count = modified_count


class _DeleteResult:
    def __init__(self, deleted_count):
        self.deleted_count = deleted_count


class _MockCursor:
    def __init__(self, docs):
        self._docs = docs

    def sort(self, field, direction=-1):
        reverse = direction == -1
        self._docs.sort(
            key=lambda d: (
                _get_nested(d, field) is not None,
                _get_nested(d, field) or "",
            ) if not isinstance(_get_nested(d, field), (int, float, datetime.datetime)) else (
                True,
                _get_nested(d, field),
            ),
            reverse=reverse,
        )
        return self

    def skip(self, n):
        if n < 0:
            raise ValueError("skip must be >= 0")
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        if n > 0:
            self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


class _MockCollection:
    def __init__(self):
        self._docs = []
        self._unique_indexes = []

    def create_index(self, keys, unique=False, **kwargs):
        if unique:
            fields = [k[0] for k in keys] if isinstance(keys, list) else [keys]
            if fields not in self._unique_indexes:
                self._unique_indexes.append(fields)

    def _check_unique(self, doc, ignore_id=None):
        for fields in self._unique_indexes:
            vals = tuple(_get_nested(doc, f) for f in fields)
            for existing in self._docs:
                if ignore_id is not None and existing.get("_id") == ignore_id:
                    continue
                if tuple(_get_nested(existing, f) for f in fields) == vals:
                    raise DuplicateKeyError(f"Duplicate key error on {fields}: {vals}")

    def find_one(self, query=None, projection=None):
        for doc in self._docs:
            if _matches(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query=None, projection=None):
        matched = [copy.deepcopy(d) for d in self._docs if _matches(d, query)]
        return _MockCursor(matched)

    def count_documents(self, query=None):
        return sum(1 for d in self._docs if _matches(d, query))

    def insert_one(self, doc):
        new_doc = copy.deepcopy(doc)
        if "_id" not in new_doc:
            new_doc["_id"] = ObjectId()
        self._check_unique(new_doc)
        self._docs.append(new_doc)
        return _InsertResult(new_doc["_id"])

    def _apply_update(self, doc, update):
        for k, v in update.get("$set", {}).items():
            _set_nested(doc, k, copy.deepcopy(v))
        for k in update.get("$unset", {}).keys():
            _unset_nested(doc, k)
        for k, v in update.get("$push", {}).items():
            arr = _get_nested(doc, k)
            if not isinstance(arr, list):
                arr = []
            arr.append(copy.deepcopy(v))
            _set_nested(doc, k, arr)
        for k, v in update.get("$inc", {}).items():
            cur = _get_nested(doc, k) or 0
            _set_nested(doc, k, cur + v)

    def update_one(self, query, update, upsert=False):
        for doc in self._docs:
            if _matches(doc, query):
                candidate = copy.deepcopy(doc)
                self._apply_update(candidate, update)
                self._check_unique(candidate, ignore_id=doc.get("_id"))
                doc.clear()
                doc.update(candidate)
                return _UpdateResult(1, 1)
        if upsert:
            new_doc = {k: v for k, v in (query or {}).items() if not k.startswith("$")}
            self._apply_update(new_doc, update)
            if "_id" not in new_doc:
                new_doc["_id"] = ObjectId()
            self._check_unique(new_doc)
            self._docs.append(new_doc)
            return _UpdateResult(0, 1)
        return _UpdateResult(0, 0)

    def update_many(self, query, update):
        matched = 0
        for doc in self._docs:
            if _matches(doc, query):
                self._apply_update(doc, update)
                matched += 1
        return _UpdateResult(matched, matched)

    def delete_one(self, query):
        for i, doc in enumerate(self._docs):
            if _matches(doc, query):
                self._docs.pop(i)
                return _DeleteResult(1)
        return _DeleteResult(0)

    def delete_many(self, query):
        before = len(self._docs)
        self._docs = [d for d in self._docs if not _matches(d, query)]
        return _DeleteResult(before - len(self._docs))

    def aggregate(self, pipeline):
        docs = [copy.deepcopy(d) for d in self._docs]
        for stage in pipeline:
            if "$match" in stage:
                docs = [d for d in docs if _matches(d, stage["$match"])]
            elif "$group" in stage:
                spec = stage["$group"]
                id_expr = spec["_id"]
                groups = {}
                for d in docs:
                    key = _get_nested(d, id_expr[1:]) if isinstance(id_expr, str) and id_expr.startswith("$") else id_expr
                    if key not in groups:
                        groups[key] = {"_id": key}
                        for field, agg in spec.items():
                            if field == "_id":
                                continue
                            groups[key][field] = 0 if "$sum" in agg else None
                    for field, agg in spec.items():
                        if field == "_id":
                            continue
                        if "$sum" in agg:
                            expr = agg["$sum"]
                            if expr == 1:
                                groups[key][field] += 1
                            elif isinstance(expr, dict) and "$cond" in expr:
                                cond, t_val, f_val = expr["$cond"]
                                if "$in" in cond:
                                    f_path, arr = cond["$in"]
                                    val = _get_nested(d, f_path[1:]) if f_path.startswith("$") else f_path
                                    groups[key][field] += t_val if val in arr else f_val
                        elif "$first" in agg:
                            if groups[key][field] is None:
                                f_path = agg["$first"]
                                groups[key][field] = _get_nested(d, f_path[1:]) if f_path.startswith("$") else f_path
                docs = list(groups.values())
            elif "$sort" in stage:
                for field, direction in reversed(list(stage["$sort"].items())):
                    docs.sort(key=lambda d: _get_nested(d, field) or 0, reverse=(direction == -1))
            elif "$limit" in stage:
                docs = docs[:stage["$limit"]]
        return docs


class MockDatabase:
    def __init__(self):
        self._collections = {}

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name not in self._collections:
            self._collections[name] = _MockCollection()
        return self._collections[name]

    def __getitem__(self, name):
        return self.__getattr__(name)


@pytest.fixture(scope="session")
def mongo_db():
    mock_db = MockDatabase()
    Database.db = mock_db
    create_indexes()
    initialize_superadmin()
    initialize_departments()
    return mock_db


@pytest.fixture(scope="session")
def app(mongo_db, monkeypatch_session=None):
    # Prevent create_app from overwriting mock Database.db with live Atlas connection
    orig_init = Database.initialize
    Database.initialize = classmethod(lambda cls, app=None: None)
    try:
        application = create_app()
        application.config["TESTING"] = True
        yield application
    finally:
        Database.initialize = orig_init


@pytest.fixture(scope="session")
def client(app):
    return app.test_client()


@pytest.fixture
def super_admin_token(mongo_db):
    user = mongo_db.users.find_one({"role": "SUPER_ADMIN"})
    if not user:
        res = mongo_db.users.insert_one({
            "name": "Super Admin Test",
            "email": "super_test@civicai.gov",
            "username": "super_test",
            "password_hash": hash_password("Password@123"),
            "role": "SUPER_ADMIN",
            "permissions": ["MANAGE_ADMINS", "VIEW_COMPLAINTS", "EMERGENCY_RESPONSE", "DELETE_COMPLAINT"],
            "active": True
        })
        user_id = str(res.inserted_id)
    else:
        user_id = str(user["_id"])

    token = generate_jwt_token({"sub": user_id, "role": "SUPER_ADMIN", "name": "Super Admin Test"})
    return token, user_id


@pytest.fixture
def client_user_token(mongo_db):
    uid = f"test_citizen_{ObjectId()}"
    res = mongo_db.users.insert_one({
        "name": "Test Citizen",
        "email": f"{uid}@example.com",
        "username": uid,
        "password_hash": hash_password("Password@123"),
        "role": "CLIENT",
        "active": True
    })
    token = generate_jwt_token({"sub": str(res.inserted_id), "role": "CLIENT", "name": "Test Citizen"})
    return token, str(res.inserted_id)


@pytest.fixture
def department_token(mongo_db):
    did = f"test_dept_{ObjectId()}"
    res = mongo_db.departments.insert_one({
        "department_name": f"Dept {did}",
        "department_email": f"{did}@civicai.gov",
        "username": did,
        "password_hash": hash_password("Password@123"),
        "role": "DEPARTMENT",
        "active": True
    })
    token = generate_jwt_token({"sub": str(res.inserted_id), "role": "DEPARTMENT", "name": f"Dept {did}"})
    return token, str(res.inserted_id)
