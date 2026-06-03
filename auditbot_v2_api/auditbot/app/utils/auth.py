"""
app/utils/auth.py — JWT configuration and decorators
"""
from functools import wraps
from flask import jsonify
from flask_jwt_extended import (
    JWTManager, verify_jwt_in_request, get_jwt, get_jwt_identity
)

jwt = JWTManager()
_revoked: set = set()

@jwt.token_in_blocklist_loader
def _check_revoked(jwt_header, jwt_payload):
    return jwt_payload["jti"] in _revoked

def revoke_token(jti):
    _revoked.add(jti)

@jwt.expired_token_loader
def _expired(h, p):
    return jsonify({"error":"Token expired","code":"TOKEN_EXPIRED"}), 401

@jwt.invalid_token_loader
def _invalid(msg):
    return jsonify({"error":"Invalid token","code":"TOKEN_INVALID"}), 401

@jwt.unauthorized_loader
def _missing(msg):
    return jsonify({"error":"Authorization header missing","code":"TOKEN_MISSING"}), 401

@jwt.revoked_token_loader
def _revoked_h(h, p):
    return jsonify({"error":"Token revoked","code":"TOKEN_REVOKED"}), 401

def require_auth(f):
    @wraps(f)
    def w(*a, **kw):
        verify_jwt_in_request()
        return f(*a, **kw)
    return w

def require_role(*roles):
    def decorator(f):
        @wraps(f)
        def w(*a, **kw):
            verify_jwt_in_request()
            role = get_jwt().get("role","viewer")
            if role not in roles:
                return jsonify({"error":"Insufficient permissions","code":"FORBIDDEN",
                                "required_roles":list(roles)}), 403
            return f(*a, **kw)
        return w
    return decorator
