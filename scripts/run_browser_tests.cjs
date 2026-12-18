#!/usr/bin/env node
/* Test the existing pages against an empty, local FastAPI and SQLite instance. */
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { randomBytes } = require("node:crypto");
const { once } = require("node:events");
const fs = require("node:fs/promises");
const path = require("node:path");
const { chromium } = require("playwright");

const root = path.resolve(__dirname, "..");
const password = "Browser-fixture!1234";
const customerEmail = "browser-customer@example.org";
const pharmacistEmail = "browser-pharmacist@example.org";
const gatewaySecret = "browser-fixture-payment-secret";
const deliveryAddress = "Synthetic Customer, 9999999999, 1 Demo Street, Pune, Maharashtra 411001";
const pause = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

const gatewayScript = `window.Razorpay = class {
    constructor(options) { this.options = options; }
    on() {}
    async open() {
        const encoder = new TextEncoder();
        const order = this.options.order_id;
        const payment = order.replace("order_", "pay_");
        const key = await crypto.subtle.importKey("raw", encoder.encode(${JSON.stringify(gatewaySecret)}),
            {name: "HMAC", hash: "SHA-256"}, false, ["sign"]);
        const digest = await crypto.subtle.sign("HMAC", key, encoder.encode(order + "|" + payment));
        this.options.handler({
            razorpay_order_id: order,
            razorpay_payment_id: payment,
            razorpay_signature: Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("")
        });
    }
};`;

function responseFor(page, url, method) {
    return page.waitForResponse(response => (
        new URL(response.url()).pathname === url && response.request().method() === method
    ));
}

async function successful(response) {
    if (!response.ok()) {
        assert.fail(`${response.status()} ${response.url()} ${(await response.text()).slice(0, 1000)}`);
    }
    return response;
}

async function go(page, baseUrl, route) {
    const response = await page.goto(baseUrl + route);
    await successful(response);
    assert.equal(new URL(page.url()).pathname, route, `Redirect from ${route}`);
}

async function fill(page, fields) {
    for (const [id, value] of Object.entries(fields)) {
        await page.locator(`#${id}`).fill(value);
    }
}

async function loginStaff(page, baseUrl, role, email) {
    await go(page, baseUrl, `/${role}/login`);
    await fill(page, { identifier: email, password });
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL(`**/${role}/dashboard`);
}

async function createPage(browser, baseUrl, errors, viewport = { width: 1440, height: 960 }) {
    const context = await browser.newContext({ viewport, serviceWorkers: "block" });
    await context.route("**/*", async route => {
        const url = new URL(route.request().url());
        if (url.origin === baseUrl || ["data:", "blob:"].includes(url.protocol)) {
            return route.continue();
        }
        if (url.href === "https://checkout.razorpay.com/v1/checkout.js") {
            return route.fulfill({ contentType: "application/javascript", body: gatewayScript });
        }
        if (["fonts.googleapis.com", "fonts.gstatic.com", "cdnjs.cloudflare.com"].includes(url.hostname)) {
            return route.fulfill({ contentType: "text/css", body: "" });
        }
        errors.push(`Unexpected outbound browser request to ${url.origin}${url.pathname}`);
        return route.abort();
    });

    const page = await context.newPage();
    page.on("pageerror", error => errors.push(`${new URL(page.url()).pathname} ${error.message}`));
    page.on("console", message => {
        if (message.type() === "error") {
            errors.push(`${message.location().url || page.url()} ${message.text()}`);
        }
    });
    page.setDefaultTimeout(20_000);
    return page;
}

async function registerCustomer(page, baseUrl) {
    const privateHistory = await page.request.get(baseUrl + "/user/api/purchase-history");
    assert.equal(privateHistory.status(), 401);
    await go(page, baseUrl, "/");
    await page.getByRole("link", { name: /create account|get started/i }).first().click();
    await page.waitForURL("**/register");
    await fill(page, {
        full_name: "Browser Fixture Customer", email: customerEmail, phone: "9999999999", password,
    });
    const registration = responseFor(page, "/customers/register", "POST");
    await page.getByRole("button", { name: "Create Account" }).click();
    await successful(await registration);
    await page.waitForURL("**/user/login");
    await fill(page, { email: customerEmail, password });
    await page.getByRole("button", { name: "Log in" }).click();
    await page.waitForURL("**/user/dashboard");
    await page.getByText("No purchase history", { exact: true }).waitFor();
    const hero = page.getByRole("search");
    await hero.getByRole("searchbox", { name: "Search medicines" }).fill("Testamine");
    await hero.getByRole("button", { name: "Search", exact: true }).click();
    await page.waitForURL("**/medicines-page?q=Testamine");
    await page.getByRole("heading", { name: "DEMO Testamine 100 mg Tablet" }).waitFor();
}

