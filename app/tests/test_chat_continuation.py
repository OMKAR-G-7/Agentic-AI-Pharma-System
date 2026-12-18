from unittest.mock import patch
from uuid import uuid4

from app.agents.cart_agent import cart_agent
from app.agents.chat_agent import run_chat_agent
from app.agents.supervisor_agent import supervisor_agent
from app.schemas.intent import UserIntent
from app.schemas.order import MedicineItem, OrderExtraction
from app.tests.test_utils import create_test_customer, seed_paracetamol_choices, seed_test_tablet, seed_testamine_tablet


@patch("app.agents.chat_agent.invoke_chat_model", side_effect=AssertionError("Unexpected Ollama call"))
def run_tests(_model):
    seed_paracetamol_choices()
    customer_id = create_test_customer()
    conversation_id = f"continuation-test:{uuid4()}"

    cases = [
        ("I want 2 paracetamol tablets", "SELECT_STRENGTH"),
        ("500mg", "SELECT_PRODUCT"),
        ("2", "CONFIRM_PRODUCT"),
        ("yes", "ADDED_TO_CART"),
        ("no", "ASK_CHECKOUT"),
        ("yes", "CHECKOUT_VALIDATED"),
    ]
    for message, expected_stage in cases:
        result = run_chat_agent(message, conversation_id, customer_id)
        stage = (result.get("pending_order") or {}).get("stage")
        assert stage == expected_stage, (message, expected_stage, stage, result.get("response"))

        cart = cart_agent.get_active_cart(customer_id)
        items = cart["items"] if cart else []
        if expected_stage in {"SELECT_STRENGTH", "SELECT_PRODUCT", "CONFIRM_PRODUCT"}:
            assert items == [], (message, items)
        else:
            assert [(item["product_id"], item["quantity"]) for item in items] == [(9700102, 2)]

    print("PASS: Chat preserves the confirmed catalogue product and quantity through checkout.")


@patch("app.agents.chat_agent.invoke_chat_model", side_effect=AssertionError("Unexpected Ollama call"))
def test_numbered_selection_on_next_page(_model):
    for index, suffix in enumerate("ABCDEFG", start=1):
        seed_test_tablet(
            9700120 + index, f"DEMO Pageramine 10 mg Tablet Pack {suffix}", "10 mg", generic_name="Pageramine"
        )
    customer_id = create_test_customer()
    conversation_id = f"catalogue-pagination:{uuid4()}"

    result = run_chat_agent("I want 2 Pageramine tablets", conversation_id, customer_id)
    assert result["pending_order"]["stage"] == "SELECT_PRODUCT"
    result = run_chat_agent("show me other options", conversation_id, customer_id)
    assert result["pending_order"]["candidate_page"] == 1
    assert "2. DEMO Pageramine 10 mg Tablet Pack G" in result["response"]

    result = run_chat_agent("2", conversation_id, customer_id)
    assert result["pending_order"]["stage"] == "CONFIRM_PRODUCT"
    assert result["pending_order"]["product_id"] == 9700127
    cart = cart_agent.get_active_cart(customer_id)
    assert not cart or not cart["items"]
    print("PASS: Numbered catalogue selections resolve only against products on the current page.")


