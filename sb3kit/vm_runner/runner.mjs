import fs from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';
import { createCanvas, loadImage } from '@napi-rs/canvas';
import { SoftwareRenderer } from './software-renderer.mjs';

const require = createRequire(import.meta.url);
const VirtualMachine = require('scratch-vm');
const { ScratchStorage } = require('scratch-storage');
const JSZip = require('jszip');

const FPS = 30;
const FRAME_MS = 1000 / FPS;

function parseArgs(argv) {
  const args = { file: null, scenario: null, seconds: 3.0, screenshots: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--scenario') args.scenario = argv[++i];
    else if (a === '--seconds') args.seconds = Math.max(0.1, parseFloat(argv[++i]) || 3.0);
    else if (a === '--screenshots') args.screenshots = argv[++i];
    else if (!args.file) args.file = a;
  }
  return args;
}

class StubAudioEngine {
  constructor(playedList) {
    this._played = playedList;
    this.audioContext = null;
    this.currentStepTime = 0;
  }
  createBank() {
    const played = this._played;
    const players = new Map();
    const fallbackPlayer = {
      id: '<sound>',
      name: '<sound>',
      isPlaying: false,
      buffer: { sampleRate: 22050, length: 3307, duration: 0.15 },
      play: () => { played.push('<sound>'); },
      stop: () => {},
      connect: () => {},
      on: () => {},
      once: () => {},
      addListener: () => {},
      removeListener: () => {},
      setPlaybackRate: () => {},
      setVolume: () => {},
    };
    return {
      soundPlayers: players,
      addSoundPlayer: (player) => {
        if (player && player.id !== undefined) players.set(player.id, player);
        return player;
      },
      getSoundPlayer: (soundId) => players.get(soundId) || fallbackPlayer,
      playSound: (_target, soundId) => {
        const p = players.get(soundId);
        if (p) {
          played.push(p.name || String(soundId));
          return Promise.resolve();
        }
        played.push(String(soundId));
        return Promise.resolve();
      },
      stop: () => {},
      stopAll: () => {},
      stopAllSounds: () => {},
      setEffects: () => {},
      dispose: () => { players.clear(); },
    };
  }
  decodeSoundPlayer(sound) {
    const name = sound?.name || sound?.soundId || '<sound>';
    const md5 = sound?.md5 || '';
    const played = this._played;
    let sampleRate = sound?.rate || 22050;
    let sampleCount = sound?.sampleCount || Math.round(sampleRate * 0.15);
    try {
      const buf = sound?.data ? Buffer.from(sound.data) : null;
      if (buf && buf.length >= 44 && buf.toString('ascii', 0, 4) === 'RIFF') {
        const sr = buf.readUInt32LE(24);
        const channels = buf.readUInt16LE(22) || 1;
        const bits = buf.readUInt16LE(34) || 16;
        const bytesPerSample = Math.max(1, (bits / 8) * channels);
        const dataSize = buf.readUInt32LE(40);
        if (sr > 0) sampleRate = sr;
        if (dataSize > 0) sampleCount = Math.max(1, Math.round(dataSize / bytesPerSample));
      }
    } catch {}
    return Promise.resolve({
      id: sound?.soundId || md5 || name,
      name,
      isPlaying: false,
      buffer: { sampleRate, length: sampleCount, duration: sampleCount / sampleRate },
      play: () => { played.push(name); },
      stop: () => {},
      connect: () => {},
      on: () => {},
      once: () => {},
      finished: () => Promise.resolve(),
      setPlaybackRate: () => {},
      setVolume: () => {},
      addListener: () => {},
      removeListener: () => {},
    });
  }
  getLoudness() { return -1; }
  dispose() {}
}

function getGlobalVariables(vm) {
  const out = {};
  const stage = vm.runtime.getTargetForStage();
  if (!stage) return out;
  for (const v of Object.values(stage.variables || {})) {
    if (v && v.type === '') out[v.name] = v.value;
    else if (v && v.type === 'list') out[v.name] = [...(v.value || [])];
  }
  return out;
}

function getCurrentBackdrop(vm) {
  const stage = vm.runtime.getTargetForStage();
  if (!stage) return '';
  const c = stage.getCostumes?.()[stage.currentCostume];
  return c ? c.name : '';
}

function getVisibleSprites(vm) {
  const names = [];
  for (const t of vm.runtime.targets) {
    if (!t.isStage && t.isOriginal && t.visible) names.push(t.getName());
  }
  return names;
}

function getCloneCount(vm, spriteName) {
  let count = 0;
  for (const t of vm.runtime.targets) {
    if (!t.isStage && !t.isOriginal && (!spriteName || t.getName() === spriteName)) {
      count++;
    }
  }
  return count;
}

