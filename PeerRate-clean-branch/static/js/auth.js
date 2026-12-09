(function () {
    "use strict";

    const THEME_STORAGE_KEY = "peerrate_theme";
    const root = document.documentElement;

    function readSavedTheme() {
        try { return localStorage.getItem(THEME_STORAGE_KEY); } catch (e) { return null; }
    }
    function saveTheme(theme) {
        try { localStorage.setItem(THEME_STORAGE_KEY, theme); } catch (e) { }
    }

    function resolveInitialTheme() {
        const saved = readSavedTheme();
        if (saved === "light" || saved === "dark") {
            return saved;
        }
        return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }

    function applyTheme(theme, toggleBtn) {
        root.setAttribute("data-theme", theme);

        if (toggleBtn) {
            const isDark = theme === "dark";
            toggleBtn.setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
        }
    }

    function initThemeToggle() {
        const toggleBtn = document.querySelector("[data-theme-toggle]");
        const initialTheme = resolveInitialTheme();
        applyTheme(initialTheme, toggleBtn);

        if (!toggleBtn) return;

        toggleBtn.addEventListener("click", function () {
            const current = root.getAttribute("data-theme") === "dark" ? "dark" : "light";
            const next = current === "dark" ? "light" : "dark";
            applyTheme(next, toggleBtn);
            saveTheme(next);
        });
    }

    function initPasswordToggles() {
        document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
            const targetId = btn.getAttribute("data-toggle-password");
            const input = targetId ? document.getElementById(targetId) : null;
            if (!input) return;

            btn.addEventListener("click", function () {
                const isVisible = input.type === "text";
                input.type = isVisible ? "password" : "text";
                btn.textContent = isVisible ? "Show" : "Hide";
                btn.setAttribute("aria-label", isVisible ? "Show password" : "Hide password");
            });
        });
    }

    function setFieldError(input, message) {
        const describedBy = (input.getAttribute("aria-describedby") || "").split(/\s+/);
        const errorId = describedBy.find(function (id) {
            return id.endsWith("-error");
        });
        const errorEl = errorId ? document.getElementById(errorId) : null;

        if (!errorEl) return;

        if (message) {
            errorEl.textContent = message;
            errorEl.hidden = false;
            input.setAttribute("aria-invalid", "true");
        } else {
            errorEl.textContent = "";
            errorEl.hidden = true;
            input.removeAttribute("aria-invalid");
        }
    }

    function validateInput(input, formType) {
        const value = input.value.trim();

        if (input.hasAttribute("required") && value === "") {
            return "This field is required.";
        }

        if (input.type === "email" && value !== "") {
            const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
            if (!emailPattern.test(value)) {
                return "Enter a valid email address.";
            }
        }

        if (input.name === "password" && formType === "register") {
            const minLen = Number(input.getAttribute("minlength")) || 8;
            if (input.value.length < minLen) {
                return `Password must be at least ${minLen} characters.`;
            }
        }

        return "";
    }

    function initFormValidation() {
        document.querySelectorAll("form[data-auth-form]").forEach(function (form) {
            const formType = form.getAttribute("data-auth-form");
            const inputs = Array.from(form.querySelectorAll("input"));

            inputs.forEach(function (input) {
                input.addEventListener("blur", function () {
                    setFieldError(input, validateInput(input, formType));
                });

                input.addEventListener("input", function () {
                    if (input.getAttribute("aria-invalid") === "true") {
                        setFieldError(input, validateInput(input, formType));
                    }
                });
            });

            form.addEventListener("submit", function (event) {
                let firstInvalid = null;

                inputs.forEach(function (input) {
                    const msg = validateInput(input, formType);
                    setFieldError(input, msg);
                    if (msg && !firstInvalid) {
                        firstInvalid = input;
                    }
                });

                if (firstInvalid) {
                    event.preventDefault();
                    firstInvalid.focus();
                    return;
                }

                const submitBtn = form.querySelector('button[type="submit"]');
                if (submitBtn) {
                    submitBtn.disabled = true;
                }
            });
        });
    }

    function initPageShowReset() {
        window.addEventListener("pageshow", function (event) {
            if (event.persisted) {
                document.querySelectorAll('button[type="submit"]').forEach(function (btn) {
                    btn.disabled = false;
                });
            }
        });
    }

    initThemeToggle();
    initPasswordToggles();
    initFormValidation();
    initPageShowReset();
})();