import { apiGet, apiPost, apiPut, apiDelete } from "./client.js";

export const listVideos = (limit = 50, offset = 0) =>
  apiGet(`/videos?limit=${limit}&offset=${offset}`);

export const getVideo = (videoId) => apiGet(`/videos/${videoId}`);
export const processVideo = (videoId) => apiPost(`/videos/${videoId}/process`, {});
export const deleteVideo = (videoId) => apiDelete(`/videos/${videoId}`);
export const addYoutubeVideo = (url) => apiPost("/videos/youtube", { url });
export const addYoutubePlaylist = (payload) => apiPost("/videos/youtube/playlist", payload);

export const initiateUpload = (payload) => apiPost("/videos/uploads/initiate", payload);

export const uploadDirectFile = (objectKey, file) => {
  const form = new FormData();
  form.append("file", file);
  return apiPost(`/videos/uploads/direct?object_key=${encodeURIComponent(objectKey)}`, form);
};

export const completeUpload = (videoId, objectKey) =>
  apiPost(`/videos/${videoId}/uploads/complete`, { object_key: objectKey });

export const updateVideoPosition = (videoId, positionSeconds) =>
  apiPut(`/videos/${videoId}/position`, { position_seconds: Math.floor(positionSeconds) });

export const getTranscript = (videoId) => apiGet(`/videos/${videoId}/transcript`);
export const getTopics = (videoId) => apiGet(`/videos/${videoId}/topics`);
export const getSegments = (videoId, includeVisuals = true) =>
  apiGet(`/videos/${videoId}/segments?include_visuals=${includeVisuals}`);
export const lockSegmentHour = (videoId, hour) =>
  apiPost(`/videos/${videoId}/segments/lock`, { hour });
export const completeSegment = (videoId, hour) =>
  apiPost(`/videos/${videoId}/segments/${hour}/complete`);

export const getScratchpad = (videoId) => apiGet(`/videos/${videoId}/scratchpad`);
export const saveScratchpad = (videoId, content) =>
  apiPut(`/videos/${videoId}/scratchpad`, { content });