async function catalogueAndPrescription(page, baseUrl, fixture) {
    await go(page, baseUrl, "/user/orders");
    await page.getByRole("link", { name: "New order" }).click();
    await page.waitForURL("**/medicines-page");
    await page.getByRole("heading", { name: "DEMO Testamine 100 mg Tablet" }).waitFor();
    await page.getByRole("combobox", { name: "Category" }).selectOption("Browser fixture");
    await page.getByRole("combobox", { name: "Availability" }).selectOption("out");
    assert.equal(await page.locator(".med-card").count(), 1);
    assert.match(await page.locator(".med-card").innerText(), /Soldoutamine/);
    await page.getByRole("combobox", { name: "Availability" }).selectOption("in");
    await page.getByRole("combobox", { name: "Prescription status" }).selectOption("TRUE");
    assert.equal(await page.locator(".med-card").count(), 1);
    const prescription = page.locator(".med-card").filter({ hasText: "Fixturex" });
    await prescription.getByRole("button", { name: "View details" }).click();
    const modal = page.getByRole("dialog", { name: "Medicine details" });
    await modal.waitFor();
    assert.match(await modal.innerText(), /In stock \(simulated\)/);
    await modal.getByRole("button", { name: "Close", exact: true }).last().click();
    await addCatalogueItem(page, prescription, 9900002);
    await page.getByRole("combobox", { name: "Prescription status" }).selectOption("FALSE");
    await page.getByRole("searchbox", { name: "Search by medicine name" }).fill("Testamine 100mg");
    await addCatalogueItem(page, page.locator(".med-card").filter({ hasText: "Testamine" }), 9900001);

    await selectDelivery(page, baseUrl);
    assert(await page.locator("#pay-button").isDisabled(), "Missing prescription must block payment");

    await go(page, baseUrl, "/user/upload-prescription");
    await page.locator("#rxProduct").selectOption("9900002");
    await page.locator("#fileInput").setInputFiles(path.join(fixture, "data/browser-prescription.png"));
    const upload = responseFor(page, "/prescriptions/upload", "POST");
    await page.getByRole("button", { name: "Upload prescription", exact: true }).click();
    await successful(await upload);
    await page.locator("#rxList").getByText(/Fixturex/).waitFor();
}

async function addCatalogueItem(page, card, productId) {
    const added = page.waitForResponse(response => (
        /^\/carts\/\d+\/items$/.test(new URL(response.url()).pathname)
        && response.request().method() === "POST"
    ));
    await card.getByRole("button", { name: "Add to cart" }).click();
    const response = await successful(await added);
    assert.equal(response.request().postDataJSON().product_id, productId);
}

