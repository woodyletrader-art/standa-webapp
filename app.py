from werkzeug.security import generate_password_hash, check_password_hash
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
import psycopg
from psycopg.types.json import Jsonb

load_dotenv()

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": ["https://woodyletrader-art.github.io", "http://127.0.0.1:8000", "http://localhost:8000"]}})
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

DATABASE_URL = os.getenv("DATABASE_URL")
TOKEN = os.getenv("BOT_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")
API_SECRET = os.getenv("API_SECRET")

lock = Lock()

def read_db():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL pa defini.")

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT customer_id, data FROM public.standa_customers"
            )
            return dict(cur.fetchall())

def save_db(data):
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL pa defini.")

    with psycopg.connect(DATABASE_URL) as conn:
        with conn.cursor() as cur:
            for customer_id, customer in data.items():
                cur.execute(
                    """
                    INSERT INTO public.standa_customers (customer_id, data)
                    VALUES (%s, %s)
                    ON CONFLICT (customer_id)
                    DO UPDATE SET data = EXCLUDED.data
                    """,
                    (customer_id, Jsonb(customer))
                )

@app.get("/")
def home():
    return jsonify({"service": "STANDA", "status": "online"})

@app.get("/health")
def health():
    return jsonify({"status": "ok"})

def generate_invitation_code(data):
    existing = {
        customer.get("invitation_code")
        for customer in data.values()
        if customer.get("invitation_code")
    }
    for _ in range(10000):
        code = "TS-ENV" + str(random.randint(0, 99999)).zfill(5)
        if code not in existing:
            return code
    raise RuntimeError("Pa gen kòd envitasyon disponib.")


@app.post("/api/register")
def register():
    body = request.get_json(silent=True) or {}

    email = str(body.get("email", "")).strip().lower()
    password = str(body.get("password", ""))
    invitation_input = str(body.get("invitation_code", "")).upper().strip()

    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return jsonify({"error": "Imèl la pa valab."}), 400

    if len(password) < 8:
        return jsonify({"error": "Modpas la dwe gen omwen 8 karaktè."}), 400

    with lock:
        data = read_db()

        if any(
            customer.get("email", "").lower() == email
            for customer in data.values()
        ):
            return jsonify({"error": "Imèl sa a deja gen yon kont."}), 409

        inviter_id = None
        if invitation_input:
            inviter_id = next(
                (
                    cid for cid, customer in data.items()
                    if customer.get("invitation_code") == invitation_input
                ),
                None
            )
            if not inviter_id:
                return jsonify({"error": "Kòd envitasyon sa a pa valab."}), 400

        for _ in range(10000):
            customer_id = "ST" + str(random.randint(0, 99999)).zfill(5) + random.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
            if customer_id not in data:
                break
        else:
            return jsonify({"error": "Pa gen ID disponib."}), 503

        data[customer_id] = {
            "email": email,
            "password_hash": generate_password_hash(password),
            "status": "registered",
            "plan": None,
            "active": False,
            "invitation_code": generate_invitation_code(data),
            "invited_by": inviter_id,
            "sta_balance": 0,
            "referral_rewards": 0
        }

        save_db(data)

    return jsonify({
        "success": True,
        "customer_id": customer_id,
        "invitation_code": data[customer_id]["invitation_code"]
    })


@app.post("/api/login")
def login():
    body = request.get_json(silent=True) or {}

    customer_id = str(body.get("customer_id", "")).upper().strip()
    password = str(body.get("password", ""))

    if not customer_id or not password:
        return jsonify({"error": "Antre ID kliyan ak modpas ou."}), 400

    with lock:
        data = read_db()
        customer = data.get(customer_id)

        if not customer or not customer.get("password_hash"):
            return jsonify({"error": "ID oswa modpas la pa kòrèk."}), 401

        if not check_password_hash(customer["password_hash"], password):
            return jsonify({"error": "ID oswa modpas la pa kòrèk."}), 401

        return jsonify({
            "success": True,
            "customer_id": customer_id,
            "status": customer.get("status"),
            "active": customer.get("active", False)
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

    if not re.fullmatch(r"(?:ST\d{4}|ST\d{5}[A-Z])", customer_id):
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
            [{
                "text": f"✅ APWOUVE {plans[plan].upper()}",
                "callback_data": f"webapprove:{plan}:{customer_id}"
            }],
            [{
                "text": "❌ REFIZE",
                "callback_data": f"webreject:{customer_id}"
            }]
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

    if not re.fullmatch(r"(?:ST\d{4}|ST\d{5}[A-Z])", customer_id):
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

            if plan not in plans or customer.get("status") != "pending" or customer.get("plan") != plans[plan]:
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

            # Rekonpans envitasyon: yon sèl fwa pou chak kliyan
            inviter_id = customer.get("invited_by")
            if inviter_id and not customer.get("referral_rewarded"):
                inviter = data.get(inviter_id)

                if inviter:
                    customer["sta_balance"] = customer.get("sta_balance", 0) + 40
                    customer["referral_rewarded"] = True
                    customer["referral_reward_date"] = now.isoformat()

                    month = now.strftime("%Y-%m")
                    ledger = inviter.setdefault("monthly_referral_ledger", {})
                    monthly = ledger.setdefault(month, {"sta": 0, "count": 0, "paid": False})

                    monthly["sta"] += 30
                    monthly["count"] += 1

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

    if not re.fullmatch(r"(?:ST\d{4}|ST\d{5}[A-Z])", customer_id):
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

@app.get("/api/invitations/<customer_id>")
def invitation_status(customer_id):
    customer_id = customer_id.upper().strip()

    if not re.fullmatch(r"(?:ST\d{4}|ST\d{5}[A-Z])", customer_id):
        return jsonify({"error": "ID pa valab."}), 400

    with lock:
        data = read_db()
        customer = data.get(customer_id)

        if not customer:
            return jsonify({"error": "Kliyan sa a pa egziste."}), 404

        month = datetime.now(timezone.utc).strftime("%Y-%m")
        ledger = customer.get("monthly_referral_ledger", {})
        monthly = ledger.get(month, {})

        invited_count = sum(
            1 for item in data.values()
            if item.get("invited_by") == customer_id
            and item.get("referral_rewarded")
        )

        total_earned = sum(
            entry.get("sta", 0)
            for entry in ledger.values()
            if entry.get("paid")
        )

        return jsonify({
            "invitation_code": customer.get("invitation_code"),
            "invited_count": invited_count,
            "monthly_sta_pending": monthly.get("sta", 0) if not monthly.get("paid") else 0,
            "total_sta_paid": total_earned
        })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", 10000)))
