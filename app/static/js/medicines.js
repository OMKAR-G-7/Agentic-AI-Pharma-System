/* ==========================================================
   medicines.js
   Backend-connected medicine catalogue.
   Data source: FastAPI GET /medicines
   ========================================================== */

const Meds = {
    medicines: [],

    async load() {
        const response = await fetch("/medicines", {
            credentials: "same-origin",
            headers: {
                "Accept": "application/json"
            }
        });

        if (response.status === 401) {
            window.location.href = "/user/login";
            throw new Error("Please log in again.");
        }

        if (!response.ok) {
            throw new Error("Unable to fetch medicines.");
        }

        const medicines = await response.json();
        this.medicines = medicines.filter(medicine => medicine.is_active !== 0);

        return this.medicines;
    },

    all() {
        return this.medicines;
    },

    get(id) {
        return this.medicines.find(
            m => String(m.product_id) === String(id)
        );
    },

    money(price) {
        if (price === null || price === undefined) return "Price unavailable";
        return new Intl.NumberFormat("en-IN", {
            style: "currency",
            currency: "INR",
            maximumFractionDigits: 2
        }).format(price);
    },

    availability(medicine) {
        if (!Number.isInteger(medicine.stock_quantity)) return "unknown";
        return medicine.stock_quantity > 0 ? "in" : "out";
    },

    stockLabel(medicine) {
        const labels = {in: "In stock", out: "Out of stock", unknown: "Stock unverified"};
        const stock = labels[Meds.availability(medicine)];
        return medicine.is_simulated_stock ? `${stock} (simulated)` : stock;
    },

    prescriptionLabel(medicine) {
        const labels = {TRUE: "Prescription required", FALSE: "Prescription not required"};
        return labels[medicine.prescription_status] || "Prescription policy unverified";
    },

    cardHTML(m) {

        const price = m.price_inr;

        const isDemo = /^demo\s/i.test(
            m.product_name || ""
        );

        return `
            <article class="med-card premium-med-card"
                     data-id="${esc(m.product_id)}">

                <div class="med-visual cat-well">

                    <span class="tag badge badge-muted">
                        ${isDemo ? "DEMO Product" : "Medicine"}
                    </span>

                    <i class="fa-solid fa-pills"
                       aria-hidden="true"></i>

                </div>

                <div class="med-body">

                    <h3>${esc(m.product_name)}</h3>

                    ${m.generic_name ? `
                        <span class="generic">
                            ${esc(m.generic_name)}
                        </span>
                    ` : ""}

                    <div class="premium-med-tags">

                        ${m.strength ? `
                            <span>${esc(m.strength)}</span>
                        ` : ""}

                        ${m.dosage_form ? `
                            <span>${esc(m.dosage_form)}</span>
                        ` : ""}

                    </div>

                    <div class="premium-med-information">

                        <span>
                            <i class="fa-solid fa-box"></i>
                            ${esc(m.package_size || "Pack size unavailable")}
                        </span>

                        <span>
                            PZN: ${esc(m.pzn || "Unavailable")}
                        </span>

                    </div>

                    <div class="premium-med-price">

                        <strong>${Meds.money(price)}</strong>

                        <span>Per catalogue unit</span>

                    </div>

                    <div class="premium-med-verification">

                        <i class="fa-solid fa-shield-halved"></i>

                        <span>
                            ${Meds.stockLabel(m)} · ${Meds.prescriptionLabel(m)}
                        </span>

                    </div>

                </div>

                <div class="premium-med-purchase">

                    <div class="premium-quantity-row">

                        <label for="qty-${esc(m.product_id)}">
                            Quantity
                        </label>

                        <div class="premium-quantity-control">

                            <button type="button"
                                    data-action="decrease"
                                    aria-label="Decrease quantity">
                                −
                            </button>

                            <input type="number"
                                   id="qty-${esc(m.product_id)}"
                                   class="med-quantity"
                                   value="1"
                                   min="1"
                                   max="999999"
                                   step="1"
                                   aria-label="Quantity">

                            <button type="button"
                                    data-action="increase"
                                    aria-label="Increase quantity">
                                +
                            </button>

                        </div>

                    </div>

                    <div class="premium-med-subtotal">

                        <span>Subtotal</span>

                        <strong class="med-subtotal">
                            ${Meds.money(price)}
                        </strong>

                    </div>

                    <button type="button"
                            class="btn btn-primary"
                            data-action="add"
                            data-id="${esc(m.product_id)}">

                        <i class="fa-solid fa-cart-plus"></i>
                        Add to cart

                    </button>

                    <button type="button"
                            class="btn btn-outline btn-sm"
                            data-action="details"
                            data-id="${esc(m.product_id)}">

                        <i class="fa-solid fa-circle-info"></i>
                        View details

                    </button>

                </div>

            </article>
        `;
    },
    openDetails(id) {
        const m = Meds.get(id);

        if (!m) return;

        const body = document.createElement("div");

        body.innerHTML = `
            <div class="flex gap-2 wrap"
                 style="align-items:center">

                <div class="med-visual cat-well"
                     style="width:100px;height:100px;
                            border-radius:20px;font-size:2.5rem">

                    <i class="fa-solid fa-pills"></i>

                </div>

                <div class="grow">

                    <h3>${esc(m.product_name)}</h3>

                    <div class="text-muted">
                        Product ID: ${esc(m.product_id)}
                    </div>

                </div>

            </div>

            <dl class="kv mt-2">

                <dt>Product ID</dt>
                <dd>${esc(m.product_id)}</dd>

                <dt>PZN</dt>
                <dd>${esc(m.pzn || "Not available")}</dd>

                <dt>Pack size</dt>
                <dd>${esc(m.package_size || "Not available")}</dd>

                <dt>Price in INR</dt>
                <dd>${Meds.money(m.price_inr)}</dd>

                <dt>Stock</dt>
                <dd>${Meds.stockLabel(m)}</dd>

                <dt>Prescription status</dt>
                <dd>${Meds.prescriptionLabel(m)}</dd>

            </dl>

            <div class="divider"></div>

            <p class="text-sm">
                ${esc(m.description || "No description available.")}
            </p>

            <p class="text-xs text-muted mt-2">
                Checkout rechecks stock and prescription eligibility.
            </p>
        `;

        Modal.open({
            title: "Medicine details",
            body,
            size: "md",
            buttons: [
                {
                    text: "Close",
                    cls: "btn-outline"
                }
            ]
        });
    },

        bindCardActions(container) {

        let adding = false;

        function validQuantity(value) {

            const quantity = Number(value);

            return Number.isSafeInteger(quantity)
                && quantity >= 1
                && quantity <= 999999;
        }

        function updateSubtotal(card) {

            const medicine = Meds.get(card.dataset.id);

            const input = card.querySelector(".med-quantity");

            const subtotal = card.querySelector(".med-subtotal");

            if (!medicine || !input || !subtotal) return;

            if (!validQuantity(input.value)) {

                subtotal.textContent = "—";
                return;
            }

            const price = medicine.price_inr;
            subtotal.textContent = Meds.money(price == null ? null : price * Number(input.value));
        }

        container.addEventListener("input", event => {

            if (!event.target.matches(".med-quantity")) {
                return;
            }

            const card = event.target.closest(".med-card");

            if (card) updateSubtotal(card);
        });

        container.addEventListener("click", async event => {

            const button = event.target.closest("[data-action]");

            if (!button) return;

            const card = button.closest(".med-card");

            if (!card) return;

            const action = button.dataset.action;

            const productId = card.dataset.id;

            const input = card.querySelector(".med-quantity");

            if (action === "details") {

                Meds.openDetails(productId);
                return;
            }

            if (
                action === "increase" ||
                action === "decrease"
            ) {

                if (adding) return;

                let quantity = validQuantity(input.value)
                    ? Number(input.value)
                    : 1;

                quantity += action === "increase" ? 1 : -1;

                input.value = Math.min(
                    999999,
                    Math.max(1, quantity)
                );

                updateSubtotal(card);

                return;
            }

            if (action !== "add" || adding) return;

            if (!validQuantity(input.value)) {

                Toast.show(
                    "Please enter a valid positive whole quantity.",
                    "warning"
                );

                input.focus();
                return;
            }

            const quantity = Number(input.value);

            const controls = card.querySelectorAll(
                "button, input"
            );

            try {

                adding = true;

                controls.forEach(
                    element => element.disabled = true
                );

                button.innerHTML = `
                    <i class="fa-solid fa-spinner fa-spin"></i>
                    Adding...
                `;

                await MedicineCart.add(
                    productId,
                    quantity
                );

                Toast.show(
                    `${quantity} unit(s) added to your cart.`,
                    "success"
                );

                input.value = 1;

                updateSubtotal(card);

                window.dispatchEvent(
                    new Event("pharmagent:cart-updated")
                );

                try {

                    await Layout.refreshBadges();

                } catch (badgeError) {

                    console.warn(
                        "Cart badge refresh failed:",
                        badgeError
                    );
                }

            } catch (error) {

                console.error("Cart error:", error);

                Toast.show(
                    error.message || "Unable to add medicine.",
                    "error"
                );

            } finally {

                adding = false;

                controls.forEach(
                    element => element.disabled = false
                );

                button.innerHTML = `
                    <i class="fa-solid fa-cart-plus"></i>
                    Add to cart
                `;
            }
        });
    }
};


