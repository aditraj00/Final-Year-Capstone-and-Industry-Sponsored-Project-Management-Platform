"use strict";

const shell = document.querySelector(".app-shell");
const sidebar = document.getElementById("sidebar");
const collapseButton = document.getElementById("collapseSidebar");
const mobileMenu = document.getElementById("mobileMenu");
const mobileScrim = document.getElementById("mobileScrim");
const profileTrigger = document.getElementById("profileTrigger");
const profileMenu = document.getElementById("profileMenu");
const toast = document.getElementById("toast");
let toastTimer;

function announce(message) {
    if (!toast) return;
    toast.textContent = message;
    toast.hidden = false;
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(() => { toast.hidden = true; }, 3600);
}

collapseButton?.addEventListener("click", () => {
    const collapsed = shell.classList.toggle("sidebar-collapsed");
    collapseButton.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
    collapseButton.title = collapsed ? "Expand sidebar" : "Collapse sidebar";
});

function setMobileMenu(open) {
    shell.classList.toggle("mobile-nav-open", open);
    mobileMenu?.setAttribute("aria-expanded", String(open));
    mobileMenu?.setAttribute("aria-label", open ? "Close navigation" : "Open navigation");
}

mobileMenu?.addEventListener("click", () => setMobileMenu(!shell.classList.contains("mobile-nav-open")));
mobileScrim?.addEventListener("click", () => setMobileMenu(false));
sidebar?.querySelectorAll(".nav-link").forEach((link) => link.addEventListener("click", () => {
    if (window.matchMedia("(max-width: 650px)").matches) setMobileMenu(false);
}));

profileTrigger?.addEventListener("click", () => {
    const expanded = profileTrigger.getAttribute("aria-expanded") === "true";
    profileTrigger.setAttribute("aria-expanded", String(!expanded));
    profileMenu.hidden = expanded;
});

document.addEventListener("click", (event) => {
    if (profileMenu && !profileMenu.hidden && !profileMenu.contains(event.target) && !profileTrigger.contains(event.target)) {
        profileMenu.hidden = true;
        profileTrigger.setAttribute("aria-expanded", "false");
    }
});

document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
        if (profileMenu) profileMenu.hidden = true;
        profileTrigger?.setAttribute("aria-expanded", "false");
        setMobileMenu(false);
    }
});

document.getElementById("notificationButton")?.addEventListener("click", () => {
    announce("You're all caught up. Notifications will appear here when available.");
});

document.querySelectorAll(".disabled-action").forEach((action) => {
    action.addEventListener("click", (event) => event.preventDefault());
});

const searchInput = document.querySelector(".search-box input");
searchInput?.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && searchInput.value.trim()) {
        event.preventDefault();
        announce("Workspace search will be available when project content is connected.");
    }
});

document.addEventListener("keydown", (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchInput?.focus();
    }
});
