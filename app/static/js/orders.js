/* ==========================================================
   PharmAgent Customer Order Tracking
   ========================================================== */

async function ordersApiGet(url) {

    const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers: {
            "Accept": "application/json"
        }
    });

    if (response.status === 401) {

        window.location.href = "/user/login";

        throw new Error("Session expired.");
    }

    if (!response.ok) {

        throw new Error(
            `Unable to retrieve orders (${response.status}).`
        );
    }

    return response.json();
}


const STATUS_BADGE = {

    PENDING: "badge-warning",
    NOT_CREATED: "badge-muted",
    PAYMENT_INIT_FAILED: "badge-error",
    PAID: "badge-success",
    SUCCESS: "badge-success",
    FAILED: "badge-error",

    SUBMITTED: "badge-warning",
    UNDER_REVIEW: "badge-warning",
    APPROVED: "badge-success",
    REJECTED: "badge-error",

    PENDING_PRESCRIPTION_REVIEW: "badge-warning",
    READY_FOR_FULFILLMENT: "badge-primary",

    PROCESSING: "badge-warning",
    PACKED: "badge-primary",
    DISPATCHED: "badge-primary",
    SHIPPED: "badge-primary",
    DELIVERED: "badge-success",
    COMPLETED: "badge-success",

    REFUND_PENDING: "badge-warning",
    REFUND_INITIATED: "badge-primary",
    REFUNDED: "badge-success",
    PROCESSED: "badge-success",
    CANCELLED: "badge-error"
};


const STATUS_ICON = {

    PENDING: "fa-clock",
    PAID: "fa-circle-check",
    SUCCESS: "fa-circle-check",
    PROCESSING: "fa-gears",
    PACKED: "fa-box",
    DISPATCHED: "fa-truck-fast",
    SHIPPED: "fa-truck-fast",
    DELIVERED: "fa-box-open",
    COMPLETED: "fa-circle-check",

    PENDING_PRESCRIPTION_REVIEW: "fa-file-medical",
    REFUND_PENDING: "fa-clock",
    REFUND_INITIATED: "fa-rotate-left",
    REFUNDED: "fa-circle-check",
    CANCELLED: "fa-ban",
    FAILED: "fa-circle-xmark",
    REJECTED: "fa-circle-xmark"
};


