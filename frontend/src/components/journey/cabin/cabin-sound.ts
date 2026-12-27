const LOUD = 0.5;
const NOISE_SECONDS = 7;

/** Noise that is stronger in the low notes, without a click where it starts again. */
function rumble(context: AudioContext): AudioBuffer {
  const { sampleRate } = context, length = NOISE_SECONDS * sampleRate, blend = sampleRate;
  const buffer = context.createBuffer(2, length, sampleRate);
  for (let side = 0; side < 2; side++) {
    const raw = new Float32Array(length + blend), out = buffer.getChannelData(side);
    let low = 0;
    for (let i = 0; i < raw.length; i++) {
      low = (low + 0.02 * (Math.random() * 2 - 1)) / 1.02;
      raw[i] = low * 3.2;
    }
    for (let i = 0; i < length; i++) {
      const t = Math.min(1, i / blend);
      out[i] = (raw[i] ?? 0) * Math.sqrt(t) + (i < blend ? (raw[length + i] ?? 0) * Math.sqrt(1 - t) : 0);
    }
  }
  return buffer;
}

/** The hum of a cabin, and open wind outside. The browser makes both; nothing is downloaded. Starts only after a click. */
export class CabinSound {
  private context: AudioContext | null = null;
  private volume: GainNode | null = null;
  private walls: BiquadFilterNode | null = null;
  private wind: GainNode | null = null;
  private outside = 0;

  setOn(on: boolean): void {
    if (on && !this.context) this.build();
    const { context, volume } = this;
    if (!context || !volume) return;
    if (on) void context.resume();
    volume.gain.setTargetAtTime(on ? LOUD : 0, context.currentTime, on ? 0.7 : 0.15);
  }

  /** 0 in the seat, 1 outside. */
  set(outside: number): void {
    if (Math.abs(outside - this.outside) < 0.004) return;
    this.outside = outside;
    const { context, walls, wind } = this;
    if (!context || !walls || !wind) return;
    walls.frequency.setTargetAtTime(this.cut, context.currentTime, 0.12);
    wind.gain.setTargetAtTime(outside * 0.3, context.currentTime, 0.2);
  }

  dispose(): void {
    void this.context?.close();
    this.context = null;
  }

  private get cut(): number {
    return 210 * Math.pow(1500 / 210, this.outside);
  }

  private build(): void {
    const context = (this.context = new AudioContext()), noise = rumble(context);
    const volume = (this.volume = context.createGain()), walls = (this.walls = context.createBiquadFilter()), wind = (this.wind = context.createGain());
    volume.gain.value = 0;
    volume.connect(context.destination);
    walls.type = "lowpass";
    walls.frequency.value = this.cut;
    walls.connect(volume);
    const from = (rate: number) => {
      const source = context.createBufferSource();
      Object.assign(source, { buffer: noise, loop: true });
      source.playbackRate.value = rate;
      source.start();
      return source;
    };
    from(1).connect(walls);
    // Two quiet engines, a little apart, so that they beat slowly.
    for (const pitch of [87, 87.6]) {
      const engine = context.createOscillator(), quiet = context.createGain();
      engine.frequency.value = pitch;
      quiet.gain.value = 0.05;
      engine.connect(quiet).connect(walls);
      engine.start();
    }
    // Wind comes in gusts.
    const band = context.createBiquadFilter(), gust = context.createGain(), slow = context.createOscillator(), depth = context.createGain();
    Object.assign(band, { type: "bandpass" });
    band.frequency.value = 620;
    band.Q.value = 0.6;
    slow.frequency.value = 0.13;
    depth.gain.value = 0.35;
    gust.gain.value = 0.9;
    slow.connect(depth).connect(gust.gain);
    slow.start();
    wind.gain.value = this.outside * 0.3;
    from(2.3).connect(band).connect(gust).connect(wind).connect(volume);
  }
}
