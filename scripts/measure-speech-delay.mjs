#!/usr/bin/env node
// Measures how long a speaker waits for the avatar: from the end of a spoken
// phrase to the first frame drawn on the /glasses page.
//
// Spoken phrases (Windows text-to-speech) are streamed to /ws/audio at real-time
// speed in the same 64 ms packets the browser sends, so Deepgram, chunking, the
// pose server and the page all do their normal work. See docs/latency.md.
//
// Usage: node scripts/measure-speech-delay.mjs [--rounds 1] [--passes 2] [--out file.json]
// Each round restarts the pose server, so its first pass is mostly first-time clips.
// Uses DEEPGRAM_API_KEY from .env: about a minute of audio with the defaults.
// Rounds run one after another: side by side they would compete for the CPU being timed.

import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as delay } from 'node:timers/promises';
import { parseArgs } from 'node:util';
import { WebSocket } from 'ws';

const repoRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const { values: args } = parseArgs({
  options: {
    rounds: { type: 'string', default: '1' },
    passes: { type: 'string', default: '2' },
    phrases: { type: 'string' }, // use only the first N phrases (for a quick trial)
    out: { type: 'string' },
  },
});

const APP_PORT = Number(process.env.MEASURE_APP_PORT || 3131);
const POSE_PORT = Number(process.env.MEASURE_POSE_PORT || 8131);
const APP_URL = `http://127.0.0.1:${APP_PORT}`;
const POSE_URL = `http://127.0.0.1:${POSE_PORT}`;
const PYTHON = process.env.MEASURE_PYTHON || join(repoRoot, 'python', '.venv', 'Scripts', 'python.exe');
const CHROME = process.env.MEASURE_CHROME || [
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
].find(existsSync);

const SAMPLE_RATE = 16000;
const PACKET = 1024; // samples, same as AUDIO_PROCESSOR_BUFFER_SIZE in the pages
const VOICES = ['Microsoft David Desktop', 'Microsoft Zira Desktop'];
const QUIET_MS = 1000; // a phrase is over when its clips arrived and nothing new came for this long
const MAX_WAIT_MS = 12000;

const ALL_PHRASES = [
  'Where is the library?',
  'Please call a doctor.',
  'I am hungry.',
  'My brother wants to eat dinner tomorrow.',
  'Can you help me find the school office?',
  'The meeting starts at three.',
  'Yesterday my teacher gave us a new book about animals and history.',
  'If the weather is nice we will walk to the park with our dog this afternoon.',
];
const PHRASES = ALL_PHRASES.slice(0, args.phrases ? Number(args.phrases) : undefined);

const tempDir = mkdtempSync(join(tmpdir(), 'deepsign-delay-'));
const children = new Set();

function start(command, commandArgs, options) {
  const child = spawn(command, commandArgs, { stdio: ['ignore', 'pipe', 'pipe'], ...options });
  const tail = [];
  const collect = (data) => {
    tail.push(data.toString());
    if (tail.length > 40) tail.shift();
  };
  child.stdout.on('data', collect);
  child.stderr.on('data', collect);
  child.tail = tail;
  children.add(child);
  return child;
}

async function stop(child) {
  if (!child || !children.delete(child) || child.exitCode !== null) return;
  const exited = new Promise((done) => child.once('exit', done));
  // The venv python.exe and Chrome both start child processes: end the whole tree.
  try { execFileSync('taskkill', ['/PID', String(child.pid), '/T', '/F'], { stdio: 'ignore' }); } catch { child.kill(); }
  await Promise.race([exited, delay(5000)]);
}

async function waitForHealth(url, child, ready = () => true) {
  const deadline = Date.now() + 90000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`process exited early:\n${child.tail.join('')}`);
    try {
      const response = await fetch(url);
      if (response.ok && ready(await response.json())) return;
    } catch { /* not up yet */ }
    await delay(300);
  }
  throw new Error(`timed out waiting for ${url}`);
}

async function assertPortFree(url) {
  try { await fetch(url); } catch { return; }
  throw new Error(`${url} is already in use`);
}

// --- Spoken phrases ---------------------------------------------------------

function synthesize() {
  const jobs = PHRASES.flatMap((text, phrase) => VOICES.map((voice, v) => ({
    text, phrase, voice, path: join(tempDir, `p${phrase}v${v}.wav`),
  })));
  const jobsPath = join(tempDir, 'jobs.json');
  const scriptPath = join(tempDir, 'speak.ps1');
  writeFileSync(jobsPath, JSON.stringify(jobs));
  writeFileSync(scriptPath, `param($Jobs)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, 'Sixteen', 'Mono')
foreach ($job in (Get-Content -Raw $Jobs | ConvertFrom-Json)) {
  $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $synth.SelectVoice($job.voice)
  $synth.SetOutputToWaveFile($job.path, $format)
  $synth.Speak($job.text)
  $synth.Dispose()
}`);
  execFileSync('powershell.exe', ['-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', scriptPath, '-Jobs', jobsPath]);
  return jobs.map((job) => ({ ...job, ...trimToSpeech(readWav(job.path)) }));
}