function evalOp(actual, op, expected) {
  const na = Number(actual);
  const ne = Number(expected);
  const bothNum = actual !== '' && expected !== '' && !Number.isNaN(na) && !Number.isNaN(ne);
  switch (op) {
    case 'eq': return bothNum ? na === ne : String(actual) === String(expected);
    case 'neq': return bothNum ? na !== ne : String(actual) !== String(expected);
    case 'gt': return na > ne;
    case 'gte': return na >= ne;
    case 'lt': return na < ne;
    case 'lte': return na <= ne;
    default: throw new Error(`Unknown assertion operator: ${op}`);
  }
}

async function predecodeBitmaps(sb3Buf) {
  const cache = new Map();
  const zip = await JSZip.loadAsync(sb3Buf);
  for (const [name, entry] of Object.entries(zip.files)) {
    if (entry.dir) continue;
    const lower = name.toLowerCase();
    if (lower.endsWith('.png') || lower.endsWith('.jpg') || lower.endsWith('.jpeg')) {
      try {
        const bytes = await entry.async('nodebuffer');
        const img = await loadImage(bytes);
        const cvs = createCanvas(img.width, img.height);
        const ctx = cvs.getContext('2d');
        ctx.drawImage(img, 0, 0);
        const idata = ctx.getImageData(0, 0, img.width, img.height);
        const md5 = name.replace(/\.[^.]+$/, '');
        cache.set(md5, { width: img.width, height: img.height, data: idata.data });
      } catch {
        // Ignore undecodable bitmap
      }
    }
  }
  return cache;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.file) {
    console.error(JSON.stringify({ ok: false, error: 'Missing .sb3 path' }));
    process.exit(1);
  }
  const sb3Path = path.resolve(args.file);
  const sb3Buf = fs.readFileSync(sb3Path);
  if (args.screenshots) {
    fs.mkdirSync(args.screenshots, { recursive: true });
  }

  const startWall = Date.now();
  const runtimeErrors = [];
  const soundsPlayed = [];
  const screenshots = [];
  const assertions = [];

  // Install virtual clock (both Date.now AND new Date().getTime()) so 30fps stepping is deterministic
  const OrigDate = Date;
  const origDateNow = OrigDate.now;
  const origPerfNow = globalThis.performance?.now?.bind(globalThis.performance);
  let virtualMs = origDateNow();
  class VirtualDate extends OrigDate {
    constructor(...dargs) {
      if (dargs.length === 0) super(Math.floor(virtualMs));
      else super(...dargs);
    }
    static now() {
      return Math.floor(virtualMs);
    }
  }
  globalThis.Date = VirtualDate;
  if (globalThis.performance) {
    globalThis.performance.now = () => virtualMs;
  }

  const bitmapCache = await predecodeBitmaps(sb3Buf);
  // Polyfill createImageBitmap so scratch-vm bitmap costume loading works synchronously in Node
  globalThis.createImageBitmap = async (blobOrBuf) => {
    let buf;
    if (blobOrBuf instanceof Uint8Array || Buffer.isBuffer(blobOrBuf)) {
      buf = Buffer.from(blobOrBuf);
    } else if (blobOrBuf && typeof blobOrBuf.arrayBuffer === 'function') {
      buf = Buffer.from(await blobOrBuf.arrayBuffer());
    } else {
      throw new Error('Unsupported bitmap source');
    }
    const img = await loadImage(buf);
    const cvs = createCanvas(img.width, img.height);
    cvs.getContext('2d').drawImage(img, 0, 0);
    const idata = cvs.getContext('2d').getImageData(0, 0, img.width, img.height);
    return { width: img.width, height: img.height, data: idata.data, close: () => {} };
  };

  const vm = new VirtualMachine();
  vm.runtime.currentStepTime = FRAME_MS;
  const renderer = new SoftwareRenderer(bitmapCache);
  vm.attachRenderer(renderer);
  vm.attachStorage(new ScratchStorage());
  vm.attachAudioEngine(new StubAudioEngine(soundsPlayed));
  vm.runtime.on('SAY', (target, type, text) => {
    if (target) renderer.setBubble(target.id, type, text);
  });
  if (vm.runtime.ioDevices?.clock?._projectTimer) {
    vm.runtime.ioDevices.clock._projectTimer.nowObj = { now: () => Math.floor(virtualMs) };
  }

  const origConsoleError = console.error;
  console.error = (...parts) => {
    const msg = parts.map((p) => (p instanceof Error ? p.message : String(p))).join(' ');
    if (msg && !msg.includes('ExperimentalWarning')) runtimeErrors.push(msg);
  };

  let vmVersion = 'unknown';
  try {
    const vmEntry = require.resolve('scratch-vm');
    let dir = path.dirname(vmEntry);
    for (let i = 0; i < 5; i++) {
      const candidate = path.join(dir, 'package.json');
      if (fs.existsSync(candidate)) {
        const pkg = JSON.parse(fs.readFileSync(candidate, 'utf-8'));
        if (pkg.name === 'scratch-vm' && pkg.version) {
          vmVersion = pkg.version;
          break;
        }
      }
      dir = path.dirname(dir);
    }
  } catch {}

  await vm.loadProject(sb3Buf);

  let framesRun = 0;
  let frameTicks = 0;
  if (vm.runtime.sequencer?.timer) {
    vm.runtime.sequencer.timer.start = () => { frameTicks = 0; };
    vm.runtime.sequencer.timer.timeElapsed = () => {
      frameTicks++;
      const limit = vm.runtime.turboMode ? 200 : 1;
      return frameTicks > limit ? 999 : 0;
    };
  }
  const stepFrames = (n) => {
    const count = Math.max(0, Math.round(n));
    for (let i = 0; i < count; i++) {
      virtualMs += FRAME_MS;
      vm.runtime.currentMSecs = Math.floor(virtualMs);
      try {
        vm.runtime._step();
      } catch (err) {
        runtimeErrors.push(err?.message || String(err));
      }
      framesRun++;
    }
  };

  const saveShot = (name) => {
    if (!args.screenshots) return;
    const safe = String(name || `frame_${framesRun}`).replace(/[^\w.\-\u4e00-\u9fff]+/g, '_');
    const fname = safe.endsWith('.png') ? safe : `${safe}.png`;
    const outPath = path.join(args.screenshots, fname);
    fs.writeFileSync(outPath, renderer.renderPng(vm));
    screenshots.push(outPath);
  };

  const moveMouse = (sx, sy) => {
    const cx = sx + 240;
    const cy = 180 - sy;
    vm.postIOData('mouse', { x: cx, y: cy, canvasWidth: 480, canvasHeight: 360 });
  };

  const clickAt = (sx, sy, holdFrames = 2) => {
    const cx = sx + 240;
    const cy = 180 - sy;
    vm.postIOData('mouse', { x: cx, y: cy, isDown: true, canvasWidth: 480, canvasHeight: 360 });
    stepFrames(holdFrames);
    vm.postIOData('mouse', { x: cx, y: cy, isDown: false, canvasWidth: 480, canvasHeight: 360 });
    stepFrames(1);
  };

  // Load scenario or default smoke test
  let steps = null;
  if (args.scenario) {
    const parsed = JSON.parse(fs.readFileSync(path.resolve(args.scenario), 'utf-8'));
    steps = Array.isArray(parsed) ? parsed : parsed.steps || [];
  } else {
    const totalFrames = Math.max(2, Math.round(args.seconds * FPS));
    const early = Math.min(10, Math.max(1, Math.floor(totalFrames / 3)));
    steps = [
      { action: 'green_flag' },
      { action: 'wait', frames: early },
      ...(args.screenshots ? [{ action: 'screenshot', name: 'start.png' }] : []),
      { action: 'wait', frames: Math.max(1, totalFrames - early) },
      ...(args.screenshots ? [{ action: 'screenshot', name: 'end.png' }] : []),
    ];
  }

  for (const step of steps) {
    const act = step.action || step.type;
    if (act === 'green_flag') {
      vm.greenFlag();
      stepFrames(1);
    } else if (act === 'wait') {
      const f = step.frames !== undefined ? step.frames : Math.round((step.seconds || 0) * FPS);
      stepFrames(f);
    } else if (act === 'key_down') {
      vm.postIOData('keyboard', { key: step.key, isDown: true });
      if (step.frames) stepFrames(step.frames);
    } else if (act === 'key_up') {
      vm.postIOData('keyboard', { key: step.key, isDown: false });
      if (step.frames) stepFrames(step.frames);
    } else if (act === 'key_tap') {
      vm.postIOData('keyboard', { key: step.key, isDown: true });
      stepFrames(step.frames ?? 3);
      vm.postIOData('keyboard', { key: step.key, isDown: false });
      stepFrames(1);
    } else if (act === 'mouse_move') {
      moveMouse(step.x ?? 0, step.y ?? 0);
      stepFrames(1);
    } else if (act === 'mouse_down') {
      const x = step.x ?? 0, y = step.y ?? 0;
      vm.postIOData('mouse', { x: x + 240, y: 180 - y, isDown: true, canvasWidth: 480, canvasHeight: 360 });
      stepFrames(1);
    } else if (act === 'mouse_up') {
      const x = step.x ?? 0, y = step.y ?? 0;
      vm.postIOData('mouse', { x: x + 240, y: 180 - y, isDown: false, canvasWidth: 480, canvasHeight: 360 });
      stepFrames(1);
    } else if (act === 'click') {
      clickAt(step.x ?? 0, step.y ?? 0, step.frames ?? 2);
    } else if (act === 'click_sprite') {
      const candidates = vm.runtime.targets.filter(
        (t) => !t.isStage && t.getName() === step.name && t.visible
      );
      if (candidates.length === 0) {
        assertions.push({ label: `click_sprite:${step.name}`, passed: false, message: `No visible sprite/clone named ${step.name}` });
      } else {
        const tgt = candidates[candidates.length - 1];
        clickAt(tgt.x, tgt.y, step.frames ?? 2);
      }
    } else if (act === 'screenshot') {
      saveShot(step.name);
    } else if (act === 'assert') {
      const vars = getGlobalVariables(vm);
      const bd = getCurrentBackdrop(vm);
      const vis = getVisibleSprites(vm);
      if ('var' in step) {
        const op = step.op || 'eq';
        const actual = vars[step.var];
        const passed = evalOp(actual, op, step.value);
        assertions.push({
          label: `var ${step.var} ${op} ${step.value}`,
          passed,
          message: passed ? 'ok' : `actual=${JSON.stringify(actual)}`,
        });
      } else if ('backdrop' in step) {
        const passed = bd === step.backdrop;
        assertions.push({
          label: `backdrop == ${step.backdrop}`,
          passed,
          message: passed ? 'ok' : `actual=${JSON.stringify(bd)}`,
        });
      } else if ('visible_sprites' in step) {
        const expected = [...step.visible_sprites].sort();
        const actual = [...vis].sort();
        const passed = JSON.stringify(expected) === JSON.stringify(actual);
        assertions.push({
          label: `visible_sprites == ${JSON.stringify(expected)}`,
          passed,
          message: passed ? 'ok' : `actual=${JSON.stringify(actual)}`,
        });
      } else if ('sprite_hidden' in step) {
        const passed = !vis.includes(step.sprite_hidden);
        assertions.push({
          label: `sprite_hidden:${step.sprite_hidden}`,
          passed,
          message: passed ? 'ok' : `${step.sprite_hidden} is still visible`,
        });
      } else if ('sprite_visible' in step) {
        const passed = vis.includes(step.sprite_visible);
        assertions.push({
          label: `sprite_visible:${step.sprite_visible}`,
          passed,
          message: passed ? 'ok' : `${step.sprite_visible} is hidden`,
        });
      } else if ('min_clones' in step) {
        const count = getCloneCount(vm, step.sprite);
        const passed = count >= step.min_clones;
        assertions.push({
          label: `min_clones:${step.sprite || '*'} >= ${step.min_clones}`,
          passed,
          message: passed ? 'ok' : `actual=${count}`,
        });
      } else if ('sound_played' in step) {
        const passed = soundsPlayed.includes(step.sound_played);
        assertions.push({
          label: `sound_played:${step.sound_played}`,
          passed,
          message: passed ? 'ok' : `played=${JSON.stringify([...new Set(soundsPlayed)])}`,
        });
      }
    } else if (act === 'record_sprite_pos') {
      // internal helper no-op
    } else {
      runtimeErrors.push(`Unknown scenario action: ${act}`);
    }
  }

  // Gather final sprite positions (useful for movement/collision inspection)
  const sprites = {};
  for (const t of vm.runtime.targets) {
    if (!t.isStage && t.isOriginal) {
      sprites[t.getName()] = { x: Math.round(t.x * 10) / 10, y: Math.round(t.y * 10) / 10, visible: t.visible, direction: t.direction };
    }
  }

  // Restore globals
  globalThis.Date = OrigDate;
  if (globalThis.performance && origPerfNow) globalThis.performance.now = origPerfNow;
  console.error = origConsoleError;

  const uniqueSounds = [...new Set(soundsPlayed.filter((s) => s !== '<sound>'))];
  const allAssertionsPassed = assertions.every((a) => a.passed);
  const result = {
    ok: runtimeErrors.length === 0 && allAssertionsPassed,
    file: sb3Path,
    vm_version: vmVersion,
    frames_run: framesRun,
    sim_seconds: Math.round((framesRun / FPS) * 100) / 100,
    wall_ms: origDateNow() - startWall,
    runtime_errors: runtimeErrors,
    backdrop: getCurrentBackdrop(vm),
    variables: getGlobalVariables(vm),
    visible_sprites: getVisibleSprites(vm),
    sprites,
    sounds_played: uniqueSounds,
    screenshots,
    assertions,
  };
  process.stdout.write(`__SB3KIT_JSON__${JSON.stringify(result)}\n`);
}

main().catch((err) => {
  process.stdout.write(`__SB3KIT_JSON__${JSON.stringify({ ok: false, runtime_errors: [err?.stack || String(err)] })}\n`);
  process.exit(1);
});
