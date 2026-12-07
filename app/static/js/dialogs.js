// Danger zone dialogs: open, close, and keep the final button off until the typed text matches.
// The server checks the same things, this only saves a round trip.
document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-dialog-open]");
  if (opener) {
    document.getElementById(opener.dataset.dialogOpen).showModal();
    return;
  }
  const closer = event.target.closest("[data-dialog-close]");
  if (closer) {
    closer.closest("dialog").close();
  }
});

function updateConfirm(form) {
  const button = form.querySelector("button[type=submit]");
  const typed = [...form.querySelectorAll("[data-confirm-text]")]
    .every((input) => input.value.trim() === input.dataset.confirmText);
  const ticked = [...form.querySelectorAll("input[type=checkbox][required]")].every((box) => box.checked);
  button.disabled = !(typed && ticked);
}

document.addEventListener("input", (event) => {
  const form = event.target.closest("form.danger-dialog-form");
  if (form) updateConfirm(form);
});

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("form.danger-dialog-form").forEach(updateConfirm);
  // a form that came back with errors opens again, so the user sees what to fix
  document.querySelectorAll("dialog[data-open-on-load]").forEach((dialog) => dialog.showModal());
});
