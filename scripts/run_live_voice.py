"""Exercise live CPU Whisper and voice checkout against a disposable local app."""

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory


def verify_voice(audio, evidence):
    from fastapi.testclient import TestClient

    from app.database.db import get_connection
    from app.main import app
    from scripts.setup_demo import seed_catalogue

    credentials = {"email": "voice-fixture@example.com", "password": "VoiceFixture-2026"}
    customer_id = "V6_SYNTHETIC_VOICE"
    address = "1 Synthetic Test Street, Demo City"

    def check(expression, message):
        if not expression:
            raise AssertionError(message)

    def successful(response):
        check(response.is_success, f"{response.request.url.path}: HTTP {response.status_code} {response.text}")
        return response.json()

    def cart_items(client):
        summary = successful(client.get("/user/api/cart/summary"))
        if summary["cart_id"] is None:
            return []
        return successful(client.get(f"/carts/{summary['cart_id']}"))["items"]

    with TestClient(app) as client:
        seed_catalogue()
        # The shipped catalogue deliberately leaves these synthetic policies
        # unknown. Authorize this one disposable fixture to exercise checkout.
        with closing(get_connection()) as conn, conn:
            product = conn.execute("""
                UPDATE prescription_policies SET prescription_required = 'FALSE'
                WHERE verification_source = 'SYNTHETIC DEMONSTRATION ONLY'
                AND product_id = (SELECT product_id FROM medicines WHERE product_name = ?)
                RETURNING product_id
            """, ("DEMO Vitamin C 500 mg Tablet",)).fetchone()
            check(product is not None, "The synthetic Vitamin C policy fixture is missing.")
            product_id = product["product_id"]
        registration = successful(client.post("/customers/register", json={
            **credentials, "customer_id": customer_id, "full_name": "Synthetic Voice",
            "phone": "0000000000", "address": address,
        }))
        check(registration["email_status"] == "DISABLED", "SMTP must be disabled.")
        successful(client.post("/auth/login", json=credentials))
        evidence["steps"].append("authenticated_synthetic_customer")

        result = successful(client.post("/api/voice/transcribe", data={"language": "en"},
                                        files={"audio": ("fixture.wav", audio, "audio/wav")}))
        transcript = result["text"]
        evidence["transcription"] = {
            key: result.get(key) for key in ("text", "language", "duration", "processing_seconds")
        }
        check(result["status"] == "SUCCESS" and transcript, "No speech was transcribed.")
        evidence["steps"].append("live_cpu_whisper_transcription")

        def voice(message):
            response = successful(client.post("/api/chat", params={"channel": "voice"},
                                              json={"message": message, "source": "voice"}))
            evidence["stages"].append(response["stage"])
            return response

        response = voice(transcript)
        check(response["stage"] == "CONFIRM_VOICE_ORDER", "Expected explicit voice confirmation: " + str(response))
        check(not cart_items(client), "The cart changed before confirmation.")
        check(voice("yes")["stage"] == "ADDED_TO_CART", "Voice confirmation did not add the item.")
        check([(item["product_id"], item["quantity"]) for item in cart_items(client)] == [(product_id, 2)],
              "Expected two units of the synthetic Vitamin C fixture.")
        evidence["steps"].append("explicit_confirmation_updates_authoritative_cart")

        check(voice("Proceed to payment")["stage"] == "CHECKOUT_VALIDATED", "Checkout validation failed.")
        check(voice("Proceed to payment")["stage"] == "DELIVERY_SELECT", "Expected delivery selection.")
        delivery = voice("Use my saved address")
        check(delivery["stage"] == "DELIVERY_CONFIRM" and delivery["action"] is None,
              "Expected address confirmation before offering payment.")
        payment = voice("yes")
        action = payment["action"]
        check(payment["stage"] == "PAYMENT_READY" and action and action["type"] == "INITIATE_PAYMENT"
              and action["delivery_confirmed"],
              "Voice checkout did not produce the payment handoff.")
        page = client.get("/checkout/payment", params={"cart_id": action["cart_id"], "source": "voice"})
        check(page.is_success and address in page.text, "The payment page did not render the reviewed address.")
        with closing(get_connection()) as conn:
            check(conn.execute("SELECT COUNT(*) FROM payment_transactions").fetchone()[0] == 0,
                  "The handoff created a payment transaction.")
        evidence["steps"].append("payment_handoff_without_provider_call")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audio", type=Path, help="Synthetic WAV saying 'I need two Vitamin C 500 mg tablets'.")
    parser.add_argument("--model-dir", required=True, type=Path, help="Existing local Whisper model cache.")
    parser.add_argument("--report", type=Path, help="Write live integration evidence as JSON.")
    args = parser.parse_args()
    audio = args.audio.read_bytes()
    model_dir = args.model_dir.resolve(strict=True)
    report = args.report.resolve() if args.report else None
    root = Path(__file__).resolve().parents[1]
    cwd = Path.cwd()
    evidence = {"suite": "live_voice", "steps": [], "stages": []}

    try:
        with TemporaryDirectory(prefix="pharmagent-voice-") as directory:
            scratch = Path(directory)
            for name in ("app", "data/demo"):
                shutil.copytree(root / name, scratch / name, ignore=shutil.ignore_patterns("__pycache__"))
            (scratch / "scripts").mkdir()
            shutil.copy2(root / "scripts/setup_demo.py", scratch / "scripts/setup_demo.py")
            os.environ.update(
                INVENTORY_MODE="DEMO", SMTP_ENABLED="false", NOTIFICATION_ENABLED="false",
                AUTO_RESTOCK_ENABLED="false", INVENTORY_WORKER_ENABLED="false",
                ORDER_MANAGEMENT_MODE="MANUAL", SESSION_SECRET="synthetic-live-voice",
                SESSION_HTTPS_ONLY="false", RAZORPAY_KEY_ID="rzp_test_voice",
                RAZORPAY_KEY_SECRET="offline-demo-placeholder", PYTHON_DOTENV_DISABLED="1",
                OLLAMA_ENDPOINT="http://127.0.0.1:11434", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                WHISPER_MODEL="base", WHISPER_MODEL_DIR=str(model_dir),
            )
            sys.path.insert(0, str(scratch))
            os.chdir(scratch)
            try:
                verify_voice(audio, evidence)
            finally:
                os.chdir(cwd)
                sys.path.pop(0)
    except Exception as error:
        evidence.update(status="FAIL", error=str(error))
    else:
        evidence["status"] = "PASS"

    payload = json.dumps(evidence, indent=2, ensure_ascii=False)
    print(payload, flush=True)
    if report:
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(payload + "\n", encoding="utf-8")
    return int(evidence["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
