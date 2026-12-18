"use strict";

const params = new URLSearchParams(window.location.search);
const cartId = Number(params.get("cart_id"));

const checkoutSource = params.get("source");

function redirectAfterPayment(result) {

    if (
        !["SUCCESS", "ALREADY_VERIFIED"]
            .includes(result.decision)
    ) {
        return;
    }

    const orderId = Number(result.order_id);

    if (
        !Number.isSafeInteger(orderId) ||
        orderId <= 0
    ) {
        return;
    }

    const destination =
    checkoutSource === "chat"
        ? "/user/chat"
        : checkoutSource === "voice"
            ? "/user/voice"
            : "/user/orders";

    const target = new URL(
        destination,
        window.location.origin
    );

    if (["chat", "voice"].includes(checkoutSource)) {

        target.searchParams.set("resume", "payment");
        target.searchParams.set("order_id", orderId);
    }

    paymentMessage.textContent +=
        " Redirecting automatically...";

    setTimeout(() => {

        window.location.replace(target.toString());

    }, 1500);
}

const payButton = document.getElementById("pay-button");
const paymentMessage = document.getElementById("payment-message");
const paymentStatusLink = document.getElementById("payment-status-link");

const orderMessages = {

    PAID:
        "Payment received successfully.",

    READY_FOR_FULFILLMENT:
        "Payment verified. Your order is ready for processing.",

    PENDING_PRESCRIPTION_REVIEW:
        "Payment received. Awaiting pharmacist approval.",

    PAYMENT_REVIEW_REQUIRED:
        "Payment received. Your order requires further verification.",

    REFUND_PENDING:
        "Your order is on hold. Refund processing is pending.",

    REFUND_INITIATED:
        "Your refund has been initiated.",

    REFUNDED:
        "Your payment has been refunded.",

    PROCESSING:
        "Your order is being processed.",

    PACKED:
        "Your order has been packed.",

    DISPATCHED:
        "Your order has been dispatched.",

    DELIVERED:
        "Your order has been delivered.",

    COMPLETED:
        "Your order has been completed."
};


if (payButton && paymentMessage && paymentStatusLink) {

    paymentMessage.setAttribute("role", "status");

    paymentMessage.setAttribute(
        "aria-live",
        "polite"
    );

    if (
        !Number.isSafeInteger(cartId) ||
        cartId <= 0
    ) {

        payButton.disabled = true;

        paymentMessage.textContent =
            "Invalid cart. Please return to your shopping cart.";
    }

    payButton.addEventListener("click", async () => {

        if (payButton.disabled) return;

        payButton.disabled = true;
        payButton.textContent = "Processing...";

        try {

            if (!window.PharmAgentPayment) {
                throw new Error("Payment service is unavailable.");
            }

            const result = await window.PharmAgentPayment.startCheckout(
                cartId,
                {
                    onStatus: (message) => {
                        paymentMessage.textContent = message;
                    }
                }
            );

            if (result.decision === "PENDING") {

                paymentMessage.textContent =
                    "Payment confirmation is pending. Do not pay again.";

                payButton.textContent = "Confirmation Pending";
                payButton.disabled = true;
                paymentStatusLink.hidden = false;

                return;
            }

            if (["SUCCESS", "ALREADY_VERIFIED"].includes(result.decision)) {

                const message =
                    orderMessages[result.order_status] ||
                    "Payment verified. Check your order status.";

                paymentMessage.textContent =
                    message + " Order ID: " + result.order_id;

                payButton.textContent = "Payment Verified";
                payButton.disabled = true;

                redirectAfterPayment(result);

                return;
            }

            paymentMessage.textContent =
                "Payment status requires verification.";

            payButton.textContent = "Verification Required";
            payButton.disabled = true;
            paymentStatusLink.hidden = false;

        } catch (error) {

            paymentMessage.textContent =
                (error.message || "Payment could not be confirmed.") +
                " Check your payment status before attempting again.";

            payButton.textContent = "Payment Interrupted";
            payButton.disabled = true;
            paymentStatusLink.hidden = false;
        }
    });
}