const Orders = {

    async all(limit = 20, offset = 0) {

        return ordersApiGet(
            `/user/api/orders?limit=${limit}&offset=${offset}`
        );
    },

    async getDetails(orderId) {

        return ordersApiGet(
            `/user/api/orders/${encodeURIComponent(orderId)}`
        );
    },

    badge(status) {

        const s = String(
            status || "PENDING"
        ).toUpperCase();

        return `
            <span class="badge ${STATUS_BADGE[s] || "badge-muted"}">

                <i class="fa-solid ${STATUS_ICON[s] || "fa-circle"}"></i>

                ${esc(s.replaceAll("_", " "))}

            </span>
        `;
    },

    payBadge(status) {

        return Orders.badge(status);
    },

    itemsText(order) {

        return (order.items || [])
            .map(item =>
                `${item.product_name} × ${item.quantity}`
            )
            .join(", ");
    },

    timeline(order) {

        const icons = {

            DONE: "fa-circle-check",
            CURRENT: "fa-circle-dot",
            FAILED: "fa-circle-xmark",
            PENDING: "fa-circle"
        };

        const states = {

            DONE: "done",
            CURRENT: "current",
            FAILED: "failed",
            PENDING: "pending"
        };

        return `
            <div class="tracking-timeline">

                ${(order.timeline || []).map(stage => `

                    <div class="tracking-stage ${states[stage.state] || "pending"}">

                        <div class="tracking-icon">

                            <i class="fa-solid ${icons[stage.state] || "fa-circle"}"></i>

                        </div>

                        <div class="tracking-content">

                            <strong>${esc(stage.label)}</strong>

                            <div class="text-xs text-muted">

                                ${stage.timestamp
                                    ? esc(Util.dateTime(stage.timestamp))
                                    : esc(stage.state)}

                            </div>

                        </div>

                    </div>

                `).join("")}

            </div>
        `;
    },

    prescriptionDetails(order) {

        if (!order.prescriptions?.length) {

            return "";
        }

        return `
            <section class="tracking-section">

                <h3>
                    <i class="fa-solid fa-file-medical"></i>
                    Prescription Verification
                </h3>

                ${order.prescriptions.map(item => `

                    <div class="tracking-detail-row">

                        <span>${esc(item.product_name)}</span>

                        ${Orders.badge(item.verification_status)}

                    </div>

                `).join("")}

            </section>
        `;
    },

    refundDetails(order) {

        if (!order.refund) return "";

        const refund = order.refund;

        return `
            <section class="tracking-section">

                <h3>
                    <i class="fa-solid fa-rotate-left"></i>
                    Refund Information
                </h3>

                <dl class="kv mt-2">

                    <dt>Refund amount</dt>

                    <dd>${Util.money(refund.amount / 100)}</dd>

                    <dt>Refund status</dt>

                    <dd>${Orders.badge(refund.refund_status)}</dd>

                    <dt>Requested on</dt>

                    <dd>${esc(Util.dateTime(refund.created_at))}</dd>

                    <dt>Processed on</dt>

                    <dd>
                        ${refund.processed_at
                            ? esc(Util.dateTime(refund.processed_at))
                            : "Awaiting processing"}
                    </dd>

                </dl>

            </section>
        `;
    },

    async openDetails(orderId) {

        try {

            const order = await Orders.getDetails(orderId);

            const rows = (order.items || []).map(item => `

                <tr>

                    <td>${esc(item.product_name)}</td>

                    <td>${esc(item.quantity)}</td>

                    <td>${Util.money(item.unit_price)}</td>

                    <td>${Util.money(
                        Number(item.quantity) *
                        Number(item.unit_price)
                    )}</td>

                </tr>

            `).join("");

            Modal.open({

                title: `Order #${order.order_id}`,

                size: "lg",

                body: `

                    <div class="flex between wrap gap-1">

                        <div>

                            <span class="text-muted text-sm">
                                Order status
                            </span>

                            <h3>${esc(order.status_message)}</h3>

                        </div>

                        ${Orders.badge(order.order_status)}

                    </div>

                    <div class="tracking-demo-banner">

                        <i class="fa-solid fa-flask"></i>

                        Razorpay test payment.

                        ${order.simulated_delivery
                            ? "Delivery tracking is simulated."
                            : ""}

                    </div>

                    <dl class="kv mt-2">

                        <dt>Order date</dt>

                        <dd>${esc(Util.dateTime(order.created_at))}</dd>

                        <dt>Payment status</dt>

                        <dd>${Orders.payBadge(order.payment_status)}</dd>

                        <dt>Order total</dt>

                        <dd>${Util.money(order.total_amount)}</dd>

                    </dl>

                    <section class="tracking-section">

                        <h3>
                            <i class="fa-solid fa-route"></i>
                            Track Your Order
                        </h3>

                        ${Orders.timeline(order)}

                    </section>

                    ${Orders.prescriptionDetails(order)}

                    ${Orders.refundDetails(order)}

                    <section class="tracking-section">

                        <h3>Ordered Medicines</h3>

                        <div class="table-wrap mt-2">

                            <table class="table">

                                <thead>

                                    <tr>
                                        <th>Medicine</th>
                                        <th>Quantity</th>
                                        <th>Price</th>
                                        <th>Total</th>
                                    </tr>

                                </thead>

                                <tbody>${rows}</tbody>

                            </table>

                        </div>

                    </section>

                    <div class="summary-row total mt-2">

                        <span>Order total</span>

                        <span>${Util.money(order.total_amount)}</span>

                    </div>

                `,

                buttons: [
                    { text: "Close" }
                ]
            });

        } catch (error) {

            console.error(error);

            Toast.show(
                "Unable to load order details.",
                "error"
            );
        }
    }
};


/* ==========================================================
   ORDER HISTORY PAGE
   ========================================================== */