function readWav(path) {
  const file = readFileSync(path);
  let offset = 12;
  while (offset < file.length) {
    const size = file.readUInt32LE(offset + 4);
    if (file.toString('ascii', offset, offset + 4) === 'data') {
      const samples = new Int16Array(size >> 1);
      for (let i = 0; i < samples.length; i += 1) samples[i] = file.readInt16LE(offset + 8 + i * 2);
      return samples;
    }
    offset += 8 + size + (size & 1);
  }
  throw new Error(`no audio in ${path}`);
}

// Cut the padding the synthesizer adds, so the last sample is the end of speech.
function trimToSpeech(samples) {
  const frame = SAMPLE_RATE / 100;
  const levels = [];
  for (let i = 0; i + frame <= samples.length; i += frame) {
    let sum = 0;
    for (let j = i; j < i + frame; j += 1) sum += samples[j] ** 2;
    levels.push(Math.sqrt(sum / frame));
  }
  const threshold = Math.max(...levels) * 0.01; // 40 dB below the loudest 10 ms
  const first = levels.findIndex((level) => level > threshold);
  const last = levels.findLastIndex((level) => level > threshold);
  return { samples: samples.slice(first * frame, (last + 1) * frame) };
}

// Sends one packet every 64 ms for as long as the "microphone" is on: quiet
// noise between phrases, speech when one is queued. A packet leaves when its
// last sample would have been captured, as in the browser.
class Microphone {
  constructor(socket) {
    this.socket = socket;
    this.queue = null;
    this.running = true;
    this.maxLateMs = 0;
    this.loop = this.run();
  }

  async run() {
    const startedAt = Date.now();
    for (let packet = 0; this.running; packet += 1) {
      const captureStart = startedAt + (packet * PACKET * 1000) / SAMPLE_RATE;
      const dueAt = captureStart + (PACKET * 1000) / SAMPLE_RATE;
      const wait = dueAt - Date.now();
      if (wait > 0) await delay(wait);
      this.maxLateMs = Math.max(this.maxLateMs, Date.now() - dueAt);
      const data = new Int16Array(PACKET);
      for (let i = 0; i < PACKET; i += 1) data[i] = Math.round((Math.random() - 0.5) * 16);
      if (this.queue) {
        const job = this.queue;
        if (job.sent === 0) job.startAt = captureStart;
        for (let i = 0; i < PACKET && job.sent < job.samples.length; i += 1) data[i] = job.samples[job.sent++];
        if (job.sent === job.samples.length) {
          this.queue = null;
          job.done({ startAt: job.startAt, endAt: job.startAt + (job.samples.length * 1000) / SAMPLE_RATE });
        }
      }
      if (this.socket.readyState === 1) this.socket.send(Buffer.from(data.buffer));
    }
  }

  speak(samples) {
    return new Promise((done) => { this.queue = { samples, sent: 0, done }; });
  }

  async stop() {
    this.running = false;
    await this.loop;
  }
}

// --- Chrome, driven over the DevTools protocol --------------------------------

async function openGlassesPage(roomId) {
  const profile = mkdtempSync(join(tempDir, 'chrome-'));
  const child = start(CHROME, [
    '--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
    '--no-first-run', '--window-size=600,600', 'about:blank',
  ]);
  const portFile = join(profile, 'DevToolsActivePort');
  for (let i = 0; i < 100 && !existsSync(portFile); i += 1) await delay(100);
  await delay(200);
  const port = readFileSync(portFile, 'utf8').split('\n')[0];
  const targets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const socket = await connect(targets.find((target) => target.type === 'page').webSocketDebuggerUrl);
  const pending = new Map();
  let nextId = 0;
  socket.on('message', (message) => {
    const { id, result, error } = JSON.parse(message.toString());
    if (!pending.has(id)) return;
    const { done, fail } = pending.get(id);
    pending.delete(id);
    if (error) fail(new Error(error.message)); else done(result);
  });
  const send = (method, params = {}) => new Promise((done, fail) => {
    pending.set(++nextId, { done, fail });
    socket.send(JSON.stringify({ id: nextId, method, params }));
  });
  const evaluate = async (expression) => {
    const { result, exceptionDetails } = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (exceptionDetails) throw new Error(exceptionDetails.text);
    return result.value;
  };

  await send('Page.enable');
  // pose-viewer reports when a clip is parsed and every time it draws.
  await send('Page.addScriptToEvaluateOnNewDocument', {
    source: `window.__avatar = [];
      for (const name of ['loadeddata$', 'render$', 'ended$']) {
        document.addEventListener(name, () => window.__avatar.push([name, Date.now()]), true);
      }`,
  });
  await send('Page.navigate', { url: `${APP_URL}/glasses?room=${roomId}` });
  await delay(1000);
  await evaluate(`customElements.whenDefined('pose-viewer').then(() => true)`);
  await delay(1000);
  return {
    child,
    takeAvatarEvents: () => evaluate('window.__avatar.splice(0)'),
  };
}

