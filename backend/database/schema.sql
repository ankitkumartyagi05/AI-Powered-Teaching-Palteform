-- PathZeo Learning (VIDYORA AI Engine) - Complete PostgreSQL 16 Schema
-- PostgreSQL schema matching SQLAlchemy models & Alembic migrations

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

CREATE TABLE IF NOT EXISTS alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

CREATE TABLE IF NOT EXISTS users (
    id CHAR(36) PRIMARY KEY,
    email VARCHAR(320) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name VARCHAR(120) NOT NULL,
    role VARCHAR(24) NOT NULL DEFAULT 'student',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    avatar_object_key TEXT,
    date_of_birth DATE,
    phone VARCHAR(32),
    institution VARCHAR(200),
    grade_or_course VARCHAR(160),
    learning_goal VARCHAR(300),
    bio TEXT,
    city VARCHAR(120),
    preferred_theme VARCHAR(16) NOT NULL DEFAULT 'light',
    guardian_name VARCHAR(120),
    guardian_relationship VARCHAR(60),
    guardian_phone VARCHAR(32),
    guardian_email VARCHAR(320),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS refresh_tokens (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS email_otps (
    id UUID PRIMARY KEY,
    email VARCHAR(320) NOT NULL,
    purpose VARCHAR(32) NOT NULL,
    otp_hash VARCHAR(64) NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_sent_at TIMESTAMP NOT NULL,
    verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_email_otps_email_purpose UNIQUE (email, purpose)
);

CREATE INDEX IF NOT EXISTS ix_email_otps_email ON email_otps(email);

CREATE TABLE IF NOT EXISTS videos (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    source_type VARCHAR(20) NOT NULL,
    source_url TEXT,
    object_key TEXT,
    title VARCHAR(500) NOT NULL,
    duration_seconds INTEGER,
    processing_status VARCHAR(24) NOT NULL DEFAULT 'queued',
    last_position_seconds INTEGER NOT NULL DEFAULT 0,
    locked_hour INTEGER,
    personal_notes TEXT,
    deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_video_source_target CHECK (
        (source_type = 'youtube' AND source_url IS NOT NULL) OR source_type = 'upload'
    )
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id CHAR(36) PRIMARY KEY,
    video_id CHAR(36) NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_type VARCHAR(40) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued',
    stage VARCHAR(40) NOT NULL DEFAULT 'queued',
    progress_percent SMALLINT,
    idempotency_key VARCHAR(160) NOT NULL UNIQUE,
    attempt_count SMALLINT NOT NULL DEFAULT 0,
    error_code VARCHAR(80),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_job_status CHECK (
        status IN ('queued', 'running', 'retrying', 'succeeded', 'failed', 'cancelled')
    )
);

CREATE TABLE IF NOT EXISTS transcripts (
    id CHAR(36) PRIMARY KEY,
    video_id CHAR(36) NOT NULL UNIQUE REFERENCES videos(id) ON DELETE CASCADE,
    language_code VARCHAR(16),
    source VARCHAR(32) NOT NULL,
    provider_model VARCHAR(120),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transcript_segments (
    id CHAR(36) PRIMARY KEY,
    transcript_id CHAR(36) NOT NULL REFERENCES transcripts(id) ON DELETE CASCADE,
    sequence_no INTEGER NOT NULL,
    start_seconds NUMERIC(10, 3) NOT NULL,
    end_seconds NUMERIC(10, 3) NOT NULL,
    text TEXT NOT NULL,
    confidence NUMERIC(4, 3),
    CONSTRAINT uq_transcript_segment_seq UNIQUE (transcript_id, sequence_no)
);

CREATE TABLE IF NOT EXISTS topics (
    id CHAR(36) PRIMARY KEY,
    video_id CHAR(36) NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    parent_topic_id CHAR(36) REFERENCES topics(id) ON DELETE CASCADE,
    title VARCHAR(240) NOT NULL,
    summary TEXT,
    start_seconds NUMERIC(10, 3) NOT NULL,
    end_seconds NUMERIC(10, 3) NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    evidence_segment_ids TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS topic_progress (
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id CHAR(36) NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    watched_seconds INTEGER NOT NULL DEFAULT 0,
    completion_percent NUMERIC(5, 2) NOT NULL DEFAULT 0.00,
    completed_manually BOOLEAN NOT NULL DEFAULT FALSE,
    last_position_seconds INTEGER NOT NULL DEFAULT 0,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, topic_id)
);

CREATE TABLE IF NOT EXISTS topic_scratchpads (
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    topic_id CHAR(36) NOT NULL REFERENCES topics(id) ON DELETE CASCADE,
    content TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, topic_id)
);

CREATE TABLE IF NOT EXISTS study_assets (
    id CHAR(36) PRIMARY KEY,
    video_id CHAR(36) NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    topic_id CHAR(36) REFERENCES topics(id) ON DELETE SET NULL,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    asset_type VARCHAR(24) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'ready',
    content TEXT,
    object_key TEXT,
    model_name VARCHAR(120),
    prompt_version VARCHAR(40),
    source_segment_ids TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS questions (
    id CHAR(36) PRIMARY KEY,
    video_id CHAR(36) NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    topic_id CHAR(36) REFERENCES topics(id) ON DELETE SET NULL,
    question_text TEXT NOT NULL,
    question_type VARCHAR(20) NOT NULL DEFAULT 'single_choice',
    difficulty VARCHAR(12) NOT NULL DEFAULT 'medium',
    explanation TEXT,
    source_segment_ids TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS answer_options (
    id CHAR(36) PRIMARY KEY,
    question_id CHAR(36) NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    option_text TEXT NOT NULL,
    is_correct BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order SMALLINT NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS exam_attempts (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    video_id CHAR(36) NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    status VARCHAR(16) NOT NULL DEFAULT 'in_progress',
    score_percent NUMERIC(5, 2),
    correct_count INTEGER,
    total_questions INTEGER NOT NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    submitted_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS exam_responses (
    id CHAR(36) PRIMARY KEY,
    attempt_id CHAR(36) NOT NULL REFERENCES exam_attempts(id) ON DELETE CASCADE,
    question_id CHAR(36) NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    selected_option_id CHAR(36) REFERENCES answer_options(id) ON DELETE SET NULL,
    is_correct BOOLEAN,
    CONSTRAINT uq_attempt_question_response UNIQUE (attempt_id, question_id)
);

CREATE TABLE IF NOT EXISTS reviews (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL,
    title VARCHAR(160) NOT NULL,
    comment TEXT NOT NULL,
    institution_or_role VARCHAR(160),
    is_approved BOOLEAN NOT NULL DEFAULT TRUE,
    admin_reply TEXT,
    admin_replied_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS feedback_submissions (
    id CHAR(36) PRIMARY KEY,
    user_id CHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    sender_name VARCHAR(120) NOT NULL,
    sender_email VARCHAR(320) NOT NULL,
    category VARCHAR(40) NOT NULL,
    subject VARCHAR(200) NOT NULL,
    message TEXT NOT NULL,
    rating INTEGER,
    status VARCHAR(24) NOT NULL DEFAULT 'new',
    admin_notes TEXT,
    resolved_by_id CHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS platform_messages (
    id CHAR(36) PRIMARY KEY,
    thread_id CHAR(36) NOT NULL,
    sender_id CHAR(36) REFERENCES users(id) ON DELETE SET NULL,
    recipient_id CHAR(36) REFERENCES users(id) ON DELETE CASCADE,
    sender_name VARCHAR(120) NOT NULL,
    sender_email VARCHAR(320) NOT NULL,
    subject VARCHAR(200) NOT NULL,
    body TEXT NOT NULL,
    is_from_admin BOOLEAN NOT NULL DEFAULT FALSE,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_videos_user_deleted ON videos(user_id, deleted_at);
CREATE INDEX IF NOT EXISTS idx_topics_video_order ON topics(video_id, sort_order);
CREATE INDEX IF NOT EXISTS idx_study_assets_video ON study_assets(video_id, asset_type);
CREATE INDEX IF NOT EXISTS idx_exam_attempts_user ON exam_attempts(user_id, video_id);
CREATE INDEX IF NOT EXISTS idx_platform_messages_thread ON platform_messages(thread_id, created_at);

