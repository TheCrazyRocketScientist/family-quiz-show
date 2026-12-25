// Shared by the quiz and the audio test: hears the call and the presenter's mic.
const $ = id => document.getElementById(id);
const log = text => { $('log').textContent += text + '\n'; };
const sleep = ms => new Promise(r => setTimeout(r, ms));

const ctx = new AudioContext();
const mix = ctx.createMediaStreamDestination(); // recorded, never played out loud
const inputs = {};

function connect(name, stream) {
  inputs[name]?.source.disconnect();
  const source = ctx.createMediaStreamSource(stream);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 2048;
  analyser.smoothingTimeConstant = 0;
  source.connect(analyser);
  source.connect(mix);
  inputs[name] = { source, analyser };
  stream.getAudioTracks()[0].onended = () => { delete inputs[name]; log(`${name}: disconnected`); };
  log(`${name}: connected`);
}

async function connectCall() {
  const stream = await navigator.mediaDevices.getDisplayMedia({
    video: true,
    // Meet has already cleaned this audio up. Doing it again makes steady sounds fade.
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
  });
  if (!stream.getAudioTracks().length) {
    stream.getTracks().forEach(t => t.stop());
    throw new Error('no audio shared. Pick a tab, not a window, and turn on tab audio.');
  }
  connect('call', stream);
}

async function connectMic() {
  connect('mic', await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } }));
}

function loudness() {
  const samples = new Float32Array(2048);
  return Math.max(0, ...Object.values(inputs).map(({ analyser }) => {
    analyser.getFloatTimeDomainData(samples);
    return Math.sqrt(samples.reduce((sum, x) => sum + x * x, 0) / samples.length);
  }));
}

function showLevel() {
  const level = Math.min(1, loudness() * 6);
  document.querySelectorAll('.meter i').forEach(bar => { bar.style.transform = `scaleX(${level})`; });
  requestAnimationFrame(showLevel);
}

const SPEECH_LEVEL = 0.015;
let listening = null; // set only while something is being recorded

// Records until the speaker stops, or until stopListening(). Resolves to null if nobody spoke or it was cancelled.
async function record({ silence = 1200, wait = 8000, max = 20000 } = {}) { // Saaras takes up to 30 s
  const recorder = new MediaRecorder(mix.stream), chunks = [];
  const session = listening = { cancelled: false, finished: false };
  document.body.classList.add('listening');
  recorder.ondataavailable = e => chunks.push(e.data);
  const stopped = new Promise(resolve => { recorder.onstop = resolve; });
  recorder.start();
  const start = performance.now();
  let lastSpeech = 0;
  while (!session.cancelled && !session.finished) {
    await sleep(50);
    const now = performance.now();
    if (loudness() > SPEECH_LEVEL) lastSpeech = now;
    if (lastSpeech ? now - lastSpeech > silence : now - start > wait) break;
    if (now - start > max) break;
  }
  recorder.stop();
  await stopped;
  if (listening === session) {
    listening = null;
    document.body.classList.remove('listening');
  }
  return session.cancelled || !lastSpeech ? null : { blob: new Blob(chunks, { type: recorder.mimeType }), lastSpeech };
}

async function api(path, options) {
  const res = await fetch('/api/' + path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error);
  return data;
}

// Puts a solid cover over each hidden area of a photo
function coverUp(cover, boxes, tag = 'div', symbol = '?') {
  cover.replaceChildren(...boxes.map(box => {
    const el = document.createElement(tag);
    ['left', 'top', 'width', 'height'].forEach((side, i) => { el.style[side] = box[i] * 100 + '%'; });
    el.append(Object.assign(document.createElement('span'), { textContent: symbol }));
    return el;
  }));
}
