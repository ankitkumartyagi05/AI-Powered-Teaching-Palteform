import { apiGet, apiPost } from "./client.js";

export const generateExam = (videoId, questionCount = 5, topicId = null) =>
  apiPost(`/videos/${videoId}/exams`, { question_count: questionCount, topic_id: topicId });

export const submitExamAttempt = (attemptId, answers) =>
  apiPost(`/attempts/${attemptId}/submit`, { answers });

export const getExamAttempt = (attemptId) => apiGet(`/attempts/${attemptId}`);

