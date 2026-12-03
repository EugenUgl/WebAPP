import os

from app import app, init_db

if __name__ == "__main__":
    init_db(retries=10, delay=2.0)
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port)
