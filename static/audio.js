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