/* ==========================================================
   FIND MEDICINES PAGE
   ========================================================== */

App.page("medicine-search", async () => {

    const grid = $("#medGrid");

    const qEl = $("#q");
    const categoryEl = $("#cat");
    const priceEl = $("#price");
    const availabilityEl = $("#avail");
    const prescriptionEl = $("#rxf");
    const sortEl = $("#sort");

    const resultCount = $("#resultCount");

    grid.innerHTML = `
        <div class="text-muted">
            Loading medicines...
        </div>
    `;

    try {

        await Meds.load();
        await MedicineCart.initialize();

        const categories = [...new Set(Meds.all().map(medicine => medicine.category).filter(Boolean))];
        categories.sort((a, b) => a.localeCompare(b));
        for (const category of categories) {
            categoryEl.add(new Option(category, category));
        }

        const params = new URLSearchParams(location.search);

        if (params.get("q")) {
            qEl.value = params.get("q");
        }

        const ranges = {
            low: [0, 500],
            mid: [500, 1000],
            high: [1000, 2000],
            top: [2000, Infinity]
        };

        const normalize = value => value.toLowerCase()
            .replace(/(\d)\s+(mg|mcg|ml|g)\b/g, "$1$2")
            .replace(/\s+/g, " ")
            .trim();

        function render() {
            const searchTerms = normalize(qEl.value).split(" ").filter(Boolean);
            const medicines = Meds.all().filter(m => {
                const searchable = normalize([
                    m.product_name, m.pzn, m.description, m.package_size,
                    m.generic_name, m.brand_name, m.active_ingredient, m.strength,
                    m.dosage_form, m.category, m.manufacturer
                ].filter(Boolean).join(" "));

                if (!searchTerms.every(term => searchable.includes(term))) return false;
                if (categoryEl.value && m.category !== categoryEl.value) return false;
                if (availabilityEl.value && Meds.availability(m) !== availabilityEl.value) return false;
                if (prescriptionEl.value && (m.prescription_status || "UNKNOWN") !== prescriptionEl.value) {
                    return false;
                }

                if (priceEl.value) {
                    const [min, max] = ranges[priceEl.value];
                    return m.price_inr != null && m.price_inr >= min && m.price_inr < max;
                }
                return true;
            });

            const [key, direction] = sortEl.value.split("-");

            medicines.sort((a, b) => {

                let comparison;

                if (key === "price") {
                    if (a.price_inr == null) return b.price_inr == null ? 0 : 1;
                    if (b.price_inr == null) return -1;
                    comparison = a.price_inr - b.price_inr;

                } else {

                    comparison = String(a.product_name)
                        .localeCompare(String(b.product_name));
                }

                return direction === "desc"
                    ? -comparison
                    : comparison;
            });

            resultCount.textContent =
                `${medicines.length} medicines found`;

            grid.innerHTML = medicines.length
                ? medicines.map(Meds.cardHTML).join("")
                : `
                    <div class="empty-state">
                        <h3>No medicines found</h3>
                        <p>Try another search or change your filters.</p>
                    </div>
                `;
        }

        qEl.addEventListener(
            "input",
            Util.debounce(render, 200)
        );

        for (const filter of [categoryEl, priceEl, availabilityEl, prescriptionEl, sortEl]) {
            filter.addEventListener("change", render);
        }

        Meds.bindCardActions(grid);

        render();

        if (params.get("id")) {
            Meds.openDetails(params.get("id"));
        }

    } catch (error) {

        console.error("Medicine catalogue error:", error);

        grid.innerHTML = `
            <div class="alert alert-error">
                <strong>Unable to load medicines.</strong>
                <p>${esc(error.message)}</p>
                <button class="btn btn-primary"
                        onclick="location.reload()">
                    Retry
                </button>
            </div>
        `;
    }

});