async function connect(url) {
  const socket = new WebSocket(url);
  await new Promise((done, fail) => { socket.once('open', done); socket.once('error', fail); });
  return socket;
}

// --- One phrase ---------------------------------------------------------------

async function measurePhrase({ mic, display, page, clip, context }) {
  display.events.length = 0;
  await page.takeAvatarEvents();
  await delay(Math.random() * 64); // do not always start on the same packet phase
  const { startAt, endAt } = await mic.speak(clip.samples);

  const deadline = endAt + MAX_WAIT_MS;
  for (;;) {
    const lastAt = display.events.filter((event) => event.type !== 'metrics').at(-1)?.at || endAt;
    const count = (type) => display.events.filter((event) => event.type === type).length;
    const clipsArrived = count('clip') > 0 && count('clip') >= count('transcript_chunk');
    if ((clipsArrived && Date.now() - Math.max(lastAt, endAt) > QUIET_MS) || Date.now() > deadline) break;
    await delay(50);
  }

  const events = [...display.events];
  const avatar = await page.takeAvatarEvents();
  const errors = events.filter((event) => event.type === 'error').map((event) => event.text);
  const finals = events.filter((event) => event.type === 'transcript' && event.is_final);
  const chunks = events.filter((event) => event.type === 'transcript_chunk').map((chunk) => {
    const pose = events.find((event) => event.type === 'pose' && event.chunkId === chunk.chunkId);
    const arrived = pose && events.find((event) => event.type === 'clip' && event.at >= pose.at && event.order > pose.order);
    const generated = pose && events.find((event) => (
      event.type === 'metrics' && event.event?.stage === 'pose_generation' && event.event.pipelineId === pose.pipelineId
    ));
    // The snapshot sent with pose_generation carries this clip's cache status.
    const detail = generated?.metrics?.timings?.alias_resolution;
    return {
      text: chunk.text,
      gloss: pose?.gloss || null,
      reason: chunk.reason,
      chunkAt: chunk.at - endAt,
      clipAt: arrived ? arrived.at - endAt : null,
      poseMs: generated?.event.durationMs ?? null,
      cached: detail?.pipelineId === pose?.pipelineId ? detail?.status === 'cache' : null,
    };
  });

  const parsedAt = avatar.find(([name]) => name === 'loadeddata$')?.[1];
  const drawnAt = parsedAt && avatar.find(([name, at]) => name === 'render$' && at >= parsedAt)?.[1];
  // Let the avatar go idle so the next phrase does not wait behind this one.
  display.send(JSON.stringify({ type: 'reset' }));
  await delay(400);

  return {
    ...context,
    phrase: clip.phrase,
    voice: clip.voice,
    spoken: clip.text,
    heard: finals.map((event) => event.text).join(' '),
    speechMs: Math.round(endAt - startAt),
    firstFinalAt: finals[0] ? finals[0].at - endAt : null,
    lastFinalAt: finals.length ? finals.at(-1).at - endAt : null,
    finals: finals.length,
    chunks,
    firstFrameAt: drawnAt ? drawnAt - endAt : null,
    firstFrameFromStart: drawnAt ? drawnAt - startAt : null,
    errors,
  };
}

// --- Report -------------------------------------------------------------------

function stats(values) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  if (!sorted.length) return null;
  const at = (q) => {
    const position = (sorted.length - 1) * q;
    const low = Math.floor(position);
    return Math.round(sorted[low] + (sorted[Math.ceil(position)] - sorted[low]) * (position - low));
  };
  return { n: sorted.length, median: at(0.5), p90: at(0.9), min: Math.round(sorted[0]), max: Math.round(sorted.at(-1)) };
}

