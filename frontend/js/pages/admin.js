import { requireAdmin } from "../auth/guards.js";
import { mountAppShell } from "../components/sidebar.js";
import {
  getAdminOverview,
  listAdminUsers,
  updateAdminUser,
  deleteAdminUser,
  resetAdminUserPassword,
  listAdminFeedback,
  updateAdminFeedback,
  deleteAdminFeedback,
  listAdminReviews,
  updateAdminReview,
  deleteAdminReview,
  listAdminMessages,
  replyAdminMessage,
  markAdminMessageRead,
  deleteAdminMessage,
  listAdminVideos,
  deleteAdminVideo,
} from "../api/admin.js";
import { escapeHtml } from "../utils/sanitizer.js";
import { formatDate } from "../utils/formatting.js";
import { showToast } from "../components/toast.js";
import { confirmDialog } from "../components/confirm-dialog.js";
import { resolveFrontendUrl } from "../utils/paths.js";

let activeTab = "users";
let currentSearch = "";
let currentAdminUser = null;

async function refreshMetrics() {
  try {
    const ov = await getAdminOverview();
    const usersEl = document.getElementById("adm-users");
    const videosEl = document.getElementById("adm-videos");
    const reviewsEl = document.getElementById("adm-reviews");
    const feedbackEl = document.getElementById("adm-feedback");

    if (usersEl) usersEl.textContent = String(ov.total_users ?? 0);
    if (videosEl) videosEl.textContent = String(ov.total_videos ?? 0);
    if (reviewsEl) reviewsEl.textContent = String(ov.total_reviews ?? 0);
    if (feedbackEl) feedbackEl.textContent = String(ov.open_feedback ?? 0);
  } catch (err) {
    console.warn("Could not load admin overview metrics:", err);
  }
}

