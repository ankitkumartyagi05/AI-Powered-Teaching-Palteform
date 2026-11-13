import { requireAdmin } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import {
  getAdminOverview,
  listAdminUsers,
  updateAdminUser,
  deleteAdminUser,
  listAdminFeedback,
  updateAdminFeedback,
  listAdminReviews,
  updateAdminReview,
  deleteAdminReview,
  listAdminMessages,
  replyAdminMessage,
  listAdminVideos,
  deleteAdminVideo,
} from "../api/admin.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDate } from "../utils/formatting.js";
import { showToast } from "../components/toast.js";

let activeTab = "users";

async function loadTab(tab) {
  activeTab = tab;
  const body = document.getElementById("admin-tab-body");
  body.innerHTML = `<p class="text-muted">Loading ${escapeHtml(tab)}...</p>`;

  try {
    if (tab === "users") {
      const users = await listAdminUsers();
      body.innerHTML = `
        <table class="data-table">
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${(users || [])
              .map(
                (u) => `
              <tr>
                <td>${escapeHtml(u.display_name)}</td>
                <td>${escapeHtml(u.email)}</td>
                <td>${escapeHtml(u.role)}</td>
                <td><span class="badge ${u.is_active ? "badge-success" : "badge-danger"}">${u.is_active ? "Active" : "Disabled"}</span></td>
                <td style="display:flex; gap:0.4rem;">
                  <button class="btn btn-secondary btn-sm" data-toggle-user="${escapeHtml(u.id)}" data-active="${u.is_active}">${u.is_active ? "Disable" : "Enable"}</button>
                  <button class="btn btn-danger btn-sm" data-del-user="${escapeHtml(u.id)}">Delete</button>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
      body.querySelectorAll("[data-toggle-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const isAct = btn.getAttribute("data-active") === "true";
          await updateAdminUser(btn.getAttribute("data-toggle-user"), { is_active: !isAct });
          showToast("User updated.");
          loadTab("users");
        });
      });
      body.querySelectorAll("[data-del-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!window.confirm("Delete this user?")) return;
          await deleteAdminUser(btn.getAttribute("data-del-user"));
          showToast("User deleted.");
          loadTab("users");
        });
      });
    } else if (tab === "feedback") {
      const items = await listAdminFeedback();
      body.innerHTML = `
        <table class="data-table">
          <thead><tr><th>Sender</th><th>Subject</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${(items || [])
              .map(
                (f) => `
              <tr>
                <td>${escapeHtml(f.sender_name)} (${escapeHtml(f.sender_email)})</td>
                <td><strong>${escapeHtml(f.subject)}</strong><div class="text-muted">${escapeHtml(f.message)}</div></td>
                <td><span class="badge badge-info">${escapeHtml(f.status)}</span></td>
                <td>
                  <button class="btn btn-primary btn-sm" data-resolve-fb="${escapeHtml(f.id)}">Mark Resolved</button>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
      body.querySelectorAll("[data-resolve-fb]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await updateAdminFeedback(btn.getAttribute("data-resolve-fb"), { status: "resolved" });
          showToast("Feedback resolved.");
          loadTab("feedback");
        });
      });
    } else if (tab === "reviews") {
      const items = await listAdminReviews();
      body.innerHTML = `
        <table class="data-table">
          <thead><tr><th>Author</th><th>Rating</th><th>Review</th><th>Actions</th></tr></thead>
          <tbody>
            ${(items || [])
              .map(
                (r) => `
              <tr>
                <td>${escapeHtml(r.author_name || r.user_id)}</td>
                <td>${"★".repeat(r.rating)}</td>
                <td><strong>${escapeHtml(r.title)}</strong><div>${escapeHtml(r.comment)}</div></td>
                <td style="display:flex; gap:0.4rem;">
                  <button class="btn btn-secondary btn-sm" data-toggle-rev="${escapeHtml(r.id)}" data-app="${r.is_approved}">${r.is_approved ? "Hide" : "Approve"}</button>
                  <button class="btn btn-danger btn-sm" data-del-rev="${escapeHtml(r.id)}">Delete</button>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
      body.querySelectorAll("[data-toggle-rev]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const app = btn.getAttribute("data-app") === "true";
          await updateAdminReview(btn.getAttribute("data-toggle-rev"), { is_approved: !app });
          loadTab("reviews");
        });
      });
      body.querySelectorAll("[data-del-rev]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await deleteAdminReview(btn.getAttribute("data-del-rev"));
          loadTab("reviews");
        });
      });
    } else if (tab === "messages") {
      const items = await listAdminMessages();
      body.innerHTML = (items || [])
        .map(
          (m) => `
        <div class="topic-item">
          <div style="display:flex; justify-content:space-between;">
            <strong>${escapeHtml(m.sender_name)} (${escapeHtml(m.sender_email)}) — ${escapeHtml(m.subject)}</strong>
            <span class="text-muted">${formatDate(m.created_at)}</span>
          </div>
          <p class="mt-1">${escapeHtml(m.body)}</p>
          ${
            !m.is_from_admin
              ? `<button class="btn btn-primary btn-sm" data-reply-msg="${escapeHtml(m.id)}">Reply</button>`
              : `<span class="badge badge-success">Admin Reply</span>`
          }
        </div>`
        )
        .join("") || `<p class="text-muted">No messages.</p>`;

      body.querySelectorAll("[data-reply-msg]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const text = window.prompt("Enter reply message:");
          if (!text) return;
          await replyAdminMessage(btn.getAttribute("data-reply-msg"), text);
          showToast("Reply sent.");
          loadTab("messages");
        });
      });
    } else if (tab === "videos") {
      const items = await listAdminVideos();
      body.innerHTML = `
        <table class="data-table">
          <thead><tr><th>Title</th><th>Source</th><th>Status</th><th>Action</th></tr></thead>
          <tbody>
            ${(items || [])
              .map(
                (v) => `
              <tr>
                <td>${escapeHtml(v.title)}</td>
                <td>${escapeHtml(v.source_type)}</td>
                <td>${escapeHtml(v.processing_status)}</td>
                <td><button class="btn btn-danger btn-sm" data-del-vid="${escapeHtml(v.id)}">Delete</button></td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;
      body.querySelectorAll("[data-del-vid]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!window.confirm("Delete this lecture?")) return;
          await deleteAdminVideo(btn.getAttribute("data-del-vid"));
          loadTab("videos");
        });
      });
    }
  } catch (err) {
    body.innerHTML = `<div class="alert alert-danger">${escapeHtml(err.message || "Failed to load admin data.")}</div>`;
  }
}

async function init() {
  const user = await requireAdmin();
  if (!user) return;
  mountAppShell({ activeNav: "admin", pageTitle: "Admin Console" });

  try {
    const ov = await getAdminOverview();
    document.getElementById("adm-users").textContent = String(ov.total_users ?? 0);
    document.getElementById("adm-videos").textContent = String(ov.total_videos ?? 0);
    document.getElementById("adm-reviews").textContent = String(ov.total_reviews ?? 0);
    document.getElementById("adm-feedback").textContent = String(ov.open_feedback ?? 0);
  } catch {}

  document.querySelectorAll("#admin-tabs [data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#admin-tabs [data-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      loadTab(btn.getAttribute("data-tab"));
    });
  });

  loadTab(activeTab);
}

init();

