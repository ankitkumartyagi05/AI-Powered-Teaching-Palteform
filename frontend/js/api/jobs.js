import { apiGet, apiPost } from "./client.js";

export const getJob = (jobId) => apiGet(`/jobs/${jobId}`);
export const retryJob = (jobId) => apiPost(`/jobs/${jobId}/retry`, {});

