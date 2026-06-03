"""
app/utils/user_store.py — Simple user store.
Swap for SQLAlchemy in production.

Roles: admin | auditor | viewer
"""
import hashlib, os, uuid, json

_DB_PATH = r"C:\AuditBot\logs\users.json"

def _h(pw):
    return hashlib.sha256(pw.encode()).hexdigest()

_DEFAULT_USERS = {
    "admin":   {"id":"usr-001","username":"admin",   "password_hash":_h("admin123"),  "role":"admin",   "active":True},
    "auditor": {"id":"usr-002","username":"auditor", "password_hash":_h("audit123"),  "role":"auditor", "active":True},
    "viewer":  {"id":"usr-003","username":"viewer",  "password_hash":_h("viewer123"), "role":"viewer",  "active":True},
}

def _load():
    try:
        if os.path.isfile(_DB_PATH):
            with open(_DB_PATH, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return dict(_DEFAULT_USERS)

def _save(store):
    try:
        os.makedirs(os.path.dirname(_DB_PATH), exist_ok=True)
        with open(_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(store, f, indent=2)
    except Exception:
        pass

def get_by_username(username):
    return _load().get(username)

def verify_password(username, password):
    u = get_by_username(username)
    if u and u.get("active") and u["password_hash"] == _h(password):
        return {"id": u["id"], "username": u["username"], "role": u["role"]}
    return None

def list_users():
    return [{"id":v["id"],"username":v["username"],"role":v["role"],"active":v["active"]}
            for v in _load().values()]

def create_user(username, password, role="viewer"):
    store = _load()
    if username in store: return None, "Username already exists"
    if role not in ("admin","auditor","viewer"): return None, "Invalid role"
    if len(password) < 8: return None, "Password min 8 chars"
    u = {"id":f"usr-{uuid.uuid4().hex[:8]}","username":username,
         "password_hash":_h(password),"role":role,"active":True}
    store[username] = u
    _save(store)
    return {"id":u["id"],"username":username,"role":role}, None

def deactivate_user(username):
    store = _load()
    if username not in store: return False
    store[username]["active"] = False
    _save(store)
    return True

def change_password(username, new_password):
    store = _load()
    if username not in store: return False
    store[username]["password_hash"] = _h(new_password)
    _save(store)
    return True
