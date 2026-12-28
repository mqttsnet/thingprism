/** Two soft notes for what happens while ThingPrism is in front: there the system plays nothing for us. */

let context: AudioContext | undefined

export function chime(): void {
  try {
    context ??= new AudioContext()
    void context.resume()
    const start = context.currentTime + 0.02
    ;[880, 1174.7].forEach((frequency, index) => note(context!, frequency, start + index * 0.13))
  } catch {
    // No sound device, or the browser allows none before the first click.
  }
}

function note(audio: AudioContext, frequency: number, at: number): void {
  const tone = audio.createOscillator()
  const volume = audio.createGain()
  tone.frequency.value = frequency
  volume.gain.setValueAtTime(0, at)
  volume.gain.linearRampToValueAtTime(0.12, at + 0.012)
  volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.42)
  tone.connect(volume).connect(audio.destination)
  tone.start(at)
  tone.stop(at + 0.45)
}
