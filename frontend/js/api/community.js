import { apiGet, apiPost, apiPut, apiDelete } from "./client.js";

export const getPublicOverview = (reviewsLimit = 6) =>
  apiGet(`/public/overview?reviews_limit=${reviewsLimit}`);

export const listReviews = ({ rating = "", search = "", limit = 20, offset = 0 } = {}) => {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (rating) params.set("rating", String(rating));
  if (search) params.set("search", search);
  return apiGet(`/reviews?${params.toString()}`);
};

export const getMyReview = () => apiGet("/reviews/me");
export const submitReview = (payload) => apiPost("/reviews", payload);
export const deleteMyReview = () => apiDelete("/reviews/me");

export const submitFeedback = (payload) => apiPost("/feedback", payload);
export const getMyFeedback = () => apiGet("/feedback/mine");

export const sendMessage = (payload) => apiPost("/messages", payload);
export const getMyMessages = () => apiGet("/messages/mine");
export const markMessageRead = (messageId) => apiPut(`/messages/${messageId}/read`, {});

