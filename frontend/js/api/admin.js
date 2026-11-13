import { apiGet, apiPost, apiPatch, apiDelete } from "./client.js";

export const getAdminOverview = () => apiGet("/admin/overview");

export const listAdminUsers = (search = "") =>
  apiGet(`/admin/users${search ? `?search=${encodeURIComponent(search)}` : ""}`);
export const updateAdminUser = (userId, payload) => apiPatch(`/admin/users/${userId}`, payload);
export const deleteAdminUser = (userId) => apiDelete(`/admin/users/${userId}`);
export const resetAdminUserPassword = (userId, newPassword) =>
  apiPost(`/admin/users/${userId}/reset-password`, { new_password: newPassword });

export const listAdminFeedback = () => apiGet("/admin/feedback");
export const updateAdminFeedback = (feedbackId, payload) =>
  apiPatch(`/admin/feedback/${feedbackId}`, payload);
export const deleteAdminFeedback = (feedbackId) => apiDelete(`/admin/feedback/${feedbackId}`);

export const listAdminReviews = () => apiGet("/admin/reviews");
export const updateAdminReview = (reviewId, payload) =>
  apiPatch(`/admin/reviews/${reviewId}`, payload);
export const deleteAdminReview = (reviewId) => apiDelete(`/admin/reviews/${reviewId}`);

export const listAdminMessages = () => apiGet("/admin/messages");
export const replyAdminMessage = (messageId, body) =>
  apiPost(`/admin/messages/${messageId}/reply`, { body });
export const markAdminMessageRead = (messageId) =>
  apiPatch(`/admin/messages/${messageId}/read`, {});
export const deleteAdminMessage = (messageId) => apiDelete(`/admin/messages/${messageId}`);

export const listAdminVideos = () => apiGet("/admin/videos");
export const deleteAdminVideo = (videoId) => apiDelete(`/admin/videos/${videoId}`);

