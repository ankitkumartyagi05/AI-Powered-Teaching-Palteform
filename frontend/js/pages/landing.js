import { mountPublicNavbar } from "../components/navbar.js";
import { getPublicOverview, submitFeedback } from "../api/community.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDate } from "../utils/formatting.js";
import { showToast } from "../components/toast.js";

mountPublicNavbar();

async function loadOverview() {
  const reviewsGrid = document.getElementById("public-reviews-grid");
  try {
    const data = await getPublicOverview(6);
    const stats = data?.stats || {};
    document.getElementById("metric-learners").textContent = String(stats.total_users ?? 0);
    document.getElementById("metric-lectures").textContent = String(stats.total_videos ?? 0);
    document.getElementById("metric-reviews-count").textContent = String(stats.total_reviews ?? 0);
    document.getElementById("metric-rating").textContent =
      stats.total_reviews > 0 && stats.average_rating !== null && stats.average_rating !== undefined
        ? `${Number(stats.average_rating).toFixed(1)} / 5`
        : "No ratings yet";

    const reviews = data?.reviews || [];
    if (!reviews.length) {
      reviewsGrid.innerHTML = `<div class="card text-secondary">Learner reviews and verified feedback will appear here. Be the first to share your study experience!</div>`;
      return;
    }

    reviewsGrid.innerHTML = reviews
      .map(
        (r) => `
      <article class="card">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:0.5rem;">
          <span style="color:var(--color-amber); font-weight:700;">${"★".repeat(r.rating)}${"☆".repeat(5 - r.rating)}</span>
          <span class="text-muted" style="font-size:0.78rem;">${formatDate(r.created_at)}</span>
        </div>
        <h3 style="font-size:1rem;">${escapeHtml(r.title)}</h3>
        <p class="text-secondary" style="font-size:0.9rem;">${escapeHtml(r.comment)}</p>
        <div class="text-muted" style="font-size:0.8rem; font-weight:600;">
          ${escapeHtml(r.author_name || "Learner")}${r.institution_or_role ? ` • ${escapeHtml(r.institution_or_role)}` : ""}
        </div>
      </article>`
      )
      .join("");
  } catch {
    reviewsGrid.innerHTML = `<div class="card text-secondary">Learner reviews and community feedback will appear here. Be the first to share your experience!</div>`;
  }
}

document.getElementById("public-feedback-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const btn = document.getElementById("fb-submit-btn");
  const alertEl = document.getElementById("public-feedback-alert");
  btn.disabled = true;
  alertEl.classList.add("hidden");

  try {
    await submitFeedback({
      sender_name: document.getElementById("fb-name").value.trim(),
      sender_email: document.getElementById("fb-email").value.trim(),
      category: document.getElementById("fb-category").value,
      rating: document.getElementById("fb-rating").value
        ? Number(document.getElementById("fb-rating").value)
        : null,
      subject: document.getElementById("fb-subject").value.trim(),
      message: document.getElementById("fb-message").value.trim(),
    });
    alertEl.className = "alert alert-success";
    alertEl.textContent = "Thank you! Your message has been delivered to PathZeo Learning support.";
    alertEl.classList.remove("hidden");
    e.target.reset();
    showToast("Feedback submitted successfully.");
  } catch (err) {
    alertEl.className = "alert alert-danger";
    alertEl.textContent = err.message || "Failed to send feedback.";
    alertEl.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
});

loadOverview();

