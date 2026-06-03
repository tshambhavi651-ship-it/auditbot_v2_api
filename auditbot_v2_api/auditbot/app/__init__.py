"""
app/__init__.py — Flask Application Factory (API-only, no templates)
"""
import datetime
from flask import Flask
from flask_jwt_extended import JWTManager
from config import SECRET_KEY

def create_app():
    app = Flask(__name__)

    # ── JWT config ────────────────────────────────────────────────
    app.config["JWT_SECRET_KEY"]            = SECRET_KEY
    app.config["JWT_ACCESS_TOKEN_EXPIRES"]  = datetime.timedelta(hours=8)
    app.config["JWT_REFRESH_TOKEN_EXPIRES"] = datetime.timedelta(days=30)
    app.config["JWT_BLACKLIST_ENABLED"]     = True
    app.config["JWT_BLACKLIST_TOKEN_CHECKS"]= ["access","refresh"]
    app.config["JSON_SORT_KEYS"]            = False

    # ── Init extensions ───────────────────────────────────────────
    from app.utils.auth import jwt
    jwt.init_app(app)

    # ── Register single routes blueprint ─────────────────────────
    from routes import api
    app.register_blueprint(api, url_prefix="/api")

    # ── CORS headers (Angular dev server on :4200) ────────────────
    @app.after_request
    def add_cors(response):
        response.headers["Access-Control-Allow-Origin"]  = "*"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, PATCH, DELETE, OPTIONS"
        return response

    @app.route("/api/<path:path>", methods=["OPTIONS"])
    def options_handler(path):
        from flask import jsonify
        return jsonify({}), 200

    return app
