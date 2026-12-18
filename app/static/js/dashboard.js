/* =====================================================================
   dashboard.js — Backend-connected Customer Dashboard and Profile.

   Authentication: FastAPI session cookie
   Customer data: GET /auth/me
   Purchase history: GET /user/api/purchase-history
   Carts: GET /customers/{customer_id}/carts

   No LocalStorage authentication or demo database dependencies.
   ===================================================================== */


/* --------------------------- API helpers --------------------------- */

async function apiGet(url) {
    const response = await fetch(url, {
        method: "GET",
        credentials: "same-origin",
        headers: {
            "Accept": "application/json"
        }
    });

    if (response.status === 401) {
        location.replace("/user/login");
        throw new Error("Your session has expired.");
    }

    if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`);
    }

    return response.json();
}


function getArray(data) {
    if (Array.isArray(data)) return data;

    if (data && Array.isArray(data.items)) return data.items;
    if (data && Array.isArray(data.history)) return data.history;
    if (data && Array.isArray(data.carts)) return data.carts;

    return [];
}


function setText(selector, value) {
    const element = $(selector);

    if (element) {
        element.textContent = value;
    }
}


/* --------------------------- Dashboard page --------------------------- */

App.page("dashboard", async () => {

    const statGrid = $("#statGrid");
    const recentOrders = $("#recentOrders");
    const frequentBox = $("#frequent");

    if (!statGrid || !recentOrders || !frequentBox) {
        return;
    }

    statGrid.innerHTML = `
        <div class="stat">
            <strong>Loading...</strong>
            <span>Dashboard statistics</span>
        </div>
    `;

    recentOrders.innerHTML = `
        <p class="text-muted">Loading purchase history...</p>
    `;

    frequentBox.innerHTML = `
        <p class="text-muted">Loading frequently purchased medicines...</p>
    `;


    try {

        // Get authenticated customer.
        const user = Layout.currentUser || await apiGet("/auth/me");

        const customerId = user.customer_id;

        if (!customerId) {
            throw new Error("Customer ID not found.");
        }


        // Search form.
        const searchForm = $("#heroSearch");

        if (searchForm) {
            searchForm.addEventListener("submit", (event) => {
                event.preventDefault();

                const query = $("#heroQ").value.trim();

                if (!query) {
                    Toast.show("Enter a medicine name.", "warning");
                    return;
                }

                location.href =
                    "/medicines-page?q=" + encodeURIComponent(query);
            });
        }


        // Load customer purchase history.
        let history = [];

        try {
            const historyData = await apiGet("/user/api/purchase-history");

            history = getArray(historyData);

        } catch (error) {
            console.error("Purchase history error:", error);
        }


        // Load customer carts.
        let carts = [];

        try {
            const cartData = await apiGet(
                `/customers/${encodeURIComponent(customerId)}/carts`
            );

            carts = getArray(cartData);

        } catch (error) {
            console.error("Cart loading error:", error);
        }


        // Calculate cart item count from SQLite cart records.
        let cartCount = 0;

        for (const cart of carts) {

            if (cart.status !== "ACTIVE") continue;

            try {
                const cartId = cart.cart_id || cart.id;

                if (!cartId) continue;

                const cartData = await apiGet(
                    `/carts/${encodeURIComponent(cartId)}`
                );

                const items = getArray(cartData);

                if (items.length) {
                    cartCount += items.reduce(
                        (sum, item) =>
                            sum + Number(item.quantity || 0),
                        0
                    );
                } else {
                    cartCount += Number(cartData.item_count || 0);
                }

            } catch (error) {
                console.error("Cart detail error:", error);
            }
        }


        // Statistics.
        const stats = [
            {
                label: "Purchase records",
                value: history.length,
                icon: "fa-box",
                color: ""
            },
            {
                label: "Active carts",
                value: carts.filter(c => c.status === "ACTIVE").length,
                icon: "fa-cart-shopping",
                color: "teal"
            },
            {
                label: "Items in cart",
                value: cartCount,
                icon: "fa-basket-shopping",
                color: "red"
            }
        ];

        statGrid.innerHTML = stats.map(stat => `
            <div class="stat">
                <span class="ic ${stat.color}">
                    <i class="fa-solid ${stat.icon}"></i>
                </span>

                <div>
                    <strong>${esc(stat.value)}</strong>
                    <span>${esc(stat.label)}</span>
                </div>
            </div>
        `).join("");


        // Recent purchase history.
        const sortedHistory = [...history].sort((a, b) => {
            return new Date(
                b.purchase_date || b.purchasedate || 0
            ) - new Date(
                a.purchase_date || a.purchasedate || 0
            );
        });

        const recent = sortedHistory.slice(0, 4);

        if (recent.length) {

            recentOrders.innerHTML = recent.map(item => {

                const medicine =
                    item.product_name ||
                    item.productname ||
                    "Medicine";

                const quantity = item.quantity || 0;

                const date =
                    item.purchase_date ||
                    item.purchasedate;

                return `
                    <div class="row-item">

                        <div class="mini">
                            <i class="fa-solid fa-receipt"></i>
                        </div>

                        <div class="grow">
                            <strong>${esc(medicine)}</strong>

                            <small>
                                Quantity: ${esc(quantity)}
                                · ${Util.date(date)}
                            </small>
                        </div>

                    </div>
                `;

            }).join("");

        } else {

            recentOrders.innerHTML = Util.emptyState({
                icon: "fa-box-open",
                title: "No purchase history",
                text: "Verified purchases appear here after delivery."
            });

        }


        // Frequently purchased medicines.
        const frequency = {};

        history.forEach(item => {

            const name =
                item.product_name ||
                item.productname;

            if (!name) return;

            frequency[name] =
                (frequency[name] || 0) +
                Number(item.quantity || 0);

        });


        const frequent = Object.entries(frequency)
            .sort((a, b) => b[1] - a[1])
            .slice(0, 4);


        if (frequent.length) {

            frequentBox.innerHTML = frequent.map(
                ([name, quantity]) => `
                    <div class="row-item">

                        <div class="mini">
                            <i class="fa-solid fa-pills"></i>
                        </div>

                        <div class="grow">
                            <strong>${esc(name)}</strong>

                            <small>
                                Previously purchased: ${quantity}
                            </small>
                        </div>

                    </div>
                `
            ).join("");

        } else {

            frequentBox.innerHTML = Util.emptyState({
                icon: "fa-pills",
                title: "Nothing yet",
                text: "Frequently purchased medicines will appear here."
            });

        }


        // Prescription shortcut.
        const rxShortcut = $("#rxShortcut");

        if (rxShortcut) {
            rxShortcut.textContent =
                "Upload prescriptions and track verification.";
        }

    } catch (error) {

        console.error("Dashboard loading error:", error);

        Toast.show(
            "Unable to load dashboard information.",
            "error"
        );

        statGrid.innerHTML = Util.emptyState({
            icon: "fa-triangle-exclamation",
            title: "Unable to load statistics",
            text: "Please refresh the page."
        });

    }

});


/* ------------------------------ Profile page ------------------------------ */

App.page("profile", async () => {

    try {

        const user = Layout.currentUser || await apiGet("/auth/me");

        setText("#memberSince", "Account registered");

        const email = $("#p_email");
        const name = $("#p_name");
        const phone = $("#p_phone");

        if (email) email.value = user.email || "";
        if (name) name.value = user.full_name || "";
        if (phone) phone.value = user.phone || "";


        // Existing profile form is not connected to a backend update API.
        const form = $("#profileForm");

        if (form) {

            form.addEventListener("submit", event => {
                event.preventDefault();

                Toast.show(
                    "Profile update API has not been implemented yet.",
                    "warning"
                );
            });

        }


        // Password change is not connected to a backend endpoint yet.
        const passwordForm = $("#pwForm");

        if (passwordForm) {

            passwordForm.addEventListener("submit", event => {
                event.preventDefault();

                Toast.show(
                    "Password change functionality is not implemented yet.",
                    "warning"
                );
            });

        }


        Form.bindPasswordToggles();

    } catch (error) {

        console.error("Profile loading error:", error);

        Toast.show(
            "Unable to load customer profile.",
            "error"
        );

    }

});
