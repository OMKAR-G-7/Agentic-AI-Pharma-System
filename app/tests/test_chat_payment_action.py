from unittest.mock import patch
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.agents.chat_agent import chat_graph
from app.tests.session_fixture import customer_session_cookie
from app.tests.test_utils import create_test_customer
from app.services.cart_service import create_cart
from app.services.confirmation_service import stamp_confirmation


CUSTOMER_ID = create_test_customer()
CART_ID = create_cart(CUSTOMER_ID)

def fake_state(stage=None, cart_id=None):

    pending = None

    if stage:
        pending = stamp_confirmation(
            {
                "stage": stage,
                "cart_id": cart_id
            },
            None
        )

    return {
        "pending_order": pending
    }

def authenticated_client():
    client = TestClient(app)

    client.cookies.set("session", customer_session_cookie(CUSTOMER_ID))
    return client


def test_payment_action(
    previous_stage,
    new_stage,
    expected_action
):
    client = authenticated_client()

    with patch.object(
        chat_graph,
        "get_state"
    ) as mock_get_state, patch(
        "app.agents.supervisor_agent.run_chat_agent"
    ) as mock_agent:

        mock_get_state.return_value = SimpleNamespace(
            values=fake_state(previous_stage, CART_ID)
        )

        mock_agent.return_value = {
            **fake_state(new_stage, CART_ID),
            "response": "Test assistant response",
            "intent": None
        }

        response = client.post(
            "/api/chat",
            json={"message": "yes"}
        )

        assert response.status_code == 200, (
            response.text
        )

        data = response.json()

        assert data["stage"] == new_stage

        if expected_action is None:
            assert data["action"] is None
        else:
            assert data["action"]["type"] == expected_action
            assert data["action"]["cart_id"] == CART_ID

        print(
            f"PASS: {previous_stage} -> {new_stage} "
            f"produced {expected_action}"
        )


def test_unauthenticated():
    client = TestClient(app)

    response = client.post(
        "/api/chat",
        json={"message": "yes"}
    )

    assert response.status_code == 401

    print("PASS: Unauthenticated request blocked")



def test_delivery_workflow():
    from app.services import conversational_delivery as delivery

    client = authenticated_client()

    cart = {
        "cart_id": CART_ID,
        "customer_id": CUSTOMER_ID,
        "status": "ACTIVE",
        "items": [{"product_id": 1, "quantity": 2}],
        "total_amount": 50.0
    }

    snapshot = {"test_snapshot": True}

    saved = [{
        "address_id": 0,
        "label": "Profile address",
        "address": "Automated Test Delivery Address",
        "is_default": True
    }]

    pending = stamp_confirmation({
        "stage": "CHECKOUT_VALIDATED",
        "cart_id": CART_ID,
        "checkout_snapshot": snapshot
    })

    state = {"pending_order": pending}

    def update_state(config, values, *args, **kwargs):
        state.update(values)

    with patch.object(
        chat_graph, "get_state",
        side_effect=lambda *a, **k: SimpleNamespace(values=state)
    ), patch.object(
        chat_graph, "update_state", side_effect=update_state
    ), patch(
        "app.agents.supervisor_agent.run_chat_agent"
    ) as agent, patch.object(
        delivery, "get_cart", return_value=cart
    ), patch.object(
        delivery, "get_checkout_snapshot", return_value=snapshot
    ), patch.object(
        delivery, "validate_payment_eligibility",
        return_value={"payment_decision": "PAYMENT_ALLOWED"}
    ), patch.object(
        delivery, "addresses", return_value=saved
    ), patch.object(
        delivery, "select_address"
    ) as select:

        agent.return_value = {
            "pending_order": {**pending, "stage": "PAYMENT_READY"},
            "response": "Test checkout",
            "intent": None
        }

        def send(message):
            response = client.post(
                "/api/chat", json={"message": message}
            )
            assert response.status_code == 200, response.text
            return response.json()

        data = send("yes")
        assert data["stage"] == "DELIVERY_SELECT", data
        assert data["action"] is None
        select.assert_not_called()

        data = send("default")
        assert data["stage"] == "DELIVERY_CONFIRM", data
        assert data["action"] is None
        select.assert_not_called()

        data = send("maybe")
        assert data["stage"] == "DELIVERY_CONFIRM", data
        assert data["action"] is None
        select.assert_not_called()

        data = send("yes")
        assert data["stage"] == "PAYMENT_READY", data
        assert data["action"]["type"] == "INITIATE_PAYMENT"
        assert data["action"]["cart_id"] == CART_ID
        assert data["action"]["delivery_confirmed"] is True

        select.assert_called_once_with(
            CART_ID, CUSTOMER_ID, None,
            saved[0]["address"], "Other", False
        )

    print("PASS: Complete delivery and payment confirmation workflow")


