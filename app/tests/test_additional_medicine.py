from unittest.mock import patch
from uuid import uuid4

from app.agents.cart_agent import cart_agent
from app.agents.chat_agent import run_chat_agent
from app.tests.test_utils import create_test_customer, seed_paracetamol_choices, seed_test_tablet


@patch("app.agents.chat_agent.invoke_chat_model", side_effect=AssertionError("Unexpected Ollama call"))
def run_tests(_model):
    seed_paracetamol_choices()
    cetirizine_id = 9700109
    seed_test_tablet(cetirizine_id, "DEMO Cetirizine 10 mg Tablet", "10 mg", generic_name="Cetirizine")
    customer_id = create_test_customer()
    conversation_id = f"additional-test-{uuid4().hex}"

    cases = [
        ("I want 1 DEMO Cetirizine 10 mg Tablet", "ADDED_TO_CART"),
        ("I want Paracetamol", "SELECT_QUANTITY"),
        ("two", "SELECT_STRENGTH"),
        ("500 mg", "SELECT_PRODUCT"),
        ("2", "CONFIRM_PRODUCT"),
        ("No thanks.", "ADDED_TO_CART"),
        ("No.", "ASK_CHECKOUT"),
        ("No thanks", None),
    ]
    for message, expected_stage in cases:
        result = run_chat_agent(message, conversation_id, customer_id)
        stage = (result.get("pending_order") or {}).get("stage")
        assert stage == expected_stage, (message, expected_stage, stage, result.get("response"))

        cart = cart_agent.get_active_cart(customer_id)
        assert cart is not None, message
        assert [(item["product_id"], item["quantity"]) for item in cart["items"]] == [
            (cetirizine_id, 1)
        ], (message, cart["items"])

    print("PASS: Cancelling the additional medicine preserves the original cart through checkout decline.")


if __name__ == "__main__":
    run_tests()
