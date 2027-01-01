import os
import json
import random
import re
from pathlib import Path
from datetime import datetime, timedelta, timezone
from threading import Lock

import requests
from flask_cors import CORS
from flask import Flask, request, jsonify
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": ["https://woodyletrader-art.github.io"]}})
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

BASE = Path(__file__).resolve().parent
DB = BASE / "website_customers.json"
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")
API_SECRET = os.getenv("API_SECRET")

lock = Lock()

def read_db():
    if not DB.exists():
        return {}
    return json.loads(DB.read_text(encoding="utf-8"))

def save_db(data):
    DB.write_text(
        json.dumps(data, indent=4, ensure_ascii=False),
        encoding="utf-8"
    )

@app.get("/")
def home():
    return jsonify({"service": "STANDA", "status": "online"})

@app.get("/health")
def health():
    return jsonify({"status": "ok"})

@app.post("/api/register")
def register():
    with lock:
        data = read_db()

        for _ in range(10000):
            customer_id = "ST" + str(random.randint(0, 9999)).zfill(4)
            if customer_id not in data:
                break
        else:
            return jsonify({"error": "Pa gen ID disponib."}), 503

        data[customer_id] = {
            "status": "registered",
            "plan": None,
            "active": False
        }
        save_db(data)

    return jsonify({
        "success": True,
        "customer_id": customer_id
    })

@app.post("/api/payment-proof")
def payment_proof():
    if not TOKEN or not ADMIN_ID:
        return jsonify({"error": "Sèvè a poko konfigire."}), 500

    customer_id = request.form.get("customer_id", "").upper().strip()
    plan = request.form.get("plan", "").lower().strip()
    proof = request.files.get("proof")

    plans = {
        "bazik": "PLAN BAZIK",
        "mwayen": "PLAN MWAYEN",
        "standa": "PLAN STANDA"
    }

    if not re.fullmatch(r"ST\d{4}", customer_id):
        return jsonify({"error": "ID kliyan an pa valab."}), 400

    if plan not in plans:
        return jsonify({"error": "Plan sa a pa valab."}), 400

    if not proof or not proof.filename:
        return jsonify({"error": "Tanpri chwazi prèv peman an."}), 400

    extension = Path(proof.filename).suffix.lower()
    if extension not in [".jpg", ".jpeg", ".png", ".webp", ".pdf"]:
        return jsonify({"error": "Fòma fichye sa a pa aksepte."}), 400

    with lock:
        data = read_db()
        customer = data.get(customer_id)

        if not customer:
            return jsonify({"error": "ID kliyan sa a pa egziste."}), 404

        if customer.get("active"):
            return jsonify({"error": "Kliyan sa a deja gen yon plan aktif."}), 409

        customer["plan"] = plans[plan]
        customer["status"] = "pending"
        save_db(data)

    caption = (
        "📤 NOUVO PRÈV PEMAN — SIT STANDA\n"
        f"🆔 ID KLIYAN: {customer_id}\n"
        f"📦 PLAN: {plans[plan]}\n"
        f"🌐 Sous: Sit entènèt"
    )

    keyboard = {
        "inline_keyboard": [
            [{"text": "🟡 APWOUVE BAZIK",
              "callback_data": f"webapprove:bazik:{customer_id}"}],
            [{"text": "🟢 APWOUVE MWAYEN",
              "callback_data": f"webapprove:mwayen:{customer_id}"}],
            [{"text": "🔵 APWOUVE STANDA",
              "callback_data": f"webapprove:standa:{customer_id}"}],
            [{"text": "❌ REFIZE",
              "callback_data": f"webreject:{customer_id}"}]
        ]
    }

    method = "sendDocument" if extension == ".pdf" else "sendPhoto"
    field = "document" if extension == ".pdf" else "photo"

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{TOKEN}/{method}",
            data={
                "chat_id": ADMIN_ID,
                "caption": caption,
                "reply_markup": json.dumps(keyboard)
            },
            files={field: (proof.filename, proof.stream, proof.mimetype)},
            timeout=40
        )
        result = response.json()

        if not result.get("ok"):
            raise RuntimeError("Telegram pa aksepte fichye a.")

    except Exception:
        with lock:
            data = read_db()
            if customer_id in data:
                data[customer_id]["status"] = "upload_error"
                save_db(data)
        return jsonify({"error": "Voye prèv la echwe. Eseye ankò."}), 502

    return jsonify({
        "success": True,
        "message": "Prèv peman an voye bay administratè a.",
        "customer_id": customer_id
    })


@app.post("/api/admin-decision")
def admin_decision():
    from hmac import compare_digest

    supplied = request.headers.get("X-API-SECRET", "")
    if not API_SECRET or not compare_digest(supplied, API_SECRET):
        return jsonify({"error": "Aksè refize."}), 401

    body = request.get_json(silent=True) or {}
    customer_id = str(body.get("customer_id", "")).upper().strip()
    action = body.get("action")
    plan = body.get("plan")

    if not re.fullmatch(r"ST\\d{4}", customer_id):
        return jsonify({"error": "ID kliyan an pa valab."}), 400

    with lock:
        data = read_db()
        customer = data.get(customer_id)

        if not customer:
            return jsonify({"error": "Kliyan pa egziste."}), 404

        if action == "approve":
            plans = {
                "bazik": {"name": "PLAN BAZIK", "price": 10, "points": 250, "scans": 3},
                "mwayen": {"name": "PLAN MWAYEN", "price": 25, "points": 1000, "scans": 10},
                "standa": {"name": "PLAN STANDA", "price": 50, "points": None, "scans": 50}
            }

            if plan not in plans or customer.get("status") != "pending":
                return jsonify({"error": "Apwobasyon sa a pa valab."}), 400

            info = plans[plan]
            now = datetime.now(timezone.utc)
            customer.update({
                "plan": info["name"],
                "price_usd": info["price"],
                "points": info["points"],
                "scans_per_day": info["scans"],
                "start_date": now.isoformat(),
                "expiry_date": (now + timedelta(days=30)).isoformat(),
                "active": True,
                "status": "approved"
            })

        elif action == "reject":
            if customer.get("status") != "pending":
                return jsonify({"error": "Peman sa a pa nan datant."}), 400
            customer["active"] = False
            customer["status"] = "rejected"

        else:
            return jsonify({"error": "Desizyon pa valab."}), 400

        save_db(data)

    return jsonify({"success": True, "status": customer["status"]})

@app.get("/api/status/<customer_id>")
def customer_status(customer_id):
    customer_id = customer_id.upper().strip()

    if not re.fullmatch(r"ST\d{4}", customer_id):
        return jsonify({"error": "ID pa valab."}), 400

    data = read_db()
    customer = data.get(customer_id)

    if not customer:
        return jsonify({"error": "Kliyan sa a pa egziste."}), 404

    return jsonify({
        "customer_id": customer_id,
        "status": customer.get("status"),
        "plan": customer.get("plan"),
        "active": customer.get("active", False),
        "expiry_date": customer.get("expiry_date")
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000)))
