from uuid import uuid4

from app.tests.test_utils import create_test_customer, seed_testamine_tablet
from app.agents.chat_agent import run_chat_agent
from app.agents.cart_agent import cart_agent


def run_tests():

    seed_testamine_tablet()
    customer_id = create_test_customer()

    conversation_id = (
        f"incomplete-demo-{uuid4().hex}"
    )

    def send(message):

        result = run_chat_agent(
            user_message=message,
            conversation_id=conversation_id,
            customer_id=customer_id
        )

        pending = result.get("pending_order") or {}

        print("\nUSER:", message)
        print("AGENT:", result.get("response"))
        print("PENDING:", pending)

        return pending

    pending = send(
        "Add 2 DEMO Testamine tablets"
    )

    assert pending.get("stage") == "SELECT_STRENGTH", (
        "Incomplete order must retain its context."
    )

    assert pending.get("quantity") == 2

    assert "testamine" in pending.get(
        "medicine", ""
    ).casefold()

    cart = cart_agent.get_active_cart(customer_id)

    assert not cart or not cart["items"], (
        "Incomplete medicine must not be added."
    )

    pending = send("100 mg")

    assert pending.get("stage") in {
        "CONFIRM_PRODUCT",
        "ADDED_TO_CART"
    }, "Strength reply must continue the existing order."

    if pending.get("stage") == "CONFIRM_PRODUCT":
        pending = send("yes")

    assert pending.get("stage") == "ADDED_TO_CART"

    cart = cart_agent.get_active_cart(customer_id)

    assert cart is not None
    assert len(cart["items"]) == 1

    item = cart["items"][0]

    assert item["product_id"] == 9900001
    assert item["quantity"] == 2

    print("\nPASS: Medicine context retained")
    print("PASS: Quantity retained")
    print("PASS: Strength clarification resolved")
    print("PASS: Correct product added")
    print("\nALL INCOMPLETE ORDER TESTS PASSED")


if __name__ == "__main__":
    run_tests()
