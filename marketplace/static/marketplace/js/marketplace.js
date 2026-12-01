"use strict";

document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
        const confirmation = event.submitter?.dataset.confirm || form.dataset.confirm;
        if (confirmation && !window.confirm(confirmation)) {
            event.preventDefault();
        }
    });
});

document.querySelectorAll("form[data-confirm-submit]").forEach((form) => {
    form.addEventListener("submit", (event) => {
        const confirmation = event.submitter?.dataset.confirm;
        if (confirmation && !window.confirm(confirmation)) {
            event.preventDefault();
        }
    });
});