App.page("order-history", async () => {

    const box = $("#orderList");

    const chips = $("#statusChips");

    if (!box || !chips) return;

    const PAGE_SIZE = 20;

    let orders = [];

    let filter = "ALL";

    let offset = 0;

    let total = 0;

    let loading = false;

    const filters = [
        "ALL",
        "PENDING",
        "PENDING_PRESCRIPTION_REVIEW",
        "PROCESSING",
        "PACKED",
        "DISPATCHED",
        "DELIVERED",
        "COMPLETED",
        "REFUND_PENDING",
        "REFUND_INITIATED",
        "REFUNDED",
        "CANCELLED"
    ];

    chips.innerHTML = filters.map(status => `

        <button
            type="button"
            class="fchip ${status === "ALL" ? "active" : ""}"
            data-s="${status}">

            ${status.replaceAll("_", " ")}

        </button>

    `).join("");

    const controls = document.createElement("div");

    controls.className = "tracking-controls";

    controls.innerHTML = `

        <span id="trackingUpdated" class="text-xs text-muted">
            Loading orders...
        </span>

        <button
            type="button"
            id="trackingRefresh"
            class="btn btn-outline btn-sm">

            <i class="fa-solid fa-rotate"></i>

            Refresh

        </button>

    `;

    box.before(controls);

    const pagination = document.createElement("div");

    pagination.className = "tracking-controls";

    pagination.innerHTML = `

        <button
            type="button"
            id="trackingPrev"
            class="btn btn-outline btn-sm"
            disabled>

            Previous

        </button>

        <span id="trackingPageInfo"></span>

        <button
            type="button"
            id="trackingNext"
            class="btn btn-outline btn-sm"
            disabled>

            Next

        </button>

    `;

    box.after(pagination);


    async function loadOrders() {

        if (loading) return;

        loading = true;

        $("#trackingRefresh").disabled = true;
        $("#trackingPrev").disabled = true;
        $("#trackingNext").disabled = true;

        try {

            const data = await Orders.all(
                PAGE_SIZE,
                offset
            );

            if (!Array.isArray(data.orders)) {

                throw new Error("Invalid orders response.");
            }

            orders = data.orders;

            total = data.total;

            render();

            $("#trackingUpdated").textContent =
                `Live tracking • Updated ${new Date().toLocaleTimeString("en-IN")}`;

            $("#trackingPageInfo").textContent =
                `Page ${Math.floor(offset / PAGE_SIZE) + 1} of ${Math.max(
                    1,
                    Math.ceil(total / PAGE_SIZE)
                )}`;

        } catch (error) {

            console.error(error);

            $("#trackingUpdated").textContent =
                "Unable to refresh. Displayed information may be outdated.";

        } finally {

            loading = false;

            $("#trackingRefresh").disabled = false;

            $("#trackingPrev").disabled = offset === 0;

            $("#trackingNext").disabled =
                offset + PAGE_SIZE >= total;
        }
    }


    function render() {

        const list = filter === "ALL"
            ? orders
            : orders.filter(order =>
                order.order_status === filter
            );

        $$(".fchip", chips).forEach(button => {

            button.classList.toggle(
                "active",
                button.dataset.s === filter
            );
        });

        if (!list.length) {

            box.innerHTML = Util.emptyState({

                icon: "fa-box-open",

                title: total
                    ? "No matching orders on this page"
                    : "No orders yet",

                text: total
                    ? "Choose another status or page."
                    : "Your orders will appear here after checkout.",

                action: `
                    <a href="/medicines-page" class="btn btn-primary">
                        Browse medicines
                    </a>
                `
            });

            return;
        }

        box.innerHTML = list.map(order => `

            <article
                class="order-card"
                data-id="${esc(order.order_id)}">

                <div class="order-top">

                    <div>

                        <strong>Order #${esc(order.order_id)}</strong>

                        <div class="text-muted text-sm">

                            ${esc(Util.date(order.created_at))}

                        </div>

                    </div>

                    ${Orders.badge(order.order_status)}

                </div>

                <p class="order-items">

                    ${esc(Orders.itemsText(order))}

                </p>

                <div class="tracking-status-message">

                    ${esc(order.status_message)}

                </div>

                <div class="tracking-payment-row">

                    <span>Payment:</span>

                    ${Orders.payBadge(order.payment_status)}

                </div>

                ${order.simulated_delivery ? `

                    <p class="text-xs text-muted">

                        <i class="fa-solid fa-flask"></i>

                        Simulated delivery

                    </p>

                ` : ""}

                ${order.refund ? `

                    <div class="tracking-refund-banner">

                        Refund: ${Util.money(order.refund.amount / 100)}

                        ${Orders.badge(order.refund.refund_status)}

                    </div>

                ` : ""}

                <div class="order-foot">

                    <span class="price">

                        ${Util.money(order.total_amount)}

                    </span>

                    <div class="flex wrap gap-1">

    <button
        type="button"
        class="btn btn-outline btn-sm"
        data-act="view">

        <i class="fa-solid fa-location-dot"></i>

        Track Order

    </button>

    ${order.invoice_available ? `

        <a
            href="/user/api/orders/${encodeURIComponent(order.order_id)}/invoice"
            class="btn btn-primary btn-sm"
            download>

            <i class="fa-solid fa-file-pdf"></i>

            Download Invoice

        </a>

    ` : ""}

</div>

                </div>

            </article>

        `).join("");
    }


    chips.addEventListener("click", event => {

        const button = event.target.closest("[data-s]");

        if (!button) return;

        filter = button.dataset.s;

        render();
    });


    box.addEventListener("click", event => {

        const button = event.target.closest("[data-act]");

        if (!button) return;

        const card = button.closest(".order-card");

        if (!card) return;

        if (button.dataset.act === "view") {

            Orders.openDetails(card.dataset.id);
        }
    });


    $("#trackingRefresh").addEventListener(
        "click",
        loadOrders
    );


    $("#trackingPrev").addEventListener("click", () => {

        if (loading) return;

        offset = Math.max(0, offset - PAGE_SIZE);

        loadOrders();
    });


    $("#trackingNext").addEventListener("click", () => {

        if (loading) return;

        if (offset + PAGE_SIZE < total) {

            offset += PAGE_SIZE;

            loadOrders();
        }
    });


    await loadOrders();


    // Automatically refresh order status every 10 seconds.

    const trackingTimer = setInterval(() => {

        if (!document.hidden) {

            loadOrders();
        }

    }, 10000);


    window.addEventListener("pagehide", () => {

        clearInterval(trackingTimer);

    }, { once: true });

});