def test_delivery_safety():
    from app.services import conversational_delivery as delivery

    snapshot = {"test_snapshot": True}

    cart = {
        "cart_id": CART_ID,
        "customer_id": CUSTOMER_ID,
        "status": "ACTIVE",
        "items": [{"product_id": 1, "quantity": 2}],
        "total_amount": 50.0
    }

    saved = [{
        "address_id": 0,
        "label": "Profile address",
        "address": "Automated Test Delivery Address",
        "is_default": True
    }]

    pending = {
        "stage": "PAYMENT_READY",
        "cart_id": CART_ID,
        "checkout_snapshot": snapshot
    }

    with patch.object(
        delivery, "get_cart", return_value=cart
    ) as get_cart, patch.object(
        delivery, "get_checkout_snapshot", return_value=snapshot
    ) as get_snapshot, patch.object(
        delivery, "validate_payment_eligibility",
        return_value={"payment_decision": "PAYMENT_ALLOWED"}
    ) as eligibility, patch.object(
        delivery, "addresses", return_value=saved
    ) as addresses, patch.object(
        delivery, "select_address"
    ) as select:

        selection, _ = delivery.start_delivery(
            CUSTOMER_ID, pending
        )

        assert selection["stage"] == "DELIVERY_SELECT"

        confirmation, _, action = delivery.advance_delivery(
            CUSTOMER_ID, selection, "default"
        )

        assert confirmation["stage"] == "DELIVERY_CONFIRM"
        assert action is None

        # Cancellation must not initiate payment.
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "cancel"
        )
        assert result is None and action is None

        # Stale cart snapshot.
        get_snapshot.return_value = {"changed": True}
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "yes"
        )
        assert result is None and action is None
        get_snapshot.return_value = snapshot

        # Wrong customer.
        get_cart.return_value = {
            **cart, "customer_id": "OTHER_CUSTOMER"
        }
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "yes"
        )
        assert result is None and action is None
        get_cart.return_value = cart

        # Eligibility changed.
        eligibility.return_value = {
            "payment_decision": "BLOCKED"
        }
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "yes"
        )
        assert result is None and action is None
        eligibility.return_value = {
            "payment_decision": "PAYMENT_ALLOWED"
        }

        # Saved address changed.
        addresses.return_value = [{
            **saved[0], "address": "Different Delivery Address"
        }]
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "yes"
        )
        assert result is None and action is None

        # Deleted address.
        addresses.return_value = []
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, confirmation, "yes"
        )
        assert result is None and action is None

        # No saved addresses.
        result, _ = delivery.start_delivery(
            CUSTOMER_ID, pending
        )
        assert result["stage"] == "DELIVERY_NEW"

        # Invalid new address.
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, result, "abc"
        )
        assert result["stage"] == "DELIVERY_NEW"
        assert action is None

        # Valid new address requires confirmation.
        result, _, action = delivery.advance_delivery(
            CUSTOMER_ID, result,
            "Test Recipient, Test Road, Nashik 422001"
        )
        assert result["stage"] == "DELIVERY_CONFIRM"
        assert action is None

        select.assert_not_called()

    print("PASS: Delivery safety and stale confirmation checks")


def run_tests():
    print("\nStarting chat payment action integration tests...")

    test_payment_action(
        previous_stage="ASK_CHECKOUT",
        new_stage="CHECKOUT_VALIDATED",
        expected_action="AWAIT_PAYMENT_CONFIRMATION"
    )

    test_delivery_workflow()
    test_delivery_safety()

    test_payment_action(
        previous_stage="PAYMENT_READY",
        new_stage="PAYMENT_READY",
        expected_action=None
    )

    test_unauthenticated()

    print("\nALL CHAT PAYMENT ACTION TESTS PASSED")


if __name__ == "__main__":
    run_tests()
