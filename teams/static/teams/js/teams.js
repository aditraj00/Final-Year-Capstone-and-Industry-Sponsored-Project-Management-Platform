"use strict";

const confirmationDialog = document.getElementById("confirmDialog");
const confirmationMessage = document.getElementById("confirmDialogMessage");
const confirmationProceed = document.getElementById("confirmProceed");
const confirmationCancel = document.getElementById("confirmCancel");
let pendingForm = null;

document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
        if (form.dataset.confirmed === "true") {
            delete form.dataset.confirmed;
            return;
        }
        if (!confirmationDialog?.showModal) {
            if (!window.confirm(form.dataset.confirm)) event.preventDefault();
            return;
        }
        event.preventDefault();
        pendingForm = form;
        const selectedLeader = form.querySelector("[name=new_leader_id]")?.selectedOptions[0]?.textContent.trim();
        confirmationMessage.textContent = form.dataset.confirm.replace("{member}", selectedLeader || "the selected member");
        confirmationDialog.showModal();
        confirmationCancel.focus();
    });
});

confirmationCancel?.addEventListener("click", () => confirmationDialog.close());
confirmationProceed?.addEventListener("click", () => {
    const form = pendingForm;
    pendingForm = null;
    if (!form) return confirmationDialog.close();
    form.dataset.confirmed = "true";
    confirmationDialog.close();
    form.requestSubmit();
});
confirmationDialog?.addEventListener("close", () => { pendingForm = null; });

const teamForm = document.querySelector(".team-form");
const teamName = teamForm?.querySelector("[name=name]");
const description = teamForm?.querySelector("[name=description]");
const descriptionCount = document.getElementById("description-count");

function updateDescriptionCount() {
    if (!description || !descriptionCount) return;
    descriptionCount.textContent = `${description.value.length.toLocaleString()} / 1,000`;
}

description?.addEventListener("input", updateDescriptionCount);
updateDescriptionCount();

teamForm?.addEventListener("submit", (event) => {
    if (teamName && !teamName.value.trim()) {
        event.preventDefault();
        teamName.setCustomValidity("Enter a team name.");
        teamName.reportValidity();
        return;
    }
    const submitButton = teamForm.querySelector("button[type=submit]");
    if (submitButton) {
        submitButton.disabled = true;
        submitButton.setAttribute("aria-busy", "true");
        submitButton.textContent = "Creating team…";
    }
});

teamName?.addEventListener("input", () => teamName.setCustomValidity(""));

const studentSearchForm = document.getElementById("studentSearchForm");
const studentSearch = document.getElementById("student-search");
const clearSearchButton = document.getElementById("clearStudentSearch");

function updateClearSearchVisibility() {
    if (clearSearchButton && studentSearch) clearSearchButton.hidden = !studentSearch.value;
}

studentSearch?.addEventListener("input", updateClearSearchVisibility);
updateClearSearchVisibility();
clearSearchButton?.addEventListener("click", () => {
    if (!studentSearch || !studentSearchForm) return;
    studentSearch.value = "";
    updateClearSearchVisibility();
    studentSearchForm.requestSubmit();
});
