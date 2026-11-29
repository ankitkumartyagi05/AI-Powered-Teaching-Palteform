import { youtubeIdFromUrl, formatTimestamp } from "../utils/formatting.js";
import { getApiBaseUrl } from "../utils/paths.js";
import { getVideoPlayback } from "../api/videos.js";

let ytApiPromise = null;

function ensureYouTubeApi() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (!ytApiPromise) {
    ytApiPromise = new Promise((resolve, reject) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        if (typeof prev === "function") prev();
        resolve(window.YT);
      };
      const tag = document.createElement("script");
      tag.src = "https://www.youtube.com/iframe_api";
      tag.async = true;
      tag.onerror = () => reject(new Error("Could not load the YouTube player."));
      document.head.appendChild(tag);
    });
  }
  return ytApiPromise;
}

export class LecturePlayer {
  constructor({ viewportEl, video, startSeconds = 0, playbackRate = 1.0, onTimeUpdate, onDurationChange, onPlaybackStateChange, onSeek, onBoundClamped, onError }) {
    this.viewportEl = viewportEl;
    this.video = video;
    this.startSeconds = Math.max(0, Number(startSeconds) || 0);
    this.playbackRate = Number(playbackRate) || 1.0;
    this.onTimeUpdate = onTimeUpdate;
    this.onDurationChange = onDurationChange;
    this.onPlaybackStateChange = onPlaybackStateChange;
    this.onSeek = onSeek;
    this.onBoundClamped = onBoundClamped;
    this.onError = onError;
    this.minBound = 0;
    this.maxBound = null;
    this.htmlVideo = null;
    this.ytPlayer = null;
    this.pollTimer = null;
    this.lastReportedDuration = 0;
    this.isReady = false;
    this.isPlaying = false;
    this.pendingSeek = null;
  }

  setPlaying(isPlaying) {
    if (this.isPlaying === isPlaying) return;
    this.isPlaying = isPlaying;
    this.onPlaybackStateChange?.(isPlaying);
  }

  playbackMetadata() {
    return {
      isPlaying: this.isPlaying && document.visibilityState === "visible",
    };
  }

  notifyDuration() {
    const duration = this.getDuration();
    if (duration > 0 && duration !== this.lastReportedDuration) {
      this.lastReportedDuration = duration;
      this.onDurationChange?.(duration);
    }
  }

  setBounds(minSeconds, maxSeconds) {
    this.minBound = Math.max(0, Number(minSeconds) || 0);
    this.maxBound = maxSeconds !== null && maxSeconds !== undefined ? Number(maxSeconds) : null;
  }

  setPlaybackRate(rate) {
    this.playbackRate = Number(rate) || 1.0;
    if (this.htmlVideo) {
      this.htmlVideo.playbackRate = this.playbackRate;
    }
    if (this.ytPlayer && typeof this.ytPlayer.setPlaybackRate === "function") {
      try {
        this.ytPlayer.setPlaybackRate(this.playbackRate);
      } catch {}
    }
  }

  getPlaybackRate() {
    if (this.htmlVideo) return this.htmlVideo.playbackRate || this.playbackRate;
    if (this.ytPlayer && typeof this.ytPlayer.getPlaybackRate === "function") {
      try {
        return this.ytPlayer.getPlaybackRate() || this.playbackRate;
      } catch {}
    }
    return this.playbackRate;
  }

  async mount() {
    this.destroy();
    if (!this.viewportEl) return;

    if (this.video.source_type === "youtube" && this.video.source_url) {
      const ytId = youtubeIdFromUrl(this.video.source_url);
      if (ytId) {
        await this.mountYouTube(ytId);
        return;
      }
    }
    await this.mountUploadVideo();
  }

  async mountUploadVideo() {
    const { stream_token: token } = await getVideoPlayback(this.video.id);
    if (!token) throw new Error("The server did not provide an authorized video playback link.");
    const src = `${getApiBaseUrl()}/videos/${encodeURIComponent(this.video.id)}/stream?token=${encodeURIComponent(token)}`;
    this.viewportEl.innerHTML = `<video id="pz-html-video" controls playsinline preload="metadata"></video>`;
    this.htmlVideo = this.viewportEl.querySelector("#pz-html-video");
    this.htmlVideo.src = src;
    this.htmlVideo.playbackRate = this.playbackRate;
    this.htmlVideo.addEventListener("error", () => {
      const code = this.htmlVideo?.error?.code;
      const details = {
        2: "The video could not be loaded. Check your connection and try again.",
        3: "The video format could not be decoded by this browser.",
        4: "This video format is not supported by this browser.",
      };
      this.onError?.(details[code] || "The imported video could not be played.");
    });
    this.htmlVideo.addEventListener("playing", () => this.setPlaying(true));
    this.htmlVideo.addEventListener("pause", () => this.setPlaying(false));
    this.htmlVideo.addEventListener("waiting", () => this.setPlaying(false));
    this.htmlVideo.addEventListener("stalled", () => this.setPlaying(false));
    this.htmlVideo.addEventListener("ended", () => this.setPlaying(false));
    this.htmlVideo.addEventListener("seeking", () => this.setPlaying(false));
    this.htmlVideo.addEventListener("seeked", () => {
      this.setPlaying(!this.htmlVideo.paused && this.htmlVideo.readyState >= 2);
    });
    this.htmlVideo.addEventListener("loadedmetadata", () => {
      const duration = this.getDuration();
      this.notifyDuration();
      this.isReady = true;
      if (this.startSeconds > 0) {
        this.htmlVideo.currentTime = Math.min(this.startSeconds, duration || this.startSeconds);
      }
      if (this.pendingSeek !== null) {
        this.seekTo(this.pendingSeek);
        this.pendingSeek = null;
      }
      this.htmlVideo.playbackRate = this.playbackRate;
    });
    this.htmlVideo.addEventListener("timeupdate", () => {
      const t = this.htmlVideo.currentTime || 0;
      const clamped = this.enforceBounds(t);
      if (!clamped && this.onTimeUpdate) this.onTimeUpdate(t, this.playbackMetadata());
    });
  }

