"""Εκκίνηση του web app.

    python run.py                  → http://127.0.0.1:8000 (μόνο από αυτόν τον υπολογιστή)
    python run.py --port 8080
    python run.py --host 0.0.0.0   → ορατό και από άλλες συσκευές του δικτύου

Οι μεταβλητές περιβάλλοντος HOST και PORT (π.χ. σε φιλοξενία) αλλάζουν τις προεπιλογές.
"""
import argparse
import os

import uvicorn

if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Drops φωτοβολταϊκών – web UI")
    p.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    p.add_argument("--reload", action="store_true", help="επανεκκίνηση όταν αλλάζει ο κώδικας")
    a = p.parse_args()
    print(f"Άνοιξε: http://{'localhost' if a.host in ('127.0.0.1', '0.0.0.0') else a.host}:{a.port}")
    uvicorn.run("pvdrops.api:app", host=a.host, port=a.port, reload=a.reload)
