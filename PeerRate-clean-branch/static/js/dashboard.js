// Sidebar
function toggleSidebar() {
    const sidebar = document.getElementById("sidebar");
    if (!sidebar) return;
    sidebar.classList.toggle("is-collapsed");
}
// Theme (remembered between visits)
function toggleTheme() {
    const html = document.documentElement;
    const newTheme = html.getAttribute('data-theme') === 'dark'
        ? 'light'
        : 'dark';

    html.setAttribute('data-theme', newTheme);
    localStorage.setItem('peerrate_theme', newTheme);

    const toggleBtn = document.querySelector('[data-theme-toggle]');

    if (toggleBtn) {
        toggleBtn.setAttribute(
            'aria-label',
            newTheme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'
        );
    }
}

function showToast(message, type = 'error') {
    const container = document.getElementById('toastContainer');

    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast-message toast-${type}`;
    toast.setAttribute(
        'role',
        type === 'error' ? 'alert' : 'status'
    );
    toast.textContent = message;

    container.appendChild(toast);

    setTimeout(() => {
        toast.remove();
    }, 4000);
}

// Profile dropdown
function toggleProfileDropdown(event) {
    event.stopPropagation();
    document.getElementById('profileDropdown').classList.toggle('show');
}

window.addEventListener('click', function () {
    const dropdown = document.getElementById('profileDropdown');
    if (dropdown && dropdown.classList.contains('show')) {
        dropdown.classList.remove('show');
    }
});

// Join / create modal
function openJoinModal() {
    openModal('joinModal');
}

function closeJoinModal() {
    closeModal('joinModal');
}
function syncSidebar(newDocument) {
    const newSidebar = newDocument.getElementById("sidebar");
    const sidebar = document.getElementById("sidebar");
    if (!newSidebar || !sidebar) return;

    sidebar.querySelectorAll("a.active").forEach(link => {
        link.classList.remove("active");
        link.removeAttribute("aria-current");
    });

    newSidebar.querySelectorAll("a.active").forEach(newLink => {
        const link = sidebar.querySelector(
            `a[href="${newLink.getAttribute("href")}"]`
        );
        if (!link) return;

        link.classList.add("active");
        link.setAttribute("aria-current", "page");

        const details = link.closest("details");
        if (details) details.open = true;

        if (link.closest("#classesSubmenu")) {
            document.getElementById("classesSubmenu").style.display = "block";
            const toggle = document.querySelector(".classes-toggle");
            if (toggle) toggle.setAttribute("aria-expanded", "true");
        }
    });
}
/* Page navigation without full refresh */

async function navigateTo(url, updateHistory = true) {
    try {
        console.time("Page navigation");

        const response = await fetch(url);

        console.timeEnd("Page navigation");

        if (!response.ok) throw new Error("Navigation failed");

        const html = await response.text();
        console.time("HTML parsing");

        const newDocument = new DOMParser().parseFromString(html, "text/html");

        console.timeEnd("HTML parsing");

        const newContent = newDocument.getElementById("pageContent");
        const newModals = newDocument.getElementById("pageModals");
        const newHeader = newDocument.getElementById("pageHeader");
        const currentHeader = document.getElementById("pageHeader");

        const currentContent = document.getElementById("pageContent");
        const currentModals = document.getElementById("pageModals");

        if (!newContent || !newModals || !currentContent || !currentModals || !newHeader || !currentHeader) {
            throw new Error("Page containers missing");
        }

        console.time("DOM replacement");

        // Load missing stylesheets before displaying the new page
        const newStyles = Array.from(
            newDocument.querySelectorAll('head link[rel="stylesheet"]')
        );

        const currentStyles = Array.from(
            document.querySelectorAll('head link[rel="stylesheet"]')
        );

        const stylesToLoad = newStyles.filter(newLink =>
            !currentStyles.some(currentLink => currentLink.href === newLink.href)
        );

        await Promise.all(stylesToLoad.map(newLink => {
            return new Promise((resolve, reject) => {
                const link = document.createElement("link");
                link.rel = "stylesheet";
                link.href = newLink.href;

                link.onload = resolve;
                link.onerror = reject;

                document.head.appendChild(link);
            });
        }));

        currentContent.replaceWith(newContent);
        currentHeader.replaceWith(newHeader);
        currentModals.replaceWith(newModals);

        console.time("Remaining navigation");

        document.title = newDocument.title;

        console.timeEnd("DOM replacement");

        document.title = newDocument.title;


        if (updateHistory) {
            history.pushState({}, "", url);
        }

        // Reset sidebar highlighting
        syncSidebar(newDocument);

        const heading = newContent.querySelector("h1, h2");
        if (heading) {
            heading.setAttribute("tabindex", "-1");
            heading.focus();
        }

        const announcement = document.getElementById("pageAnnouncement");
        if (announcement) {
            announcement.textContent = document.title;
        }

    } catch (error) {
        window.location.href = url;
    }
}

// Handle navigation clicks
document.addEventListener("click", function (event) {
    if (event.defaultPrevented) return;

    const link = event.target.closest(
        "a.spa-link, .tabs a, .sidebar-menu a[href^='/']"
    );
    if (!link) return;

    const href = link.getAttribute("href");
    if (!href || href.startsWith("#")) return;

    if (
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.altKey ||
        event.button !== 0 ||
        link.target === "_blank"
    ) {
        return;
    }

    const url = new URL(link.href, window.location.origin);

    if (url.origin !== window.location.origin) return;
    if (url.pathname === "/logout") return;

    event.preventDefault();
    navigateTo(url.href);
});

// Browser Back and Forward
window.addEventListener("popstate", function () {
    navigateTo(window.location.href, false);
});

/* Group modals */
let previouslyFocusedElement = null;

function openModal(modalId) {
    const modal = document.getElementById(modalId);

    if (!modal) return;

    previouslyFocusedElement = document.activeElement;

    modal.style.display = "flex";
    modal.dataset.modalOpen = "true";

    const dialog = modal.querySelector('[role="dialog"]') || modal;

    const firstField = dialog.querySelector(
        'input:not([disabled]), select:not([disabled]), textarea:not([disabled])'
    );

    const firstButton = dialog.querySelector('button:not([disabled])');

    if (firstField) {
        firstField.focus();
    } else if (firstButton) {
        firstButton.focus();
    } else {
        dialog.setAttribute('tabindex', '-1');
        dialog.focus();
    }
}

function closeModal(modalId) {
    const modal = document.getElementById(modalId);

    if (!modal) return;

    modal.style.display = "none";
    delete modal.dataset.modalOpen;

    if (previouslyFocusedElement?.isConnected) {
        previouslyFocusedElement.focus();
    }

    previouslyFocusedElement = null;
}
document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape') return;

    const activeModal = document.querySelector(
        '[data-modal-open="true"]'
    );

    if (activeModal) {
        closeModal(activeModal.id);
    }
});

document.addEventListener('keydown', function (e) {
    if (e.key !== 'Tab') return;

    const modal = document.querySelector('[data-modal-open="true"]');
    if (!modal) return;

    const focusableElements = modal.querySelectorAll(
        'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    );

    if (focusableElements.length === 0) {
        e.preventDefault();
        modal.focus();
        return;
    }

    const firstElement = focusableElements[0];
    const lastElement = focusableElements[focusableElements.length - 1];

    if (e.shiftKey && document.activeElement === firstElement) {
        e.preventDefault();
        lastElement.focus();
    } else if (!e.shiftKey && document.activeElement === lastElement) {
        e.preventDefault();
        firstElement.focus();
    }
});


let activeRename = null;

function startRenameGroup(event, groupId) {
    event.preventDefault();
    event.stopPropagation();

    // Finish the previous rename before starting another.
    if (activeRename && activeRename.id !== groupId) {
        finishRenameGroup(activeRename.id, true);
    }

    const nameElement = document.getElementById(`groupName_${groupId}`);
    const form = document.getElementById(`renameForm_${groupId}`);

    if (!nameElement || !form) return;

    if (nameElement.isContentEditable) {
        nameElement.focus();
        return;
    }

    activeRename = {
        id: groupId,
        original: nameElement.textContent.trim()
    };

    nameElement.contentEditable = "true";
    nameElement.spellcheck = false;
    nameElement.focus();

    // Put the cursor at the end of the name.
    const selection = window.getSelection();
    const range = document.createRange();
    range.selectNodeContents(nameElement);
    range.collapse(false);
    selection.removeAllRanges();
    selection.addRange(range);

    nameElement.onkeydown = function (e) {
        e.stopPropagation();

        if (e.key === "Enter") {
            e.preventDefault();
            finishRenameGroup(groupId, true);
        }

        if (e.key === "Escape") {
            e.preventDefault();
            finishRenameGroup(groupId, false);
        }
    };

    nameElement.onblur = function () {
        finishRenameGroup(groupId, true);
    };
}

async function finishRenameGroup(groupId, save) {
    if (!activeRename || activeRename.id !== groupId) return;

    const nameElement = document.getElementById(`groupName_${groupId}`);
    const form = document.getElementById(`renameForm_${groupId}`);
    const hiddenInput = document.getElementById(`renameValue_${groupId}`);

    if (!nameElement || !form || !hiddenInput) return;

    const original = activeRename.original;
    const newName = nameElement.textContent.trim();

    nameElement.contentEditable = "false";
    nameElement.onblur = null;
    nameElement.onkeydown = null;

    activeRename = null;

    if (!save || !newName) {
        nameElement.textContent = original;
        return;
    }

    if (newName === original) return;

    hiddenInput.value = newName;

    try {
        const response = await fetch(form.action, {
            method: "POST",
            body: new FormData(form),
            headers: {
                "X-Requested-With": "XMLHttpRequest"
            }
        });

        if (!response.ok) {
            throw new Error("Failed to rename group.");
        }

        nameElement.textContent = newName;
        nameElement.dataset.original = newName;
    } catch (error) {
        nameElement.textContent = original;
        showToast("Could not rename the group. Please try again.");
    }
}

function validateGroupRename(form) {
    const input = form.querySelector('input[name="group_name"]');

    if (!input || !input.value.trim()) {
        return false;
    }

    input.value = input.value.trim();
    return true;
}

function filterModalStudents(groupId) {
    const input = document.getElementById(`modalSearch_${groupId}`);
    const modal = document.getElementById(`groupModal_${groupId}`);

    if (!input || !modal) return;

    const filter = input.value.toLowerCase();
    const rows = modal.querySelectorAll('.check-row');

    rows.forEach(row => {
        const text = row.textContent || row.innerText;
        row.style.display = text.toLowerCase().includes(filter) ? "" : "none";
    });
}

function toggleGroupSource(source) {
    const existingSec = document.getElementById('existingGroupSection');
    const newSec = document.getElementById('newGroupSection');

    if (!existingSec || !newSec) return;

    if (source === 'existing') {
        existingSec.style.display = 'block';
        newSec.style.display = 'none';
    } else {
        existingSec.style.display = 'none';
        newSec.style.display = 'block';
    }
}


function updateWeightTotal(form) {
    const total = Array.from(form.querySelectorAll(".weight-input"))
        .reduce((sum, input) => sum + (parseInt(input.value, 10) || 0), 0);
    const left = 100 - total;
    const label = form.querySelector(".weight-total");

    if (label) {
        const hint = left === 0
            ? "All weight assigned ✓"
            : left > 0
                ? `${left}% left to assign`
                : `${-left}% over`;

        label.classList.toggle("is-valid", left === 0);
        label.classList.toggle("is-invalid", left !== 0);
        label.innerHTML = `<span>${hint}</span><strong>${total}%</strong>`;
    }
}

function equalSplitWeights(button) {
    const form = button.closest("form");
    const inputs = form.querySelectorAll(".weight-input");
    if (!inputs.length) return;

    const base = Math.floor(100 / inputs.length);
    const remainder = 100 - base * inputs.length;
    inputs.forEach((input, i) => {
        input.value = base + (i < remainder ? 1 : 0);
    });
    updateWeightTotal(form);
}

function removeCriterionRow(btn) {
    const row = btn.closest(".criterion-row");
    const container = row.parentElement;
    const form = btn.closest("form");

    if (container.children.length > 1) {
        row.remove();
        updateCriteriaLimit(container);
        updateWeightTotal(form);
    } else {
        showToast("A criteria set must have at least one item.");
    }
}
function updateCriteriaLimit(container) {
    const count = container.querySelectorAll(".criterion-row").length;
    const addButton = container.nextElementSibling;
    const message = addButton.nextElementSibling;

    addButton.disabled = count >= 8;

    if (count >= 8) {
        message.textContent = "Maximum of 8 criteria.";
    } else if (count > 6) {
        message.textContent = "Sets with many criteria take longer to rate and give less reliable results.";
    } else {
        message.textContent = "";
    }
}

function addCriterionRow(containerId) {
    const container = document.getElementById(containerId);
    if (!container) return;

    if (container.querySelectorAll(".criterion-row").length >= 8) return;

    const row = document.createElement("div");
    row.className = "criterion-row";
    row.innerHTML = `
        <input type="text" name="criteria[]" required maxlength="100"
            placeholder="Criterion name" aria-label="Criterion name" class="modal-search-input">
        <div class="weight-field">
            <input type="text" name="weights[]" class="modal-search-input weight-input"
                inputmode="numeric" maxlength="3" pattern="[1-9][0-9]?|100"
                title="Whole number from 1 to 100" required aria-label="Weight in percent" placeholder="0">
            <span class="weight-suffix" aria-hidden="true">%</span>
        </div>
        <button type="button" class="close-btn" aria-label="Remove criterion"
            onclick="removeCriterionRow(this)">&times;</button>
    `;

    container.appendChild(row);
    updateCriteriaLimit(container);
    updateWeightTotal(container.closest("form"));
    row.querySelector("input").focus();
}

document.addEventListener("input", function (e) {
    if (!e.target.classList.contains("weight-input")) return;

    const input = e.target;
    let digits = input.value.replace(/\D/g, "").slice(0, 3).replace(/^0+(?=\d)/, "");
    if (digits !== "" && Number(digits) > 100) digits = "100";
    input.value = digits;

    updateWeightTotal(input.closest("form"));
});

// Save task draft and navigate to groups tab
function goToGroupsAndSaveDraft(sectionId) {
    const draft = {
        title: document.getElementById('title') ? document.getElementById('title').value : '',
        dueDate: document.getElementById('due_date') ? document.getElementById('due_date').value : ''
    };
    sessionStorage.setItem('task_draft', JSON.stringify(draft));
    window.location.href = `/dashboard/${sectionId}?tab=groups`;
}

// Restore draft automatically when the page loads if fields exist
document.addEventListener('DOMContentLoaded', () => {
    const savedDraft = sessionStorage.getItem('task_draft');

    if (!savedDraft) return;

    try {
        const draft = JSON.parse(savedDraft);

        const titleField = document.getElementById('title');
        const dueDateField = document.getElementById('due_date');

        if (titleField && draft.title) titleField.value = draft.title;
        if (dueDateField && draft.dueDate) dueDateField.value = draft.dueDate;
    } catch (error) {
        console.error('Could not restore task draft:', error);
        sessionStorage.removeItem('task_draft');
    }
});

// Clear draft from storage once the task is successfully created
document.addEventListener('submit', function (e) {
    if (e.target && e.target.dataset.formAction === 'create-task') {
        sessionStorage.removeItem('task_draft');
    }
});

// Toggle member card
function toggleMemberCard(memberId) {
    const card = document.getElementById(`memberCard_${memberId}`);
    if (!card) return;

    const targetForm = document.getElementById(`form_${memberId}`);
    const targetArrow = document.getElementById(`arrow_${memberId}`);
    if (!targetForm) return;

    const isAlreadyOpen = targetForm.style.display === 'block';

    document.querySelectorAll('.member-rating-form').forEach(form => {
        form.style.display = 'none';

        const id = form.id.replace('form_', '');
        const arrow = document.getElementById(`arrow_${id}`);
        const c = document.getElementById(`memberCard_${id}`);

        if (arrow) arrow.style.transform = 'rotate(0deg)';
        if (c) c.classList.remove('is-open');
    });

    if (!isAlreadyOpen) {
        targetForm.style.display = 'block';
        card.classList.add('is-open');
        if (targetArrow) targetArrow.style.transform = 'rotate(180deg)';
    }
}

// Submit student ratings via AJAX
document.addEventListener('submit', async function (e) {
    if (!e.target.classList.contains('member-rating-form')) return;

    e.preventDefault();

    const form = e.target;
    const button = form.querySelector('button[type="submit"]');
    const rateeId = form.querySelector('input[name="ratee_id"]').value;

    if (button) button.disabled = true;

    try {
        const response = await fetch(form.action, {
            method: 'POST',
            body: new FormData(form),
            headers: {
                'X-Requested-With': 'XMLHttpRequest'
            }
        });

        const result = await response.json();

        if (!response.ok || !result.success) {
            showToast(result.error || "Failed to save rating. Please try again.");
            return;
        }

        const card = document.getElementById(`memberCard_${rateeId}`);

        if (card) {
            card.classList.add('rated');
            card.setAttribute('data-rated', 'true');

            const avatar = card.querySelector('.subject-avatar');
            if (avatar) {
                avatar.classList.remove('member-avatar-pending');
                avatar.classList.add('member-avatar-rated');
            }

            const statusSpan = card.querySelector(
                '.member-status-pending, .member-status-rated'
            );

            if (statusSpan) {
                statusSpan.className = 'member-status-rated';
                statusSpan.textContent = 'Rated ✓';
            }
        }

        toggleMemberCard(rateeId);

    } catch (error) {
        console.error('Error submitting rating:', error);
        showToast("Unable to save rating. Check your connection and try again.");
    } finally {
        if (button) button.disabled = false;
    }
});

function toggleClassesDropdown(button) {
    const submenu = document.getElementById("classesSubmenu");
    if (!submenu) return;

    const isExpanded = button.getAttribute("aria-expanded") === "true";
    const newState = !isExpanded;

    button.setAttribute("aria-expanded", String(newState));
    submenu.style.display = newState ? "block" : "none";
}

function sortPendingRatings(mode) {
    const list = document.getElementById("pendingList");
    if (!list) return;

    const num = (card, key) => Number(card.dataset[key]);
    const sorters = {
        "default": (a, b) => num(a, "index") - num(b, "index"),
        "least-done": (a, b) => num(a, "done") - num(b, "done"),
        "most-done": (a, b) => num(b, "done") - num(a, "done"),
        "title": (a, b) => a.dataset.title.localeCompare(b.dataset.title)
    };

    Array.from(list.children)
        .sort(sorters[mode] || sorters["default"])
        .forEach(card => list.appendChild(card));
}

/* Create subject / section: validate first, submit without leaving the page */

function normalizeName(value) {
    return value.split(/\s+/).filter(Boolean).join(" ");
}

function nameFormCheck(form) {
    const input = form.querySelector("input[type='text']");
    const name = normalizeName(input.value);
    const kind = form.dataset.nameForm;
    const existing = JSON.parse(form.dataset.existing || "[]")
        .map(n => n.toLowerCase());

    let message = "";
    if (!name) {
        message = `Enter a ${kind} name.`;
    } else if (existing.includes(name.toLowerCase())) {
        message = kind === "subject"
            ? `You already have a subject named "${name}".`
            : `This subject already has a section named "${name}".`;
    }
    return { input, name, message };
}

function showNameError(form, input, message) {
    const error = form.parentElement.querySelector(".field-error");
    if (!error) return;

    error.textContent = message;
    error.hidden = !message;

    if (message) {
        input.setAttribute("aria-invalid", "true");
        input.setAttribute("aria-describedby", error.id);
    } else {
        input.removeAttribute("aria-invalid");
        input.removeAttribute("aria-describedby");
    }
}

function refreshSidebarMenu(newDocument) {
    const current = document.querySelector("#sidebar .menu-top");
    const fresh = newDocument.querySelector("#sidebar .menu-top");
    if (!current || !fresh) return;

    const submenu = document.getElementById("classesSubmenu");
    const wasOpen = submenu && submenu.style.display === "block";

    current.replaceWith(fresh);

    const newSubmenu = document.getElementById("classesSubmenu");
    const toggle = document.querySelector(".classes-toggle");
    if (wasOpen && newSubmenu) {
        newSubmenu.style.display = "block";
        if (toggle) toggle.setAttribute("aria-expanded", "true");
    }
}

async function refreshCurrentPage() {
    const response = await fetch(window.location.href);
    if (!response.ok) throw new Error("Refresh failed");

    const doc = new DOMParser().parseFromString(await response.text(), "text/html");

    ["pageContent", "pageHeader", "pageModals"].forEach(id => {
        const fresh = doc.getElementById(id);
        const current = document.getElementById(id);
        if (fresh && current) current.replaceWith(fresh);
    });

    refreshSidebarMenu(doc);
}

// Flag duplicates while typing (empty is only flagged on submit)
document.addEventListener("input", function (e) {
    const form = e.target.closest("form[data-name-form]");
    if (!form) return;

    const { input, message } = nameFormCheck(form);
    showNameError(form, input, input.value.trim() ? message : "");
});

document.addEventListener("submit", async function (e) {
    const form = e.target.closest("form[data-name-form]");
    if (!form) return;

    e.preventDefault();

    const { input, name, message } = nameFormCheck(form);
    showNameError(form, input, message);
    if (message) {
        input.focus();
        return;
    }

    const button = form.querySelector("button[type='submit']");
    if (button.disabled) return;
    button.disabled = true;

    try {
        const data = new FormData(form);
        data.set(input.name, name);

        const response = await fetch(form.action, {
            method: "POST",
            body: data,
            headers: { "X-Requested-With": "XMLHttpRequest" }
        });
        const result = await response.json();

        if (!response.ok || !result.success) {
            showNameError(form, input, result.error || "Something went wrong. Please try again.");
            input.focus();
            return;
        }

        if (form.dataset.nameForm === "subject") closeModal("joinModal");
        await refreshCurrentPage();
        showToast(result.message, "success");
    } catch (error) {
        showNameError(form, input, "Something went wrong. Please try again.");
    } finally {
        button.disabled = false;
    }
});

let pendingTaskForm = null;

function confirmTaskUpdate(form) {
    const criteria = form.querySelector("#edit_criteria_set_id");
    const groups = form.querySelector("#edit_group_set_id");

    const criteriaChanged = criteria.value !== criteria.dataset.original;
    const groupsChanged = groups.value !== groups.dataset.original;

    if (!criteriaChanged && !groupsChanged) return true;

    pendingTaskForm = form;
    openModal("taskUpdateConfirmModal");

    return false;
}

function closeTaskUpdateConfirm() {
    closeModal("taskUpdateConfirmModal");
    pendingTaskForm = null;
}

function confirmTaskUpdateSubmit() {
    if (!pendingTaskForm) return;

    const form = pendingTaskForm;
    pendingTaskForm = null;

    closeModal("taskUpdateConfirmModal");
    form.submit();
}

function copyJoinCode(button) {
    const code = button.dataset.code;
    if (!code) return;

    navigator.clipboard.writeText(code).then(() => {
        const label = button.querySelector('span');
        const original = label.textContent;
        label.textContent = 'Copied!';
        setTimeout(() => { label.textContent = original; }, 1500);
    }).catch(() => {
        showToast('Could not copy. Please copy manually.', 'error');
    });
}

/* Drag and Drop Students */
function dragStudent(ev) {
    ev.dataTransfer.setData("text/plain", ev.target.dataset.userId);
    ev.dataTransfer.effectAllowed = "move";
}

async function dropStudent(ev, newGroupId) {
    ev.preventDefault();

    const userId = ev.dataTransfer.getData("text/plain");
    if (!userId) return;

    // Visual feedback: find the pill and move it in the DOM
    const draggedPill = document.querySelector(`.draggable-student[data-user-id="${userId}"]`);
    if (!draggedPill) return;

    const targetContainer = document.getElementById(`groupMembers_${newGroupId}`);

    // Prevent dropping into the exact same group
    if (draggedPill.parentElement === targetContainer) return;

    // Remove "No members yet" if it exists
    const emptyMsg = targetContainer.querySelector('.members-count');
    if (emptyMsg) emptyMsg.remove();

    // Move the element in the UI instantly
    targetContainer.appendChild(draggedPill);

    // Save to database
    const formData = new FormData();
    formData.append('user_id', userId);
    formData.append('group_id', newGroupId);

    // Need CSRF token for Flask
    const csrfToken = document.querySelector('input[name="csrf_token"]')?.value;
    if (csrfToken) formData.append('csrf_token', csrfToken);

    try {
        const response = await fetch('/move_student_group', {
            method: 'POST',
            body: formData,
            headers: { 'X-Requested-With': 'XMLHttpRequest' }
        });

        if (!response.ok) throw new Error("Failed to move student.");

        // Optional: If you want to confirm the move visually after saving
        // You could add a tiny animation or just leave it as is.

    } catch (error) {
        // If it fails, reload the page to reset the visual state
        showToast("Could not move student. Refreshing...");
        setTimeout(() => window.location.reload(), 1500);
    }
}