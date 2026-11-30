import { apiGet, apiPost, apiPut, apiDelete } from "./client.js";
import { getApiBaseUrl } from "../utils/paths.js";
import { getAccessToken } from "../auth/session.js";

export const listVideos = (limit = 50, offset = 0) =>
  apiGet(`/videos?limit=${limit}&offset=${offset}`);

export const getVideo = (videoId) => apiGet(`/videos/${videoId}`);
export const getVideoPlayback = (videoId) => apiGet(`/videos/${videoId}/playback`);
export const processVideo = (videoId) => apiPost(`/videos/${videoId}/process`, {});
export const deleteVideo = (videoId) => apiDelete(`/videos/${videoId}`);
export const addYoutubeVideo = (url) => apiPost("/videos/youtube", { url });
export const addYoutubePlaylist = (payload) => apiPost("/videos/youtube/playlist", payload);

export const initiateUpload = (payload) => apiPost("/videos/uploads/initiate", payload);

export const uploadDirectFile = (objectKey, file, onProgress) =>
  new Promise((resolve, reject) => {
    const form = new FormData();
    form.append("file", file);
    const xhr = new XMLHttpRequest();
    xhr.open(
      "POST",
      `${getApiBaseUrl()}/videos/uploads/direct?object_key=${encodeURIComponent(objectKey)}`,
      true,
    );
    xhr.withCredentials = true;
    const token = getAccessToken();
    if (token) xhr.setRequestHeader("Authorization", `Bearer ${token}`);
    xhr.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) onProgress?.(Math.round((event.loaded / event.total) * 100));
    });
    xhr.addEventListener("load", () => {
      let payload = null;
      try {
        payload = JSON.parse(xhr.responseText);
      } catch {
        payload = xhr.responseText ? { detail: xhr.responseText } : null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(payload);
      } else {
        const message = payload?.detail || payload?.message || `Upload failed (${xhr.status})`;
        reject(new Error(message));
      }
    });
    xhr.addEventListener("error", () => reject(new Error("Unable to connect to the server.")));
    xhr.addEventListener("abort", () => reject(new Error("Upload was cancelled.")));
    xhr.send(form);
  });

export const completeUpload = (videoId, objectKey) =>
  apiPost(`/videos/${videoId}/uploads/complete`, { object_key: objectKey });

export const updateVideoPosition = (videoId, positionSeconds) =>
  apiPut(`/videos/${videoId}/position`, { position_seconds: Math.floor(positionSeconds) });

export const getTranscript = (videoId) => apiGet(`/videos/${videoId}/transcript`);
export const getTopics = (videoId) => apiGet(`/videos/${videoId}/topics`);
export const getTopicSelection = (videoId) => apiGet(`/videos/${videoId}/topic-selection`);
export const saveTopicSelection = (videoId, topicIds) =>
  apiPut(`/videos/${videoId}/topic-selection`, { topic_ids: topicIds });
export const getSegments = (videoId, includeVisuals = true) =>
  apiGet(`/videos/${videoId}/segments?include_visuals=${includeVisuals}`);
export const lockSegmentHour = (videoId, hour) =>
  apiPost(`/videos/${videoId}/segments/lock`, { hour });
export const completeSegment = (videoId, hour) =>
  apiPost(`/videos/${videoId}/segments/${hour}/complete`);

export const getScratchpad = (videoId) => apiGet(`/videos/${videoId}/scratchpad`);
export const saveScratchpad = (videoId, content) =>
  apiPut(`/videos/${videoId}/scratchpad`, { content });