def test_model_output_requires_grounding_and_confirmation():
    seed_test_tablet(9700130, "Signal Labs Sampletab 10 mg Tablet", "10 mg")
    seed_test_tablet(9700131, "Alternate Labs Sampletab 10 mg Tablet", "10 mg")
    customer_id = create_test_customer()
    conversation_id = f"model-grounding:{uuid4()}"
    request = "I need 2 Signal Labs Sampletab 10 mg tablets"
    matching = MedicineItem(medicine="Signal Labs Sampletab", dosage="10 mg", quantity=10, unit="tablets")
    alternate = matching.model_copy(update={"medicine": "Alternate Labs Sampletab"})

    with patch("app.agents.chat_agent.invoke_chat_model", side_effect=[
        UserIntent(intent="ORDER"),
        OrderExtraction(items=[alternate]),
        UserIntent(intent="ORDER"),
        OrderExtraction(items=[matching]),
    ]) as model:
        response = run_chat_agent(request, conversation_id, customer_id)
        assert response.get("pending_order") is None
        assert cart_agent.get_active_cart(customer_id) is None

        response = run_chat_agent(request, conversation_id, customer_id)
        pending = response["pending_order"]
        assert pending["stage"] == "CONFIRM_PRODUCT"
        assert (pending["product_id"], pending["quantity"]) == (9700130, 2)
        assert cart_agent.get_active_cart(customer_id) is None

        response = run_chat_agent("yes", conversation_id, customer_id)
        assert response["pending_order"]["stage"] == "ADDED_TO_CART"
        cart = cart_agent.get_active_cart(customer_id)
        assert [(item["product_id"], item["quantity"]) for item in cart["items"]] == [(9700130, 2)]
        assert model.call_count == 4

    advice = UserIntent.model_validate({
        "intent": "MEDICINE_ADVICE", "symptoms": ["fever"], "suggested_medicines": ["Unverified Sampletab"]
    })
    customer_id = create_test_customer()
    with patch("app.agents.chat_agent.invoke_chat_model", return_value=advice):
        response = run_chat_agent("What should I take for fever?", f"medicine-advice:{uuid4()}", customer_id)
    assert "pharmacist or clinician" in response["response"]
    assert "Unverified Sampletab" not in response["response"]
    assert cart_agent.get_active_cart(customer_id) is None
    print("PASS: Model suggestions cannot substitute a catalogue product, add an unconfirmed item or prescribe.")


@patch("app.agents.chat_agent.invoke_chat_model", side_effect=AssertionError("Unexpected Ollama call"))
def test_multilingual_customer_followups(_model):
    seed_testamine_tablet()
    english_customer = create_test_customer()
    english_thread = f"english-followup:{uuid4()}"

    def send_english(message):
        return supervisor_agent.process_message(message, english_customer, english_thread)

    assert send_english("I need two Testamine 100 mg tablets")["stage"] == "ADDED_TO_CART"
    assert "which medicine" in send_english("Add one more medicine")["response"]
    assert "Quantity: 3" in send_english("Change the quantity to three")["response"]
    assert "Quantity: 3" in send_english("Show my cart")["response"]
    assert send_english("Proceed to payment")["stage"] == "CHECKOUT_VALIDATED"
    assert send_english("Proceed to payment")["stage"] == "DELIVERY_SELECT"
    delivery = send_english("Use my saved address")
    assert delivery["stage"] == "DELIVERY_CONFIRM"
    assert "Automated Test Delivery Address" in delivery["response"]
    assert delivery["action"] is None
    payment = send_english("yes")
    assert payment["stage"] == "PAYMENT_READY"
    assert payment["action"]["type"] == "INITIATE_PAYMENT"
    assert "not placed any orders" in send_english("Where is my order?")["response"]
    send_english("Remove the previous medicine")
    cart = cart_agent.get_active_cart(english_customer)
    assert not cart or not cart["items"]

    hindi_customer = create_test_customer()
    hindi = supervisor_agent.process_message(
        "मुझे पाँच Testamine 100 mg tablets चाहिए।", hindi_customer, f"hindi-followup:{uuid4()}"
    )
    assert hindi["stage"] == "ADDED_TO_CART"
    assert cart_agent.get_active_cart(hindi_customer)["items"][0]["quantity"] == 5

    marathi_customer = create_test_customer()
    marathi_thread = f"marathi-followup:{uuid4()}"
    marathi = supervisor_agent.process_message(
        "मला सहा Testamine 100 mg tablets हव्यात", marathi_customer, marathi_thread, source="voice"
    )
    assert marathi["stage"] == "CONFIRM_VOICE_ORDER"
    assert cart_agent.get_active_cart(marathi_customer) is None
    confirmed = supervisor_agent.process_message("हो", marathi_customer, marathi_thread, source="voice")
    assert confirmed["stage"] == "ADDED_TO_CART"
    assert cart_agent.get_active_cart(marathi_customer)["items"][0]["quantity"] == 6
    print("PASS: Text and voice commands share the authoritative cart and delivery services.")


if __name__ == "__main__":
    run_tests()
    test_numbered_selection_on_next_page()
    test_model_output_requires_grounding_and_confirmation()
    test_multilingual_customer_followups()
