import { Citation, VoiceState } from "../types";

export interface VoiceCallbacks {
  onStateChange: (state: VoiceState) => void;
  onMicLevel: (level: number) => void;
  onUserTranscript: (text: string) => void;
  onAssistantDelta: (delta: string) => void;
  onAssistantDone: (fullText: string) => void;
  onToolStarted: (payload: {
    call_id: string;
    tool: string;
    arguments: Record<string, unknown>;
  }) => void;
  onToolCompleted: (payload: {
    call_id: string;
    tool: string;
    arguments: Record<string, unknown>;
    status: "ok" | "error";
    duration_ms: number;
    summary: string;
    result: unknown;
  }) => void;
  onCitations: (citations: Citation[]) => void;
  onError: (message: string) => void;
}

function arrayBufferToBase64(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToInt16Array(base64: string): Int16Array {
  const binary = atob(base64);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new Int16Array(bytes.buffer);
}

export class VoiceLiveEngine {
  private ws: WebSocket | null = null;
  private recordCtx: AudioContext | null = null;
  private playCtx: AudioContext | null = null;
  private mediaStream: MediaStream | null = null;
  private playbackNode: AudioWorkletNode | null = null;
  private muted = false;
  private assistantTranscriptBuf = "";
  private cb: VoiceCallbacks;

  constructor(callbacks: VoiceCallbacks) {
    this.cb = callbacks;
  }

  public isActive(): boolean {
    return this.ws !== null && this.ws.readyState === WebSocket.OPEN;
  }

  public setMuted(mute: boolean): void {
    this.muted = mute;
  }

  public async start(voice: string): Promise<void> {
    this.cb.onStateChange("connecting");

    try {
      this.mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 24000,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      this.cb.onStateChange("idle");
      this.cb.onError(
        `Microphone access denied or unavailable: ${err instanceof Error ? err.message : String(err)}`
      );
      return;
    }

    try {
      // Playback AudioContext at 24kHz
      this.playCtx = new AudioContext({ sampleRate: 24000 });
      await this.playCtx.audioWorklet.addModule("/audio-playback-worklet.js");
      this.playbackNode = new AudioWorkletNode(this.playCtx, "audio-playback-worklet");
      this.playbackNode.connect(this.playCtx.destination);

      // Capture AudioContext at 24kHz
      this.recordCtx = new AudioContext({ sampleRate: 24000 });
      await this.recordCtx.audioWorklet.addModule("/audio-processor-worklet.js");
      const source = this.recordCtx.createMediaStreamSource(this.mediaStream);
      const recorderNode = new AudioWorkletNode(this.recordCtx, "audio-recorder-worklet");
      source.connect(recorderNode);

      const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
      const wsUrl = `${protocol}//${window.location.host}/realtime?voice=${encodeURIComponent(voice)}`;
      const ws = new WebSocket(wsUrl);
      this.ws = ws;

      recorderNode.port.onmessage = (event) => {
        const { pcm16, rms } = event.data as { pcm16: ArrayBuffer; rms: number };
        this.cb.onMicLevel(this.muted ? 0 : Math.min(1, rms * 6));
        if (!this.muted && ws.readyState === WebSocket.OPEN) {
          ws.send(
            JSON.stringify({
              type: "input_audio_buffer.append",
              audio: arrayBufferToBase64(pcm16),
            })
          );
        }
      };

      ws.onmessage = (ev) => this.handleServerEvent(ev.data);
      ws.onerror = () => {
        this.cb.onError("WebSocket connection error while connecting to Foundry Voice Live.");
      };
      ws.onclose = () => {
        this.cleanup();
      };
    } catch (err) {
      this.cleanup();
      this.cb.onError(
        `Failed to initialize voice session: ${err instanceof Error ? err.message : String(err)}`
      );
    }
  }

  public sendText(text: string): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "extension.send_text", text }));
    }
  }

  public changeVoice(voice: string): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type: "extension.change_voice", voice }));
    }
  }

  public stop(): void {
    if (this.ws) {
      try {
        this.ws.close(1000, "User ended voice session");
      } catch {
        // ignore
      }
    }
    this.cleanup();
  }

  private clearPlayback(): void {
    if (this.playbackNode) {
      this.playbackNode.port.postMessage({ type: "clear" });
    }
  }

  private cleanup(): void {
    this.ws = null;
    this.assistantTranscriptBuf = "";
    this.cb.onMicLevel(0);
    this.cb.onStateChange("idle");

    if (this.mediaStream) {
      this.mediaStream.getTracks().forEach((t) => t.stop());
      this.mediaStream = null;
    }
    if (this.recordCtx) {
      this.recordCtx.close().catch(() => {});
      this.recordCtx = null;
    }
    if (this.playCtx) {
      this.playCtx.close().catch(() => {});
      this.playCtx = null;
    }
    this.playbackNode = null;
  }

  private handleServerEvent(raw: string): void {
    let msg: Record<string, unknown>;
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }

    const type = String(msg.type || "");
    switch (type) {
      case "extension.connected":
      case "session.updated":
        this.cb.onStateChange("listening");
        break;

      case "input_audio_buffer.speech_started":
        // Immediate barge-in interruption
        this.clearPlayback();
        this.cb.onStateChange("user-speaking");
        break;

      case "input_audio_buffer.speech_stopped":
        this.cb.onStateChange("listening");
        break;

      case "conversation.item.input_audio_transcription.completed": {
        const transcript = String(msg.transcript || "").trim();
        if (transcript) {
          this.cb.onUserTranscript(transcript);
        }
        break;
      }

      case "response.audio.delta": {
        const b64 = String(msg.delta || "");
        if (b64 && this.playbackNode) {
          this.cb.onStateChange("assistant-speaking");
          const pcm = base64ToInt16Array(b64);
          this.playbackNode.port.postMessage(pcm, [pcm.buffer]);
        }
        break;
      }

      case "response.audio_transcript.delta":
      case "response.text.delta": {
        const delta = String(msg.delta || "");
        if (delta) {
          this.assistantTranscriptBuf += delta;
          this.cb.onAssistantDelta(this.assistantTranscriptBuf);
        }
        break;
      }

      case "response.audio_transcript.done": {
        const text = String(msg.transcript || this.assistantTranscriptBuf).trim();
        this.assistantTranscriptBuf = "";
        if (text) {
          this.cb.onAssistantDone(text);
        }
        break;
      }

      case "response.done":
        if (this.assistantTranscriptBuf.trim()) {
          this.cb.onAssistantDone(this.assistantTranscriptBuf.trim());
          this.assistantTranscriptBuf = "";
        }
        this.cb.onStateChange("listening");
        break;

      case "extension.tool_call.started":
        this.cb.onStateChange("tool-running");
        this.cb.onToolStarted({
          call_id: String(msg.call_id || ""),
          tool: String(msg.tool || ""),
          arguments: (msg.arguments as Record<string, unknown>) || {},
        });
        break;

      case "extension.tool_call.completed":
        this.cb.onToolCompleted({
          call_id: String(msg.call_id || ""),
          tool: String(msg.tool || ""),
          arguments: (msg.arguments as Record<string, unknown>) || {},
          status: msg.status === "error" ? "error" : "ok",
          duration_ms: Number(msg.duration_ms || 0),
          summary: String(msg.summary || ""),
          result: msg.result,
        });
        break;

      case "extension.citations":
        if (Array.isArray(msg.citations)) {
          this.cb.onCitations(msg.citations as Citation[]);
        }
        break;

      case "extension.error":
        this.cb.onError(String(msg.message || "Voice Live error"));
        break;

      case "error": {
        const errObj = msg.error as { message?: string } | undefined;
        this.cb.onError(errObj?.message || "Voice Live server returned an error.");
        break;
      }
    }
  }
}
