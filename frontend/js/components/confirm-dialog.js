export function confirmDialog({
  title = "Are you sure?",
  message = "",
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
} = {}) {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.className = "pz-confirm-dialog";
    dialog.innerHTML = `
      <div class="pz-confirm-dialog__glow" aria-hidden="true"></div>
      <div class="pz-confirm-dialog__content">
        <div class="pz-confirm-dialog__icon" aria-hidden="true">${danger ? "!" : "?"}</div>
        <h2 class="pz-confirm-dialog__title"></h2>
        <p class="pz-confirm-dialog__message"></p>
        <div class="pz-confirm-dialog__actions">
          <button type="button" class="btn btn-secondary" data-confirm-cancel></button>
          <button type="button" class="btn ${danger ? "btn-danger" : "btn-primary"}" data-confirm-accept></button>
        </div>
      </div>
    `;
    dialog.querySelector(".pz-confirm-dialog__title").textContent = title;
    dialog.querySelector(".pz-confirm-dialog__message").textContent = message;
    dialog.querySelector("[data-confirm-cancel]").textContent = cancelLabel;
    dialog.querySelector("[data-confirm-accept]").textContent = confirmLabel;
    document.body.appendChild(dialog);

    let confirmed = false;
    const finish = () => {
      dialog.remove();
      resolve(confirmed);
    };
    dialog.addEventListener("close", finish, { once: true });
    dialog.querySelector("[data-confirm-cancel]").addEventListener("click", () => dialog.close());
    dialog.querySelector("[data-confirm-accept]").addEventListener("click", () => {
      confirmed = true;
      dialog.close();
    });
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
    dialog.showModal();
    dialog.querySelector("[data-confirm-cancel]").focus();
  });
}
