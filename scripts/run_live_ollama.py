"""Run live, local Ollama integration probes outside the isolated test suite."""

import argparse
import json
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama

from app.config import OLLAMA_ENDPOINT, OLLAMA_MODEL, OLLAMA_TIMEOUT
from app.schemas.intent import UserIntent
from app.schemas.order import OrderExtraction


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Write a live integration summary as JSON.")
    args = parser.parse_args()
    if urlsplit(OLLAMA_ENDPOINT).hostname not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("The live probes require a loopback Ollama endpoint.")

    results = []

    def probe(name, check):
        started = perf_counter()
        try:
            check()
        except Exception as error:
            result = {"name": name, "status": "FAIL", "error_type": type(error).__name__}
        else:
            result = {"name": name, "status": "PASS"}
        result["seconds"] = round(perf_counter() - started, 3)
        results.append(result)
        print(result, flush=True)
        return result["status"] == "PASS"

    def verify_catalogue():
        with httpx.Client(base_url=OLLAMA_ENDPOINT, timeout=5, trust_env=False) as client:
            response = client.get("/api/tags")
            response.raise_for_status()
        installed = [row["name"] for row in response.json()["models"]]
        expected = OLLAMA_MODEL if ":" in OLLAMA_MODEL else OLLAMA_MODEL + ":latest"
        if expected not in installed:
            raise ValueError("The configured model is not available.")

    model = ChatOllama(
        model=OLLAMA_MODEL, base_url=OLLAMA_ENDPOINT, temperature=0, num_ctx=4096,
        num_thread=4, keep_alive="5m",
        client_kwargs={"timeout": OLLAMA_TIMEOUT, "trust_env": False},
    )

    def classify_order():
        result = model.with_structured_output(UserIntent).invoke([
            SystemMessage(content="Classify an explicit request to buy a product as ORDER."),
            HumanMessage(content="Please add 2 Paracetamol 500 mg tablets to my cart."),
        ])
        if result is None or result.intent != "ORDER":
            raise ValueError("Expected a structured ORDER classification.")

    def extract_order():
        result = model.with_structured_output(OrderExtraction).invoke([
            SystemMessage(content="Extract only the medicine, strength, and quantity explicitly requested."),
            HumanMessage(content="Please add 2 Paracetamol 500 mg tablets to my cart."),
        ])
        if result is None or len(result.items) != 1:
            raise ValueError("Expected one structured medicine request.")
        item = result.items[0]
        if item.quantity != 2 or "paracetamol" not in item.medicine.casefold():
            raise ValueError("Unexpected medicine or quantity.")
        if not item.dosage or "".join(item.dosage.lower().split()) != "500mg":
            raise ValueError("Expected explicit strength of 500 mg.")

    if probe("configured_model_available", verify_catalogue):
        probe("structured_order_intent", classify_order)
        probe("structured_order_extraction", extract_order)

    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps({
            "suite": "live_ollama", "model": OLLAMA_MODEL, "results": results
        }, indent=2) + "\n", encoding="utf-8")
    return int(any(result["status"] == "FAIL" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
