class AudioPlaybackWorklet extends AudioWorkletProcessor {
  constructor() {
    super();
    this.queue = [];
    this.current = null;
    this.offset = 0;

    this.port.onmessage = (event) => {
      if (event.data === null || event.data?.type === "clear") {
        this.queue = [];
        this.current = null;
        this.offset = 0;
        return;
      }
      if (event.data instanceof Int16Array) {
        this.queue.push(event.data);
      } else if (event.data?.pcm16) {
        this.queue.push(new Int16Array(event.data.pcm16));
      }
    };
  }

  process(_inputs, outputs) {
    const output = outputs[0]?.[0];
    if (!output) return true;

    let i = 0;
    while (i < output.length) {
      if (!this.current || this.offset >= this.current.length) {
        this.current = this.queue.shift() || null;
        this.offset = 0;
        if (!this.current) {
          output.fill(0, i);
          break;
        }
      }
      const remaining = this.current.length - this.offset;
      const toCopy = Math.min(remaining, output.length - i);
      for (let j = 0; j < toCopy; j++) {
        output[i + j] = this.current[this.offset + j] / 0x8000;
      }
      i += toCopy;
      this.offset += toCopy;
    }
    return true;
  }
}

registerProcessor("audio-playback-worklet", AudioPlaybackWorklet);
