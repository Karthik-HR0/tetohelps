/**
 * PARALLAX Field Co-Pilot — Browser Media, Audio & TTS Helpers
 * Exposed on window.ParallaxMedia with zero external dependencies.
 */
(function (global) {
  "use strict";

  const AUDIO_MIME_CANDIDATES = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
  ];

  /**
   * Compute proportional target dimensions bounded by maxWidth x maxHeight.
   */
  function computeScaledSize(width, height, maxWidth, maxHeight) {
    if (!width || !height) {
      return { width: 0, height: 0 };
    }
    const scale = Math.min(1, maxWidth / width, maxHeight / height);
    return {
      width: Math.max(1, Math.round(width * scale)),
      height: Math.max(1, Math.round(height * scale)),
    };
  }

  /**
   * Draw an HTMLVideoElement or HTMLImageElement onto an offscreen canvas
   * and encode as raw base64 JPEG (without data URI prefix).
   */
  function encodeSourceToJpegBase64(source, srcWidth, srcHeight, maxWidth, maxHeight, quality) {
    const target = computeScaledSize(srcWidth, srcHeight, maxWidth, maxHeight);
    if (!target.width || !target.height) {
      return null;
    }
    const canvas = document.createElement("canvas");
    canvas.width = target.width;
    canvas.height = target.height;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      return null;
    }
    ctx.drawImage(source, 0, 0, target.width, target.height);
    const dataUrl = canvas.toDataURL("image/jpeg", quality);
    const commaIdx = dataUrl.indexOf(",");
    return commaIdx >= 0 ? dataUrl.slice(commaIdx + 1) : dataUrl;
  }

  /**
   * Capture current frame from a <video> element and downscale to <= 640x480 JPEG.
   * @returns {string|null} Raw base64 JPEG string or null if video not ready.
   */
  function captureAndDownscaleFromVideo(
    videoEl,
    maxWidth = 640,
    maxHeight = 480,
    quality = 0.65
  ) {
    if (!videoEl || videoEl.readyState < 2 || !videoEl.videoWidth || !videoEl.videoHeight) {
      return null;
    }
    return encodeSourceToJpegBase64(
      videoEl,
      videoEl.videoWidth,
      videoEl.videoHeight,
      maxWidth,
      maxHeight,
      quality
    );
  }

  function captureBlobFromVideo(
    videoEl,
    maxWidth = 640,
    maxHeight = 480,
    quality = 0.55
  ) {
    return new Promise((resolve) => {
      if (!videoEl || videoEl.readyState < 2 || !videoEl.videoWidth || !videoEl.videoHeight) {
        resolve(null);
        return;
      }
      const target = computeScaledSize(videoEl.videoWidth, videoEl.videoHeight, maxWidth, maxHeight);
      if (!target.width || !target.height) {
        resolve(null);
        return;
      }
      const canvas = document.createElement("canvas");
      canvas.width = target.width;
      canvas.height = target.height;
      const ctx = canvas.getContext("2d");
      if (!ctx || typeof canvas.toBlob !== "function") {
        resolve(null);
        return;
      }
      ctx.drawImage(videoEl, 0, 0, target.width, target.height);
      canvas.toBlob((blob) => resolve(blob || null), "image/jpeg", quality);
    });
  }

  /**
   * Load an image File (e.g., native <input type="file" capture="environment">)
   * and downscale to <= 640x480 JPEG.
   * @returns {Promise<string>} Raw base64 JPEG string.
   */
  function captureAndDownscaleFromFile(
    file,
    maxWidth = 640,
    maxHeight = 480,
    quality = 0.65
  ) {
    return new Promise((resolve, reject) => {
      if (!file) {
        reject(new Error("No image file provided."));
        return;
      }
      const reader = new FileReader();
      reader.onerror = () => reject(new Error("Failed to read image file."));
      reader.onload = () => {
        const img = new Image();
        img.onerror = () => reject(new Error("Selected file is not a valid image."));
        img.onload = () => {
          const b64 = encodeSourceToJpegBase64(
            img,
            img.naturalWidth || img.width,
            img.naturalHeight || img.height,
            maxWidth,
            maxHeight,
            quality
          );
          if (!b64) {
            reject(new Error("Could not encode image frame."));
            return;
          }
          resolve(b64);
        };
        img.src = String(reader.result || "");
      };
      reader.readAsDataURL(file);
    });
  }

  /**
   * Start camera stream on a <video> element using requested facingMode.
   * @returns {Promise<MediaStream>}
   */
  async function startCamera(videoEl, facingMode = "environment") {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
      throw new Error(
        "Live camera API unavailable (browser requires HTTPS or localhost). Use Native Snap instead."
      );
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: { ideal: facingMode },
        width: { ideal: 1280 },
        height: { ideal: 720 },
      },
      audio: false,
    });
    if (videoEl) {
      videoEl.playsInline = true;
      videoEl.muted = true;
      videoEl.srcObject = stream;
      await videoEl.play();
    }
    return stream;
  }

  /**
   * Stop all tracks on a MediaStream and detach from optional <video>.
   */
  function stopCamera(stream, videoEl = null) {
    if (stream && typeof stream.getTracks === "function") {
      stream.getTracks().forEach((track) => {
        try {
          track.stop();
        } catch (_) {
          // Ignore already-stopped tracks
        }
      });
    }
    if (videoEl) {
      try {
        videoEl.pause();
      } catch (_) {
        // Ignore pause errors
      }
      videoEl.srcObject = null;
    }
  }

  /**
   * Pick the first supported MediaRecorder MIME type from contract candidates.
   */
  function pickAudioMimeType() {
    if (typeof MediaRecorder === "undefined") {
      return "";
    }
    if (typeof MediaRecorder.isTypeSupported !== "function") {
      return "audio/webm";
    }
    for (const candidate of AUDIO_MIME_CANDIDATES) {
      try {
        if (MediaRecorder.isTypeSupported(candidate)) {
          return candidate;
        }
      } catch (_) {
        // Continue checking fallbacks
      }
    }
    return "";
  }

  /**
   * Normalize negotiated MIME type to contract-supported values.
   */
  function normalizeAudioMimeType(rawMime) {
    const lower = String(rawMime || "").toLowerCase();
    if (lower.includes("mp4") || lower.includes("m4a") || lower.includes("aac")) {
      return "audio/mp4";
    }
    if (lower.includes("opus")) {
      return "audio/webm;codecs=opus";
    }
    return "audio/webm";
  }

  /**
   * Microphone recorder using MediaRecorder with optional parallel SpeechRecognition preview.
   */
  class AudioRecorder {
    constructor(options = {}) {
      this.onInterimText = typeof options.onInterimText === "function" ? options.onInterimText : null;
      this.stream = null;
      this.recorder = null;
      this.chunks = [];
      this.mimeType = "";
      this.recognition = null;
      this.latestTranscript = "";
      this.isRecording = false;
    }

    async start(onInterimText = null) {
      if (onInterimText) {
        this.onInterimText = onInterimText;
      }
      if (this.isRecording) {
        return;
      }
      if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
        throw new Error("Microphone API unavailable (requires HTTPS or localhost).");
      }
      if (typeof MediaRecorder === "undefined") {
        throw new Error("MediaRecorder is not supported by this browser.");
      }

      this.stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      this.chunks = [];
      this.latestTranscript = "";

      const preferredMime = pickAudioMimeType();
      try {
        this.recorder = preferredMime
          ? new MediaRecorder(this.stream, { mimeType: preferredMime })
          : new MediaRecorder(this.stream);
      } catch (err) {
        this._stopStream();
        throw err;
      }

      this.mimeType = normalizeAudioMimeType(this.recorder.mimeType || preferredMime);
      this.recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          this.chunks.push(event.data);
        }
      };

      this.recorder.start();
      this.isRecording = true;
      this._startSpeechPreview();
    }

    async stop() {
      if (!this.isRecording || !this.recorder) {
        this._cleanup();
        return null;
      }

      this._stopSpeechPreview();
      const activeRecorder = this.recorder;
      const resolvedMime = normalizeAudioMimeType(activeRecorder.mimeType || this.mimeType);

      const blob = await new Promise((resolve, reject) => {
        activeRecorder.onerror = (event) => {
          reject(event.error || new Error("Audio recording failed."));
        };
        activeRecorder.onstop = () => {
          const combined = new Blob(this.chunks, { type: resolvedMime });
          resolve(combined);
        };
        try {
          activeRecorder.stop();
        } catch (err) {
          reject(err);
        }
      }).finally(() => {
        this._cleanup();
      });

      if (!blob || blob.size === 0) {
        throw new Error("Recorded audio clip was empty.");
      }

      const transcript = this.latestTranscript;
      const audio_b64 = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onerror = () => reject(new Error("Failed to encode recorded audio."));
        reader.onload = () => {
          const res = String(reader.result || "");
          const idx = res.indexOf(",");
          resolve(idx >= 0 ? res.slice(idx + 1) : res);
        };
        reader.readAsDataURL(blob);
      });

      return { audio_b64, mime_type: resolvedMime, transcript };
    }

    cancel() {
      this._stopSpeechPreview();
      if (this.recorder && this.recorder.state !== "inactive") {
        try {
          this.recorder.onstop = null;
          this.recorder.stop();
        } catch (_) {
          // Ignore
        }
      }
      this._cleanup();
    }

    _startSpeechPreview() {
      try {
        const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition;
        if (!SpeechRec) {
          return;
        }
        const rec = new SpeechRec();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang = "en-US";
        rec.onresult = (event) => {
          let preview = "";
          for (let i = 0; i < event.results.length; i += 1) {
            preview += event.results[i][0].transcript;
          }
          this.latestTranscript = preview.trim();
          if (this.onInterimText) {
            this.onInterimText(this.latestTranscript);
          }
        };
        rec.onerror = () => {
          // Non-fatal: MediaRecorder remains unaffected
        };
        rec.start();
        this.recognition = rec;
      } catch (_) {
        this.recognition = null;
      }
    }

    _stopSpeechPreview() {
      if (this.recognition) {
        try {
          this.recognition.onresult = null;
          this.recognition.stop();
        } catch (_) {
          // Ignore
        }
        this.recognition = null;
      }
    }

    _stopStream() {
      if (this.stream) {
        this.stream.getTracks().forEach((track) => {
          try {
            track.stop();
          } catch (_) {
            // Ignore
          }
        });
        this.stream = null;
      }
    }

    _cleanup() {
      this.isRecording = false;
      this.recorder = null;
      this.chunks = [];
      this._stopStream();
    }
  }

  /**
   * Downsample Float32 PCM chunks to 16kHz mono 16-bit WAV and return base64.
   */
  function encodeWav16kBase64(chunks, sourceSampleRate) {
    let totalSamples = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      totalSamples += chunks[i].length;
    }
    if (!totalSamples) {
      return null;
    }
    const merged = new Float32Array(totalSamples);
    let offset = 0;
    for (let i = 0; i < chunks.length; i += 1) {
      merged.set(chunks[i], offset);
      offset += chunks[i].length;
    }

    const targetRate = 16000;
    const ratio = sourceSampleRate / targetRate;
    const outLength = Math.max(1, Math.round(merged.length / ratio));
    const pcm16 = new Int16Array(outLength);

    for (let i = 0; i < outLength; i += 1) {
      const start = Math.floor(i * ratio);
      const end = Math.min(merged.length, Math.floor((i + 1) * ratio));
      let acc = 0;
      let count = 0;
      for (let j = start; j < end; j += 1) {
        acc += merged[j];
        count += 1;
      }
      const sample = count > 0 ? acc / count : merged[Math.min(start, merged.length - 1)];
      const clamped = Math.max(-1, Math.min(1, sample));
      pcm16[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
    }

    const buffer = new ArrayBuffer(44 + pcm16.byteLength);
    const view = new DataView(buffer);
    const writeStr = (pos, str) => {
      for (let i = 0; i < str.length; i += 1) {
        view.setUint8(pos + i, str.charCodeAt(i));
      }
    };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + pcm16.byteLength, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, targetRate, true);
    view.setUint32(28, targetRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, "data");
    view.setUint32(40, pcm16.byteLength, true);
    new Uint8Array(buffer, 44).set(new Uint8Array(pcm16.buffer));

    const bytes = new Uint8Array(buffer);
    let binary = "";
    const chunkSize = 0x8000;
    for (let i = 0; i < bytes.length; i += chunkSize) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
    }
    return btoa(binary);
  }

  /**
   * Hands-free Voice Activity Detector:
   * - Speech-band filtered (250Hz-3400Hz) RMS energy detection ignores fan/AC rumble
   * - 600ms ambient noise calibration + adaptive floor + hysteresis stop
   * - 450ms pre-roll PCM ring buffer prevents clipping the first word
   * - Direct 16kHz WAV encoding for fast backend faster-whisper transcription
   */
  class VoiceActivityDetector {
    constructor(options = {}) {
      this.onSpeechStart = typeof options.onSpeechStart === "function" ? options.onSpeechStart : null;
      this.onSpeechEnd = typeof options.onSpeechEnd === "function" ? options.onSpeechEnd : null;
      this.onInterimText = typeof options.onInterimText === "function" ? options.onInterimText : null;
      this.onStateChange = typeof options.onStateChange === "function" ? options.onStateChange : null;
      this.onError = typeof options.onError === "function" ? options.onError : null;
      this.shouldPause = typeof options.shouldPause === "function" ? options.shouldPause : () => false;
      this.isAgentSpeaking = typeof options.isAgentSpeaking === "function" ? options.isAgentSpeaking : () => false;

      this.stream = null;
      this.audioCtx = null;
      this.analyser = null;
      this.processor = null;
      this.muteGain = null;
      this.pollTimer = null;
      this.recognition = null;
      this._speechRecDisabled = false;
      this.active = false;
      this.speaking = false;
      this.utteranceDuringTts = false;
      this.wasPaused = false;
      this.cooldownUntil = 0;
      this.calibratedUntil = 0;

      this.noiseFloor = 0.012;
      this.sensitivity = "balanced";
      this.bargeInMode = options.bargeInMode || "safe";
      this.voiceHits = 0;
      this.activeSpeechTicks = 0;
      this.lastVoiceAt = 0;
      this.utteranceStartAt = 0;

      this.preRollChunks = [];
      this.preRollSamples = 0;
      this.utteranceChunks = [];
    }

    setSensitivity(mode) {
      if (mode === "quiet" || mode === "balanced" || mode === "noisy") {
        this.sensitivity = mode;
      }
    }

    setBargeInMode(mode) {
      if (mode === "safe" || mode === "pause" || mode === "open") {
        this.bargeInMode = mode;
      }
    }

    async start() {
      if (this.active) {
        return;
      }
      if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== "function") {
        throw new Error("Microphone API unavailable (requires HTTPS or localhost).");
      }

      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        video: false,
      });

      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      this.audioCtx = new AudioCtx();
      if (this.audioCtx.state === "suspended") {
        await this.audioCtx.resume();
      }
      const source = this.audioCtx.createMediaStreamSource(this.stream);

      // Single connected audio graph: source -> processor -> muteGain -> destination
      // Computing high-pass RMS directly inside onaudioprocess avoids Chromium dangling-node silence
      this.processor = this.audioCtx.createScriptProcessor(2048, 1, 1);
      this.muteGain = this.audioCtx.createGain();
      this.muteGain.gain.value = 0.00001;
      source.connect(this.processor);
      this.processor.connect(this.muteGain);
      this.muteGain.connect(this.audioCtx.destination);

      this.active = true;
      this.speaking = false;
      this.wasPaused = false;
      this.voiceHits = 0;
      this.noiseFloor = 0.003;
      this.calibratedUntil = Date.now() + 550;
      this.cooldownUntil = 0;
      if (this.onStateChange) this.onStateChange("calibrating", 0);

      let prevIn = 0;
      let prevHp = 0;
      let lastReportAt = 0;
      const maxPreRoll = Math.round(this.audioCtx.sampleRate * 0.45);

      this.processor.onaudioprocess = (event) => {
        if (!this.active) return;
        const input = event.inputBuffer.getChannelData(0);
        const copy = new Float32Array(input.length);
        copy.set(input);

        // Compute 1-pole high-pass filtered RMS directly from live PCM samples
        let sumSq = 0;
        for (let i = 0; i < copy.length; i += 1) {
          const x = copy[i];
          const hp = 0.94 * (prevHp + x - prevIn);
          prevIn = x;
          prevHp = hp;
          sumSq += hp * hp;
        }
        const rms = Math.sqrt(sumSq / copy.length);
        const now = Date.now();
        const paused = this.shouldPause();
        const agentSpeaking = this.isAgentSpeaking();
        const echoTail = !agentSpeaking && isInPostTtsCooldown();
        const echoGuard = agentSpeaking || echoTail;

        if (paused || (this.bargeInMode === "pause" && echoGuard)) {
          this.wasPaused = true;
          if (this.speaking) {
            this._finishUtterance(false);
          }
          this.voiceHits = 0;
          if (now - lastReportAt > 400 && this.onStateChange) {
            lastReportAt = now;
            this.onStateChange(paused ? "paused" : "paused_tts", 0);
          }
          return;
        }

        if (this.wasPaused) {
          this.wasPaused = false;
          this.cooldownUntil = now + 500;
          this.voiceHits = 0;
          return;
        }

        if (this.speaking) {
          if (echoGuard) {
            this.utteranceDuringTts = true;
          }
          this.utteranceChunks.push(copy);
        } else {
          this.preRollChunks.push(copy);
          this.preRollSamples += copy.length;
          while (this.preRollSamples > maxPreRoll && this.preRollChunks.length > 1) {
            const removed = this.preRollChunks.shift();
            this.preRollSamples -= removed.length;
          }
        }

        if (now < this.cooldownUntil) {
          return;
        }

        if (now < this.calibratedUntil) {
          this.noiseFloor = this.noiseFloor * 0.72 + rms * 0.28;
          return;
        }

        const mult =
          this.sensitivity === "quiet" ? 1.6 : this.sensitivity === "noisy" ? 3.1 : 2.1;
        const floorMin =
          this.sensitivity === "quiet" ? 0.0028 : this.sensitivity === "noisy" ? 0.007 : 0.004;
        const bargeMult = echoGuard ? (this.bargeInMode === "open" ? 1.6 : 3.4) : 1.0;
        const requiredHits = echoGuard ? (this.bargeInMode === "open" ? 3 : 4) : 2;
        const startThreshold = Math.max(floorMin, Math.min(0.14, this.noiseFloor * mult * bargeMult));
        const stopThreshold = Math.max(floorMin * 0.65, Math.min(0.04, this.noiseFloor * (mult * 0.68)));

        if (!this.speaking) {
          if (now - lastReportAt > 300 && this.onStateChange) {
            lastReportAt = now;
            this.onStateChange(echoGuard ? "barge_in_listening" : "listening", rms);
          }
          if (rms < startThreshold) {
            if (!echoGuard) {
              this.noiseFloor = this.noiseFloor * 0.92 + Math.min(rms, this.noiseFloor * 2.0) * 0.08;
            }
            this.voiceHits = 0;
          } else {
            this.voiceHits += 1;
            if (this.voiceHits >= requiredHits) {
              this.voiceHits = 0;
              this._beginUtterance(now);
            }
          }
        } else {
          if (rms >= stopThreshold) {
            this.lastVoiceAt = now;
            this.activeSpeechTicks += 1;
          }
          if (now - this.lastVoiceAt >= 1200 || now - this.utteranceStartAt >= 15000) {
            const validSpeech = this.activeSpeechTicks >= 3;
            this._finishUtterance(validSpeech);
          }
        }
      };

      // Keep AudioContext awake if browser suspends it
      this.pollTimer = setInterval(() => {
        if (this.active && this.audioCtx && this.audioCtx.state === "suspended") {
          this.audioCtx.resume().catch(() => {});
        }
      }, 500);

      this._startSpeechPreview();
    }

    _startSpeechPreview() {
      if (this._speechRecDisabled || !this.active || this.recognition) {
        return;
      }
      try {
        const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition;
        if (!SpeechRec) {
          this._speechRecDisabled = true;
          return;
        }
        const rec = new SpeechRec();
        rec.continuous = true;
        rec.interimResults = true;
        rec.lang = "en-US";
        rec.onresult = (event) => {
          if (!this.active || !this.onInterimText) return;
          let latest = "";
          for (let i = Math.max(0, event.results.length - 2); i < event.results.length; i += 1) {
            latest += " " + event.results[i][0].transcript;
          }
          const clean = latest.trim();
          if (clean) {
            this.onInterimText(clean);
          }
        };
        rec.onerror = (event) => {
          const code = event && event.error;
          if (code === "network" || code === "not-allowed" || code === "service-not-allowed") {
            this._speechRecDisabled = true;
            this._stopSpeechPreview();
          }
        };
        rec.onend = () => {
          this.recognition = null;
          if (this.active && !this._speechRecDisabled) {
            setTimeout(() => this._startSpeechPreview(), 250);
          }
        };
        rec.start();
        this.recognition = rec;
      } catch (_) {
        this._speechRecDisabled = true;
        this.recognition = null;
      }
    }

    _stopSpeechPreview() {
      if (this.recognition) {
        try {
          this.recognition.onresult = null;
          this.recognition.onend = null;
          this.recognition.onerror = null;
          this.recognition.stop();
        } catch (_) {}
        this.recognition = null;
      }
    }

    _beginUtterance(now) {
      if (!this.active || this.speaking) {
        return;
      }
      this.speaking = true;
      this.utteranceDuringTts = Boolean(this.isAgentSpeaking());
      this.utteranceStartAt = now;
      this.lastVoiceAt = now;
      this.activeSpeechTicks = 1;
      this.utteranceChunks = this.preRollChunks.slice();
      this.preRollChunks = [];
      this.preRollSamples = 0;
      if (this.onSpeechStart) {
        this.onSpeechStart();
      }
    }

    _finishUtterance(emitClip) {
      if (!this.speaking) {
        return;
      }
      this.speaking = false;
      const duringTts = Boolean(this.utteranceDuringTts);
      this.utteranceDuringTts = false;
      const chunks = this.utteranceChunks;
      this.utteranceChunks = [];
      if (!emitClip || !this.audioCtx) {
        if (this.onSpeechEnd) this.onSpeechEnd(null);
        return;
      }
      const audio_b64 = encodeWav16kBase64(chunks, this.audioCtx.sampleRate);
      if (!audio_b64) {
        if (this.onSpeechEnd) this.onSpeechEnd(null);
        return;
      }
      if (this.onSpeechEnd) {
        this.onSpeechEnd({
          audio_b64,
          mime_type: "audio/wav",
          transcript: "",
          fromVad: true,
          duringTts,
        });
      }
    }

    stop() {
      this.active = false;
      this.speaking = false;
      this._stopSpeechPreview();
      if (this.pollTimer !== null) {
        clearInterval(this.pollTimer);
        this.pollTimer = null;
      }
      this.utteranceChunks = [];
      this.preRollChunks = [];
      this.preRollSamples = 0;
      if (this.processor) {
        try {
          this.processor.onaudioprocess = null;
          this.processor.disconnect();
        } catch (_) {}
        this.processor = null;
      }
      if (this.muteGain) {
        try {
          this.muteGain.disconnect();
        } catch (_) {}
        this.muteGain = null;
      }
      if (this.audioCtx) {
        try {
          this.audioCtx.close();
        } catch (_) {}
        this.audioCtx = null;
      }
      this.analyser = null;
      if (this.stream) {
        this.stream.getTracks().forEach((t) => {
          try {
            t.stop();
          } catch (_) {}
        });
        this.stream = null;
      }
    }
  }

  let _ttsBusyUntil = 0;
  let _ttsCooldownUntil = 0;
  let _ttsActiveCount = 0;
  let _ttsRate = 1.05;
  let _ttsVoicePreset = "natural";
  let _ttsVoiceUri = "";
  let _onSpeakingChange = null;
  let _ttsEpoch = 0;
  let _audioQueue = [];
  let _ttsQueueProcessing = false;
  let _activeAudio = null;
  let _activeAudioUrl = null;
  let _activeTtsController = null;
  let _audioPlaying = false;

  function setTtsRate(rate) {
    const num = Number(rate);
    if (Number.isFinite(num)) {
      _ttsRate = Math.max(0.75, Math.min(1.6, num));
    }
    return _ttsRate;
  }

  function getTtsRate() {
    return _ttsRate;
  }

  function setTtsVoicePreset(preset) {
    if (preset === "natural" || preset === "browser") {
      _ttsVoicePreset = preset;
    } else if (preset === "teto") {
      _ttsVoicePreset = "natural";
    }
    return _ttsVoicePreset;
  }

  function getTtsVoicePreset() {
    return _ttsVoicePreset;
  }

  function setTtsVoiceUri(uri) {
    _ttsVoiceUri = String(uri || "");
    return _ttsVoiceUri;
  }

  function getTtsVoiceUri() {
    return _ttsVoiceUri;
  }

  function setOnSpeakingChange(cb) {
    _onSpeakingChange = typeof cb === "function" ? cb : null;
  }

  function getAvailableVoices() {
    if (!("speechSynthesis" in global) || typeof global.speechSynthesis.getVoices !== "function") {
      return [];
    }
    try {
      return global.speechSynthesis.getVoices() || [];
    } catch (_) {
      return [];
    }
  }

  function _pickUtteranceVoice() {
    const voices = getAvailableVoices();
    if (!voices.length) return null;
    if (_ttsVoiceUri) {
      const exact = voices.find((v) => v.voiceURI === _ttsVoiceUri || v.name === _ttsVoiceUri);
      if (exact) return exact;
    }
    return null;
  }

  function _configureUtterance(utterance) {
    const voice = _pickUtteranceVoice();
    if (voice) {
      utterance.voice = voice;
    }
    utterance.pitch = 1.0;
    utterance.rate = _ttsRate;
  }

  function _trackUtterance(utterance, text) {
    const words = String(text || "").trim().split(/\s+/).filter(Boolean).length;
    const maxMs = Math.min(10000, Math.max(2000, words * 450 + 1200));
    _ttsActiveCount += 1;
    _ttsBusyUntil = Math.max(_ttsBusyUntil, Date.now() + maxMs);
    if (_onSpeakingChange) _onSpeakingChange(true);
    let settled = false;
    const done = () => {
      if (settled) return;
      settled = true;
      _ttsActiveCount = Math.max(0, _ttsActiveCount - 1);
      if (_ttsActiveCount === 0) {
        _ttsBusyUntil = 0;
        _ttsCooldownUntil = Date.now() + 700;
        if (_onSpeakingChange) _onSpeakingChange(false);
      }
    };
    utterance.onend = done;
    utterance.onerror = done;
  }

  function _speakBrowserFallback(text) {
    if (!("speechSynthesis" in global) || !text) return;
    try {
      const utterance = new SpeechSynthesisUtterance(String(text));
      _configureUtterance(utterance);
      _trackUtterance(utterance, text);
      global.speechSynthesis.speak(utterance);
    } catch (_) {}
  }

  function _cleanupActiveAudio() {
    if (_activeAudio) {
      try {
        _activeAudio.onended = null;
        _activeAudio.onerror = null;
        _activeAudio.pause();
        _activeAudio.src = "";
      } catch (_) {}
      _activeAudio = null;
    }
    if (_activeAudioUrl) {
      try {
        URL.revokeObjectURL(_activeAudioUrl);
      } catch (_) {}
      _activeAudioUrl = null;
    }
    _audioPlaying = false;
  }

  async function _playBlobAudio(blob, epoch) {
    if (epoch !== _ttsEpoch || !blob || blob.size === 0) {
      return;
    }
    _cleanupActiveAudio();
    const url = URL.createObjectURL(blob);
    _activeAudioUrl = url;
    const audio = new Audio(url);
    _activeAudio = audio;
    _audioPlaying = true;
    if (_onSpeakingChange) _onSpeakingChange(true);

    await new Promise((resolve) => {
      let settled = false;
      const finish = () => {
        if (settled) return;
        settled = true;
        _cleanupActiveAudio();
        _ttsCooldownUntil = Date.now() + 700;
        if (_onSpeakingChange) _onSpeakingChange(false);
        resolve();
      };
      audio.onended = finish;
      audio.onerror = finish;
      const playPromise = audio.play();
      if (playPromise && typeof playPromise.catch === "function") {
        playPromise.catch(finish);
      }
    });
  }

  async function _drainAudioQueue() {
    if (_ttsQueueProcessing) {
      return;
    }
    _ttsQueueProcessing = true;
    if (_onSpeakingChange) _onSpeakingChange(true);
    try {
      while (_audioQueue.length > 0) {
        const item = _audioQueue.shift();
        if (!item || item.epoch !== _ttsEpoch) {
          continue;
        }
        if (_ttsVoicePreset === "browser") {
          _speakBrowserFallback(item.text);
          continue;
        }
        const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
        _activeTtsController = controller;
        try {
          const res = await fetch("/api/tts", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: item.text,
              preset: "natural",
              rate: _ttsRate,
            }),
            signal: controller ? controller.signal : undefined,
          });
          _activeTtsController = null;
          if (item.epoch !== _ttsEpoch) {
            continue;
          }
          if (!res.ok) {
            throw new Error(`TTS HTTP ${res.status}`);
          }
          const blob = await res.blob();
          await _playBlobAudio(blob, item.epoch);
        } catch (err) {
          _activeTtsController = null;
          if (item.epoch === _ttsEpoch && !(err && err.name === "AbortError")) {
            _speakBrowserFallback(item.text);
          }
        }
      }
    } finally {
      _ttsQueueProcessing = false;
      if (!isSpeaking() && _onSpeakingChange) {
        _onSpeakingChange(false);
      }
    }
  }

  function isSpeaking() {
    const browserSpeaking =
      "speechSynthesis" in global &&
      Boolean(global.speechSynthesis.speaking || global.speechSynthesis.pending);
    if (
      _audioPlaying ||
      _ttsQueueProcessing ||
      browserSpeaking ||
      (_ttsActiveCount > 0 && Date.now() < _ttsBusyUntil)
    ) {
      return true;
    }
    _ttsActiveCount = 0;
    _ttsBusyUntil = 0;
    return false;
  }

  function isInPostTtsCooldown() {
    return !isSpeaking() && Date.now() < _ttsCooldownUntil;
  }

  /**
   * Stop any currently speaking TTS output.
   */
  function stopSpeaking() {
    _ttsEpoch += 1;
    _audioQueue = [];
    if (_activeTtsController) {
      try {
        _activeTtsController.abort();
      } catch (_) {}
      _activeTtsController = null;
    }
    _cleanupActiveAudio();
    _ttsActiveCount = 0;
    _ttsBusyUntil = 0;
    _ttsCooldownUntil = Date.now() + 450;
    if ("speechSynthesis" in global) {
      try {
        global.speechSynthesis.cancel();
      } catch (_) {
        // Ignore
      }
    }
    if (_onSpeakingChange) _onSpeakingChange(false);
  }

  /**
   * Speak text using neural Teto/Natural TTS with browser speechSynthesis fallback.
   */
  function speakText(text, enabled) {
    if (!enabled || !text) {
      return;
    }
    stopSpeaking();
    const clean = String(text).trim();
    if (!clean) return;
    if (_ttsVoicePreset === "browser") {
      _speakBrowserFallback(clean);
      return;
    }
    _audioQueue.push({ text: clean, epoch: _ttsEpoch });
    _drainAudioQueue();
  }

  /**
   * Queue a streamed sentence without canceling prior chunks of the same reply.
   */
  function speakChunk(text, enabled) {
    if (!enabled || !text) {
      return;
    }
    const clean = String(text).trim();
    if (!clean) return;
    if (_ttsVoicePreset === "browser") {
      _speakBrowserFallback(clean);
      return;
    }
    _audioQueue.push({ text: clean, epoch: _ttsEpoch });
    _drainAudioQueue();
  }

  async function startScreenShare(videoEl) {
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getDisplayMedia !== "function") {
      throw new Error("Screen sharing is unavailable in this browser.");
    }
    const stream = await navigator.mediaDevices.getDisplayMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    });
    if (videoEl) {
      videoEl.playsInline = true;
      videoEl.muted = true;
      videoEl.srcObject = stream;
      await videoEl.play();
    }
    return stream;
  }

  global.ParallaxMedia = {
    captureAndDownscaleFromVideo,
    captureBlobFromVideo,
    captureAndDownscaleFromFile,
    startCamera,
    stopCamera,
    startScreenShare,
    AudioRecorder,
    VoiceActivityDetector,
    speakText,
    speakChunk,
    stopSpeaking,
    isSpeaking,
    isInPostTtsCooldown,
    setTtsRate,
    getTtsRate,
    setTtsVoicePreset,
    getTtsVoicePreset,
    setTtsVoiceUri,
    getTtsVoiceUri,
    getAvailableVoices,
    setOnSpeakingChange,
  };
})(window);
