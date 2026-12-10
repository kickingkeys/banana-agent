const notes = [261.63, 293.66, 329.63, 349.23, 392.00, 440.00, 493.88, 523.25];
const names = ["C4", "D4", "E4", "F4", "G4", "A4", "B4", "C5"];
const rows = [523.25, 392.00, 329.63, 261.63];
const gridData = [
  [1, 0, 0, 0, 1, 0, 0, 0],
  [0, 0, 1, 0, 0, 0, 1, 0],
  [0, 1, 0, 0, 0, 1, 0, 0],
  [1, 0, 0, 1, 1, 0, 0, 1]
];
const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
const playBtn = document.getElementById("playBtn");
const wave = document.getElementById("wave");
const bpm = document.getElementById("bpm");
const bpmVal = document.getElementById("bpmVal");
const grid = document.getElementById("grid");
const keys = document.getElementById("keys");

function playNote(freq, d = 0.3) {
  if (audioCtx.state === "suspended") audioCtx.resume();
  const osc = audioCtx.createOscillator();
  const gain = audioCtx.createGain();
  osc.type = wave.value;
  osc.frequency.setValueAtTime(freq, audioCtx.currentTime);
  gain.gain.setValueAtTime(0.15, audioCtx.currentTime);
  gain.gain.exponentialRampToValueAtTime(0.001, audioCtx.currentTime + d);
  osc.connect(gain);
  gain.connect(audioCtx.destination);
  osc.start();
  osc.stop(audioCtx.currentTime + d);
}

names.forEach((n, i) => {
  const k = document.createElement("button");
  k.className = "key";
  k.textContent = n;
  k.addEventListener("mousedown", () => playNote(notes[i], 0.4));
  keys.appendChild(k);
});

for (let r = 0; r < 4; r++) {
  for (let c = 0; c < 8; c++) {
    const el = document.createElement("div");
    el.className = "cell" + (gridData[r][c] ? " active" : "");
    el.dataset.r = r;
    el.dataset.c = c;
    el.addEventListener("click", () => {
      gridData[r][c] = gridData[r][c] ? 0 : 1;
      el.classList.toggle("active");
    });
    grid.appendChild(el);
  }
}

let playing = false, currentStep = 0, timer = null;
function tick() {
  if (!playing) return;
  grid.querySelectorAll(".cell").forEach(c => {
    c.classList.toggle("playhead", parseInt(c.dataset.c) === currentStep);
  });
  for (let r = 0; r < 4; r++) {
    if (gridData[r][currentStep]) playNote(rows[r], 0.2);
  }
  currentStep = (currentStep + 1) % 8;
  timer = setTimeout(tick, (60 / bpm.value / 2) * 1000);
}

bpm.addEventListener("input", () => { bpmVal.textContent = bpm.value; });
playBtn.addEventListener("click", () => {
  if (audioCtx.state === "suspended") audioCtx.resume();
  if (playing) {
    playing = false;
    clearTimeout(timer);
    playBtn.textContent = "PLAY";
    grid.querySelectorAll(".cell").forEach(c => c.classList.remove("playhead"));
  } else {
    playing = true;
    playBtn.textContent = "STOP";
    currentStep = 0;
    tick();
  }
});
