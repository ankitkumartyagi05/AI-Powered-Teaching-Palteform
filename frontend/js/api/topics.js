import { apiPost, apiPut } from "./client.js";

export const updateTopicProgress = (topicId, payload) =>
  apiPut(`/topics/${topicId}/progress`, payload);

export const generateTopicExplanation = (topicId, payload) =>
  apiPost(`/topics/${topicId}/explanation`, payload);

export const generateTopicDiagram = (topicId, payload) =>
  apiPost(`/topics/${topicId}/diagram`, payload);

