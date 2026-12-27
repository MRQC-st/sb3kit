import { createCanvas, ImageData } from '@napi-rs/canvas';
import { Resvg } from '@resvg/resvg-js';

const STAGE_WIDTH = 480;
const STAGE_HEIGHT = 360;
const HALF_W = STAGE_WIDTH / 2;
const HALF_H = STAGE_HEIGHT / 2;
const NONE_ID = -1;

function parseSvgSize(svgString) {
  const tagMatch = String(svgString).match(/<svg\b[^>]*>/i);
  const tag = tagMatch ? tagMatch[0] : String(svgString);
  const vbMatch = tag.match(/viewBox\s*=\s*["']\s*[-+\d.eE]+[\s,]+[-+\d.eE]+[\s,]+([\d.eE]+)[\s,]+([\d.eE]+)\s*["']/i);
  if (vbMatch) {
    const w = parseFloat(vbMatch[1]);
    const h = parseFloat(vbMatch[2]);
    if (w > 0 && h > 0) return [w, h];
  }
  const mw = tag.match(/(?<![a-zA-Z-])width\s*=\s*["']([\d.]+(?:[eE][+-]?\d+)?)(?:px)?["']/i);
  const mh = tag.match(/(?<![a-zA-Z-])height\s*=\s*["']([\d.]+(?:[eE][+-]?\d+)?)(?:px)?["']/i);
  if (mw && mh) {
    const w = parseFloat(mw[1]);
    const h = parseFloat(mh[1]);
    if (w > 0 && h > 0) return [w, h];
  }
  return [STAGE_WIDTH, STAGE_HEIGHT];
}

function ensureSvgDimensions(svgString) {
  const str = String(svgString);
  const [w, h] = parseSvgSize(str);
  const tagMatch = str.match(/<svg\b[^>]*>/i);
  if (!tagMatch) return { svg: str, width: w, height: h };
  const tag = tagMatch[0];
  let newTag = tag;
  if (!/(?<![a-zA-Z-])width\s*=/i.test(tag)) {
    newTag = newTag.replace(/<svg\b/i, `<svg width="${w}"`);
  }
  if (!/(?<![a-zA-Z-])height\s*=/i.test(tag)) {
    newTag = newTag.replace(/<svg\b/i, `<svg height="${h}"`);
  }
  return {
    svg: newTag === tag ? str : str.replace(tag, newTag),
    width: w,
    height: h,
  };
}

function hexToRgba(hex, fallback = [0, 0, 255, 255]) {
  if (typeof hex !== 'string') return fallback;
  const m = hex.trim().match(/^#?([0-9a-fA-F]{6})$/);
  if (!m) return fallback;
  const n = parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, 255];
}

function penColorToCss(color4f) {
  if (!Array.isArray(color4f) || color4f.length < 3) return 'rgba(0,0,255,1)';
  const r = Math.round(Math.max(0, Math.min(1, color4f[0])) * 255);
  const g = Math.round(Math.max(0, Math.min(1, color4f[1])) * 255);
  const b = Math.round(Math.max(0, Math.min(1, color4f[2])) * 255);
  const a = color4f.length >= 4 ? Math.max(0, Math.min(1, color4f[3])) : 1;
  return `rgba(${r},${g},${b},${a})`;
}

export class SoftwareRenderer {
  constructor(bitmapCache = new Map()) {
    this._bitmapCache = bitmapCache;
    this._nextSkinId = 1;
    this._nextDrawableId = 1;
    this._skins = new Map();
    this._drawables = new Map();
    this._bubbles = new Map();
    this._layerGroupOrder = [];
    this._layerGroups = new Map();
    this._allDrawables = [];
    this.canvas = createCanvas(STAGE_WIDTH, STAGE_HEIGHT);
    this._ctx = this.canvas.getContext('2d');
    this.dirty = false;
    this._xLeft = -HALF_W;
    this._xRight = HALF_W;
    this._yBottom = -HALF_H;
    this._yTop = HALF_H;
  }

  get _nativeSize() {
    return [STAGE_WIDTH, STAGE_HEIGHT];
  }

  getNativeSize() {
    return [STAGE_WIDTH, STAGE_HEIGHT];
  }

  resize() {
    // Fixed 480x360 logical stage
  }

  setLayerGroupOrdering(groupNames) {
    this._layerGroupOrder = [...groupNames];
    for (const g of groupNames) {
      if (!this._layerGroups.has(g)) {
        this._layerGroups.set(g, []);
      }
    }
    this._rebuildAllDrawables();
  }

  _rebuildAllDrawables() {
    const out = [];
    for (const g of this._layerGroupOrder) {
      const list = this._layerGroups.get(g) || [];
      for (const id of list) out.push(id);
    }
    for (const [g, list] of this._layerGroups.entries()) {
      if (!this._layerGroupOrder.includes(g)) {
        for (const id of list) out.push(id);
      }
    }
    this._allDrawables = out;
  }

  _allocateSkin(skin) {
    const id = this._nextSkinId++;
    skin.id = id;
    this._skins.set(id, skin);
    return id;
  }

  _rasterizeSvg(svgInput) {
    const svgStr = typeof svgInput === 'string'
      ? svgInput
      : Buffer.from(svgInput).toString('utf-8');
    const { svg, width, height } = ensureSvgDimensions(svgStr);
    try {
      const resvg = new Resvg(svg, {
        fitTo: { mode: 'width', value: Math.max(1, Math.round(width)) },
        font: { loadSystemFonts: true },
      });
      const rendered = resvg.render();
      const pw = rendered.width;
      const ph = rendered.height;
      const pixels = new Uint8ClampedArray(rendered.pixels);
      const cvs = createCanvas(pw, ph);
      const ctx = cvs.getContext('2d');
      ctx.putImageData(new ImageData(pixels, pw, ph), 0, 0);
      return { width: pw, height: ph, logicalW: width, logicalH: height, pixels, canvas: cvs };
    } catch {
      const pw = Math.max(1, Math.round(width));
      const ph = Math.max(1, Math.round(height));
      const cvs = createCanvas(pw, ph);
      return {
        width: pw,
        height: ph,
        logicalW: width,
        logicalH: height,
        pixels: new Uint8ClampedArray(pw * ph * 4),
        canvas: cvs,
      };
    }
  }

  createSVGSkin(svgData, rotationCenter) {
    const ras = this._rasterizeSvg(svgData);
    const rc = rotationCenter ? [rotationCenter[0], rotationCenter[1]] : [ras.logicalW / 2, ras.logicalH / 2];
    return this._allocateSkin({
      kind: 'svg',
      width: ras.logicalW,
      height: ras.logicalH,
      pixelWidth: ras.width,
      pixelHeight: ras.height,
      resolution: 1,
      rotationCenter: rc,
      pixels: ras.pixels,
      canvas: ras.canvas,
    });
  }

  updateSVGSkin(skinId, svgData, rotationCenter) {
    const skin = this._skins.get(skinId);
    if (!skin) return;
    const ras = this._rasterizeSvg(svgData);
    skin.width = ras.logicalW;
    skin.height = ras.logicalH;
    skin.pixelWidth = ras.width;
    skin.pixelHeight = ras.height;
    skin.pixels = ras.pixels;
    skin.canvas = ras.canvas;
    if (rotationCenter) skin.rotationCenter = [rotationCenter[0], rotationCenter[1]];
  }

  _extractBitmap(imgData) {
    if (!imgData) {
      const cvs = createCanvas(1, 1);
      return { width: 1, height: 1, pixels: new Uint8ClampedArray(4), canvas: cvs };
    }
    if (imgData.data && imgData.width && imgData.height) {
      const pw = imgData.width;
      const ph = imgData.height;
      const pixels = new Uint8ClampedArray(imgData.data);
      const cvs = createCanvas(pw, ph);
      cvs.getContext('2d').putImageData(new ImageData(pixels, pw, ph), 0, 0);
      return { width: pw, height: ph, pixels, canvas: cvs };
    }
    if (imgData.width && imgData.height && typeof imgData.getContext === 'function') {
      const pw = imgData.width;
      const ph = imgData.height;
      const ctx = imgData.getContext('2d');
      const idata = ctx.getImageData(0, 0, pw, ph);
      return { width: pw, height: ph, pixels: new Uint8ClampedArray(idata.data), canvas: imgData };
    }
    if (imgData._md5 && this._bitmapCache.has(imgData._md5)) {
      return this._extractBitmap(this._bitmapCache.get(imgData._md5));
    }
    const cvs = createCanvas(Math.max(1, imgData.width || 1), Math.max(1, imgData.height || 1));
    try {
      const ctx = cvs.getContext('2d');
      ctx.drawImage(imgData, 0, 0);
      const idata = ctx.getImageData(0, 0, cvs.width, cvs.height);
      return { width: cvs.width, height: cvs.height, pixels: new Uint8ClampedArray(idata.data), canvas: cvs };
    } catch {
      return { width: 1, height: 1, pixels: new Uint8ClampedArray(4), canvas: cvs };
    }
  }

  createBitmapSkin(imgData, bitmapResolution = 1, rotationCenter) {
    const res = bitmapResolution || 1;
    const bmp = this._extractBitmap(imgData);
    const w = bmp.width / res;
    const h = bmp.height / res;
    const rc = rotationCenter ? [rotationCenter[0] / res, rotationCenter[1] / res] : [w / 2, h / 2];
    return this._allocateSkin({
      kind: 'bitmap',
      width: w,
      height: h,
      pixelWidth: bmp.width,
      pixelHeight: bmp.height,
      resolution: res,
      rotationCenter: rc,
      pixels: bmp.pixels,
      canvas: bmp.canvas,
    });
  }

  updateBitmapSkin(skinId, imgData, bitmapResolution = 1, rotationCenter) {
    const skin = this._skins.get(skinId);
    if (!skin) return;
    const res = bitmapResolution || 1;
    const bmp = this._extractBitmap(imgData);
    skin.width = bmp.width / res;
    skin.height = bmp.height / res;
    skin.pixelWidth = bmp.width;
    skin.pixelHeight = bmp.height;
    skin.resolution = res;
    skin.pixels = bmp.pixels;
    skin.canvas = bmp.canvas;
    skin.rotationCenter = rotationCenter ? [rotationCenter[0] / res, rotationCenter[1] / res] : [skin.width / 2, skin.height / 2];
  }

  createTextSkin(type, text, points) {
    return this._allocateSkin({
      kind: 'text',
      bubbleType: type || 'say',
      text: String(text || ''),
      points: points || [0, 0],
      width: 100,
      height: 40,
      pixelWidth: 100,
      pixelHeight: 40,
      resolution: 1,
      rotationCenter: [0, 40],
      pixels: new Uint8ClampedArray(0),
      canvas: null,
    });
  }

  updateTextSkin(skinId, type, text, points) {
    const skin = this._skins.get(skinId);
    if (!skin) return;
    skin.bubbleType = type || 'say';
    skin.text = String(text || '');
    skin.points = points || [0, 0];
  }

  createPenSkin() {
    const cvs = createCanvas(STAGE_WIDTH, STAGE_HEIGHT);
    const ctx = cvs.getContext('2d');
    return this._allocateSkin({
      kind: 'pen',
      width: STAGE_WIDTH,
      height: STAGE_HEIGHT,
      pixelWidth: STAGE_WIDTH,
      pixelHeight: STAGE_HEIGHT,
      resolution: 1,
      rotationCenter: [HALF_W, HALF_H],
      canvas: cvs,
      ctx,
      pixels: new Uint8ClampedArray(STAGE_WIDTH * STAGE_HEIGHT * 4),
    });
  }

  _syncPenPixels(skin) {
    if (skin && skin.kind === 'pen') {
      skin.pixels = new Uint8ClampedArray(skin.ctx.getImageData(0, 0, STAGE_WIDTH, STAGE_HEIGHT).data);
    }
  }

  penClear(skinId) {
    const skin = this._skins.get(skinId);
    if (!skin || skin.kind !== 'pen') return;
    skin.ctx.clearRect(0, 0, STAGE_WIDTH, STAGE_HEIGHT);
    skin.pixels.fill(0);
  }

  penPoint(skinId, penAttributes, x, y) {
    const skin = this._skins.get(skinId);
    if (!skin || skin.kind !== 'pen') return;
    const d = Math.max(1, penAttributes?.diameter || 1);
    skin.ctx.fillStyle = penColorToCss(penAttributes?.color4f);
    skin.ctx.beginPath();
    skin.ctx.arc(x + HALF_W, HALF_H - y, d / 2, 0, Math.PI * 2);
    skin.ctx.fill();
    this._syncPenPixels(skin);
  }

  penLine(skinId, penAttributes, x0, y0, x1, y1) {
    const skin = this._skins.get(skinId);
    if (!skin || skin.kind !== 'pen') return;
    skin.ctx.strokeStyle = penColorToCss(penAttributes?.color4f);
    skin.ctx.lineWidth = Math.max(1, penAttributes?.diameter || 1);
    skin.ctx.lineCap = 'round';
    skin.ctx.beginPath();
    skin.ctx.moveTo(x0 + HALF_W, HALF_H - y0);
    skin.ctx.lineTo(x1 + HALF_W, HALF_H - y1);
    skin.ctx.stroke();
    this._syncPenPixels(skin);
  }

  penStamp(skinId, stampId) {
    const skin = this._skins.get(skinId);
    const drawable = this._drawables.get(stampId);
    if (!skin || skin.kind !== 'pen' || !drawable) return;
    this._drawDrawableOnCtx(skin.ctx, drawable);
    this._syncPenPixels(skin);
  }

  destroySkin(skinId) {
    this._skins.delete(skinId);
  }

  getSkinSize(skinId) {
    const skin = this._skins.get(skinId);
    return skin ? [skin.width, skin.height] : [0, 0];
  }

  getSkinRotationCenter(skinId) {
    const skin = this._skins.get(skinId);
    return skin ? [skin.rotationCenter[0], skin.rotationCenter[1]] : [0, 0];
  }

  createDrawable(group = 'sprite') {
    const id = this._nextDrawableId++;
    const d = {
      id,
      group,
      skinId: NONE_ID,
      position: [0, 0],
      direction: 90,
      scale: [100, 100],
      visible: true,
      effects: { color: 0, fisheye: 0, whirl: 0, pixelate: 0, mosaic: 0, brightness: 0, ghost: 0 },
    };
    this._drawables.set(id, d);
    if (!this._layerGroups.has(group)) this._layerGroups.set(group, []);
    this._layerGroups.get(group).push(id);
    this._rebuildAllDrawables();
    return id;
  }

  destroyDrawable(drawableId, group) {
    this._drawables.delete(drawableId);
    const g = group || null;
    if (g && this._layerGroups.has(g)) {
      const list = this._layerGroups.get(g);
      const idx = list.indexOf(drawableId);
      if (idx !== -1) list.splice(idx, 1);
    } else {
      for (const list of this._layerGroups.values()) {
        const idx = list.indexOf(drawableId);
        if (idx !== -1) list.splice(idx, 1);
      }
    }
    this._rebuildAllDrawables();
  }

  updateDrawableProperties(drawableId, props) {
    const d = this._drawables.get(drawableId);
    if (!d || !props) return;
    if ('skinId' in props) d.skinId = props.skinId;
    if ('position' in props && Array.isArray(props.position)) d.position = [props.position[0], props.position[1]];
    if ('direction' in props) d.direction = props.direction;
    if ('scale' in props && Array.isArray(props.scale)) d.scale = [props.scale[0], props.scale[1]];
    if ('visible' in props) d.visible = Boolean(props.visible);
    for (const k of ['color', 'fisheye', 'whirl', 'pixelate', 'mosaic', 'brightness', 'ghost']) {
      if (k in props) d.effects[k] = props[k];
    }
  }

  updateDrawableSkinId(drawableId, skinId) {
    const d = this._drawables.get(drawableId);
    if (d) d.skinId = skinId;
  }

  updateDrawablePosition(drawableId, pos) {
    const d = this._drawables.get(drawableId);
    if (d && Array.isArray(pos)) d.position = [pos[0], pos[1]];
  }

  updateDrawableDirectionScale(drawableId, direction, scale) {
    const d = this._drawables.get(drawableId);
    if (!d) return;
    if (direction !== undefined) d.direction = direction;
    if (Array.isArray(scale)) d.scale = [scale[0], scale[1]];
  }

  updateDrawableVisible(drawableId, visible) {
    const d = this._drawables.get(drawableId);
    if (d) d.visible = Boolean(visible);
  }

  updateDrawableEffect(drawableId, effectName, value) {
    const d = this._drawables.get(drawableId);
    if (d) d.effects[effectName] = value;
  }

  getDrawableOrder(drawableId) {
    const d = this._drawables.get(drawableId);
    if (!d) return -1;
    const list = this._layerGroups.get(d.group) || [];
    return list.indexOf(drawableId);
  }

  setDrawableOrder(drawableId, order, group, optIsRelative = false) {
    const d = this._drawables.get(drawableId);
    if (!d) return 0;
    const g = group || d.group;
    const list = this._layerGroups.get(g);
    if (!list) return 0;
    const oldIdx = list.indexOf(drawableId);
    if (oldIdx === -1) return 0;
    list.splice(oldIdx, 1);
    let newIdx = optIsRelative ? oldIdx + order : order;
    newIdx = Math.max(0, Math.min(list.length, Math.round(newIdx)));
    list.splice(newIdx, 0, drawableId);
    this._rebuildAllDrawables();
    return newIdx;
  }

  getCurrentSkinSize(drawableId) {
    const d = this._drawables.get(drawableId);
    if (!d) return [0, 0];
    return this.getSkinSize(d.skinId);
  }

  _getTransform(d) {
    const skin = this._skins.get(d.skinId);
    if (!skin) return null;
    const sx = d.scale[0] / 100;
    const sy = d.scale[1] / 100;
    // Scratch direction 90° = upright unrotated (0 rad in canvas/math)
    const rad = ((90 - d.direction) * Math.PI) / 180;
    const cos = Math.cos(rad);
    const sin = Math.sin(rad);
    return { skin, sx, sy, cos, sin, rad };
  }

  getBounds(drawableId) {
    const d = this._drawables.get(drawableId);
    if (!d) return { left: 0, right: 0, top: 0, bottom: 0, width: 0, height: 0 };
    const t = this._getTransform(d);
    if (!t || t.skin.width <= 0 || t.skin.height <= 0) {
      return { left: d.position[0], right: d.position[0], top: d.position[1], bottom: d.position[1], width: 0, height: 0 };
    }
    const { skin, sx, sy, cos, sin } = t;
    const rcX = skin.rotationCenter[0];
    const rcY = skin.rotationCenter[1];
    // Local corners in Scratch Y-up coords relative to rotation center
    const lx0 = -rcX * sx;
    const lx1 = (skin.width - rcX) * sx;
    const ly0 = (rcY - skin.height) * sy;
    const ly1 = rcY * sy;
    const corners = [
      [lx0, ly0], [lx1, ly0], [lx1, ly1], [lx0, ly1],
    ];
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    for (const [cx, cy] of corners) {
      const wx = d.position[0] + cx * cos - cy * sin;
      const wy = d.position[1] + cx * sin + cy * cos;
      if (wx < minX) minX = wx;
      if (wx > maxX) maxX = wx;
      if (wy < minY) minY = wy;
      if (wy > maxY) maxY = wy;
    }
    return {
      left: minX,
      right: maxX,
      top: maxY,
      bottom: minY,
      width: maxX - minX,
      height: maxY - minY,
    };
  }

  getBoundsForBubble(drawableId) {
    return this.getBounds(drawableId);
  }

  getFencedPositionOfDrawable(drawableId, position) {
    const d = this._drawables.get(drawableId);
    if (!d) return [position[0], position[1]];
    const b = this.getBounds(drawableId);
    const halfW = Math.min(HALF_W - 15, (b.width || 0) / 2);
    const halfH = Math.min(HALF_H - 15, (b.height || 0) / 2);
    const dx = position[0] - d.position[0];
    const dy = position[1] - d.position[1];
    let x = position[0];
    let y = position[1];
    const maxX = STAGE_WIDTH / 2 + halfW;
    const maxY = STAGE_HEIGHT / 2 + halfH;
    if (x > maxX) x = maxX;
    if (x < -maxX) x = -maxX;
    if (y > maxY) y = maxY;
    if (y < -maxY) y = -maxY;
    // Keep at least ~15px inside stage if bounds were huge
    if (Number.isNaN(x)) x = dx;
    if (Number.isNaN(y)) y = dy;
    return [x, y];
  }

  _sampleDrawablePixel(d, t, worldX, worldY) {
    const { skin, sx, sy, cos, sin } = t;
    if (!skin.pixels || skin.pixels.length === 0 || Math.abs(sx) < 1e-6 || Math.abs(sy) < 1e-6) {
      return null;
    }
    const dx = worldX - d.position[0];
    const dy = worldY - d.position[1];
    // Inverse rotation (Scratch Y-up)
    const lx = (dx * cos + dy * sin) / sx;
    const ly = (-dx * sin + dy * cos) / sy;
    // Convert local Y-up relative to rotation center -> skin top-left pixel coords
    const skinX = lx + skin.rotationCenter[0];
    const skinY = skin.rotationCenter[1] - ly;
    const px = Math.floor(skinX * (skin.pixelWidth / skin.width));
    const py = Math.floor(skinY * (skin.pixelHeight / skin.height));
    if (px < 0 || py < 0 || px >= skin.pixelWidth || py >= skin.pixelHeight) return null;
    const off = (py * skin.pixelWidth + px) * 4;
    const a = skin.pixels[off + 3];
    if (a < 10) return null;
    return [skin.pixels[off], skin.pixels[off + 1], skin.pixels[off + 2], a];
  }

  isTouchingDrawables(drawableId, candidateIds) {
    const a = this._drawables.get(drawableId);
    if (!a || !a.visible) return false;
    const ta = this._getTransform(a);
    if (!ta || !ta.skin.pixels || ta.skin.pixels.length === 0) return false;
    const ba = this.getBounds(drawableId);
    for (const cid of candidateIds || []) {
      if (cid === drawableId) continue;
      const b = this._drawables.get(cid);
      if (!b || !b.visible) continue;
      const tb = this._getTransform(b);
      if (!tb || !tb.skin.pixels || tb.skin.pixels.length === 0) continue;
      const bb = this.getBounds(cid);
      const minX = Math.max(-HALF_W, Math.floor(Math.max(ba.left, bb.left)));
      const maxX = Math.min(HALF_W, Math.ceil(Math.min(ba.right, bb.right)));
      const minY = Math.max(-HALF_H, Math.floor(Math.max(ba.bottom, bb.bottom)));
      const maxY = Math.min(HALF_H, Math.ceil(Math.min(ba.top, bb.top)));
      if (minX > maxX || minY > maxY) continue;
      for (let y = minY; y <= maxY; y++) {
        for (let x = minX; x <= maxX; x++) {
          if (this._sampleDrawablePixel(a, ta, x, y) && this._sampleDrawablePixel(b, tb, x, y)) {
            return true;
          }
        }
      }
    }
    return false;
  }

  isTouchingColor(drawableId, color3b, mask3b) {
    const a = this._drawables.get(drawableId);
    if (!a || !a.visible) return false;
    const ta = this._getTransform(a);
    if (!ta || !ta.skin.pixels || ta.skin.pixels.length === 0) return false;
    this.draw();
    const bgData = this._ctx.getImageData(0, 0, STAGE_WIDTH, STAGE_HEIGHT).data;
    const ba = this.getBounds(drawableId);
    const minX = Math.max(-HALF_W, Math.floor(ba.left));
    const maxX = Math.min(HALF_W - 1, Math.ceil(ba.right));
    const minY = Math.max(-HALF_H + 1, Math.floor(ba.bottom));
    const maxY = Math.min(HALF_H, Math.ceil(ba.top));
    const cr = color3b[0] & 0xf8, cg = color3b[1] & 0xf8, cb = color3b[2] & 0xf0;
    const mr = mask3b ? mask3b[0] : 0xff, mg = mask3b ? mask3b[1] : 0xff, mb = mask3b ? mask3b[2] : 0xff;
    for (let y = minY; y <= maxY; y++) {
      for (let x = minX; x <= maxX; x++) {
        if (!this._sampleDrawablePixel(a, ta, x, y)) continue;
        if (mask3b) {
          const pa = this._sampleDrawablePixel(a, ta, x, y);
          if (((pa[0] ^ mr) & 0xf8) || ((pa[1] ^ mg) & 0xf8) || ((pa[2] ^ mb) & 0xf0)) continue;
        }
        const cx = Math.floor(x + HALF_W);
        const cy = Math.floor(HALF_H - y);
        if (cx < 0 || cy < 0 || cx >= STAGE_WIDTH || cy >= STAGE_HEIGHT) continue;
        const off = (cy * STAGE_WIDTH + cx) * 4;
        if (
          Math.abs((bgData[off] & 0xf8) - cr) <= 8 &&
          Math.abs((bgData[off + 1] & 0xf8) - cg) <= 8 &&
          Math.abs((bgData[off + 2] & 0xf0) - cb) <= 16
        ) {
          return true;
        }
      }
    }
    return false;
  }

  drawableTouching(drawableId, worldX, worldY, candidateIds = null) {
    // scratch-vm passes Scratch stage coords (x in [-240,240], y in [-180,180])
    const d = this._drawables.get(drawableId);
    if (!d || !d.visible) return false;
    const t = this._getTransform(d);
    if (!t || !t.skin.pixels || t.skin.pixels.length === 0) return false;
    if (this._sampleDrawablePixel(d, t, worldX, worldY) !== null) return true;
    if (Array.isArray(candidateIds) && candidateIds.length > 0) {
      return this.isTouchingDrawables(drawableId, candidateIds);
    }
    return false;
  }

  pick(centerX, centerY, touchWidth = 1, touchHeight = 1, candidateIds = null) {
    // centerX, centerY are top-left canvas pixel coordinates [0..480, 0..360]
    const worldX = centerX - HALF_W;
    const worldY = HALF_H - centerY;
    const allowed = candidateIds ? new Set(candidateIds) : null;
    for (let i = this._allDrawables.length - 1; i >= 0; i--) {
      const id = this._allDrawables[i];
      if (allowed && !allowed.has(id)) continue;
      const d = this._drawables.get(id);
      if (!d || !d.visible) continue;
      const t = this._getTransform(d);
      if (!t || t.skin.kind === 'text' || t.skin.kind === 'pen') continue;
      const halfTW = Math.max(0, Math.floor((touchWidth - 1) / 2));
      const halfTH = Math.max(0, Math.floor((touchHeight - 1) / 2));
      for (let dy = -halfTH; dy <= halfTH; dy++) {
        for (let dx = -halfTW; dx <= halfTW; dx++) {
          if (this._sampleDrawablePixel(d, t, worldX + dx, worldY + dy)) {
            return id;
          }
        }
      }
    }
    return NONE_ID;
  }

  extractColor(x, y, radius = 1) {
    this.draw();
    const cx = Math.max(0, Math.min(STAGE_WIDTH - 1, Math.floor(x + HALF_W)));
    const cy = Math.max(0, Math.min(STAGE_HEIGHT - 1, Math.floor(HALF_H - y)));
    const d = this._ctx.getImageData(cx, cy, 1, 1).data;
    return { data: new Uint8ClampedArray([d[0], d[1], d[2], d[3]]) };
  }

  _drawDrawableOnCtx(ctx, d) {
    const t = this._getTransform(d);
    if (!t || !t.skin.canvas) return;
    const { skin, sx, sy, rad } = t;
    const ghostAlpha = Math.max(0, Math.min(1, 1 - (d.effects.ghost || 0) / 100));
    if (ghostAlpha <= 0) return;
    ctx.save();
    ctx.globalAlpha = ghostAlpha;
    ctx.translate(HALF_W + d.position[0], HALF_H - d.position[1]);
    ctx.rotate(-rad);
    ctx.scale(sx, sy);
    ctx.drawImage(skin.canvas, -skin.rotationCenter[0], -skin.rotationCenter[1], skin.width, skin.height);
    ctx.restore();
  }

  draw() {
    const ctx = this._ctx;
    ctx.fillStyle = '#FFFFFF';
    ctx.fillRect(0, 0, STAGE_WIDTH, STAGE_HEIGHT);
    for (const id of this._allDrawables) {
      const d = this._drawables.get(id);
      if (!d || !d.visible) continue;
      const skin = this._skins.get(d.skinId);
      if (!skin || skin.kind === 'text') continue;
      this._drawDrawableOnCtx(ctx, d);
    }
    this.dirty = false;
  }

  _drawMonitors(ctx, vm) {
    const state = vm.runtime.getMonitorState?.();
    if (!state) return;
    const entries = typeof state.values === 'function' ? [...state.values()] : [];
    for (const m of entries) {
      const visible = typeof m.get === 'function' ? m.get('visible') : m.visible;
      if (!visible) continue;
      const x = (typeof m.get === 'function' ? m.get('x') : m.x) ?? 5;
      const y = (typeof m.get === 'function' ? m.get('y') : m.y) ?? 5;
      const mode = (typeof m.get === 'function' ? m.get('mode') : m.mode) || 'default';
      const id = typeof m.get === 'function' ? m.get('id') : m.id;
      const spriteName = typeof m.get === 'function' ? m.get('spriteName') : m.spriteName;
      const params = typeof m.get === 'function' ? m.get('params') : m.params;
      const label = (params && (params.VARIABLE || params.LIST)) || id;
      let val = typeof m.get === 'function' ? m.get('value') : m.value;
      if (val === undefined) {
        const tgt = spriteName ? vm.runtime.getSpriteTargetByName(spriteName) : vm.runtime.getTargetForStage();
        const vobj = tgt?.variables?.[id];
        val = vobj ? vobj.value : '';
      }
      const valStr = Array.isArray(val) ? `[${val.slice(0, 6).join(', ')}]` : String(val);

      ctx.save();
      ctx.font = 'bold 12px "Microsoft YaHei", "Noto Sans CJK SC", sans-serif';
      if (mode === 'large') {
        const vw = Math.max(36, ctx.measureText(valStr).width + 18);
        ctx.fillStyle = '#FF8C1A';
        ctx.strokeStyle = '#FFFFFF';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.roundRect(x, y, vw, 24, 5);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#FFFFFF';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(valStr, x + vw / 2, y + 12.5);
      } else {
        const labelStr = spriteName ? `${spriteName}: ${label}` : String(label);
        const lw = ctx.measureText(labelStr).width;
        const vw = Math.max(28, ctx.measureText(valStr).width + 14);
        const boxW = lw + vw + 18;
        ctx.fillStyle = '#E5F0FF';
        ctx.strokeStyle = 'rgba(0,0,0,0.18)';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.roundRect(x, y, boxW, 22, 5);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#1F2937';
        ctx.textAlign = 'left';
        ctx.textBaseline = 'middle';
        ctx.fillText(labelStr, x + 7, y + 11.5);
        ctx.fillStyle = '#FF8C1A';
        ctx.beginPath();
        ctx.roundRect(x + lw + 12, y + 3, vw, 16, 4);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.textAlign = 'center';
        ctx.fillText(valStr, x + lw + 12 + vw / 2, y + 11.5);
      }
      ctx.restore();
    }
  }

  setBubble(targetId, type, text) {
    if (!text) {
      this._bubbles.delete(targetId);
    } else {
      this._bubbles.set(targetId, { type: type || 'say', text: String(text) });
    }
  }

  _drawBubbles(ctx, vm) {
    for (const target of vm.runtime.targets) {
      if (!target.visible || target.isStage) continue;
      const bubble = this._bubbles.get(target.id) || target.getCustomState?.('Scratch.looks');
      if (!bubble || !bubble.text) continue;
      const text = String(bubble.text);
      ctx.save();
      ctx.font = '12px "Microsoft YaHei", "Noto Sans CJK SC", sans-serif';
      const tw = Math.min(200, ctx.measureText(text).width + 16);
      const th = 26;
      const bx = Math.max(4, Math.min(STAGE_WIDTH - tw - 4, HALF_W + target.x + 12));
      const by = Math.max(4, Math.min(STAGE_HEIGHT - th - 4, HALF_H - target.y - 42));
      ctx.fillStyle = '#FFFFFF';
      ctx.strokeStyle = '#94A3B8';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(bx, by, tw, th, 8);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#1E293B';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(text, bx + 8, by + th / 2);
      ctx.restore();
    }
  }

  renderPng(vm) {
    this.draw();
    this._drawBubbles(this._ctx, vm);
    this._drawMonitors(this._ctx, vm);
    return this.canvas.toBuffer('image/png');
  }
}
