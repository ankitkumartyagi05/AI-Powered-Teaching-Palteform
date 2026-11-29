import { requireAuth } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import {
  getMyReview,
  submitReview,
  deleteMyReview,
  listReviews,
  sendMessage,
  getMyMessages,
  markMessageRead,
} from "../api/community.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDate } from "../utils/formatting.js";
import { showToast } from "../components/toast.js";

async function loadAllReviews(search = "") {
  const host = document.getElementById("all-reviews-list");
  try {
    const rating = document.getElementById("rev-filter")?.value || "";
    const res = await listReviews({ rating, search, limit: 30 });
    const items = res?.items || [];
    host.innerHTML = items.length
      ? items
          .map(
            (r) => `
          <article class="card">
            <div style="display:flex; justify-content:space-between; margin-bottom:0.4rem;">
              <span style="color:var(--color-amber);">${"★".repeat(r.rating)}${"☆".repeat(5 - r.rating)}</span>
              <span class="text-muted" style="font-size:0.78rem;">${formatDate(r.created_at)}</span>
            </div>
            <h4 style="font-size:1rem;">${escapeHtml(r.title)}</h4>
            <p class="text-secondary" style="font-size:0.875rem;">${escapeHtml(r.comment)}</p>
            <div class="text-muted" style="font-size:0.78rem;">${escapeHtml(r.author_name || "Learner")}</div>
            ${r.admin_reply ? `<div class="alert alert-info mt-2" style="margin-bottom:0;"><strong>Team Reply:</strong> ${escapeHtml(r.admin_reply)}</div>` : ""}
          </article>`
          )
          .join("")
      : `<p class="text-muted">No reviews found.</p>`;
  } catch {
    host.innerHTML = `<p class="text-muted">Could not load reviews.</p>`;
  }
}

async function loadMessages() {
  const host = document.getElementById("my-messages-list");
  try {
    const res = await getMyMessages();
    const items = res?.items || [];
    if (!items.length) {
      host.innerHTML = `<p class="text-muted">No support messages yet.</p>`;
      return;
    }
    host.innerHTML = items
      .map(
        (m) => `
      <div class="topic-item">
        <div style="display:flex; justify-content:space-between; gap:0.5rem;">
          <strong>${m.is_from_admin ? "🛡️ Admin" : "You"}: ${escapeHtml(m.subject)}</strong>
          <span class="text-muted" style="font-size:0.75rem;">${formatDate(m.created_at)}</span>
        </div>
        <p class="text-secondary mt-1" style="font-size:0.875rem; margin-bottom:0;">${escapeHtml(m.body)}</p>
        ${m.is_from_admin && !m.is_read ? `<button type="button" class="btn btn-ghost btn-sm mt-1" data-mark-read="${escapeHtml(m.id)}">Mark Read</button>` : ""}
      </div>`
      )
      .join("");

    host.querySelectorAll("[data-mark-read]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          await markMessageRead(btn.getAttribute("data-mark-read"));
          await loadMessages();
        } catch (err) {
          showToast(err.message || "Could not mark message as read.", "error");
          btn.disabled = false;
        }
      });
    });
  } catch {
    host.innerHTML = `<p class="text-muted">Could not load messages.</p>`;
  }
}

async function init() {
  const user = await requireAuth();
  if (!user) return;
  mountAppShell({ activeNav: "community", pageTitle: "Reviews & Support" });

  const ratingInput = document.getElementById("rev-rating");
  const starButtons = Array.from(document.querySelectorAll(".review-star"));
  function setRating(rating) {
    const value = Math.max(1, Math.min(5, Number(rating) || 5));
    ratingInput.value = String(value);
    starButtons.forEach((button) => {
      const selected = Number(button.dataset.rating) <= value;
      button.classList.toggle("is-active", selected);
      button.setAttribute("aria-checked", String(Number(button.dataset.rating) === value));
    });
  }
  starButtons.forEach((button) => {
    button.addEventListener("click", () => setRating(button.dataset.rating));
  });
  setRating(5);

  try {
    const mine = await getMyReview();
    if (mine) {
      setRating(mine.rating);
      document.getElementById("rev-title").value = mine.title || "";
      document.getElementById("rev-role").value = mine.institution_or_role || "";
      document.getElementById("rev-comment").value = mine.comment || "";
      document.getElementById("rev-delete-btn").classList.remove("hidden");
    }
  } catch {}

  document.getElementById("review-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = document.getElementById("rev-save-btn");
    button.disabled = true;
    button.classList.add("is-loading");
    try {
      await submitReview({
        rating: Number(document.getElementById("rev-rating").value),
        title: document.getElementById("rev-title").value.trim(),
        institution_or_role: document.getElementById("rev-role").value.trim() || null,
        comment: document.getElementById("rev-comment").value.trim(),
      });
      document.getElementById("rev-delete-btn").classList.remove("hidden");
      showToast("Review saved!");
      await loadAllReviews(document.getElementById("rev-search")?.value || "");
    } catch (err) {
      showToast(err.message || "Failed to save review.", "error");
    } finally {
      button.disabled = false;
      button.classList.remove("is-loading");
    }
  });

  document.getElementById("rev-delete-btn")?.addEventListener("click", async () => {
    try {
      await deleteMyReview();
      document.getElementById("review-form").reset();
      setRating(5);
      document.getElementById("rev-delete-btn").classList.add("hidden");
      showToast("Review deleted.");
      loadAllReviews();
    } catch (err) {
      showToast(err.message || "Failed to delete review.", "error");
    }
  });

  document.getElementById("support-msg-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const button = e.target.querySelector("button[type='submit']");
    button.disabled = true;
    try {
      await sendMessage({
        subject: document.getElementById("msg-subject").value.trim(),
        body: document.getElementById("msg-body").value.trim(),
      });
      e.target.reset();
      showToast("Support message sent!");
      await loadMessages();
    } catch (err) {
      showToast(err.message || "Failed to send message.", "error");
    } finally {
      button.disabled = false;
    }
  });

  document.getElementById("rev-search")?.addEventListener("input", (e) => loadAllReviews(e.target.value));
  document.getElementById("rev-filter")?.addEventListener("change", () =>
    loadAllReviews(document.getElementById("rev-search")?.value || "")
  );
  loadAllReviews();
  loadMessages();
}

init();

