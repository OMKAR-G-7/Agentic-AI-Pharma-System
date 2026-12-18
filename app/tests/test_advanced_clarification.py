from uuid import uuid4

from app.tests.test_utils import create_test_customer, seed_testamine_tablet
from app.agents.chat_agent import run_chat_agent
from app.agents.cart_agent import cart_agent


def run_tests():

    seed_testamine_tablet()
    customer_id = create_test_customer()

    conversation_id = (
        f"advanced-clarification-{uuid4().hex}"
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
        print("STAGE:", pending.get("stage"))

        return pending

    def assert_empty_cart():

        cart = cart_agent.get_active_cart(customer_id)

        assert not cart or not cart["items"], (
            "Cart must remain unchanged before confirmation."
        )

    # Test 1: Natural quantity clarification.

    pending = send(
        "I need DEMO Testamine 100 mg tablets"
    )

    assert pending.get("stage") == "SELECT_QUANTITY"

    pending = send("I need two")

    assert pending.get("stage") == "CONFIRM_PRODUCT"
    assert pending.get("quantity") == 2
    assert pending.get("product_id") == 9900001

    assert_empty_cart()

    print("PASS: Natural quantity clarification")

    # Test 2: Cancellation.

    send("cancel")

    assert_empty_cart()

    print("PASS: Cancellation prevents cart mutation")

    # Test 3: Missing strength.

    pending = send("Add 2 DEMO Testamine tablets")

    assert pending.get("stage") == "SELECT_STRENGTH"
    assert pending.get("quantity") == 2

    # Test 4: Invalid strength must not substitute.

    pending = send("999 mg")

    assert pending.get("stage") == "SELECT_STRENGTH"

    assert_empty_cart()

    print("PASS: Unavailable strength rejected")

    # Test 5: Combined strength and quantity.

    pending = send("100 mg, 3 tablets")

    assert pending.get("stage") == "CONFIRM_PRODUCT"
    assert pending.get("quantity") == 3
    assert pending.get("product_id") == 9900001

    assert_empty_cart()

    print("PASS: Combined strength and quantity")

    # Test 6: Confirm the resolved medicine.

    pending = send("yes")

    assert pending.get("stage") == "ADDED_TO_CART"

    cart = cart_agent.get_active_cart(customer_id)

    assert cart is not None
    assert len(cart["items"]) == 1
    assert cart["items"][0]["product_id"] == 9900001
    assert cart["items"][0]["quantity"] == 3

    print("PASS: Correct quantity added to database cart")

    # Test 7: Continue towards checkout.

    pending = send("no")

    assert pending.get("stage") == "ASK_CHECKOUT"

    print("PASS: Natural checkout continuation")

    print("\nALL ADVANCED CLARIFICATION TESTS PASSED")


if __name__ == "__main__":

    run_tests()
