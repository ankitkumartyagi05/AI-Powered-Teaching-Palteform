import { youtubeIdFromUrl, formatTimestamp } from "../utils/formatting.js";
import { getApiBaseUrl } from "../utils/paths.js";

let ytApiPromise = null;

function ensureYouTubeApi() {
  if (window.YT && window.YT.Player) return Promise.resolve(window.YT);
  if (!ytApiPromise) {
    ytApiPromise = new Promise((resolve) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => {
        if (typeof prev === "function") prev();
        resolve(window.YT);
      };
      const tag = document.createElement("script");
      tag.src = "https://www.youtube.com/iframe_api";
      tag.async = true;
      document.head.appendChild(tag);
    });
  }
  return ytApiPromise;
}

export class LecturePlayer {
  constructor({ viewportEl, video, startSeconds = 0, playbackRate = 1.0, onTimeUpdate, onBoundClamped }) {
    this.viewportEl = viewportEl;
    this.video = video;
    this.startSeconds = Math.max(0, Number(startSeconds) || 0);
    this.playbackRate = Number(playbackRate) || 1.0;
    this.onTimeUpdate = onTimeUpdate;
    this.onBoundClamped = onBoundClamped;
    this.minBound = 0;
    this.maxBound = null;
    this.htmlVideo = null;
    this.ytPlayer = null;
    this.pollTimer = null;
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
    this.mountUploadVideo();
  }

  mountUploadVideo() {
    const src = `${getApiBaseUrl()}/videos/${this.video.id}/stream`;
    this.viewportEl.innerHTML = `<video id="pz-html-video" controls playsinline preload="metadata"></video>`;
    this.htmlVideo = this.viewportEl.querySelector("#pz-html-video");
    this.htmlVideo.src = src;
    this.htmlVideo.playbackRate = this.playbackRate;
    this.htmlVideo.addEventListener("loadedmetadata", () => {
      if (this.startSeconds > 0) {
        this.htmlVideo.currentTime = this.startSeconds;
      }
      this.htmlVideo.playbackRate = this.playbackRate;
    });
    this.htmlVideo.addEventListener("timeupdate", () => {
      const t = this.htmlVideo.currentTime || 0;
      this.enforceBounds(t);
      if (this.onTimeUpdate) this.onTimeUpdate(t);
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
          onReady: () => {
            if (this.ytPlayer && typeof this.ytPlayer.setPlaybackRate === "function") {
              try {
                this.ytPlayer.setPlaybackRate(this.playbackRate);
              } catch {}
            }
            this.pollTimer = window.setInterval(() => {
              if (!this.ytPlayer || typeof this.ytPlayer.getCurrentTime !== "function") return;
              const t = this.ytPlayer.getCurrentTime() || 0;
              this.enforceBounds(t);
              if (this.onTimeUpdate) this.onTimeUpdate(t);
            }, 500);
          },
        },
      });
    } catch {
      this.viewportEl.innerHTML = `<iframe src="https://www.youtube.com/embed/${ytId}?start=${Math.floor(this.startSeconds)}" allowfullscreen></iframe>`;
    }
  }

  enforceBounds(currentTime) {
    if (this.maxBound !== null && currentTime > this.maxBound + 1.5) {
      this.seekTo(this.maxBound);
      if (this.onBoundClamped) {
        this.onBoundClamped(`Locked to current session (ends at ${formatTimestamp(this.maxBound)}).`);
      }
    } else if (currentTime < this.minBound - 1.5) {
      this.seekTo(this.minBound);
    }
  }

  seekTo(seconds) {
    const target = Math.max(this.minBound, this.maxBound !== null ? Math.min(seconds, this.maxBound) : seconds);
    if (this.htmlVideo) {
      this.htmlVideo.currentTime = target;
    } else if (this.ytPlayer && typeof this.ytPlayer.seekTo === "function") {
      this.ytPlayer.seekTo(target, true);
    }
  }

  getCurrentTime() {
    if (this.htmlVideo) return this.htmlVideo.currentTime || 0;
    if (this.ytPlayer && typeof this.ytPlayer.getCurrentTime === "function") {
      return this.ytPlayer.getCurrentTime() || 0;
    }
    return this.startSeconds;
  }

  requestFullscreen() {
    const el = this.viewportEl?.closest(".player-shell") || this.viewportEl;
    if (el && el.requestFullscreen) {
      el.requestFullscreen().catch(() => {});
    }
  }

  destroy() {
    if (this.pollTimer) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
    if (this.ytPlayer && typeof this.ytPlayer.destroy === "function") {
      try { this.ytPlayer.destroy(); } catch {}
    }
    this.ytPlayer = null;
    this.htmlVideo = null;
  }
}
