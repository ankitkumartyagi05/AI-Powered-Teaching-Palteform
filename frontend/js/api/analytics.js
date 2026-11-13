import { apiGet } from "./client.js";

export const getDashboardAnalytics = () => apiGet("/dashboard");
export const getVideoAnalytics = (videoId) => apiGet(`/videos/${videoId}/analytics`);

