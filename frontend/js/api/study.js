import { apiGet, apiPost } from "./client.js";

export const generateNotes = (videoId, formatType = "structured") =>
  apiPost(`/videos/${videoId}/notes`, { format_type: formatType });

export const getStudyAsset = (assetId) => apiGet(`/study-assets/${assetId}`);
export const listStudyAssets = (videoId) =>
  apiGet(`/study-assets${videoId ? `?video_id=${encodeURIComponent(videoId)}` : ""}`);