  async mountYouTube(ytId) {
    this.viewportEl.innerHTML = `<div id="pz-yt-slot" style="width:100%;height:100%;"></div>`;
    try {
      const YT = await ensureYouTubeApi();
      this.ytPlayer = new YT.Player("pz-yt-slot", {
        videoId: ytId,
        playerVars: {
          start: Math.floor(this.startSeconds),
          rel: 0,
          modestbranding: 1,
        },
        events: {
          onError: (event) => {
            const details = {
              2: "The YouTube video URL is invalid.",
              5: "The YouTube video could not be decoded by the player.",
              100: "This YouTube video is unavailable or private.",
              101: "The owner does not allow this video to play on other websites.",
              150: "The owner does not allow this video to play on other websites.",
              153: "YouTube could not verify the player origin. Refresh and try again.",
            };
            this.onError?.(details[event.data] || "The YouTube video could not be played.");
          },
          onStateChange: (event) => {
            this.setPlaying(event.data === YT.PlayerState.PLAYING);
          },
          onReady: () => {
            this.notifyDuration();
            this.isReady = true;
            if (this.pendingSeek !== null) {
              this.seekTo(this.pendingSeek);
              this.pendingSeek = null;
            }
            if (this.ytPlayer && typeof this.ytPlayer.setPlaybackRate === "function") {
              try {
                this.ytPlayer.setPlaybackRate(this.playbackRate);
              } catch {}
            }
            this.pollTimer = window.setInterval(() => {
              if (!this.ytPlayer || typeof this.ytPlayer.getCurrentTime !== "function") return;
              this.notifyDuration();
              const t = this.ytPlayer.getCurrentTime() || 0;
              const clamped = this.enforceBounds(t);
              if (!clamped && this.onTimeUpdate) this.onTimeUpdate(t, this.playbackMetadata());
            }, 500);
          },
        },
      });
    } catch {
      const iframe = document.createElement("iframe");
      const url = new URL(`https://www.youtube.com/embed/${ytId}`);
      url.searchParams.set("start", String(Math.floor(this.startSeconds)));
      url.searchParams.set("playsinline", "1");
      url.searchParams.set("origin", window.location.origin);
      iframe.src = url.toString();
      iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
      iframe.allowFullscreen = true;
      this.viewportEl.replaceChildren(iframe);
    }
  }

  enforceBounds(currentTime) {
    const upperBound = this.maxBound !== null
      ? Math.min(this.maxBound, this.getDuration() || this.maxBound)
      : null;
    if (upperBound !== null && currentTime > upperBound + 1.5) {
      this.seekTo(upperBound);
      if (this.onBoundClamped) {
        this.onBoundClamped(`Locked to current session (ends at ${formatTimestamp(upperBound)}).`);
      }
      return true;
    } else if (currentTime < this.minBound - 1.5) {
      this.seekTo(this.minBound);
      return true;
    }
    return false;
  }

  seekTo(seconds) {
    const upperBound = this.maxBound !== null
      ? Math.min(this.maxBound, this.getDuration() || this.maxBound)
      : this.getDuration() || null;
    const target = Math.max(
      this.minBound,
      upperBound !== null ? Math.min(seconds, upperBound) : seconds,
    );
    this.onSeek?.(target);
    if (this.htmlVideo) {
      this.htmlVideo.currentTime = target;
    } else if (this.ytPlayer && typeof this.ytPlayer.seekTo === "function") {
      if (this.isReady) this.ytPlayer.seekTo(target, true);
      else this.pendingSeek = target;
    } else {
      this.pendingSeek = target;
    }
  }

  getCurrentTime() {
    if (this.htmlVideo) return this.htmlVideo.currentTime || 0;
    if (this.ytPlayer && typeof this.ytPlayer.getCurrentTime === "function") {
      return this.ytPlayer.getCurrentTime() || 0;
    }
    return this.startSeconds;
  }

  getDuration() {
    if (this.htmlVideo && Number.isFinite(this.htmlVideo.duration)) return this.htmlVideo.duration;
    if (this.ytPlayer && typeof this.ytPlayer.getDuration === "function") {
      return Number(this.ytPlayer.getDuration()) || 0;
    }
    return Number(this.video.duration_seconds) || 0;
  }

  requestFullscreen() {
    const el = this.viewportEl?.closest(".player-shell") || this.viewportEl;
    if (el && el.requestFullscreen) {
      el.requestFullscreen().catch(() => {});
    }
  }

  destroy() {
    this.setPlaying(false);
    if (this.pollTimer) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
    if (this.ytPlayer && typeof this.ytPlayer.destroy === "function") {
      try { this.ytPlayer.destroy(); } catch {}
    }
    this.ytPlayer = null;
    this.htmlVideo = null;
    this.isReady = false;
    this.pendingSeek = null;
  }
}