async function pharmacistWorkflow(staff, admin, baseUrl) {
    await go(staff, baseUrl, "/pharmacist/register");
    await fill(staff, {
        name: "Browser Fixture Pharmacist", email: pharmacistEmail, phone: "9999999998",
        licence: "TEST-LICENCE-123", qualification: "Synthetic QA fixture", password, confirmation: password,
    });
    const registration = responseFor(staff, "/pharmacist/auth/register", "POST");
    await staff.getByRole("button", { name: "Register", exact: true }).click();
    await successful(await registration);
    await loginStaff(admin, baseUrl, "admin", "browser-admin@example.org");
    await admin.getByRole("button", { name: "Staff registration" }).click();
    await admin.getByRole("button", { name: "Load registrations" }).click();
    const row = admin.locator("#pharmacist-registrations li").filter({ hasText: pharmacistEmail });
    await row.getByRole("button", { name: "Approve" }).click();
    await row.getByRole("button", { name: "Deactivate" }).waitFor();

    await loginStaff(staff, baseUrl, "pharmacist", pharmacistEmail);
    await staff.getByRole("row").filter({ hasText: "Fixturex" }).getByRole("button", { name: "Review" }).click();
    const review = staff.getByRole("dialog");
    const documentPath = await review.getByRole("link", { name: "View Prescription Document" }).getAttribute("href");
    const document = await successful(await staff.request.get(baseUrl + documentPath));
    assert.match(document.headers()["content-type"], /^image\/png/);
    if (process.env.PHARM_BROWSER_OCR) {
        const ocr = staff.waitForResponse(response => new URL(response.url()).pathname.endsWith("/ocr"));
        await review.getByRole("button", { name: "Read image with local OCR" }).click();
        const data = await (await successful(await ocr)).json();
        assert.match(data.lines.map(line => line.text).join(" "), /Fixturex/i);
        await review.locator("#prescription-ocr-text").waitFor();
    }
    await review.getByLabel("Review Decision").selectOption("APPROVED");
    const validUntil = new Date(Date.now() + 7 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
    await fill(staff, { "valid-until": validUntil, "authorized-quantity": "1", "review-notes": "Verified synthetic browser fixture." });
    const reviewSaved = responseFor(staff, documentPath.replace(/\/document$/, "/review"), "POST");
    const confirmation = staff.waitForEvent("dialog").then(async prompt => {
        assert.equal(prompt.type(), "confirm");
        assert.match(prompt.message(), /Approve this prescription/);
        await prompt.accept();
    });
    await review.getByRole("button", { name: "Submit Review" }).click();
    await confirmation;
    await successful(await reviewSaved);
    await review.waitFor({ state: "hidden" });
    await staff.getByRole("button", { name: "Approved", exact: true }).click();
    await staff.getByRole("row").filter({ hasText: "Fixturex" }).getByRole("button", { name: "View Details" }).waitFor();
}

async function checkoutAndInvoice(page, baseUrl) {
    await selectDelivery(page, baseUrl, true);
    const paymentResponse = responseFor(page, "/payments/verify", "POST");
    await page.locator("#pay-button").click();
    const verification = await successful(await paymentResponse);
    const payment = await verification.json();
    assert.equal(payment.decision, "SUCCESS");
    const callback = verification.request().postDataJSON();
    const retry = await successful(await page.request.post(baseUrl + "/payments/verify", { data: callback }));
    assert.equal((await retry.json()).decision, "ALREADY_VERIFIED");
    const invalid = await page.request.post(baseUrl + "/payments/verify", {
        data: { ...callback, razorpay_signature: "0".repeat(64) },
    });
    assert.equal(invalid.status(), 400);

    await page.waitForURL("**/user/orders");
    await page.locator("#orderList").getByText(`Order #${payment.order_id}`, { exact: false }).first().waitFor();
    await page.getByRole("button", { name: /track order/i }).first().click();
    await page.getByRole("dialog").waitFor();
    const invoiceUrl = `${baseUrl}/user/api/orders/${payment.order_id}/invoice`;
    for (let attempt = 0; attempt < 30; attempt++) {
        const invoice = await page.request.get(invoiceUrl);
        if (invoice.ok()) {
            assert.match(invoice.headers()["content-type"], /^application\/pdf/);
            assert((await invoice.body()).subarray(0, 4).equals(Buffer.from("%PDF")));
            return payment.order_id;
        }
        await pause(1000);
    }
    throw new Error(`Invoice not generated for order ${payment.order_id}`);
}

async function selectDelivery(page, baseUrl, useSaved = false) {
    await go(page, baseUrl, "/user/cart");
    await page.locator("[data-action=checkout]").click();
    await page.waitForURL("**/checkout?*");
    if (useSaved) {
        await page.getByRole("radio", { name: new RegExp(deliveryAddress) }).check();
    } else {
        await page.getByLabel("Complete delivery address").fill(deliveryAddress);
        await page.getByLabel("Save for future orders").check();
    }
    await page.getByRole("button", { name: /Continue to payment/ }).click();
    await page.waitForURL("**/checkout/payment?*");
}

async function adminOperations(page) {
    for (const [label, section] of [
        ["Inventory", "inventory"], ["Inventory Intelligence", "inventory-intelligence"],
        ["Agent Activity", "agent-activity"], ["Orders", "orders"],
        ["Financial Analytics", "finance"], ["Prescriptions", "prescriptions"],
    ]) {
        await page.getByRole("button", { name: label, exact: true }).click();
        await page.locator(`#${section}`).waitFor();
    }
    await page.getByRole("button", { name: "Recovery and restocking", exact: true }).click();
    for (const [label, endpoint, method] of [
        ["Load analytics", "/admin/api/operations-analytics", "GET"],
        ["Refresh recovery jobs", "/admin/api/recovery", "GET"],
        ["Load restocking diagnostics", "/admin/api/restocking-diagnostics", "GET"],
        ["Refresh workers", "/admin/api/worker-health", "GET"],
        ["Create verified backup", "/admin/api/backups", "POST"],
        ["Show recent traces", "/admin/api/agent-traces", "GET"],
    ]) {
        const response = responseFor(page, endpoint, method);
        await page.getByRole("button", { name: label, exact: true }).click();
        await successful(await response);
    }
    await page.locator("#backup-history li").first().waitFor();
    assert.match(await page.locator("#worker-health").innerText(), /pharmagent-invoice-worker.*Running/);
}

async function assistants(page, baseUrl) {
    await go(page, baseUrl, "/user/chat");
    async function sendChat(message) {
        await fill(page, { chatInput: message });
        const response = responseFor(page, "/api/chat", "POST");
        await page.locator("#sendBtn").click();
        return (await successful(await response)).json();
    }
    for (const message of ["I need 2 Testamine 100 mg tablets", "yes", "Show my cart"]) {
        await sendChat(message);
    }
    const summary = await (await successful(await page.request.get(baseUrl + "/user/api/cart/summary"))).json();
    assert(Number.isInteger(summary.cart_id), "Chat did not create a customer cart");
    const cart = await (await successful(await page.request.get(baseUrl + `/carts/${summary.cart_id}`))).json();
    assert(cart.items.some(item => item.product_id === 9900001 && item.quantity === 2));

    await go(page, baseUrl, "/user/voice");
    await fill(page, { textCmd: "Show my cart" });
    const voice = responseFor(page, "/api/chat", "POST");
    await page.locator("#textForm button").click();
    const response = await successful(await voice);
    assert.equal(new URL(response.url()).searchParams.get("channel"), "voice");
    await page.locator("#voiceLog").getByText(/Testamine/).first().waitFor();

    await go(page, baseUrl, "/user/chat");
    assert.equal((await sendChat("Proceed to payment")).stage, "CHECKOUT_VALIDATED");
    assert.equal((await sendChat("Proceed to payment")).stage, "DELIVERY_SELECT");
    const delivery = await sendChat("Use my saved address");
    assert.equal(delivery.stage, "DELIVERY_CONFIRM");
    assert(delivery.response.includes(deliveryAddress));
    const confirmation = await sendChat("yes");
    assert.equal(confirmation.action.type, "INITIATE_PAYMENT");
    assert.equal(confirmation.action.delivery_confirmed, true);
    await page.getByRole("link", { name: "Continue to Secure Checkout" }).click();
    await page.waitForURL("**/checkout/payment?*source=chat");
    const chatPayment = responseFor(page, "/payments/verify", "POST");
    const resumption = responseFor(page, "/api/chat/payment/resume", "POST");
    await page.locator("#pay-button").click();
    assert.equal((await (await successful(await chatPayment)).json()).decision, "SUCCESS");
    await successful(await resumption);
}

async function mobilePages(customer, staff, admin, baseUrl) {
    for (const page of [customer, staff, admin]) {
        await page.setViewportSize({ width: 390, height: 844 });
    }
    const routes = [
        [customer, ["/user/dashboard", "/medicines-page", "/user/cart", "/user/profile", "/user/orders", "/user/upload-prescription", "/user/chat", "/user/voice"]],
        [staff, ["/pharmacist/dashboard"]],
        [admin, ["/admin/dashboard"]],
    ];
    for (const [page, pages] of routes) {
        for (const route of pages) {
            await go(page, baseUrl, route);
            await page.waitForLoadState("networkidle");
            const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
            assert(overflow <= 1, `${route} has ${overflow}px of horizontal overflow at 390px`);
        }
    }
    for (const [role, section] of [["admin", "Recovery and restocking"], ["pharmacist", "Review History"]]) {
        const page = role === "admin" ? admin : staff;
        const menu = page.getByRole("button", { name: "Menu", exact: true });
        await menu.click();
        assert.equal(await menu.getAttribute("aria-expanded"), "true");
        await page.getByRole("button", { name: section, exact: true }).click();
        assert.equal(await menu.getAttribute("aria-expanded"), "false");
    }
}

async function run() {
    const fixture = await fs.mkdtemp(path.join(path.dirname(root), ".pharmagent-browser-"));
    const report = { passed: [], failed: [], browserErrors: [] };
    let child;
    let browser;
    let serverOutput = "";
    const runStep = async (name, operation) => {
        console.log(`RUN ${name}`);
        await operation();
        report.passed.push(name);
        console.log(`PASS ${name}`);
    };

    try {
        for (const name of ["app", "scripts"]) {
            await fs.cp(path.join(root, name), path.join(fixture, name), { recursive: true });
        }
        await fs.mkdir(path.join(fixture, "data"));
        const python = process.env.PHARM_BROWSER_PYTHON || "python";
        child = spawn(python, ["-m", "scripts.browser_test_server"], {
            cwd: fixture,
            env: {
                PATH: process.env.PATH, PYTHONUTF8: "1", INVENTORY_MODE: "DEMO", SMTP_ENABLED: "false",
                SESSION_SECRET: randomBytes(32).toString("hex"),
                RAZORPAY_KEY_ID: "rzp_test_browser_fixture", RAZORPAY_KEY_SECRET: gatewaySecret,
                PHARMAGENT_ISOLATED_TEST: "1", HF_HUB_OFFLINE: "1", TRANSFORMERS_OFFLINE: "1",
                OLLAMA_TIMEOUT: "2", PRESCRIPTION_OCR_BINARY: process.env.PHARM_BROWSER_OCR || "",
            },
            stdio: ["ignore", "pipe", "pipe"],
        });
        child.stdout.on("data", chunk => { serverOutput += chunk; });
        child.stderr.on("data", chunk => { serverOutput += chunk; });
        child.on("error", error => { serverOutput += error.message; });

        let baseUrl;
        const startupDeadline = Date.now() + 60_000;
        while (Date.now() < startupDeadline && child.exitCode === null) {
            const port = serverOutput.match(/BROWSER_TEST_PORT=(\d+)/)?.[1];
            if (port) {
                baseUrl = `http://127.0.0.1:${port}`;
                try {
                    if ((await fetch(`${baseUrl}/`, { signal: AbortSignal.timeout(1500) })).ok) break;
                } catch {
                    // Wait until ASGI startup has completed.
                }
            }
            baseUrl = undefined;
            await pause(200);
        }
        assert(baseUrl, "Disposable server did not start");
        const browserCache = path.join(fixture, "browser-cache");
        const browserConfig = path.join(fixture, "browser-config");
        await fs.mkdir(browserCache);
        await fs.mkdir(browserConfig);
        browser = await chromium.launch({
            executablePath: process.env.PHARM_BROWSER_CHROMIUM, timeout: 60_000,
            env: { PATH: process.env.PATH, XDG_CACHE_HOME: browserCache, XDG_CONFIG_HOME: browserConfig },
        });
        const customer = await createPage(browser, baseUrl, report.browserErrors);
        const staff = await createPage(browser, baseUrl, report.browserErrors);
        const admin = await createPage(browser, baseUrl, report.browserErrors);
        await runStep("Customer registration, login, purchase history and dashboard search", () => registerCustomer(customer, baseUrl));
        await runStep("Catalogue filters, cart and prescription upload", () => catalogueAndPrescription(customer, baseUrl, fixture));
        await runStep("Staff registration, approval, and prescription review", () => pharmacistWorkflow(staff, admin, baseUrl));
        await runStep("Checkout, offline gateway, duplicate callback, tracking and invoice", () => checkoutAndInvoice(customer, baseUrl));
        await runStep("Chat cart, saved address, signed checkout and voice text fallback", () => assistants(customer, baseUrl));
        await runStep("Admin analytics, recovery, worker health and backup", () => adminOperations(admin));
        await runStep("Mobile customer and staff navigation", () => mobilePages(customer, staff, admin, baseUrl));
        assert.deepEqual(report.browserErrors, [], "Browser reported application errors");
        console.log(`PASS Browser console (${report.browserErrors.length} errors)`);
    } catch (error) {
        report.failed.push(error.message);
        console.error(serverOutput.slice(-6000));
        throw error;
    } finally {
        if (browser) await browser.close();
        if (child?.pid && child.exitCode === null && child.signalCode === null) {
            const stopped = once(child, "exit");
            child.kill("SIGTERM");
            const timer = setTimeout(() => child.kill("SIGKILL"), 5000);
            await stopped;
            clearTimeout(timer);
        }
        await fs.rm(fixture, { recursive: true, force: true });
        if (process.env.PHARM_BROWSER_REPORT) {
            await fs.writeFile(process.env.PHARM_BROWSER_REPORT, JSON.stringify(report, null, 2) + "\n");
        }
    }
}

run().catch(error => {
    console.error(error);
    process.exitCode = 1;
});