function summarize(runs) {
  const good = runs.filter((run) => run.firstFrameAt !== null && run.chunks[0]?.clipAt !== null && !run.errors.length);
  const single = good.filter((run) => run.finals === 1);
  const group = (list) => ({
    endOfSpeechToFirstFrame: stats(list.map((run) => run.firstFrameAt)),
    endOfSpeechToTranscript: stats(list.map((run) => run.firstFinalAt)),
    transcriptToClip: stats(list.map((run) => run.chunks[0].clipAt - run.firstFinalAt)),
    clipToFirstFrame: stats(list.map((run) => run.firstFrameAt - run.chunks[0].clipAt)),
  });
  const clips = good.flatMap((run) => run.chunks);
  return {
    phrases: runs.length,
    failed: runs.length - good.length,
    // Phrases Deepgram finalized in one piece, split by the state of their first clip.
    cachedFirstClip: group(single.filter((run) => run.chunks[0].cached === true)),
    newFirstClip: group(single.filter((run) => run.chunks[0].cached === false)),
    severalTranscripts: group(good.filter((run) => run.finals > 1)),
    poseCachedMs: stats(clips.filter((clip) => clip.cached === true).map((clip) => clip.poseMs)),
    poseNewMs: stats(clips.filter((clip) => clip.cached === false).map((clip) => clip.poseMs)),
  };
}

// --- Main ---------------------------------------------------------------------

async function main() {
  if (!existsSync(PYTHON)) throw new Error(`Python not found: ${PYTHON} (set MEASURE_PYTHON)`);
  if (!CHROME) throw new Error('Chrome or Edge not found (set MEASURE_CHROME)');
  await assertPortFree(APP_URL);
  await assertPortFree(POSE_URL);

  const clips = synthesize();
  const runs = [];
  const micLateMs = [];

  for (let round = 1; round <= Number(args.rounds); round += 1) {
    const pose = start(PYTHON, ['-m', 'uvicorn', 'server:app', '--host', '127.0.0.1', '--port', String(POSE_PORT)], {
      cwd: join(repoRoot, 'python'),
      // Preloading would warm some of the measured signs.
      env: { ...process.env, POSE_PRELOAD_TEXTS: '0', PYTHONIOENCODING: 'utf-8' },
    });
    await waitForHealth(`${POSE_URL}/health`, pose);
    const app = start(process.execPath, ['server.js'], {
      cwd: repoRoot,
      env: { ...process.env, PORT: String(APP_PORT), POSE_SERVER_URL: POSE_URL },
    });
    await waitForHealth(`${APP_URL}/api/health`, app, (health) => {
      if (!health.services.deepgram.configured) throw new Error('DEEPGRAM_API_KEY is not set');
      return health.services.pose.reachable;
    });

    const { roomId } = await (await fetch(`${APP_URL}/api/sessions/new`)).json();
    const wsBase = APP_URL.replace('http', 'ws');
    const display = await connect(`${wsBase}/ws/display/${roomId}`);
    display.events = [];
    let order = 0;
    display.on('message', (message, isBinary) => {
      const at = Date.now();
      order += 1;
      if (isBinary) display.events.push({ type: 'clip', bytes: message.length, at, order });
      else display.events.push({ ...JSON.parse(message.toString()), at, order });
    });
    const page = await openGlassesPage(roomId);
    const audio = await connect(`${wsBase}/ws/audio/${roomId}`);
    const mic = new Microphone(audio);
    await delay(2000);

    for (let pass = 1; pass <= Number(args.passes); pass += 1) {
      // The voice changes between rounds, not within one, so a repeated phrase
      // is heard the same way and its clips can come from the cache.
      const voice = VOICES[(round - 1) % VOICES.length];
      for (const clip of clips.filter((item) => item.voice === voice)) {
        const run = await measurePhrase({ mic, display, page, clip, context: { round, pass } });
        runs.push(run);
        const first = run.chunks[0];
        console.log(`r${round} p${pass} ${String(run.firstFrameAt).padStart(6)} ms  transcript ${run.firstFinalAt}  clip ${first?.clipAt}`
          + `  ${first?.cached ? 'cached' : 'new'}  finals ${run.finals}  "${run.heard}"${run.errors.length ? `  ERROR ${run.errors[0]}` : ''}`);
      }
    }
    micLateMs.push(Math.round(mic.maxLateMs));
    await mic.stop();
    audio.close();
    display.close();
    await stop(page.child);
    await stop(app);
    await stop(pose);
  }

  const result = {
    measuredAt: new Date().toISOString(),
    settings: { rounds: Number(args.rounds), passes: Number(args.passes), phrases: PHRASES, voices: VOICES, node: process.version },
    maxPacketLateMs: micLateMs,
    summary: summarize(runs),
    runs,
  };
  console.log(JSON.stringify(result.summary, null, 2));
  if (args.out) {
    writeFileSync(args.out, `${JSON.stringify(result, null, 2)}\n`);
    console.log(`Saved ${args.out}`);
  }
}

let exitCode = 0;
try {
  await main();
} catch (error) {
  console.error(error.message);
  exitCode = 1;
} finally {
  for (const child of [...children]) await stop(child);
  try { rmSync(tempDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); } catch { /* temp files */ }
}
process.exit(exitCode);
