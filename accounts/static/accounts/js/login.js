"use strict";

const passwordInput = document.getElementById("password");
const togglePassword = document.getElementById("togglePassword");
const loginForm = document.querySelector(".login-form");
const loginButton = document.querySelector(".login-button");
const recoveryDialog = document.getElementById("recoveryDialog");

if (passwordInput && togglePassword) {
    togglePassword.addEventListener("click", () => {
        const reveal = passwordInput.type === "password";
        passwordInput.type = reveal ? "text" : "password";
        togglePassword.textContent = reveal ? "Hide" : "Show";
        togglePassword.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
        togglePassword.setAttribute("aria-pressed", String(reveal));
        passwordInput.focus();
    });
}

const validations = [
    { input: document.getElementById("identifier"), error: document.getElementById("identifier-error"), message: "Enter your email or username." },
    { input: passwordInput, error: document.getElementById("password-error"), message: "Enter your password." }
];

function validateField(field) {
    if (!field.input || !field.error) return true;
    const invalid = !field.input.value.trim();
    field.input.setAttribute("aria-invalid", String(invalid));
    field.error.textContent = invalid ? field.message : "";
    return !invalid;
}

validations.forEach((field) => {
    if (!field.input) return;
    field.input.addEventListener("blur", () => validateField(field));
    field.input.addEventListener("input", () => {
        if (field.input.getAttribute("aria-invalid") === "true") validateField(field);
    });
});

if (loginForm) {
    loginForm.addEventListener("submit", (event) => {
        const valid = validations.map(validateField).every(Boolean);
        if (!valid) {
            event.preventDefault();
            const firstInvalid = validations.find((field) => field.input?.getAttribute("aria-invalid") === "true");
            firstInvalid?.input.focus();
            return;
        }
        if (loginButton) {
            loginButton.disabled = true;
            loginButton.querySelector(".button-label").textContent = "Signing in…";
            loginButton.setAttribute("aria-busy", "true");
        }
    });
}

const forgotPassword = document.getElementById("forgotPassword");
const closeRecovery = document.getElementById("closeRecovery");
const backToSignIn = document.getElementById("backToSignIn");

function closeRecoveryDialog() {
    if (recoveryDialog?.open) recoveryDialog.close();
    forgotPassword?.focus();
}

forgotPassword?.addEventListener("click", () => recoveryDialog?.showModal());
closeRecovery?.addEventListener("click", closeRecoveryDialog);
backToSignIn?.addEventListener("click", closeRecoveryDialog);
recoveryDialog?.addEventListener("click", (event) => {
    if (event.target === recoveryDialog) closeRecoveryDialog();
});