async function loadTab(tab, search = "") {
  activeTab = tab;
  currentSearch = search;
  const body = document.getElementById("admin-tab-body");
  if (!body) return;

  const searchInput = document.getElementById("admin-search-input");
  if (searchInput && searchInput.value !== search) {
    searchInput.value = search;
  }

  body.innerHTML = `<div style="padding:2rem; text-align:center;" class="text-muted">Loading ${escapeHtml(tab)} data...</div>`;

  try {
    if (tab === "users") {
      const users = await listAdminUsers(search);
      if (!users || users.length === 0) {
        body.innerHTML = `<div style="padding:2.5rem; text-align:center;" class="text-muted">No users found matching "${escapeHtml(search)}".</div>`;
        return;
      }

      body.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>User</th>
              <th>Role</th>
              <th>Account Status</th>
              <th>Email Verified</th>
              <th>Joined</th>
              <th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>
            ${users
              .map((u) => {
                const isSelf = currentAdminUser && (u.id === currentAdminUser.id || u.email === currentAdminUser.email);
                const roleBadge = u.role === "admin" ? "badge-primary" : "badge-secondary";
                const statusBadge = u.is_active ? "badge-success" : "badge-danger";
                const verifiedBadge = u.is_verified ? "badge-success" : "badge-warning";

                return `
              <tr>
                <td>
                  <div style="font-weight:600;">${escapeHtml(u.display_name || "User")} ${isSelf ? '<span class="badge badge-info" style="font-size:0.7rem; padding:0.1rem 0.4rem;">You</span>' : ""}</div>
                  <div class="text-muted" style="font-size:0.8rem;">${escapeHtml(u.email)}</div>
                </td>
                <td>
                  <span class="badge ${roleBadge}" style="text-transform:capitalize;">${escapeHtml(u.role)}</span>
                </td>
                <td>
                  <span class="badge ${statusBadge}">${u.is_active ? "Active" : "Disabled"}</span>
                </td>
                <td>
                  <span class="badge ${verifiedBadge}">${u.is_verified ? "Verified" : "Unverified"}</span>
                </td>
                <td style="font-size:0.85rem;" class="text-muted">
                  ${formatDate(u.created_at)}
                </td>
                <td>
                  <div style="display:flex; justify-content:flex-end; gap:0.4rem; flex-wrap:wrap;">
                    <button type="button" class="btn btn-secondary btn-sm" data-toggle-user="${escapeHtml(u.id)}" data-active="${u.is_active}" title="${u.is_active ? "Disable login access" : "Re-enable login access"}">
                      ${u.is_active ? "Disable" : "Enable"}
                    </button>
                    ${
                      !isSelf
                        ? `
                    <button type="button" class="btn btn-ghost btn-sm" data-role-user="${escapeHtml(u.id)}" data-role="${u.role}" title="Toggle between student and admin">
                      ${u.role === "admin" ? "Demote to Student" : "Promote to Admin"}
                    </button>`
                        : ""
                    }
                    <button type="button" class="btn btn-ghost btn-sm" data-reset-pw="${escapeHtml(u.id)}" data-email="${escapeHtml(u.email)}" title="Directly set a new password">
                      🔑 Reset PW
                    </button>
                    ${
                      !isSelf
                        ? `
                    <button type="button" class="btn btn-danger btn-sm" data-del-user="${escapeHtml(u.id)}" title="Permanently delete user record">
                      Delete
                    </button>`
                        : ""
                    }
                  </div>
                </td>
              </tr>`;
              })
              .join("")}
          </tbody>
        </table>`;

      // Wire User actions
      body.querySelectorAll("[data-toggle-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const userId = btn.getAttribute("data-toggle-user");
          const isAct = btn.getAttribute("data-active") === "true";
          try {
            await updateAdminUser(userId, { is_active: !isAct });
            showToast(`User ${!isAct ? "enabled" : "disabled"} successfully.`);
            loadTab("users", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not update user.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-role-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const userId = btn.getAttribute("data-role-user");
          const oldRole = btn.getAttribute("data-role");
          const newRole = oldRole === "admin" ? "student" : "admin";
          if (!window.confirm(`Are you sure you want to change this user's role to ${newRole}?`)) return;
          try {
            await updateAdminUser(userId, { role: newRole });
            showToast(`User role updated to ${newRole}.`);
            loadTab("users", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not update user role.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-reset-pw]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const userId = btn.getAttribute("data-reset-pw");
          const email = btn.getAttribute("data-email");
          const newPass = window.prompt(`Enter a new temporary password for ${email} (minimum 8 characters):`);
          if (!newPass) return;
          if (newPass.length < 8) {
            window.alert("Password must be at least 8 characters long.");
            return;
          }
          try {
            await resetAdminUserPassword(userId, newPass);
            showToast("Password has been reset successfully.");
          } catch (err) {
            showToast(err.message || "Failed to reset password.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-del-user]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const userId = btn.getAttribute("data-del-user");
          const confirmed = await confirmDialog({
            title: "Delete user account?",
            message: "This account and its associated learning records will be permanently deleted.",
            confirmLabel: "Delete account",
            danger: true,
          });
          if (!confirmed) return;
          try {
            await deleteAdminUser(userId);
            showToast("User deleted.");
            refreshMetrics();
            loadTab("users", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not delete user.", "danger");
          }
        });
      });
    } else if (tab === "feedback") {
      let items = await listAdminFeedback();
      if (search) {
        const q = search.toLowerCase();
        items = (items || []).filter(
          (f) =>
            (f.sender_name && f.sender_name.toLowerCase().includes(q)) ||
            (f.sender_email && f.sender_email.toLowerCase().includes(q)) ||
            (f.subject && f.subject.toLowerCase().includes(q)) ||
            (f.message && f.message.toLowerCase().includes(q))
        );
      }

      if (!items || items.length === 0) {
        body.innerHTML = `<div style="padding:2.5rem; text-align:center;" class="text-muted">No feedback tickets found.</div>`;
        return;
      }

      body.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Sender</th>
              <th>Category & Subject</th>
              <th>Status</th>
              <th>Received</th>
              <th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (f) => `
              <tr>
                <td>
                  <div style="font-weight:600;">${escapeHtml(f.sender_name || "Anonymous")}</div>
                  <div class="text-muted" style="font-size:0.8rem;">${escapeHtml(f.sender_email || "No email")}</div>
                </td>
                <td>
                  <div style="font-size:0.75rem; text-transform:uppercase; color:var(--color-primary); font-weight:700;">${escapeHtml(f.category || "General")}</div>
                  <div style="font-weight:600;">${escapeHtml(f.subject)}</div>
                  <div class="text-muted" style="font-size:0.85rem; max-width:48ch; line-height:1.4;">${escapeHtml(f.message)}</div>
                  ${f.admin_notes ? `<div class="text-secondary" style="font-size:0.82rem; margin-top:0.35rem;"><strong>Last response:</strong> ${escapeHtml(f.admin_notes)}</div>` : ""}
                </td>
                <td>
                  <span class="badge ${f.status === "resolved" ? "badge-success" : f.status === "in_progress" ? "badge-warning" : "badge-info"}">
                    ${escapeHtml(f.status)}
                  </span>
                </td>
                <td style="font-size:0.85rem;" class="text-muted">
                  ${formatDate(f.created_at)}
                </td>
                <td>
                  <div style="display:flex; justify-content:flex-end; gap:0.4rem;">
                    <button type="button" class="btn btn-secondary btn-sm" data-reply-fb="${escapeHtml(f.id)}" data-subject="${escapeHtml(f.subject)}">Reply by Email</button>
                    ${
                      f.status !== "resolved"
                        ? `<button type="button" class="btn btn-primary btn-sm" data-resolve-fb="${escapeHtml(f.id)}">Mark Resolved</button>`
                        : `<button type="button" class="btn btn-secondary btn-sm" data-reopen-fb="${escapeHtml(f.id)}">Reopen</button>`
                    }
                    <button type="button" class="btn btn-danger btn-sm" data-del-fb="${escapeHtml(f.id)}">Delete</button>
                  </div>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;

      body.querySelectorAll("[data-reply-fb]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const response = window.prompt(`Enter your email response to: ${btn.getAttribute("data-subject")}`);
          if (response === null || !response.trim()) return;
          try {
            await updateAdminFeedback(btn.getAttribute("data-reply-fb"), { response: response.trim() });
            showToast("Response saved and emailed to the sender.");
            loadTab("feedback", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not email the feedback response.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-resolve-fb]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await updateAdminFeedback(btn.getAttribute("data-resolve-fb"), { status: "resolved" });
            showToast("Feedback marked resolved.");
            refreshMetrics();
            loadTab("feedback", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to update feedback.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-reopen-fb]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await updateAdminFeedback(btn.getAttribute("data-reopen-fb"), { status: "in_progress" });
            showToast("Feedback reopened.");
            refreshMetrics();
            loadTab("feedback", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to update feedback.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-del-fb]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const confirmed = await confirmDialog({
            title: "Delete feedback?",
            message: "This feedback submission will be permanently deleted.",
            confirmLabel: "Delete feedback",
            danger: true,
          });
          if (!confirmed) return;
          try {
            await deleteAdminFeedback(btn.getAttribute("data-del-fb"));
            showToast("Feedback deleted.");
            refreshMetrics();
            loadTab("feedback", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not delete feedback.", "danger");
          }
        });
      });
    } else if (tab === "reviews") {
      let items = await listAdminReviews();
      if (search) {
        const q = search.toLowerCase();
        items = (items || []).filter(
          (r) =>
            (r.author_name && r.author_name.toLowerCase().includes(q)) ||
            (r.title && r.title.toLowerCase().includes(q)) ||
            (r.comment && r.comment.toLowerCase().includes(q))
        );
      }

      if (!items || items.length === 0) {
        body.innerHTML = `<div style="padding:2.5rem; text-align:center;" class="text-muted">No student reviews found.</div>`;
        return;
      }

      body.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Author</th>
              <th>Rating</th>
              <th>Review & Admin Reply</th>
              <th>Visibility</th>
              <th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map(
                (r) => `
              <tr>
                <td style="font-weight:600;">${escapeHtml(r.author_name || "Student")}</td>
                <td style="color:#f59e0b; font-size:1.1rem; white-space:nowrap;">
                  ${"★".repeat(r.rating || 5)}${"☆".repeat(Math.max(0, 5 - (r.rating || 5)))}
                </td>
                <td>
                  <div style="font-weight:600;">${escapeHtml(r.title || "No Title")}</div>
                  <div class="text-secondary" style="font-size:0.88rem; max-width:48ch; line-height:1.4;">${escapeHtml(r.comment || "")}</div>
                  ${
                    r.admin_reply
                      ? `<div style="margin-top:0.4rem; padding:0.4rem 0.6rem; background:rgba(2,132,199,0.08); border-left:3px solid var(--color-primary); border-radius:4px; font-size:0.82rem;">
                          <strong style="color:var(--color-primary);">Admin Response:</strong> ${escapeHtml(r.admin_reply)}
                        </div>`
                      : ""
                  }
                </td>
                <td>
                  <span class="badge ${r.is_approved ? "badge-success" : "badge-secondary"}">
                    ${r.is_approved ? "Public" : "Hidden"}
                  </span>
                </td>
                <td>
                  <div style="display:flex; justify-content:flex-end; gap:0.4rem; flex-wrap:wrap;">
                    <button type="button" class="btn btn-secondary btn-sm" data-toggle-rev="${escapeHtml(r.id)}" data-app="${r.is_approved}">
                      ${r.is_approved ? "Hide" : "Approve"}
                    </button>
                    <button type="button" class="btn btn-ghost btn-sm" data-reply-rev="${escapeHtml(r.id)}">
                      ${r.admin_reply ? "Edit Reply" : "Reply"}
                    </button>
                    <button type="button" class="btn btn-danger btn-sm" data-del-rev="${escapeHtml(r.id)}">
                      Delete
                    </button>
                  </div>
                </td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>`;

      body.querySelectorAll("[data-toggle-rev]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const revId = btn.getAttribute("data-toggle-rev");
          const app = btn.getAttribute("data-app") === "true";
          try {
            await updateAdminReview(revId, { is_approved: !app });
            showToast(`Review ${!app ? "approved" : "hidden"}.`);
            loadTab("reviews", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to update review status.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-reply-rev]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const revId = btn.getAttribute("data-reply-rev");
          const reply = window.prompt("Enter public admin reply to this review:");
          if (reply === null) return;
          try {
            await updateAdminReview(revId, { admin_reply: reply.trim() });
            showToast("Review reply saved.");
            loadTab("reviews", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to save reply.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-del-rev]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const confirmed = await confirmDialog({
            title: "Delete review?",
            message: "This student review will be permanently deleted.",
            confirmLabel: "Delete review",
            danger: true,
          });
          if (!confirmed) return;
          try {
            await deleteAdminReview(btn.getAttribute("data-del-rev"));
            showToast("Review deleted.");
            refreshMetrics();
            loadTab("reviews", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not delete review.", "danger");
          }
        });
      });
    } else if (tab === "messages") {
      let items = await listAdminMessages();
      if (search) {
        const q = search.toLowerCase();
        items = (items || []).filter(
          (m) =>
            (m.sender_name && m.sender_name.toLowerCase().includes(q)) ||
            (m.sender_email && m.sender_email.toLowerCase().includes(q)) ||
            (m.subject && m.subject.toLowerCase().includes(q)) ||
            (m.body && m.body.toLowerCase().includes(q))
        );
      }

      if (!items || items.length === 0) {
        body.innerHTML = `<div style="padding:2.5rem; text-align:center;" class="text-muted">No support messages found.</div>`;
        return;
      }

      body.innerHTML = items
        .map(
          (m) => `
        <div class="card" style="margin-bottom:0.85rem; border:1px solid var(--border-color); background:var(--bg-card); padding:1rem;">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:1rem; flex-wrap:wrap; margin-bottom:0.5rem;">
            <div>
              <div style="display:flex; align-items:center; gap:0.5rem;">
                <span style="font-weight:700; font-size:1rem;">${escapeHtml(m.subject || "No Subject")}</span>
                ${m.is_from_admin ? '<span class="badge badge-success">Admin Response</span>' : ""}
                ${!m.is_read && !m.is_from_admin ? '<span class="badge badge-warning">New</span>' : ""}
              </div>
              <div class="text-muted" style="font-size:0.82rem; margin-top:0.2rem;">
                From: <strong>${escapeHtml(m.sender_name || "User")}</strong> (${escapeHtml(m.sender_email || "no-email")})
              </div>
            </div>
            <div style="font-size:0.8rem;" class="text-muted">${formatDate(m.created_at)}</div>
          </div>
          <p style="font-size:0.9rem; line-height:1.5; color:var(--text-main); margin:0.5rem 0 1rem 0; white-space:pre-wrap;">${escapeHtml(m.body || "")}</p>
          <div style="display:flex; justify-content:flex-end; gap:0.4rem;">
            ${
              !m.is_from_admin
                ? `<button type="button" class="btn btn-primary btn-sm" data-reply-msg="${escapeHtml(m.id)}">💬 Send Reply</button>`
                : ""
            }
            ${
              !m.is_read
                ? `<button type="button" class="btn btn-secondary btn-sm" data-read-msg="${escapeHtml(m.id)}">Mark Read</button>`
                : ""
            }
            <button type="button" class="btn btn-danger btn-sm" data-del-msg="${escapeHtml(m.id)}">Delete</button>
          </div>
        </div>`
        )
        .join("");

      body.querySelectorAll("[data-reply-msg]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const text = window.prompt("Enter reply message to send to the student:");
          if (!text || !text.trim()) return;
          try {
            await replyAdminMessage(btn.getAttribute("data-reply-msg"), text.trim());
            showToast("Reply sent successfully.");
            loadTab("messages", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to send reply.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-read-msg]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          try {
            await markAdminMessageRead(btn.getAttribute("data-read-msg"));
            showToast("Message marked as read.");
            loadTab("messages", currentSearch);
          } catch (err) {
            showToast(err.message || "Could not update status.", "danger");
          }
        });
      });

      body.querySelectorAll("[data-del-msg]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const confirmed = await confirmDialog({
            title: "Delete message?",
            message: "This support message will be permanently deleted.",
            confirmLabel: "Delete message",
            danger: true,
          });
          if (!confirmed) return;
          try {
            await deleteAdminMessage(btn.getAttribute("data-del-msg"));
            showToast("Message deleted.");
            loadTab("messages", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to delete message.", "danger");
          }
        });
      });
    } else if (tab === "videos") {
      let items = await listAdminVideos();
      if (search) {
        const q = search.toLowerCase();
        items = (items || []).filter(
          (v) =>
            (v.title && v.title.toLowerCase().includes(q)) ||
            (v.source_type && v.source_type.toLowerCase().includes(q)) ||
            (v.processing_status && v.processing_status.toLowerCase().includes(q))
        );
      }

      if (!items || items.length === 0) {
        body.innerHTML = `<div style="padding:2.5rem; text-align:center;" class="text-muted">No lectures found.</div>`;
        return;
      }

      body.innerHTML = `
        <table class="data-table">
          <thead>
            <tr>
              <th>Lecture Title</th>
              <th>Source</th>
              <th>Status</th>
              <th>Created</th>
              <th style="text-align:right;">Actions</th>
            </tr>
          </thead>
          <tbody>
            ${items
              .map((v) => {
                const statusBadge =
                  v.processing_status === "completed"
                    ? "badge-success"
                    : v.processing_status === "failed"
                    ? "badge-danger"
                    : "badge-warning";
                return `
              <tr>
                <td>
                  <div style="font-weight:600;">${escapeHtml(v.title || "Untitled Lecture")}</div>
                  <div class="text-muted" style="font-size:0.78rem;">ID: ${escapeHtml(v.id)}</div>
                </td>
                <td>
                  <span class="badge badge-muted" style="text-transform:uppercase; font-size:0.75rem;">${escapeHtml(v.source_type || "video")}</span>
                </td>
                <td>
                  <span class="badge ${statusBadge}">${escapeHtml(v.processing_status || "unknown")}</span>
                </td>
                <td style="font-size:0.85rem;" class="text-muted">
                  ${formatDate(v.created_at)}
                </td>
                <td>
                  <div style="display:flex; justify-content:flex-end; gap:0.4rem;">
                    <a href="${resolveFrontendUrl(`pages/watch.html?v=${encodeURIComponent(v.id)}`)}" class="btn btn-secondary btn-sm" target="_blank" title="Review lecture player and segments">
                      ▶ Watch
                    </a>
                    <button type="button" class="btn btn-danger btn-sm" data-del-vid="${escapeHtml(v.id)}" title="Delete lecture and transcript segments">
                      Delete
                    </button>
                  </div>
                </td>
              </tr>`;
              })
              .join("")}
          </tbody>
        </table>`;

      body.querySelectorAll("[data-del-vid]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const confirmed = await confirmDialog({
            title: "Delete lecture?",
            message: "This lecture, video assets, and generated study notes will be permanently deleted.",
            confirmLabel: "Delete lecture",
            danger: true,
          });
          if (!confirmed) return;
          try {
            await deleteAdminVideo(btn.getAttribute("data-del-vid"));
            showToast("Lecture deleted.");
            refreshMetrics();
            loadTab("videos", currentSearch);
          } catch (err) {
            showToast(err.message || "Failed to delete lecture.", "danger");
          }
        });
      });
    }
  } catch (err) {
    body.innerHTML = `
      <div class="alert alert-danger" style="margin:1.5rem 0;">
        <strong>Error:</strong> ${escapeHtml(err.message || "Failed to load admin data.")}
      </div>`;
  }
}

async function init() {
  currentAdminUser = await requireAdmin();
  if (!currentAdminUser) return;

  mountAppShell({ activeNav: "admin", pageTitle: "Admin Console" });
  await refreshMetrics();

  // Search input listeners
  const searchInput = document.getElementById("admin-search-input");
  const searchBtn = document.getElementById("admin-search-btn");
  const refreshBtn = document.getElementById("admin-refresh-btn");

  if (searchBtn && searchInput) {
    searchBtn.addEventListener("click", () => {
      loadTab(activeTab, searchInput.value.trim());
    });
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        loadTab(activeTab, searchInput.value.trim());
      }
    });
  }

  if (refreshBtn) {
    refreshBtn.addEventListener("click", async () => {
      refreshBtn.disabled = true;
      refreshBtn.textContent = "Refreshing...";
      await refreshMetrics();
      await loadTab(activeTab, currentSearch);
      refreshBtn.disabled = false;
      refreshBtn.textContent = "🔄 Refresh";
      showToast("Admin data refreshed.");
    });
  }

  // Workspace tab switching
  document.querySelectorAll("#admin-tabs [data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#admin-tabs [data-tab]").forEach((b) => b.classList.toggle("active", b === btn));
      const targetTab = btn.getAttribute("data-tab");
      const searchBox = document.getElementById("admin-search-input");
      if (searchBox) searchBox.value = "";
      loadTab(targetTab, "");
    });
  });

  loadTab(activeTab, "");
}

init();