/* ==========================================================
   BACKEND CART INTEGRATION
   ========================================================== */

const MedicineCart = {

    customerId: null,
    cartId: null,

    async request(url, method = "GET", body = null) {

        const options = {
            method,
            credentials: "same-origin",
            headers: {
                "Accept": "application/json"
            }
        };

        if (body) {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body);
        }

        const response = await fetch(url, options);

        if (response.status === 401) {
            window.location.href = "/user/login";
            throw new Error("Please log in again.");
        }

        if (!response.ok) {
            const error = await response.text();
            throw new Error(error);
        }

        return response.json();
    },

    async initialize() {

        const customer = await this.request("/auth/me");

        this.customerId = customer.customer_id;

        const result = await this.request(
            `/customers/${encodeURIComponent(this.customerId)}/carts`
        );

        // Support either a direct array or a wrapped response.
        const carts = Array.isArray(result)
            ? result
            : (result.carts || result.data || []);

        const activeCart = carts.find(
            cart => String(cart.status).toUpperCase() === "ACTIVE"
        );

        if (activeCart) {

            this.cartId = activeCart.cart_id;

        } else {

            const created = await this.request(
                `/customers/${encodeURIComponent(this.customerId)}/carts`,
                "POST",
                {
                    cart_name: "My Shopping Cart"
                }
            );

            this.cartId = created.cart_id;
        }

        if (!this.cartId) {
            throw new Error("Unable to initialize your shopping cart.");
        }

        console.log("Active cart initialized:", this.cartId);
    },

        async add(productId, quantity = 1) {

        productId = Number(productId);
        quantity = Number(quantity);

        if (
            !Number.isSafeInteger(productId) ||
            productId <= 0
        ) {
            throw new Error("Invalid medicine.");
        }

        if (
            !Number.isSafeInteger(quantity) ||
            quantity < 1 ||
            quantity > 999999
        ) {
            throw new Error("Invalid quantity.");
        }

        // Resolve the current active cart before adding.
        await this.initialize();

        return this.request(
            `/carts/${this.cartId}/items`,
            "POST",
            {
                product_id: productId,
                quantity: quantity
            }
        );
    }
};
