document.addEventListener("DOMContentLoaded", function () {
    const forms = document.querySelectorAll("form[data-auth-form]");

    forms.forEach(form => {
        form.addEventListener("submit", function (e) {
            let isValid = true;

            // Clear existing error states
            form.querySelectorAll(".error-message").forEach(el => el.remove());
            form.querySelectorAll("input").forEach(input => {
                input.style.borderColor = "#cbd5e1";
                input.style.boxShadow = "none";
            });

            // Validate inputs
            const inputs = form.querySelectorAll("input[required], input[type='email'], input[type='password']");

            inputs.forEach(input => {
                const value = input.value.trim();
                let errorMessage = "";

                if (!value) {
                    errorMessage = "This field is required.";
                } else if (input.type === "email" && !isValidEmail(value)) {
                    errorMessage = "Please enter a valid email address.";
                } else if (
                    input.type === "password" &&
                    form.dataset.authForm === "register" &&
                    value.length < (Number(input.getAttribute("minlength")) || 8)
                ) {
                    errorMessage =
                        `Password must be at least ${Number(input.getAttribute("minlength")) || 8} characters long.`;
                }

                if (errorMessage) {
                    isValid = false;
                    highlightError(input, errorMessage);
                }
            });

            if (!isValid) {
                e.preventDefault();
            }
        });
    });

    function isValidEmail(email) {
        return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
    }

    function highlightError(input, message) {
        input.style.borderColor = "#dc2626";
        input.style.boxShadow = "0 0 0 4px rgba(239, 68, 68, 0.15)";

        const errorDiv = document.createElement("div");
        errorDiv.className = "error-message";
        errorDiv.style.color = "#dc2626";
        errorDiv.style.fontSize = "12px";
        errorDiv.style.fontWeight = "700";
        errorDiv.style.marginTop = "4px";
        errorDiv.textContent = message;

        // Insert error right after the input element or its parent input-group
        const parentGroup = input.closest(".input-group");
        if (parentGroup) {
            parentGroup.appendChild(errorDiv);
        } else {
            input.parentNode.insertBefore(errorDiv, input.nextSibling);
        }
    }
});