// Microphone capture (16 kHz PCM16 mono) and playback (24 kHz PCM16) for Gemini Live.

const WORKLET = `
class Capture extends AudioWorkletProcessor {
  constructor() { super(); this.buf = []; this.pos = 0; this.ratio = sampleRate / 16000; this.acc = 0; this.n = 0; }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.n++; this.pos++;
      if (this.pos >= this.ratio) {
        this.pos -= this.ratio;
        this.buf.push(this.acc / this.n); this.acc = 0; this.n = 0;
        if (this.buf.length >= 1600) {
          const out = new Int16Array(this.buf.length);
          for (let k = 0; k < out.length; k++) out[k] = Math.max(-1, Math.min(1, this.buf[k])) * 32767;
          this.port.postMessage(out.buffer, [out.buffer]);
          this.buf = [];
        }
      }
    }
    return true;
  }
}
registerProcessor("fp-capture", Capture);
`;

export class MicCapture {
  ctx?: AudioContext;
  stream?: MediaStream;
  analyser?: AnalyserNode;
  muted = false;

  /** Throws a user-presentable Error if permission is denied / no device. */
  async start(onChunk: (b: ArrayBuffer) => void) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("This browser does not support microphone capture (HTTPS required).");
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch (e) {
      const n = (e as DOMException).name;
      if (n === "NotAllowedError" || n === "SecurityError") throw new Error("Microphone permission was denied. Allow microphone access in your browser settings and retry.");
      if (n === "NotFoundError") throw new Error("No microphone was found on this device.");
      throw new Error(`Could not open the microphone (${n}).`);
    }
    this.ctx = new AudioContext();
    const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
    await this.ctx.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 256;
    const node = new AudioWorkletNode(this.ctx, "fp-capture");
    node.port.onmessage = (e) => { if (!this.muted) onChunk(e.data as ArrayBuffer); };
    src.connect(this.analyser);
    src.connect(node);
  }

  setMuted(m: boolean) { this.muted = m; this.stream?.getAudioTracks().forEach((t) => (t.enabled = !m)); }

  stop() {
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    this.ctx = undefined; this.stream = undefined; this.analyser = undefined;
  }
}

export class Player {
  ctx = new AudioContext({ sampleRate: 24000 });
  analyser = this.ctx.createAnalyser();
  next = 0;
  sources = new Set<AudioBufferSourceNode>();

  constructor() { this.analyser.fftSize = 256; this.analyser.connect(this.ctx.destination); }

  play(pcm: ArrayBuffer) {
    if (this.ctx.state === "suspended") void this.ctx.resume();
    const i16 = new Int16Array(pcm.byteLength & ~1 ? pcm.slice(0, pcm.byteLength & ~1) : pcm);
    const f = new Float32Array(i16.length);
    for (let i = 0; i < i16.length; i++) f[i] = i16[i] / 32768;
    const buf = this.ctx.createBuffer(1, f.length, 24000);
    buf.copyToChannel(f, 0);
    const s = this.ctx.createBufferSource();
    s.buffer = buf;
    s.connect(this.analyser);
    this.next = Math.max(this.next, this.ctx.currentTime + 0.02);
    s.start(this.next);
    this.next += buf.duration;
    this.sources.add(s);
    s.onended = () => this.sources.delete(s);
  }

  /** Barge-in: drop everything queued. */
  interrupt() {
    this.sources.forEach((s) => { try { s.stop(); } catch { /* already stopped */ } });
    this.sources.clear();
    this.next = 0;
  }

  get speaking() { return this.sources.size > 0; }
  close() { this.interrupt(); void this.ctx.close(); }
}
