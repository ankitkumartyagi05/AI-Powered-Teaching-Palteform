import { apiGet, apiPost, apiPut } from "./client.js";

export const updateTopicProgress = (topicId, payload) =>
  apiPut(`/topics/${topicId}/progress`, payload);

export const generateTopicExplanation = (topicId, payload, topicIds = [topicId]) =>
  apiPost(`/topics/${topicId}/explanation`, { ...payload, topic_ids: topicIds });

export const generateTopicDiagram = (topicId, payload, topicIds = [topicId]) =>
  apiPost(`/topics/${topicId}/diagram`, { ...payload, topic_ids: topicIds });

export const getTopicScratchpad = (topicId) => apiGet(`/topics/${topicId}/scratchpad`);
export const saveTopicScratchpad = (topicId, content) =>
  apiPut(`/topics/${topicId}/scratchpad`, { content });

