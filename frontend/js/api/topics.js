import { apiGet, apiPost, apiPut } from "./client.js";

export const updateTopicProgress = (topicId, payload) =>
  apiPut(`/topics/${topicId}/progress`, payload);

export const generateTopicExplanation = (topicId, payload) =>
  apiPost(`/topics/${topicId}/explanation`, payload);

export const generateTopicDiagram = (topicId, payload) =>
  apiPost(`/topics/${topicId}/diagram`, payload);

export const getTopicScratchpad = (topicId) => apiGet(`/topics/${topicId}/scratchpad`);
export const saveTopicScratchpad = (topicId, content) =>
  apiPut(`/topics/${topicId}/scratchpad`, { content });

