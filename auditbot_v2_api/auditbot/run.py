"""
run.py — AuditBot Flask Entry Point
Usage:
    python run.py              # dev server
    flask run --port 5050      # alternative
"""

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5050)
