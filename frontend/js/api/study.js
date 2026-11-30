import { apiGet, apiPost } from "./client.js";

export const generateNotes = (videoId, formatType = "structured") =>
  apiPost(`/videos/${videoId}/notes`, { format_type: formatType });

export const generateTopicNotes = (topicId, formatType = "structured", topicIds = [topicId]) =>
  apiPost(`/topics/${topicId}/notes`, { format_type: formatType, topic_ids: topicIds });

export const getTopicAssets = (topicId) => apiGet(`/topics/${topicId}/assets`);
export const getStudyAsset = (assetId) => apiGet(`/study-assets/${assetId}`);
export const listStudyAssets = (videoId) =>
  apiGet(`/study-assets${videoId ? `?video_id=${encodeURIComponent(videoId)}` : ""}`);

