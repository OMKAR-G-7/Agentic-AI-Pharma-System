App.page("upload-prescription", () => {

    const productSelect = $("#rxProduct");
    const requirement = $("#rxRequirement");

    const dropzone = $("#dropzone");
    const fileInput = $("#fileInput");
    const selected = $("#selected");

    const fileName = $("#fileName");
    const fileMeta = $("#fileMeta");
    const fileThumb = $("#fileThumb");

    const uploadBtn = $("#uploadBtn");
    const rxList = $("#rxList");

    const params = new URLSearchParams(
        window.location.search
    );

    let activeCartId = null;
    let selectedFile = null;
    let uploading = false;

    const allowedTypes = [
        "application/pdf",
        "image/jpeg",
        "image/png"
    ];

    const maxSize = 5 * 1024 * 1024;

    function updateUploadButton() {

        uploadBtn.disabled = (
            uploading ||
            !selectedFile ||
            !productSelect.value ||
            !activeCartId
        );

    }

    async function api(url, options = {}) {

        const response = await fetch(url, {
            credentials: "same-origin",
            cache: "no-store",
            ...options
        });

        if (response.status === 401) {

            window.location.href = "/user/login";

            throw new Error("Please log in again.");
        }

        const data = await response.json();

        if (!response.ok) {

            throw new Error(
                typeof data.detail === "string"
                    ? data.detail
                    : "Request failed."
            );
        }

        return data;

    }

    async function loadRequirements() {

        productSelect.disabled = true;
        activeCartId = null;

        updateUploadButton();

        try {

            const requestedCart = params.get("cart_id");

            const query = requestedCart
                ? `?cart_id=${encodeURIComponent(requestedCart)}`
                : "";

            const data = await api(
                `/user/api/prescription-requirements${query}`
            );

            activeCartId = data.cart_id;

            productSelect.replaceChildren();

            productSelect.add(
                new Option("Select medicine", "")
            );

            for (const item of data.items || []) {

                const option = new Option(
                    `${item.product_name} — Qty ${item.quantity}`,
                    String(item.product_id)
                );

                productSelect.add(option);

            }

            if (!data.items?.length) {

                requirement.textContent =
                    "No medicines with a confirmed prescription requirement were found in this cart.";

                updateUploadButton();

                return;

            }

            productSelect.disabled = false;

            const requestedProduct =
                params.get("product_id");

            if (requestedProduct) {

                productSelect.value = requestedProduct;

            } else if (data.items.length === 1) {

                productSelect.selectedIndex = 1;

            }

            requirement.textContent =
                "Choose the medicine covered by your prescription.";

        } catch (error) {

            requirement.textContent = error.message;

        }

        updateUploadButton();

    }

    function selectFile(file) {

        if (uploading || !file) return;

        if (!allowedTypes.includes(file.type)) {

            Toast.show(
                "Only PDF, JPEG and PNG files are allowed.",
                "error"
            );

            return;
        }

        if (file.size === 0 || file.size > maxSize) {

            Toast.show(
                "File must be non-empty and under 5 MB.",
                "error"
            );

            return;
        }

        selectedFile = file;

        fileName.textContent = file.name;

        fileMeta.textContent =
            `${(file.size / 1024).toFixed(1)} KB`;

        fileThumb.innerHTML =
            file.type === "application/pdf"
                ? '<i class="fa-solid fa-file-pdf"></i>'
                : '<i class="fa-solid fa-file-image"></i>';

        dropzone.hidden = true;
        selected.hidden = false;

        updateUploadButton();

    }

    function clearFile() {

        selectedFile = null;
        fileInput.value = "";

        selected.hidden = true;
        dropzone.hidden = false;

        updateUploadButton();

    }

    async function loadHistory() {

        try {

            const data = await api(
                "/prescriptions/my-submissions"
            );

            const submissions = data.submissions || [];

            if (!submissions.length) {

                rxList.innerHTML =
                    '<p class="text-muted">No prescriptions uploaded yet.</p>';

                return;

            }

            rxList.innerHTML = submissions.map(item => {

                const status =
                    item.verification_status || "UNKNOWN";
                const medicine = item.product_name || `Product #${item.product_id}`;

                return `
                    <div class="rx-history-item">

                        <div>

                            <strong>
                                Prescription #${esc(String(item.submission_id))}
                            </strong>

                            <p class="text-sm text-muted">
                                ${esc(medicine)}
                            </p>

                            <p class="text-sm">
                                Uploaded:
                                ${esc(item.submitted_at || "Unavailable")}
                            </p>

                            ${
                                item.review_notes
                                ? `<p>${esc(item.review_notes)}</p>`
                                : ""
                            }

                        </div>

                        <span class="rx-status"
                              data-status="${esc(status)}">

                            ${esc(status.replaceAll("_", " "))}

                        </span>

                    </div>
                `;

            }).join("");

        } catch (error) {

            rxList.textContent =
                "Unable to load prescription history.";

        }

    }

    async function uploadPrescription() {

        if (
            uploading ||
            !selectedFile ||
            !activeCartId ||
            !productSelect.value
        ) return;

        uploading = true;

        updateUploadButton();

        productSelect.disabled = true;

        uploadBtn.textContent = "Uploading...";

        const formData = new FormData();

        formData.append(
            "product_id",
            productSelect.value
        );

        formData.append(
            "cart_id",
            String(activeCartId)
        );

        formData.append(
            "file",
            selectedFile
        );

        try {

            await api("/prescriptions/upload", {
                method: "POST",
                body: formData
            });

            Toast.show(
                "Prescription uploaded successfully.",
                "success"
            );

            clearFile();

            await loadHistory();
            await loadRequirements();

            if (params.get("source") === "chat") {

                window.location.href =
                    "/user/chat?resume=prescription";

            } else if (params.get("source") === "voice") {

                window.location.href =
                    "/user/voice?resume=prescription";

            }

        } catch (error) {

            Toast.show(error.message, "error");

        } finally {

            uploading = false;

            productSelect.disabled =
                productSelect.options.length <= 1;

            uploadBtn.innerHTML =
                '<i class="fa-solid fa-cloud-arrow-up"></i> Upload prescription';

            updateUploadButton();

        }

    }

    dropzone.addEventListener("click", () => {

        if (!uploading) fileInput.click();

    });

    dropzone.addEventListener("keydown", event => {

        if (
            event.key === "Enter" ||
            event.key === " "
        ) {

            event.preventDefault();

            if (!uploading) fileInput.click();

        }

    });

    dropzone.addEventListener("dragover", event => {

        event.preventDefault();

    });

    dropzone.addEventListener("drop", event => {

        event.preventDefault();

        selectFile(event.dataTransfer.files[0]);

    });

    fileInput.addEventListener("change", () => {

        selectFile(fileInput.files[0]);

    });

    $("#replaceFile").addEventListener("click", () => {

        if (!uploading) fileInput.click();

    });

    $("#removeFile").addEventListener("click", () => {

        if (!uploading) clearFile();

    });

    productSelect.addEventListener(
        "change",
        updateUploadButton
    );

    uploadBtn.addEventListener(
        "click",
        uploadPrescription
    );

    $("#refreshRx").addEventListener("click", () => {

        if (!uploading) {

            loadHistory();
            loadRequirements();

        }

    });

    updateUploadButton();

    loadRequirements();
    loadHistory();

    setInterval(() => {

        if (!document.hidden && !uploading) {

            loadHistory();

        }

    }, 15000);

});
