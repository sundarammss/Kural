// 80 ms packets of 16 kHz mono audio.
class DictationPCM extends AudioWorkletProcessor {
  samples = new Int16Array(1280);
  offset = 0;
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (const x of channel) {
      this.samples[this.offset++] = Math.max(
        -32768,
        Math.min(32767, x * 32768),
      );
      if (this.offset === this.samples.length) {
        this.port.postMessage(this.samples.buffer);
        this.offset = 0;
      }
    }
    return true;
  }
}
registerProcessor("dictation-pcm", DictationPCM);
