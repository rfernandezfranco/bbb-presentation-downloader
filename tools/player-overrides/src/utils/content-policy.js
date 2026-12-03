const INTERNAL_FILES = new Set([
  'captions.json', 'slides_new.xml', 'cursor.xml', 'deskshare.xml',
  'external_videos.json', 'layout.xml', 'metadata.xml', 'notes.html', 'panzooms.xml',
  'polls.json', 'shapes.svg', 'tldraw.json', 'presentation_text.json',
]);
const PRESENTATION_FILE = /^presentation\/(?:[A-Za-z0-9][A-Za-z0-9._-]*\/)*[A-Za-z0-9][A-Za-z0-9._-]*\.(?:png|jpe?g|gif|webp|svg)$/;
const THUMBNAIL_FILE = /^thumbnails\/[A-Za-z0-9][A-Za-z0-9._-]*\.(?:png|jpe?g|gif|webp|svg)$/;
const MEDIA_FILES = /^(?:video\/webcams\.(?:mp4|webm)|audio\/audio\.webm|deskshare\/deskshare\.(?:mp4|webm))$/;
const CAPTION_FILE = /^caption_[A-Za-z0-9_-]{1,64}\.vtt$/;
const COLOR = /^(?:none|transparent|currentColor|#[0-9a-f]{3,8}|(?:rgb|rgba|hsl|hsla)\([0-9.,% ]+\))$/i;
const LENGTH = /^(?:0|[0-9]+(?:\.[0-9]+)?(?:px|em|rem|%)?)$/i;
const OPACITY = /^(?:0|1|0?\.[0-9]+|1\.0+)$/;

const STYLE_RULES = {
  'stroke': value => COLOR.test(value) || /^(?:#[0-9a-f]{3,8}|[a-z]+)$/i.test(value),
  'fill': value => COLOR.test(value) || /^(?:#[0-9a-f]{3,8}|[a-z]+)$/i.test(value),
  'stroke-width': value => LENGTH.test(value),
  'fill-opacity': value => OPACITY.test(value),
  'stroke-opacity': value => OPACITY.test(value),
  'stroke-dasharray': value => /^(?:[0-9]+(?:\.[0-9]+)?)(?:[ ,]+[0-9]+(?:\.[0-9]+)?)*$/.test(value),
  'stroke-linecap': value => /^(?:butt|round|square)$/.test(value),
  'stroke-linejoin': value => /^(?:arcs|bevel|miter|miter-clip|round)$/.test(value),
};

function safeString(value) {
  return typeof value === 'string' && value.length > 0 && value.length <= 1024;
}

export function safeRecordingPath(value) {
  if (!safeString(value) || !/^[\x21-\x7e]+$/.test(value)) return false;
  if (value.startsWith('/') || value.includes('\\') || value.includes('%')
      || value.includes('?') || value.includes('#')) return false;
  if (INTERNAL_FILES.has(value)) return true;
  return PRESENTATION_FILE.test(value)
    || THUMBNAIL_FILE.test(value)
    || MEDIA_FILES.test(value)
    || CAPTION_FILE.test(value);
}

export function safeStyle(data) {
  const style = {};
  if (typeof data !== 'string' || data.length > 4096) return style;
  data.split(';').forEach(item => {
    const split = item.split(':');
    if (split.length !== 2) return;
    const key = split[0].trim().toLowerCase();
    const value = split[1].trim();
    const rule = Object.prototype.hasOwnProperty.call(STYLE_RULES, key) ? STYLE_RULES[key] : null;
    if (rule && rule(value)) style[key] = value;
  });
  return style;
}

export function safeColor(value) {
  return typeof value === 'string' && COLOR.test(value) ? value : 'none';
}

export function safeLength(value) {
  return typeof value === 'string' && LENGTH.test(value) ? value : '0';
}

const DROP_KEYS = new Set(['url', 'src', 'href', 'assetId', 'meta', 'embedUrl',
  '__proto__', 'constructor', 'prototype']);
const DROP_TYPES = new Set(['embed', 'bookmark', 'image', 'video', 'group']);
const ALLOWED_TYPES = new Set(['draw', 'geo', 'line', 'arrow', 'text', 'highlight',
  'note', 'frame', 'sticky', 'rectangle', 'ellipse', 'triangle']);

function clean(value, depth = 0) {
  if (depth > 12 || value === null || value === undefined) return value;
  if (Array.isArray(value)) return value.map(item => clean(item, depth + 1));
  if (typeof value !== 'object') return value;
  const result = {};
  Object.keys(value).forEach(key => {
    if (DROP_KEYS.has(key)) return;
    result[key] = clean(value[key], depth + 1);
  });
  return result;
}

export function safeTldrawShape(shape) {
  if (!shape || typeof shape !== 'object' || typeof shape.type !== 'string'
      || !ALLOWED_TYPES.has(shape.type) || DROP_TYPES.has(shape.type)
      || typeof shape.id !== 'string' || shape.id.length > 256) {
    return null;
  }
  return clean(shape);
}
