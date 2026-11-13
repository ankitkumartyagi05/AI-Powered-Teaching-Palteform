import { apiGet, apiPost } from "./client.js";

export const generateExam = (videoId, questionCount = 5) =>
  apiPost(`/videos/${videoId}/exams`, { question_count: questionCount });

export const submitExamAttempt = (attemptId, answers) =>
  apiPost(`/attempts/${attemptId}/submit`, { answers });

export const getExamAttempt = (attemptId) => apiGet(`/attempts/${attemptId}`);

