#!/usr/bin/env bash
set -euo pipefail

if [[ ${#SESSION_SECRET} -lt 32 || ${RAZORPAY_KEY_ID:-} != rzp_test_* || -z ${RAZORPAY_KEY_SECRET:-} ]]; then
    echo 'Staging needs a strong session secret and Razorpay test-mode configuration.' >&2
    exit 1
fi
if [[ ! ${PHARMAGENT_RELEASE:-} =~ ^[a-f0-9]{40}$ ]]; then
    echo 'Staging release metadata is missing.' >&2
    exit 1
fi

# Enforce the staging profile independently of operator-supplied secrets.
unset SMTP_EMAIL SMTP_PASSWORD NOTIFICATION_TEST_EMAIL
export INVENTORY_MODE=DEMO ORDER_MANAGEMENT_MODE=AUTOMATIC_DEMO
export SMTP_ENABLED=false NOTIFICATION_ENABLED=false REMINDER_WORKER_ENABLED=false
export INVENTORY_WORKER_ENABLED=false AUTO_RESTOCK_ENABLED=false SESSION_HTTPS_ONLY=false
export OLLAMA_ENDPOINT=http://127.0.0.1:11434 OLLAMA_MODEL=llama3.2
export WHISPER_MODEL=base WHISPER_MODEL_DIR=/opt/pharmagent-v6-test/tools/whisper_models
export PRESCRIPTION_OCR_BINARY=/opt/pharmagent-v6-test/tools/ocr/bin/tesseract
export PYTHONUTF8=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHON_DOTENV_DISABLED=1
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 XDG_CACHE_HOME="$PWD/data/.cache"

printf '{"event":"staging_start","release":"%s"}\n' "$PHARMAGENT_RELEASE"
exec ./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8766 --workers 1 --no-proxy-headers
