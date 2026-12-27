// Intimate procedural felt-piano rendition of Debussy's Clair de Lune (Suite bergamasque, Db major, 9/8)
// plus whisper-quiet Giverny breeze / evening pond ambience. Pure Web Audio API, zero external assets.

const NOTE_SEMITONES = { C: 0, D: 2, E: 4, F: 5, G: 7, A: 9, B: 11 };

function toMidi(note) {
  if (typeof note === 'number') return note;
  const m = /^([A-G])([b#]?)(-?\d)$/.exec(note);
  if (!m) return 60;
  let p = NOTE_SEMITONES[m[1]];
  if (m[2] === 'b') p -= 1;
  if (m[2] === '#') p += 1;
  return 12 * (Number(m[3]) + 1) + p;
}

function midiToFreq(midi) {
  return 440 * Math.pow(2, (midi - 69) / 12);
}

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

function smoothstep(a, b, x) {
  const t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
}

function createRng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Lush harmonic beds: Dbmaj9, Fm7, Eb7sus, GbM9, Bbm9 (bass octaves support small speakers).
const HARMONY = {
  Dbmaj9: { bass: ['Db2', 'Ab2', 'Db3'], pad: ['F3', 'Ab3', 'C4'] },
  Fm7: { bass: ['F2', 'C3', 'F3'], pad: ['Ab3', 'C4', 'Eb4'] },
  Eb7sus: { bass: ['Eb2', 'Bb2', 'Eb3'], pad: ['Ab3', 'Bb3', 'Db4', 'F4'] },
  GbM9: { bass: ['Gb2', 'Db3', 'Gb3'], pad: ['Bb3', 'Db4', 'F4'] },
  Bbm9: { bass: ['Bb1', 'F2', 'Bb2'], pad: ['Db3', 'Ab3', 'C4'] },
};

const TOTAL_BARS = 24;
const TOTAL_EIGHTHS = TOTAL_BARS * 9;

// Eighth-note base durations (seconds): Andante tres expressif -> Un poco mosso -> calm return.
const BAR_EIGHTH_SEC = [
  0.366, 0.352, 0.35, 0.348, 0.342, 0.34, 0.336, 0.34, 0.345, 0.34, 0.338, 0.336, 0.338, 0.358,
  0.268, 0.26, 0.256, 0.262, 0.27, 0.278,
  0.33, 0.338, 0.352, 0.372,
];

function buildTimeline() {
  const durations = new Float64Array(TOTAL_EIGHTHS);
  const times = new Float64Array(TOTAL_EIGHTHS + 1);
  for (let i = 0; i < TOTAL_EIGHTHS; i += 1) {
    const bar = Math.floor(i / 9);
    const local = (i % 9) / 9;
    const nextBar = Math.min(TOTAL_BARS - 1, bar + 1);
    const blend = smoothstep(0, 1, local);
    let eighth = BAR_EIGHTH_SEC[bar] * (1 - blend) + BAR_EIGHTH_SEC[nextBar] * blend;
    // Breathing phrase arch plus delicate tenuto/ritardando at phrase endings.
    eighth *= 1 + 0.034 * Math.cos(local * Math.PI * 2 - 0.8);
    if ((bar === 13 || bar === 19 || bar === 23) && i % 9 >= 6) eighth *= 1.075;
    durations[i] = eighth;
    times[i + 1] = times[i] + eighth;
  }
  const toSeconds = (pos) => {
    const p = clamp(pos, 0, TOTAL_EIGHTHS);
    const i = Math.min(TOTAL_EIGHTHS - 1, Math.floor(p));
    return times[i] + (p - i) * durations[i];
  };
  return { toSeconds, loopDuration: times[TOTAL_EIGHTHS] };
}

function composeScore() {
  const raw = [];
  const add = (bar, offset, notes, dur, vel, opts = {}) => {
    const list = (Array.isArray(notes) ? notes : [notes]).map(toMidi);
    raw.push({
      pos: bar * 9 + offset,
      notes: list,
      durEighths: dur,
      vel: clamp(vel, 0.12, 0.72),
      roll: opts.roll !== undefined ? opts.roll : list.length > 1 ? 0.013 : 0,
      pad: opts.pad ? 1 : 0,
    });
  };
  const bass = (bar, notes, offset = 0, dur = 8.6, vel = 0.195) => add(bar, offset, notes, dur, vel, { roll: 0.036, pad: 1 });
  const pad = (bar, notes, offset = 0.25, dur = 8, vel = 0.145) => add(bar, offset, notes, dur, vel, { roll: 0.052, pad: 1 });
  const bed = (bar, chord, vel = 0.195) => {
    bass(bar, HARMONY[chord].bass, 0.06, 8.6, vel);
    pad(bar, HARMONY[chord].pad, 0.28, 7.9, vel * 0.75);
  };

  // Section A: authentic opening mm. 1-14 in Db major 9/8 (descending parallel thirds & inner pedals).
  bass(0, HARMONY.Dbmaj9.bass, 0.04, 8.8, 0.2);
  pad(0, HARMONY.Dbmaj9.pad, 0.4, 7.8, 0.15);
  add(0, 1, ['F4', 'Ab4'], 3.5, 0.32);
  add(0, 2, ['F5', 'Ab5'], 5, 0.43, { roll: 0.018 });
  add(0, 6, ['Db5', 'F5'], 5.2, 0.39, { roll: 0.018 });

  bed(1, 'Fm7', 0.2);
  add(1, 0, ['Db5', 'F5'], 2.5, 0.4);
  add(1, 1, ['C5', 'Eb5'], 2.2, 0.35);
  add(1, 2, ['Db5', 'F5'], 2.2, 0.38);
  add(1, 3, ['C5', 'Eb5'], 6.4, 0.33, { roll: 0.018 });

  bass(2, HARMONY.Eb7sus.bass, 0, 6.2, 0.2);
  pad(2, ['Ab3', 'Bb3', 'Db4'], 0.25, 5.8, 0.145);
  bass(2, ['F2', 'C3'], 6, 3.2, 0.18);
  pad(2, ['Ab3', 'C4'], 6.2, 3, 0.14);
  add(2, 0, ['C5', 'Eb5'], 1.4, 0.36);
  add(2, 1, ['Bb4', 'Db5'], 1.4, 0.32);
  add(2, 2, ['C5', 'Eb5'], 1.6, 0.35);
  add(2, 3, 'Bb4', 6, 0.23);
  add(2, 3, 'Db5', 1.6, 0.34);
  add(2, 4.5, 'F5', 1.6, 0.39);
  add(2, 6, 'F5', 1.6, 0.36);
  add(2, 7.5, 'Db5', 2.2, 0.32);

  bed(3, 'Bbm9', 0.2);
  add(3, 0, ['Bb4', 'Db5'], 1.3, 0.35);
  add(3, 1, ['Ab4', 'C5'], 1.4, 0.32);
  add(3, 2, ['Bb4', 'Db5'], 1.4, 0.34);
  add(3, 3, ['Ab4', 'C5'], 6, 0.31, { roll: 0.018 });

  bed(4, 'GbM9', 0.2);
  add(4, 0, 'Gb4', 6, 0.21);
  add(4, 6, 'Gb4', 3, 0.19);
  const m5 = ['C5', 'Bb4', 'C5', 'Bb4', 'Eb5', 'Bb4', 'Ab4', 'Bb4', 'Ab4'];
  const m5v = [0.33, 0.3, 0.32, 0.3, 0.37, 0.28, 0.3, 0.27, 0.29];
  m5.forEach((n, i) => add(4, i, n, i === 8 ? 2.4 : i === 4 ? 1.4 : 1, m5v[i]));

  bass(5, ['Db2', 'Ab2'], 0, 4.6, 0.19);
  pad(5, ['F3', 'Ab3', 'Db4'], 0.2, 4.4, 0.14);
  bass(5, ['F2', 'C3'], 6, 3.2, 0.19);
  pad(5, ['Ab3', 'C4'], 6.2, 3, 0.135);
  add(5, 0, 'Eb4', 6, 0.2);
  add(5, 6, 'C4', 3, 0.19);
  [['Ab4', 0, 1, 0.32], ['Gb4', 1, 1, 0.28], ['Ab4', 2, 1, 0.31], ['Gb4', 3, 3, 0.29], ['F4', 6, 4, 0.32]]
    .forEach(([n, o, d, v]) => add(5, o, n, d, v));

  bass(6, ['Bb2', 'F3'], 0, 6.2, 0.19);
  pad(6, ['Db4', 'Ab4'], 0.25, 5.8, 0.135);
  bass(6, ['Gb2', 'Db3'], 6, 3.2, 0.18);
  pad(6, ['Bb3', 'F4'], 6.2, 3, 0.13);
  add(6, 0, 'Db4', 6, 0.21);
  add(6, 6, 'Db4', 3, 0.2);
  const m7 = ['F4', 'F4', 'Gb4', 'F4', 'Bb4', 'F4', 'Eb4', 'F4', 'Eb4'];
  const m7v = [0.3, 0.27, 0.3, 0.29, 0.34, 0.27, 0.29, 0.27, 0.28];
  m7.forEach((n, i) => add(6, i, n, i === 8 ? 2 : 1, m7v[i]));

  bass(7, HARMONY.Eb7sus.bass, 0, 4.5, 0.19);
  pad(7, ['Ab3', 'Db4'], 0.2, 4.2, 0.14);
  bass(7, ['Db2', 'Ab2', 'Db3'], 4.5, 4.6, 0.2);
  pad(7, ['F3', 'Ab3'], 4.7, 4.2, 0.14);
  add(7, 0, 'Bb3', 6, 0.21);
  add(7, 0, 'Eb4', 1, 0.3);
  add(7, 1, 'Db4', 1, 0.28);
  add(7, 2, 'Eb4', 1, 0.3);
  add(7, 3, 'Db4', 3, 0.29);
  add(7, 6, ['C4', 'F4'], 3.8, 0.29, { roll: 0.02 });

  // Bars 9-14 (m.9-m.14) varied restatement.
  bass(8, HARMONY.Dbmaj9.bass, 0.05, 8.8, 0.2);
  pad(8, HARMONY.Dbmaj9.pad, 0.4, 8, 0.145);
  add(8, 1, ['F4', 'Ab4'], 2, 0.33);
  add(8, 3, ['F5', 'Ab5'], 3.2, 0.44, { roll: 0.018 });
  add(8, 6, ['Db5', 'F5'], 3.8, 0.39, { roll: 0.018 });

  bed(9, 'GbM9', 0.2);
  add(9, 1, ['Gb4', 'Bb4'], 6, 0.19, { pad: 1 });
  add(9, 0, ['Db5', 'F5'], 1.4, 0.39);
  add(9, 1, 'Eb5', 1.2, 0.35);
  add(9, 2, 'F5', 1.2, 0.37);
  add(9, 3, 'Eb5', 5.5, 0.33);

  bass(10, ['F2', 'C3'], 0, 6, 0.2);
  pad(10, HARMONY.Fm7.pad, 0.2, 5.8, 0.14);
  bass(10, ['Db2', 'Ab2'], 6, 3.2, 0.2);
  pad(10, ['F3', 'Ab3'], 6.2, 3, 0.14);
  add(10, 0, 'Eb5', 1.1, 0.35);
  add(10, 1, 'Db5', 1.1, 0.32);
  add(10, 2, 'Eb5', 1.2, 0.34);
  add(10, 3, ['Ab4', 'Db5', 'F5'], 3.2, 0.36, { roll: 0.038 });
  add(10, 6, ['F4', 'Db5', 'F5'], 3.8, 0.33, { roll: 0.038 });

  bass(11, HARMONY.GbM9.bass, 0, 4.6, 0.19);
  pad(11, HARMONY.GbM9.pad, 0.2, 4.3, 0.135);
  bass(11, ['Bb2', 'F3'], 4.5, 4.6, 0.19);
  pad(11, ['Db4', 'F4'], 4.7, 4.2, 0.135);
  add(11, 0, 'F5', 1, 0.35);
  add(11, 1, 'Eb5', 1, 0.32);
  add(11, 2, 'F5', 1, 0.35);
  add(11, 3, 'Eb5', 3, 0.31);
  add(11, 6, ['Bb4', 'Db5'], 4, 0.31);

  bass(12, HARMONY.Bbm9.bass, 0, 6, 0.19);
  pad(12, HARMONY.Bbm9.pad, 0.2, 5.8, 0.135);
  bass(12, ['Ab2', 'Eb3'], 6, 3.2, 0.18);
  pad(12, ['Db4', 'F4'], 6.2, 3, 0.13);
  add(12, 0, ['Db5', 'F5'], 1.2, 0.33);
  add(12, 1, ['C5', 'Eb5'], 1.2, 0.3);
  add(12, 2, ['Bb4', 'Db5'], 1.4, 0.32);
  add(12, 3, ['Bb4', 'Db5'], 1.6, 0.32);
  add(12, 4.5, ['Ab4', 'C5'], 1.6, 0.3);
  add(12, 6, ['F4', 'Ab4'], 3.2, 0.29, { roll: 0.016 });

  bass(13, HARMONY.Eb7sus.bass, 0, 6, 0.19);
  pad(13, ['Ab3', 'Db4'], 0.2, 5.6, 0.135);
  bass(13, ['F2', 'C3'], 6, 3.2, 0.19);
  pad(13, ['Ab3', 'Eb4'], 6.2, 3, 0.135);
  [['F4', 0, 1, 0.3], ['Eb4', 1, 1, 0.28], ['F4', 2, 1, 0.3], ['Eb4', 3, 1.6, 0.28], ['Db4', 4.5, 1.6, 0.27]]
    .forEach(([n, o, d, v]) => add(13, o, n, d, v));
  add(13, 6, ['Bb3', 'Db4'], 3.8, 0.29);

  // Section B: Un poco mosso — flowing 16th-note arpeggiated motifs (mm. 27-32 voicings).
  const ARPS = [
    [
      ['Db3', 'Ab3', 'Db4', 'F4', 'Ab4', 'Db5'],
      ['F3', 'C4', 'F4', 'Ab4', 'C5', 'F5'],
      ['Db3', 'Ab3', 'Db4', 'F4', 'Ab4', 'C5'],
    ],
    [
      ['Db3', 'Ab3', 'Db4', 'F4', 'Ab4', 'Db5'],
      ['F3', 'C4', 'F4', 'Ab4', 'C5', 'F5'],
      ['Ab3', 'Eb4', 'Ab4', 'C5', 'Eb5', 'C5'],
    ],
    [
      ['Db3', 'Ab3', 'Db4', 'F4', 'Ab4', 'Db5'],
      ['F3', 'Ab3', 'Db4', 'F4', 'Ab4', 'F5'],
      ['F4', 'Db4', 'Ab3', 'Db4', 'F4', 'Ab4'],
    ],
    [
      ['Eb3', 'Bb3', 'Eb4', 'Ab4', 'Bb4', 'Eb5'],
      ['Eb3', 'Bb3', 'Eb4', 'G4', 'Bb4', 'Eb5'],
      ['Bb3', 'Db4', 'Eb4', 'G4', 'Bb4', 'G4'],
    ],
    [
      ['Bb2', 'F3', 'Bb3', 'Db4', 'F4', 'Ab4'],
      ['Gb3', 'Db4', 'F4', 'Ab4', 'Bb4', 'Db5'],
      ['Db4', 'F4', 'Ab4', 'Bb4', 'Db5', 'Ab4'],
    ],
    [
      ['F3', 'C4', 'F4', 'Ab4', 'C5', 'Ab4'],
      ['Bb3', 'F4', 'Ab4', 'C5', 'Db5', 'F5'],
      ['Bb3', 'Db4', 'Eb4', 'Ab4', 'Bb4', 'Db5'],
    ],
  ];
  const ARP_BASS = [['Db2', 'Ab2'], ['Db2', 'Ab2'], ['Db2', 'F3'], ['Eb2', 'Bb2'], ['Bb1', 'F2'], ['F2', 'C3']];
  const ARP_BASS_2 = [null, null, null, null, ['Gb2', 'Db3'], ['Bb1', 'F2']];
  const ARP_VEL = [0.205, 0.23, 0.255, 0.28, 0.305, 0.26];

  ARPS.forEach((groups, i) => {
    const bar = 14 + i;
    bass(bar, ARP_BASS[i], 0, 8.6, 0.23);
    if (ARP_BASS_2[i]) bass(bar, ARP_BASS_2[i], 4.5, 4.4, 0.2);
    groups.forEach((group, g) => {
      group.forEach((note, k) => {
        const idx = g * 6 + k;
        const swell = 1 + 0.1 * Math.sin((idx / 18) * Math.PI) - (i >= 4 && g === 2 ? 0.08 : 0);
        add(bar, idx * 0.5, note, 2.4, ARP_VEL[k] * swell, { roll: 0 });
      });
    });
  });

  // Cantabile melody floating over the arpeggios (mm. 27-32).
  add(14, 0, ['F4', 'Ab4'], 6, 0.38, { roll: 0.022 });
  add(14, 6, ['Ab4', 'Cb5'], 2, 0.34, { roll: 0.02 });
  add(14, 8, 'Db5', 1.8, 0.35);

  add(15, 0, ['F4', 'Ab4'], 6, 0.37, { roll: 0.022 });
  add(15, 6, ['Ab4', 'Cb5'], 2, 0.33, { roll: 0.02 });
  add(15, 8, 'Ab4', 1.8, 0.33);

  add(16, 0, ['F4', 'Db5'], 2, 0.37, { roll: 0.02 });
  add(16, 2, 'Eb5', 1, 0.34);
  add(16, 3, ['Db5', 'F5'], 3, 0.38, { roll: 0.022 });
  add(16, 6, ['F4', 'Db5'], 2, 0.34, { roll: 0.02 });
  add(16, 8, ['Db5', 'F5'], 1.8, 0.35);

  add(17, 0, ['Eb5', 'G5'], 1.1, 0.37);
  add(17, 1, ['Db5', 'F5'], 1.1, 0.34);
  add(17, 2, ['Bb4', 'Db5'], 1.1, 0.33);
  add(17, 3, ['Bb4', 'Db5'], 3.6, 0.32, { roll: 0.024 });
  add(17, 4.5, 'G4', 1.4, 0.24);
  add(17, 5.8, 'F4', 1.4, 0.23);
  add(17, 7.2, 'Db4', 2, 0.22);

  add(18, 0, 'Bb4', 6, 0.36);
  add(18, 6, 'C5', 2, 0.33);
  add(18, 8, 'F5', 1.8, 0.35);

  add(19, 0, 'Bb4', 6, 0.34);
  add(19, 6, 'C5', 2, 0.31);
  add(19, 8, 'Db5', 2, 0.31);

  // Section C: return of the opening thirds and a serene Dbmaj9 cadence bridging into bar 1.
  bass(20, HARMONY.Dbmaj9.bass, 0.05, 8.8, 0.19);
  pad(20, HARMONY.Dbmaj9.pad, 0.35, 8, 0.14);
  add(20, 0.5, ['F4', 'Ab4'], 3, 0.32);
  add(20, 2, ['F5', 'Ab5'], 4.6, 0.41, { roll: 0.018 });
  add(20, 6, ['Db5', 'F5'], 4.4, 0.37, { roll: 0.018 });

  bass(21, ['F2', 'C3'], 0, 4.6, 0.19);
  pad(21, HARMONY.Fm7.pad, 0.2, 4.3, 0.135);
  bass(21, ['Eb2', 'Bb2'], 4.5, 4.6, 0.18);
  pad(21, ['Ab3', 'Db4'], 4.7, 4.2, 0.13);
  add(21, 0, ['Db5', 'F5'], 1.5, 0.38);
  add(21, 1.5, ['C5', 'Eb5'], 1.5, 0.34);
  add(21, 3, ['Db5', 'F5'], 1.5, 0.36);
  add(21, 4.5, ['C5', 'Eb5'], 3, 0.32);
  add(21, 6, ['Bb4', 'Db5'], 3.6, 0.31);

  bass(22, ['Bb2', 'F3'], 0, 6, 0.18);
  pad(22, ['Db4', 'Ab4'], 0.2, 5.8, 0.13);
  bass(22, HARMONY.GbM9.bass, 6, 3.4, 0.18);
  add(22, 0, ['Db5', 'F5'], 1.6, 0.34);
  add(22, 1.5, ['C5', 'Eb5'], 1.6, 0.32);
  add(22, 3, ['Bb4', 'Db5'], 1.6, 0.31);
  add(22, 4.5, ['Ab4', 'C5'], 2.2, 0.29);
  add(22, 6.5, ['F4', 'Ab4'], 4, 0.28);

  bass(23, HARMONY.Dbmaj9.bass, 0, 8.9, 0.19);
  pad(23, HARMONY.Dbmaj9.pad, 0.3, 8.4, 0.135);
  add(23, 0, ['F5', 'Ab5'], 3, 0.31, { roll: 0.02 });
  add(23, 3, ['C5', 'Eb5'], 3, 0.28, { roll: 0.018 });
  add(23, 6, ['Db5', 'F5'], 9, 0.29, { roll: 0.024 });

  const timeline = buildTimeline();
  const rng = createRng(0xdec15e);
  const events = raw.map((ev) => {
    const startEighth = ev.pos;
    const t0 = timeline.toSeconds(startEighth);
    const t1 = timeline.toSeconds(Math.min(TOTAL_EIGHTHS, startEighth + ev.durEighths));
    const human = ev.pad ? (rng() - 0.5) * 0.012 : (rng() - 0.5) * 0.018;
    const melodyLag = !ev.pad && ev.roll > 0 ? 0.014 : 0;
    const ring = Math.min(ev.pad ? 8.6 : 5.4, Math.max(ev.pad ? 3.2 : 1.35, (t1 - t0) * (ev.pad ? 1.35 : 2.1)));
    return { time: Math.max(0, t0 + human + melodyLag), notes: ev.notes, dur: ring, vel: ev.vel, roll: ev.roll, pad: ev.pad };
  }).sort((a, b) => a.time - b.time);
  return { events, loopDuration: timeline.loopDuration };
}

const SCORE = composeScore();

export function createAudioEngine() {
  let ctx = null;
  let enabled = false;
  let timeOfDay = 0.22;
  let nightMix = 0;

  let masterGain = null;
  let pianoBus = null;
  let reverbSend = null;
  let wetGain = null;
  let breezeGain = null;
  let pondGain = null;
  let periodicWave = null;
  let feltNoise = null;

  let schedulerId = null;
  let cleanupTimer = null;
  let playing = false;
  let cursor = 0;
  let loopStart = 0;
  let nextDropTime = 0;
  let nextDropIndex = 0;

  const activeVoices = new Set();
  const rng = createRng(0x5eed1234);

  function rampParam(param, value, duration = 0.8) {
    if (!param || !ctx) return;
    const now = ctx.currentTime;
    try {
      param.cancelScheduledValues(now);
      param.setValueAtTime(param.value, now);
      param.linearRampToValueAtTime(value, now + duration);
    } catch (_) {
      try { param.value = value; } catch (__) { /* noop */ }
    }
  }

  function createHallImpulse(context, seconds = 3.9) {
    const sr = context.sampleRate;
    const len = Math.floor(sr * seconds);
    const buffer = context.createBuffer(2, len, sr);
    const irRng = createRng(0x1a11c0de);
    const preDelay = Math.floor(sr * 0.022);
    const early = [
      [0.029, 0.34, 0], [0.038, -0.28, 1], [0.051, 0.24, 0], [0.067, -0.2, 1], [0.086, 0.16, 0], [0.113, -0.12, 1],
    ];
    for (let ch = 0; ch < 2; ch += 1) {
      const data = buffer.getChannelData(ch);
      let lp = 0;
      for (let i = preDelay; i < len; i += 1) {
        const t = (i - preDelay) / sr;
        const build = 1 - Math.exp(-t * 22);
        const decay = Math.exp(-t * 1.48);
        const noise = irRng() * 2 - 1;
        // One-pole dark hall damping grows warmer as the tail decays.
        const damp = 0.3 - Math.min(0.18, t * 0.04);
        lp += damp * (noise - lp);
        data[i] = lp * decay * build * 0.85;
      }
      early.forEach(([time, gain, side]) => {
        if (side !== ch) return;
        const idx = preDelay + Math.floor(time * sr * (ch === 1 ? 1.08 : 0.94));
        if (idx < len) data[idx] += gain * 0.65;
      });
    }
    return buffer;
  }

  function buildGraph() {
    if (ctx) return true;
    const AudioCtx = (typeof globalThis !== 'undefined' && (globalThis.AudioContext || globalThis.webkitAudioContext)) || null;
    if (!AudioCtx) return false;
    try {
      try { ctx = new AudioCtx({ latencyHint: 'playback' }); } catch (_) { ctx = new AudioCtx(); }

      const compressor = ctx.createDynamicsCompressor();
      compressor.threshold.value = -18;
      compressor.knee.value = 18;
      compressor.ratio.value = 3.2;
      compressor.attack.value = 0.012;
      compressor.release.value = 0.28;

      masterGain = ctx.createGain();
      masterGain.gain.value = 0;
      compressor.connect(masterGain);
      masterGain.connect(ctx.destination);

      pianoBus = ctx.createGain();
      pianoBus.gain.value = 0.9;
      pianoBus.connect(compressor);

      const dryGain = ctx.createGain();
      dryGain.gain.value = 0.86;
      pianoBus.connect(dryGain);
      dryGain.connect(compressor);

      reverbSend = ctx.createGain();
      reverbSend.gain.value = 0.56;
      pianoBus.connect(reverbSend);

      const convolver = ctx.createConvolver();
      convolver.buffer = createHallImpulse(ctx, 3.9);
      const wetFilter = ctx.createBiquadFilter();
      wetFilter.type = 'lowpass';
      wetFilter.frequency.value = 4800;
      wetFilter.Q.value = 0.4;
      wetGain = ctx.createGain();
      wetGain.gain.value = 0.62;
      reverbSend.connect(convolver);
      convolver.connect(wetFilter);
      wetFilter.connect(wetGain);
      wetGain.connect(compressor);

      // Felt piano PeriodicWave: warm fundamental, soft 2nd/3rd/4th harmonics rolled off.
      const real = new Float32Array(7);
      const imag = new Float32Array([0, 1.0, 0.36, 0.14, 0.052, 0.018, 0.006]);
      periodicWave = ctx.createPeriodicWave(real, imag, { disableNormalization: false });

      // Short pre-softened felt-hammer noise buffer (thud, never a click).
      const noiseLen = Math.floor(ctx.sampleRate * 0.06);
      feltNoise = ctx.createBuffer(1, noiseLen, ctx.sampleRate);
      const nd = feltNoise.getChannelData(0);
      let nlp = 0;
      for (let i = 0; i < noiseLen; i += 1) {
        nlp += 0.16 * ((rng() * 2 - 1) - nlp);
        nd[i] = nlp;
      }

      // Continuous stereo Giverny air/breeze bed (brownish-pink noise, heavily filtered).
      const ambSec = 5;
      const ambBuf = ctx.createBuffer(2, ctx.sampleRate * ambSec, ctx.sampleRate);
      for (let ch = 0; ch < 2; ch += 1) {
        const d = ambBuf.getChannelData(ch);
        let brown = 0;
        let pink = 0;
        for (let i = 0; i < d.length; i += 1) {
          const w = rng() * 2 - 1;
          brown = (brown + 0.02 * w) / 1.02;
          pink = 0.85 * pink + 0.15 * w;
          d[i] = brown * 2.6 + pink * 0.35;
        }
        // Crossfade ends for click-free loop.
        const fade = Math.floor(ctx.sampleRate * 0.08);
        for (let i = 0; i < fade; i += 1) {
          const k = i / fade;
          d[i] = d[i] * k + d[d.length - fade + i] * (1 - k);
        }
      }
      const ambSource = ctx.createBufferSource();
      ambSource.buffer = ambBuf;
      ambSource.loop = true;

      const breezeFilter = ctx.createBiquadFilter();
      breezeFilter.type = 'lowpass';
      breezeFilter.frequency.value = 360;
      breezeFilter.Q.value = 0.5;
      breezeGain = ctx.createGain();
      breezeGain.gain.value = 0.024;

      const pondFilter = ctx.createBiquadFilter();
      pondFilter.type = 'bandpass';
      pondFilter.frequency.value = 560;
      pondFilter.Q.value = 1.6;
      pondGain = ctx.createGain();
      pondGain.gain.value = 0;

      ambSource.connect(breezeFilter);
      breezeFilter.connect(breezeGain);
      breezeGain.connect(compressor);

      ambSource.connect(pondFilter);
      pondFilter.connect(pondGain);
      pondGain.connect(compressor);
      // Tiny share of ambience into the hall for natural outdoor space.
      pondGain.connect(reverbSend);

      // Slow breathing LFO on breeze filter cutoff.
      const lfo = ctx.createOscillator();
      lfo.type = 'sine';
      lfo.frequency.value = 0.075;
      const lfoGain = ctx.createGain();
      lfoGain.gain.value = 95;
      lfo.connect(lfoGain);
      lfoGain.connect(breezeFilter.frequency);

      ambSource.start(0);
      lfo.start(0);
      applyAmbienceLevels(1.0);
      return true;
    } catch (_) {
      try { if (ctx && ctx.close) ctx.close().catch(() => {}); } catch (__) { /* noop */ }
      ctx = null;
      return false;
    }
  }

  function applyAmbienceLevels(fade = 1.4) {
    if (!ctx || !breezeGain || !pondGain) return;
    const breezeTarget = 0.025 * (1 - 0.62 * nightMix);
    const pondTarget = 0.0085 * nightMix;
    rampParam(breezeGain.gain, breezeTarget, fade);
    rampParam(pondGain.gain, pondTarget, fade);
  }

  function stopAllVoices() {
    activeVoices.forEach((voice) => {
      voice.oscs.forEach((osc) => {
        try { osc.onended = null; osc.stop(); osc.disconnect(); } catch (_) { /* noop */ }
      });
      try { voice.filter.disconnect(); voice.gain.disconnect(); } catch (_) { /* noop */ }
      voice.extra.forEach((node) => { try { node.disconnect(); } catch (_) { /* noop */ } });
    });
    activeVoices.clear();
  }

  function scheduleFeltNote(midi, startTime, velocity, durSec, noteCount) {
    if (!ctx || !periodicWave || !pianoBus) return;
    const t0 = Math.max(startTime, ctx.currentTime + 0.004);
    const attack = 0.014 + (1 - velocity) * 0.0075; // 14-21.5 ms velvety hammer attack
    const chordScale = 1 / Math.sqrt(Math.max(1, noteCount * 0.72));
    const peak = 0.215 * velocity * chordScale;
    const ring = clamp(durSec + 0.85, 2.3, 7.6);
    const stopAt = t0 + ring + 0.14;

    const filter = ctx.createBiquadFilter();
    filter.type = 'lowpass';
    filter.frequency.value = clamp(1400 + velocity * 1000 - nightMix * 80 + (midi - 60) * 2.2, 1400, 2400);
    filter.Q.value = 0.42;

    const env = ctx.createGain();
    env.gain.setValueAtTime(0, t0);
    env.gain.linearRampToValueAtTime(peak, t0 + attack);
    env.gain.exponentialRampToValueAtTime(Math.max(0.00015, peak * 0.45), t0 + Math.min(0.85, ring * 0.28));
    env.gain.exponentialRampToValueAtTime(0.00008, t0 + ring);
    env.gain.linearRampToValueAtTime(0, stopAt);

    filter.connect(env);
    const extra = [];
    let tailNode = env;
    if (typeof ctx.createStereoPanner === 'function') {
      const panner = ctx.createStereoPanner();
      panner.pan.value = clamp((midi - 64) / 52, -0.38, 0.38);
      env.connect(panner);
      tailNode = panner;
      extra.push(panner);
    }
    tailNode.connect(pianoBus);

    const detunes = [-2.15 + (rng() - 0.5) * 0.7, 2.2 + (rng() - 0.5) * 0.7];
    const oscs = detunes.map((cents) => {
      const osc = ctx.createOscillator();
      osc.setPeriodicWave(periodicWave);
      osc.frequency.setValueAtTime(midiToFreq(midi), t0);
      osc.detune.setValueAtTime(cents, t0);
      osc.connect(filter);
      osc.start(t0);
      osc.stop(stopAt);
      return osc;
    });

    // Delicate felt-hammer contact whisper (only audible on close listening).
    if (feltNoise) {
      const hammer = ctx.createBufferSource();
      hammer.buffer = feltNoise;
      const hFilter = ctx.createBiquadFilter();
      hFilter.type = 'bandpass';
      hFilter.frequency.value = 540 + velocity * 460;
      hFilter.Q.value = 0.85;
      const hGain = ctx.createGain();
      hGain.gain.setValueAtTime(0, t0);
      hGain.gain.linearRampToValueAtTime(0.026 * velocity, t0 + 0.005);
      hGain.gain.exponentialRampToValueAtTime(0.00005, t0 + 0.034);
      hammer.connect(hFilter);
      hFilter.connect(hGain);
      hGain.connect(filter);
      hammer.start(t0);
      hammer.stop(t0 + 0.045);
      extra.push(hFilter, hGain);
    }

    const voice = { oscs, filter, gain: env, extra };
    activeVoices.add(voice);
    oscs[0].onended = () => {
      activeVoices.delete(voice);
      try { oscs.forEach((o) => o.disconnect()); } catch (_) { /* noop */ }
      try { filter.disconnect(); env.disconnect(); } catch (_) { /* noop */ }
      extra.forEach((n) => { try { n.disconnect(); } catch (_) { /* noop */ } });
    };
  }

  function scheduleDroplet(when) {
    if (!ctx || nightMix < 0.2) return;
    try {
      const osc = ctx.createOscillator();
      const g = ctx.createGain();
      const base = 720 + rng() * 380;
      osc.type = 'sine';
      osc.frequency.setValueAtTime(base, when);
      osc.frequency.exponentialRampToValueAtTime(base * 0.74, when + 0.075);
      g.gain.setValueAtTime(0, when);
      g.gain.linearRampToValueAtTime(0.0045 * nightMix, when + 0.008);
      g.gain.exponentialRampToValueAtTime(0.00005, when + 0.11);
      osc.connect(g);
      g.connect(pianoBus);
      osc.start(when);
      osc.stop(when + 0.13);
      osc.onended = () => { try { osc.disconnect(); g.disconnect(); } catch (_) { /* noop */ } };
    } catch (_) { /* noop */ }
  }

  function scheduleEvent(ev, when) {
    const baseVel = ev.vel * (0.94 + rng() * 0.12);
    for (let i = 0; i < ev.notes.length; i += 1) {
      const noteTime = when + i * ev.roll + (ev.roll > 0 ? i * 0.003 : 0);
      const noteVel = clamp(baseVel * (0.95 + rng() * 0.1), 0.1, 0.8);
      scheduleFeltNote(ev.notes[i], noteTime, noteVel, ev.dur, ev.notes.length);
    }
  }

  function tickScheduler() {
    if (!enabled || !playing || !ctx || ctx.state !== 'running') return;
    try {
      const now = ctx.currentTime;
      if (loopStart + SCORE.loopDuration < now - 0.25) {
        loopStart = now + 0.18;
        cursor = 0;
      }
      const horizon = now + 0.45;
      let guard = 0;
      while (guard < 160) {
        guard += 1;
        const ev = SCORE.events[cursor];
        const when = loopStart + ev.time;
        if (when >= horizon) break;
        if (when >= now - 0.035) scheduleEvent(ev, Math.max(when, now + 0.006));
        cursor += 1;
        if (cursor >= SCORE.events.length) {
          cursor = 0;
          loopStart += SCORE.loopDuration;
        }
      }
      if (nightMix > 0.25 && now >= nextDropTime) {
        scheduleDroplet(now + 0.08);
        nextDropIndex = (nextDropIndex + 1) % 7;
        nextDropTime = now + 3.6 + rng() * 4.8 + (nextDropIndex === 0 ? 2.0 : 0);
      }
    } catch (_) { /* never throw from timer */ }
  }

  function startPlayback() {
    if (!ctx || !enabled || playing || ctx.state !== 'running') return;
    stopAllVoices();
    playing = true;
    cursor = 0;
    loopStart = ctx.currentTime + 0.24;
    nextDropTime = ctx.currentTime + 2.8;
    applyAmbienceLevels(1.2);
    rampParam(wetGain && wetGain.gain, 0.62 + nightMix * 0.1, 1.0);
    tickScheduler();
    schedulerId = setInterval(tickScheduler, 90);
  }

  function stopPlayback() {
    playing = false;
    if (schedulerId !== null) {
      clearInterval(schedulerId);
      schedulerId = null;
    }
    if (cleanupTimer !== null) clearTimeout(cleanupTimer);
    cleanupTimer = setTimeout(() => {
      cleanupTimer = null;
      if (!enabled) stopAllVoices();
    }, 700);
  }

  function unlock() {
    try {
      if (!buildGraph() || !ctx) return Promise.resolve(false);
      if (enabled) {
        rampParam(masterGain.gain, 0.85, 0.9);
        if (ctx.state === 'running') startPlayback();
      }
      if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
        return Promise.resolve(ctx.resume()).then(() => {
          if (enabled && ctx && ctx.state === 'running') {
            rampParam(masterGain.gain, 0.85, 0.9);
            startPlayback();
          }
          return Boolean(ctx && ctx.state === 'running');
        }).catch(() => false);
      }
      if (enabled && ctx.state === 'running') startPlayback();
      return Promise.resolve(ctx.state === 'running');
    } catch (_) {
      return Promise.resolve(false);
    }
  }

  function setEnabled(value) {
    const next = Boolean(value);
    if (next === enabled && (next ? playing : !playing)) {
      if (next) unlock();
      return enabled;
    }
    enabled = next;
    if (enabled) {
      if (cleanupTimer !== null) { clearTimeout(cleanupTimer); cleanupTimer = null; }
      unlock();
      if (!ctx) {
        // Headless / unsupported environment: keep preference state without throwing.
        return enabled;
      }
      rampParam(masterGain && masterGain.gain, 0.85, 0.9);
      if (ctx.state === 'suspended' && typeof ctx.resume === 'function') {
        ctx.resume().then(() => { if (enabled) startPlayback(); }).catch(() => {});
      } else {
        startPlayback();
      }
    } else {
      stopPlayback();
      if (masterGain && ctx) rampParam(masterGain.gain, 0, 0.55);
    }
    return enabled;
  }

  function toggle() {
    return setEnabled(!enabled);
  }

  function setTimeOfDay(t) {
    const num = Number(t);
    timeOfDay = clamp(Number.isFinite(num) ? num : 0, 0, 1);
    // t > 0.78 blends gently into still evening pond air around Clair de Lune.
    nightMix = smoothstep(0.74, 0.87, timeOfDay);
    applyAmbienceLevels(1.6);
    if (wetGain && ctx) rampParam(wetGain.gain, 0.62 + nightMix * 0.1, 1.6);
    return timeOfDay;
  }

  function isEnabled() {
    return enabled;
  }

  return { unlock, toggle, setEnabled, isEnabled, setTimeOfDay };
}
