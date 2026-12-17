class AudioRecorderWorklet extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = [];
    this.chunkSize = 2400; // 100ms at 24kHz
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0]) {
      return true;
    }
    const samples = input[0];
    let sumSq = 0;
    for (let i = 0; i < samples.length; i++) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      sumSq += s * s;
      this.buffer.push(s < 0 ? s * 0x8000 : s * 0x7fff);
    }

    if (this.buffer.length >= this.chunkSize) {
      const int16 = new Int16Array(this.buffer.splice(0, this.chunkSize));
      const rms = Math.sqrt(sumSq / samples.length);
      this.port.postMessage({ pcm16: int16.buffer, rms }, [int16.buffer]);
    }
    return true;
  }
}

registerProcessor("audio-recorder-worklet", AudioRecorderWorklet);
