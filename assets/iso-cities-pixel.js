/* Sprite rasterizer, projection and palettes adapted from iso-cities
   https://github.com/RayNCooper/iso-cities/tree/bf09d9da33230f04f8cf18c1e39364569c484890

MIT License

Copyright (c) 2026 Dennis Reinkober

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

NOTE: This license covers the source code of iso-cities only. Map data
fetched at runtime comes from OpenStreetMap and is licensed separately under
the Open Database License (ODbL). See ATTRIBUTION.md.

*/
var UchiIsoCities = (() => {
  var __defProp = Object.defineProperty;
  var __getOwnPropDesc = Object.getOwnPropertyDescriptor;
  var __getOwnPropNames = Object.getOwnPropertyNames;
  var __hasOwnProp = Object.prototype.hasOwnProperty;
  var __defNormalProp = (obj, key, value) => key in obj ? __defProp(obj, key, { enumerable: true, configurable: true, writable: true, value }) : obj[key] = value;
  var __export = (target, all) => {
    for (var name in all)
      __defProp(target, name, { get: all[name], enumerable: true });
  };
  var __copyProps = (to, from, except, desc) => {
    if (from && typeof from === "object" || typeof from === "function") {
      for (let key of __getOwnPropNames(from))
        if (!__hasOwnProp.call(to, key) && key !== except)
          __defProp(to, key, { get: () => from[key], enumerable: !(desc = __getOwnPropDesc(from, key)) || desc.enumerable });
    }
    return to;
  };
  var __toCommonJS = (mod) => __copyProps(__defProp({}, "__esModule", { value: true }), mod);
  var __publicField = (obj, key, value) => __defNormalProp(obj, typeof key !== "symbol" ? key + "" : key, value);

  // uchi-exports.ts
  var uchi_exports_exports = {};
  __export(uchi_exports_exports, {
    createProjector: () => createProjector,
    getTheme: () => getTheme,
    paintTileSprites: () => paintTileSprites
  });

  // src/render/color.ts
  function hex(value) {
    let s = value.trim().replace(/^#/, "");
    if (s.length === 3) s = s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
    if (s.length !== 6 || !/^[0-9a-fA-F]{6}$/.test(s)) {
      throw new Error(`Invalid hex colour: ${value}`);
    }
    return [
      parseInt(s.slice(0, 2), 16),
      parseInt(s.slice(2, 4), 16),
      parseInt(s.slice(4, 6), 16)
    ];
  }
  function clamp(n, min, max) {
    return n < min ? min : n > max ? max : n;
  }
  function shade(c, factor) {
    return [clamp(c[0] * factor, 0, 255), clamp(c[1] * factor, 0, 255), clamp(c[2] * factor, 0, 255)];
  }
  function mix(a, b, t) {
    const u = clamp(t, 0, 1);
    return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, a[2] + (b[2] - a[2]) * u];
  }
  function lighten(c, amount) {
    return mix(c, [255, 255, 255], amount);
  }
  function darken(c, amount) {
    return mix(c, [0, 0, 0], amount);
  }
  function luminance(c) {
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function quantiseFactor(t, steps, min, max) {
    const u = clamp(t, 0, 1);
    const level = Math.min(steps - 1, Math.floor(u * steps));
    return min + (max - min) * level / Math.max(1, steps - 1);
  }
  var BAYER_8 = (() => {
    const m = Array.from({ length: 8 }, () => new Array(8).fill(0));
    for (let y = 0; y < 8; y++) {
      for (let x = 0; x < 8; x++) {
        let v = 0;
        let mask = 4;
        let bit = 0;
        while (mask > 0) {
          const bx = x & mask ? 1 : 0;
          const by = y & mask ? 1 : 0;
          v |= (bx ^ by) << 2 * bit + 1 | by << 2 * bit;
          mask >>= 1;
          bit++;
        }
        m[y][x] = v;
      }
    }
    return m;
  })();

  // src/render/palette.ts
  function nearest(color, palette) {
    let best = palette[0];
    let bestDistance = Infinity;
    for (const candidate of palette) {
      const dr = color[0] - candidate[0];
      const dg = color[1] - candidate[1];
      const db = color[2] - candidate[2];
      const d = dr * dr + dg * dg + db * db;
      if (d < bestDistance) {
        bestDistance = d;
        best = candidate;
      }
    }
    return best;
  }
  function buildTheme(spec) {
    var _a, _b, _c;
    const palette = (_a = spec.quantise) == null ? void 0 : _a.map(hex);
    const q = (c) => palette ? nearest(c, palette) : c;
    const sky = hex(spec.sky);
    const ground = hex(spec.ground);
    const water = hex(spec.water);
    const greenery = hex(spec.greenery);
    const asphalt = hex(spec.asphalt);
    const ink = hex(spec.ink);
    const paper = hex(spec.paper);
    const landmark = hex(spec.landmark);
    const straw = mix(greenery, [222, 205, 130], 0.55);
    const greenPair = (base) => [q(base), q(darken(base, 0.07))];
    return {
      name: spec.name,
      description: spec.description,
      sky: q(sky),
      ground: [q(ground), q(darken(ground, 0.045))],
      groundEdge: q(darken(ground, 0.35)),
      water: [q(water), q(darken(water, 0.09))],
      waterShore: q(lighten(water, 0.22)),
      green: {
        park: greenPair(greenery),
        forest: greenPair(darken(greenery, 0.2)),
        garden: greenPair(lighten(greenery, 0.08)),
        grass: greenPair(lighten(greenery, 0.14)),
        farmland: greenPair(straw),
        cemetery: greenPair(darken(greenery, 0.1)),
        pitch: greenPair(mix(greenery, [120, 170, 110], 0.4))
      },
      sand: [q(mix(ground, [232, 216, 168], 0.75)), q(mix(ground, [216, 199, 150], 0.75))],
      landcover: {
        residential: q(mix(ground, hex((_b = spec.roofs[0]) != null ? _b : spec.ink), 0.07)),
        industrial: q(mix(ground, asphalt, 0.35)),
        commercial: q(mix(ground, hex((_c = spec.roofs[2]) != null ? _c : spec.ink), 0.09)),
        parking: q(mix(ground, asphalt, 0.6))
      },
      road: {
        motorway: q(lighten(asphalt, 0.1)),
        trunk: q(lighten(asphalt, 0.08)),
        primary: q(lighten(asphalt, 0.06)),
        secondary: q(lighten(asphalt, 0.03)),
        tertiary: q(asphalt),
        residential: q(darken(asphalt, 0.03)),
        service: q(darken(asphalt, 0.07)),
        pedestrian: q(mix(asphalt, ground, 0.45)),
        cycleway: q(mix(asphalt, ground, 0.35)),
        footway: q(mix(asphalt, ground, 0.55)),
        track: q(mix(asphalt, ground, 0.65)),
        steps: q(mix(asphalt, ground, 0.4))
      },
      roadCasing: q(darken(asphalt, 0.34)),
      rail: q(darken(asphalt, 0.2)),
      railTie: q(darken(asphalt, 0.45)),
      shadow: q(mix(darken(ground, 0.45), ink, 0.35)),
      shadowAlpha: spec.shadowAlpha,
      outline: q(ink),
      roofs: spec.roofs.map((c) => q(hex(c))),
      walls: spec.walls.map((c) => q(hex(c))),
      landmarkRoof: q(landmark),
      landmarkWall: q(lighten(landmark, 0.55)),
      tree: {
        canopy: [q(darken(greenery, 0.16)), q(darken(greenery, 0.36))],
        trunk: q(mix(darken(greenery, 0.5), [90, 62, 44], 0.6))
      },
      window: {
        dark: q(hex(spec.window.dark)),
        lit: spec.window.lit ? q(hex(spec.window.lit)) : null,
        litChance: spec.window.litChance
      },
      // Labels sit on the sky, so their contrast has to follow it: dark ink on a
      // bright sky, light paper on a dark one.
      ...luminance(sky) < 110 ? { text: q(paper), textShadow: q(ink) } : { text: q(ink), textShadow: q(paper) }
    };
  }
  var SPECS = [
    {
      name: "daylight",
      description: "Clear midday light, warm roofs, dry pavement.",
      sky: "#bcdff0",
      ground: "#cdc8b0",
      water: "#4c9fc4",
      greenery: "#78ab55",
      asphalt: "#aaa79d",
      roofs: ["#c2705a", "#b05f4b", "#9c5744", "#8c6a58", "#98897a", "#7c8b8c", "#b98d52", "#6f8266"],
      walls: ["#e3d2bb", "#d9c6ae", "#cfbaa2", "#cbbcaa", "#ddd6c8", "#d1d6d4", "#e0cdad", "#ccd3c2"],
      landmark: "#5f9c8c",
      ink: "#3d3628",
      paper: "#f6f1e4",
      window: { dark: "#5c6b74", litChance: 0 },
      shadowAlpha: 0.26
    },
    {
      name: "dusk",
      description: "Low sun and long blue shadows, with the first lights on.",
      sky: "#3d3a63",
      ground: "#6a6070",
      water: "#3a5d8f",
      greenery: "#4e7355",
      asphalt: "#5f5867",
      roofs: ["#8f5347", "#7d4a41", "#6f4a45", "#6a5560", "#5f6472", "#7a5f4a", "#565f6b", "#84604f"],
      walls: ["#9b8b8a", "#918082", "#877a7e", "#8a8290", "#7f8390", "#9a8878", "#7c8492", "#a08a7d"],
      landmark: "#c98a4b",
      ink: "#241f33",
      paper: "#ece6f4",
      window: { dark: "#3a3450", lit: "#ffd98a", litChance: 0.45 },
      shadowAlpha: 0.3
    },
    {
      name: "night",
      description: "Deep night, windows glowing, streets barely lit.",
      sky: "#111426",
      ground: "#262b3d",
      water: "#16233f",
      greenery: "#1f3a2c",
      asphalt: "#2f3448",
      roofs: ["#3a3140", "#33303c", "#2e3340", "#3d3a44", "#2b3242", "#3f3536", "#343d48", "#2f3a3c"],
      walls: ["#454050", "#3f3c4c", "#3a3a4a", "#4a4654", "#383f52", "#4c4245", "#3f4856", "#3a4650"],
      landmark: "#6b4f7a",
      ink: "#080a12",
      paper: "#cfd6ee",
      window: { dark: "#1c2033", lit: "#ffd27a", litChance: 0.62 },
      shadowAlpha: 0.34
    },
    {
      name: "noir",
      description: "Greyscale, high contrast, no colour at all.",
      sky: "#d8d8d8",
      ground: "#b4b4b4",
      water: "#8e8e8e",
      greenery: "#9a9a9a",
      asphalt: "#a0a0a0",
      roofs: ["#5a5a5a", "#4e4e4e", "#666666", "#454545", "#727272", "#3c3c3c", "#5f5f5f", "#4a4a4a"],
      walls: ["#dcdcdc", "#d0d0d0", "#e4e4e4", "#c6c6c6", "#eaeaea", "#bcbcbc", "#d6d6d6", "#c8c8c8"],
      landmark: "#2e2e2e",
      ink: "#121212",
      paper: "#ffffff",
      window: { dark: "#3a3a3a", litChance: 0 },
      shadowAlpha: 0.28
    },
    {
      name: "gameboy",
      description: "The original four-tone DMG palette, and nothing else.",
      sky: "#9bbc0f",
      ground: "#8bac0f",
      water: "#306230",
      greenery: "#306230",
      asphalt: "#8bac0f",
      roofs: ["#0f380f", "#306230", "#0f380f", "#306230", "#0f380f", "#306230", "#0f380f", "#306230"],
      walls: ["#9bbc0f", "#8bac0f", "#9bbc0f", "#8bac0f", "#9bbc0f", "#8bac0f", "#9bbc0f", "#8bac0f"],
      landmark: "#0f380f",
      ink: "#0f380f",
      paper: "#9bbc0f",
      window: { dark: "#0f380f", lit: "#9bbc0f", litChance: 0.4 },
      shadowAlpha: 0.5,
      quantise: ["#0f380f", "#306230", "#8bac0f", "#9bbc0f"]
    },
    {
      name: "blueprint",
      description: "White line-work on drafting blue, like a site plan.",
      sky: "#0b2545",
      ground: "#133a63",
      water: "#1b5480",
      greenery: "#1a4a66",
      asphalt: "#17406b",
      roofs: ["#7fb2d9", "#6ba3cf", "#89bfe0", "#5f9ac6", "#9dcbe8", "#74aad3", "#82b6dc", "#68a0cb"],
      walls: ["#c9e2f5", "#bcd9f0", "#d4e9f8", "#b0d1ec", "#dcf0fb", "#c2dff3", "#cbe4f6", "#b6d5ee"],
      landmark: "#ffd166",
      // Light ink: on a blueprint the lines are white and the paper is blue.
      ink: "#dceefb",
      paper: "#f2f9ff",
      window: { dark: "#2a6591", litChance: 0 },
      shadowAlpha: 0.22
    },
    {
      name: "sepia",
      description: "Aged paper and brown ink, like a survey from 1890.",
      sky: "#e9ddc2",
      ground: "#d8c9a6",
      water: "#b3a37c",
      greenery: "#b0a377",
      asphalt: "#c4b590",
      roofs: ["#8a6b47", "#7d6040", "#967752", "#6f5638", "#a3865f", "#5f4a30", "#8f7350", "#755c3c"],
      walls: ["#e6d9bd", "#ddcfb2", "#efe3c8", "#d4c5a6", "#f2e8d2", "#cbbc9c", "#e2d5b8", "#d8c9ab"],
      landmark: "#4a3b28",
      ink: "#4a3b28",
      paper: "#f5ecd6",
      window: { dark: "#8a7550", litChance: 0 },
      shadowAlpha: 0.2
    },
    {
      name: "neon",
      description: "Synthwave after midnight \u2014 magenta, cyan and a lot of glow.",
      sky: "#12071f",
      ground: "#1e1030",
      water: "#0e2a4a",
      greenery: "#16324a",
      asphalt: "#251639",
      // Mostly dark, with one hot roof in eight. The glow comes from lit windows
      // rather than from the roofs  -  a whole skyline of fluorescent rooftops
      // reads as confetti, not as a city at night.
      roofs: ["#2a1b3d", "#241733", "#302046", "#ff2e88", "#281a3a", "#221530", "#352450", "#2b1c3e"],
      walls: ["#331c4a", "#2a1740", "#3a2154", "#2e1a45", "#412663", "#26153a", "#371f50", "#2c1943"],
      landmark: "#00e5ff",
      ink: "#080312",
      paper: "#ffd6f5",
      window: { dark: "#2a1740", lit: "#00e5ff", litChance: 0.7 },
      shadowAlpha: 0.38
    },
    {
      name: "autumn",
      description: "Late October \u2014 turning leaves and low warm light.",
      sky: "#cfe0e8",
      ground: "#c9b48c",
      water: "#5a8fa8",
      greenery: "#b5762e",
      asphalt: "#a89a86",
      roofs: ["#a8452a", "#8c3d28", "#c2622f", "#7a4a2a", "#b5561f", "#96502e", "#c47a35", "#6f3f22"],
      walls: ["#e6d3b0", "#dcc7a2", "#efdcbb", "#d3bd97", "#f2e3c6", "#cbb590", "#e0cda8", "#d8c39c"],
      landmark: "#5c4033",
      ink: "#3d2b1c",
      paper: "#f7efdc",
      window: { dark: "#6b5a45", lit: "#ffc978", litChance: 0.15 },
      shadowAlpha: 0.24
    },
    {
      name: "arctic",
      description: "Snow on the ground and a pale winter sky.",
      sky: "#dbe9f2",
      ground: "#eef4f8",
      water: "#8fc2d9",
      greenery: "#a7bcae",
      asphalt: "#c3cfd6",
      roofs: ["#5b7c96", "#4d6d87", "#6b8ca6", "#42607a", "#7a9bb5", "#39566e", "#628aa4", "#4a6e88"],
      walls: ["#f4f9fc", "#eaf2f7", "#fbfdfe", "#e0ebf2", "#ffffff", "#d6e4ee", "#f0f7fb", "#e6f0f6"],
      landmark: "#2d4a63",
      ink: "#243b4d",
      paper: "#ffffff",
      window: { dark: "#7d95a8", lit: "#ffe9b8", litChance: 0.2 },
      shadowAlpha: 0.18
    },
    {
      name: "newsprint",
      description: "Three tones of grey ink, like a broadsheet diagram.",
      sky: "#f2f0ea",
      ground: "#d8d5cd",
      water: "#8f8d87",
      greenery: "#9b9992",
      asphalt: "#b5b2ab",
      roofs: ["#1c1b19", "#8f8d87", "#1c1b19", "#8f8d87", "#1c1b19", "#8f8d87", "#1c1b19", "#8f8d87"],
      walls: ["#d8d5cd", "#f2f0ea", "#d8d5cd", "#f2f0ea", "#d8d5cd", "#f2f0ea", "#d8d5cd", "#f2f0ea"],
      landmark: "#1c1b19",
      ink: "#1c1b19",
      paper: "#f2f0ea",
      window: { dark: "#1c1b19", litChance: 0 },
      shadowAlpha: 0.4,
      // Three tones and nothing between them, so everything reads as flat ink.
      quantise: ["#1c1b19", "#8f8d87", "#d8d5cd", "#f2f0ea"]
    },
    {
      name: "candy",
      description: "Soft pastels, toy-town colours, gentle contrast.",
      sky: "#ffd9e8",
      ground: "#f4e7db",
      water: "#7fd4e8",
      greenery: "#8fd98a",
      asphalt: "#ddcbd2",
      roofs: ["#ff8fa3", "#ffb26b", "#c79bff", "#7fd4e8", "#ffd76b", "#8fd98a", "#ff9ecd", "#9ab8ff"],
      walls: ["#fff5ee", "#fff1e4", "#f7f0ff", "#eafaff", "#fff9e6", "#effbea", "#fff2f9", "#f0f3ff"],
      landmark: "#b06bff",
      ink: "#6b4a5a",
      paper: "#ffffff",
      window: { dark: "#c9aeba", lit: "#fff3b0", litChance: 0.25 },
      shadowAlpha: 0.16
    }
  ];
  var THEMES = Object.fromEntries(
    SPECS.map((spec) => [spec.name, buildTheme(spec)])
  );
  var THEME_NAMES = SPECS.map((s) => s.name);
  function getTheme(name) {
    const theme = THEMES[name];
    if (!theme) {
      throw new Error(`Unknown theme "${name}". Available: ${THEME_NAMES.join(", ")}`);
    }
    return theme;
  }
  function buildingColors(theme, index, landmark) {
    if (landmark) return { roof: theme.landmarkRoof, wall: theme.landmarkWall };
    const i = (index % theme.roofs.length + theme.roofs.length) % theme.roofs.length;
    return {
      roof: theme.roofs[i],
      wall: theme.walls[i % theme.walls.length]
    };
  }
  function jitterColor(color, unit, strength = 0.06) {
    return shade(color, 1 + (unit - 0.5) * 2 * strength);
  }

  // src/render/iso.ts
  function createProjector(options) {
    var _a;
    const { scale, originX, originY } = options;
    const verticalScale = scale * ((_a = options.verticalExaggeration) != null ? _a : 1);
    return {
      scale,
      verticalScale,
      originX,
      originY,
      project(x, y, z = 0) {
        return {
          x: originX + (x - y) * scale,
          y: originY + (x + y) * scale * 0.5 - z * verticalScale
        };
      },
      depth(x, y) {
        return x + y;
      }
    };
  }
  function projectRing(projector, ring, z = 0) {
    const out = new Array(ring.length);
    for (let i = 0; i < ring.length; i++) {
      const p = ring[i];
      out[i] = projector.project(p.x, p.y, z);
    }
    return out;
  }

  // src/util/rand.ts
  function hash32(input) {
    let h = 2166136261;
    for (let i = 0; i < input.length; i++) {
      h ^= input.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return h >>> 0;
  }
  function mix32(a, b) {
    let h = (a ^ Math.imul(b, 2654435761)) >>> 0;
    h = Math.imul(h ^ h >>> 16, 2246822507);
    h = Math.imul(h ^ h >>> 13, 3266489909);
    return (h ^ h >>> 16) >>> 0;
  }
  function stableUnit(id, seed, channel = "") {
    return mix32(hash32(`${id}:${channel}`), seed) / 4294967296;
  }
  function stableIndex(id, seed, n, channel = "") {
    if (n <= 0) return 0;
    return Math.min(n - 1, Math.floor(stableUnit(id, seed, channel) * n));
  }

  // src/render/raster.ts
  function solid(color) {
    return () => color;
  }
  function scanPath(rings, width, height, onSpan) {
    const edges = [];
    let minY = Infinity;
    let maxY = -Infinity;
    for (const ring of rings) {
      const n = ring.length;
      if (n < 3) continue;
      for (let i = 0; i < n; i++) {
        const a = ring[i];
        const b = ring[(i + 1) % n];
        if (a.y === b.y) continue;
        edges.push({ x0: a.x, y0: a.y, x1: b.x, y1: b.y });
        if (a.y < minY) minY = a.y;
        if (a.y > maxY) maxY = a.y;
        if (b.y < minY) minY = b.y;
        if (b.y > maxY) maxY = b.y;
      }
    }
    if (edges.length === 0) return;
    const yStart = Math.max(0, Math.floor(minY));
    const yEnd = Math.min(height - 1, Math.ceil(maxY));
    const crossings = [];
    for (let py = yStart; py <= yEnd; py++) {
      const sy = py + 0.5;
      crossings.length = 0;
      for (const e of edges) {
        const { y0, y1 } = e;
        if (sy >= y0 === sy >= y1) continue;
        const t = (sy - y0) / (y1 - y0);
        crossings.push(e.x0 + t * (e.x1 - e.x0));
      }
      if (crossings.length < 2) continue;
      crossings.sort((a, b) => a - b);
      for (let i = 0; i + 1 < crossings.length; i += 2) {
        const px0 = Math.max(0, Math.ceil(crossings[i] - 0.5));
        const px1 = Math.min(width - 1, Math.floor(crossings[i + 1] - 0.5));
        if (px1 >= px0) onSpan(py, px0, px1);
      }
    }
  }
  var Raster = class _Raster {
    constructor(width, height, background) {
      __publicField(this, "width");
      __publicField(this, "height");
      /** RGBA, 4 bytes per pixel, row-major. */
      __publicField(this, "data");
      /**
       * Optional coverage mask, one byte per pixel. While set, every write outside
       * it is discarded. Used to confine the ground and everything flat on it to a
       * boundary shape, while buildings  -  which stand up out of the ground plane  -
       * are drawn with it cleared.
       */
      __publicField(this, "clipMask", null);
      if (width <= 0 || height <= 0) throw new Error(`Raster: invalid size ${width}x${height}`);
      this.width = Math.floor(width);
      this.height = Math.floor(height);
      this.data = new Uint8ClampedArray(this.width * this.height * 4);
      if (background) this.clear(background);
    }
    clear(color, alpha = 255) {
      const { data } = this;
      for (let i = 0; i < data.length; i += 4) {
        data[i] = color[0];
        data[i + 1] = color[1];
        data[i + 2] = color[2];
        data[i + 3] = alpha;
      }
    }
    set(x, y, color) {
      const px = x | 0;
      const py = y | 0;
      if (px < 0 || py < 0 || px >= this.width || py >= this.height) return;
      if (this.clipMask && this.clipMask[py * this.width + px] === 0) return;
      const i = (py * this.width + px) * 4;
      this.data[i] = color[0];
      this.data[i + 1] = color[1];
      this.data[i + 2] = color[2];
      this.data[i + 3] = 255;
    }
    /** Source-over blend with a constant alpha in [0, 1]. */
    blend(x, y, color, alpha) {
      if (alpha >= 1) return this.set(x, y, color);
      if (alpha <= 0) return;
      const px = x | 0;
      const py = y | 0;
      if (px < 0 || py < 0 || px >= this.width || py >= this.height) return;
      if (this.clipMask && this.clipMask[py * this.width + px] === 0) return;
      const i = (py * this.width + px) * 4;
      const d = this.data;
      d[i] = d[i] + (color[0] - d[i]) * alpha;
      d[i + 1] = d[i + 1] + (color[1] - d[i + 1]) * alpha;
      d[i + 2] = d[i + 2] + (color[2] - d[i + 2]) * alpha;
      d[i + 3] = 255;
    }
    get(x, y) {
      const px = x | 0;
      const py = y | 0;
      if (px < 0 || py < 0 || px >= this.width || py >= this.height) return [0, 0, 0];
      const i = (py * this.width + px) * 4;
      return [this.data[i], this.data[i + 1], this.data[i + 2]];
    }
    fillRect(x, y, w, h, color) {
      const x0 = Math.max(0, Math.floor(x));
      const y0 = Math.max(0, Math.floor(y));
      const x1 = Math.min(this.width, Math.ceil(x + w));
      const y1 = Math.min(this.height, Math.ceil(y + h));
      for (let py = y0; py < y1; py++) {
        for (let px = x0; px < x1; px++) this.set(px, py, color);
      }
    }
    /**
     * Scanline-fills a path made of one or more rings using the even-odd rule,
     * so inner rings punch holes (courtyards, islands in lakes).
     */
    fillPath(rings, shader) {
      scanPath(rings, this.width, this.height, (y, x0, x1) => {
        for (let px = x0; px <= x1; px++) {
          const c = shader(px, y);
          if (c) this.set(px, y, c);
        }
      });
    }
    fillPolygon(ring, shader) {
      this.fillPath([ring], shader);
    }
    /** Bresenham line, one pixel wide. */
    line(x0, y0, x1, y1, color) {
      let ax = Math.round(x0);
      let ay = Math.round(y0);
      const bx = Math.round(x1);
      const by = Math.round(y1);
      const dx = Math.abs(bx - ax);
      const dy = -Math.abs(by - ay);
      const sx = ax < bx ? 1 : -1;
      const sy = ay < by ? 1 : -1;
      let err = dx + dy;
      const limit = dx - dy + 4;
      for (let guard = 0; guard <= limit; guard++) {
        this.set(ax, ay, color);
        if (ax === bx && ay === by) break;
        const e2 = 2 * err;
        if (e2 >= dy) {
          err += dy;
          ax += sx;
        }
        if (e2 <= dx) {
          err += dx;
          ay += sy;
        }
      }
    }
    /** Draws the closed outline of a ring. */
    outline(ring, color) {
      const n = ring.length;
      if (n < 2) return;
      for (let i = 0; i < n; i++) {
        const a = ring[i];
        const b = ring[(i + 1) % n];
        this.line(a.x, a.y, b.x, b.y, color);
      }
    }
    fillDisc(cx, cy, radius, color) {
      if (radius <= 0.5) {
        this.set(Math.round(cx), Math.round(cy), color);
        return;
      }
      const r2 = radius * radius;
      const x0 = Math.floor(cx - radius);
      const x1 = Math.ceil(cx + radius);
      const y0 = Math.floor(cy - radius);
      const y1 = Math.ceil(cy + radius);
      for (let py = y0; py <= y1; py++) {
        for (let px = x0; px <= x1; px++) {
          const dx = px + 0.5 - cx;
          const dy = py + 0.5 - cy;
          if (dx * dx + dy * dy <= r2) this.set(px, py, color);
        }
      }
    }
    /**
     * Draws a polyline with a given pixel width by filling one quad per
     * segment plus a disc at each interior joint. Good enough for roads, and it
     * keeps corners from developing notches.
     */
    strokePolyline(points, width, color) {
      if (points.length < 2) {
        if (points.length === 1) this.fillDisc(points[0].x, points[0].y, width / 2, color);
        return;
      }
      const half = Math.max(0.5, width / 2);
      const shader = solid(color);
      for (let i = 0; i < points.length - 1; i++) {
        const a = points[i];
        const b = points[i + 1];
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.hypot(dx, dy);
        if (len < 1e-6) continue;
        const nx = -dy / len * half;
        const ny = dx / len * half;
        this.fillPath(
          [
            [
              { x: a.x + nx, y: a.y + ny },
              { x: b.x + nx, y: b.y + ny },
              { x: b.x - nx, y: b.y - ny },
              { x: a.x - nx, y: a.y - ny }
            ]
          ],
          shader
        );
      }
      if (half > 1) {
        for (let i = 1; i < points.length - 1; i++) {
          this.fillDisc(points[i].x, points[i].y, half, color);
        }
      }
    }
    /** Nearest-neighbour upscale  -  the only correct way to enlarge pixel art. */
    scaleUp(factor) {
      const f = Math.max(1, Math.floor(factor));
      if (f === 1) return this;
      const out = new _Raster(this.width * f, this.height * f);
      for (let y = 0; y < this.height; y++) {
        for (let x = 0; x < this.width; x++) {
          const si = (y * this.width + x) * 4;
          const r = this.data[si];
          const g = this.data[si + 1];
          const b = this.data[si + 2];
          const a = this.data[si + 3];
          for (let dy = 0; dy < f; dy++) {
            let di = ((y * f + dy) * out.width + x * f) * 4;
            for (let dx = 0; dx < f; dx++) {
              out.data[di] = r;
              out.data[di + 1] = g;
              out.data[di + 2] = b;
              out.data[di + 3] = a;
              di += 4;
            }
          }
        }
      }
      return out;
    }
  };

  // src/render/render.ts
  var LIGHT = { x: 0.86, y: -0.51 };
  var WALL_SHADE_STEPS = 4;
  var MIN_SCALE_FOR_WINDOWS = 0.55;
  function drawShadows(raster, projector, scene, theme) {
    const alpha = theme.shadowAlpha;
    if (alpha <= 0) return;
    const shadowColor = theme.shadow;
    const blendShader = (x, y) => mix(raster.get(x, y), shadowColor, alpha);
    for (const building of scene.buildings) {
      const offset = Math.min(building.height * 0.45, 22);
      const dx = -LIGHT.x * offset;
      const dy = -LIGHT.y * offset;
      const rings = building.rings.map(
        (ring) => projectRing(
          projector,
          ring.map((p) => ({ x: p.x + dx, y: p.y + dy }))
        )
      );
      raster.fillPath(rings, blendShader);
    }
    for (const tree of scene.trees) {
      const offset = tree.size * 0.9;
      const centre = projector.project(
        tree.position.x - LIGHT.x * offset,
        tree.position.y - LIGHT.y * offset,
        0
      );
      const radius = Math.max(1, tree.size * projector.scale * 0.7);
      fillDiscBlend(raster, centre.x, centre.y, radius, shadowColor, alpha * 0.9);
    }
  }
  function fillDiscBlend(raster, cx, cy, radius, color, alpha) {
    const ry = Math.max(0.6, radius * 0.5);
    const x0 = Math.floor(cx - radius);
    const x1 = Math.ceil(cx + radius);
    const y0 = Math.floor(cy - ry);
    const y1 = Math.ceil(cy + ry);
    for (let py = y0; py <= y1; py++) {
      for (let px = x0; px <= x1; px++) {
        const dx = (px + 0.5 - cx) / radius;
        const dy = (py + 0.5 - cy) / ry;
        if (dx * dx + dy * dy <= 1) raster.blend(px, py, color, alpha);
      }
    }
  }
  function drawSprites(raster, projector, scene, theme, options) {
    const sprites = [];
    for (const building of scene.buildings) {
      sprites.push({
        kind: "building",
        depth: projector.depth(building.centroid.x, building.centroid.y),
        building
      });
    }
    for (const tree of scene.trees) {
      sprites.push({
        kind: "tree",
        depth: projector.depth(tree.position.x, tree.position.y),
        tree
      });
    }
    sprites.sort((a, b) => {
      if (a.depth !== b.depth) return a.depth - b.depth;
      const ai = a.kind === "building" ? a.building.id : a.tree.id;
      const bi = b.kind === "building" ? b.building.id : b.tree.id;
      return ai < bi ? -1 : ai > bi ? 1 : 0;
    });
    for (const sprite of sprites) {
      if (sprite.kind === "building") {
        drawBuilding(raster, projector, sprite.building, theme, options);
      } else {
        drawTree(raster, projector, sprite.tree, theme, options.seed);
      }
    }
  }
  function drawBuilding(raster, projector, building, theme, options) {
    const outer = building.rings[0];
    if (!outer || outer.length < 3) return;
    const { seed } = options;
    const tone = stableUnit(building.id, seed, "tone");
    let roofColor;
    let wallBase;
    if (building.highlighted) {
      roofColor = options.accent;
      wallBase = lighten(options.accent, 0.22);
    } else {
      const palette = buildingColors(
        theme,
        stableIndex(building.id, seed, theme.roofs.length, "colour"),
        building.landmark
      );
      roofColor = jitterColor(palette.roof, tone, 0.07);
      wallBase = jitterColor(palette.wall, tone, 0.05);
    }
    const height = building.height * (0.94 + stableUnit(building.id, seed, "height") * 0.12);
    const faces = [];
    const visible = new Array(outer.length).fill(false);
    for (let i = 0; i < outer.length; i++) {
      const a = outer[i];
      const b = outer[(i + 1) % outer.length];
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      if (Math.abs(dx) < 1e-9 && Math.abs(dy) < 1e-9) continue;
      const nx = dy;
      const ny = -dx;
      if (nx + ny <= 0) continue;
      visible[i] = true;
      const length = Math.hypot(nx, ny);
      const dot = nx / length * LIGHT.x + ny / length * LIGHT.y;
      const factor = quantiseFactor((dot + 1) / 2, WALL_SHADE_STEPS, 0.58, 1.02);
      faces.push({
        quad: [
          projector.project(a.x, a.y, 0),
          projector.project(b.x, b.y, 0),
          projector.project(b.x, b.y, height),
          projector.project(a.x, a.y, height)
        ],
        color: shade(wallBase, factor),
        index: i,
        ax: a.x,
        ay: a.y,
        bx: b.x,
        by: b.y
      });
    }
    for (const face of faces) {
      raster.fillPath([face.quad], solid(face.color));
    }
    if (options.windows && !building.highlighted && projector.scale >= MIN_SCALE_FOR_WINDOWS && height >= 5) {
      for (const face of faces) {
        drawWindows(raster, projector, building, face, height, theme, seed);
      }
    }
    const roofRings = building.rings.map((ring) => projectRing(projector, ring, height));
    raster.fillPath(roofRings, solid(roofColor));
    const footprintPixels = Math.sqrt(Math.max(0, building.area)) * projector.scale;
    if (options.outlines && (footprintPixels >= 2.5 || building.highlighted)) {
      const ink = theme.outline;
      for (const ring of roofRings) raster.outline(ring, ink);
      for (const face of faces) {
        const p0 = face.quad[0];
        const p1 = face.quad[1];
        raster.line(p0.x, p0.y, p1.x, p1.y, ink);
      }
      for (let i = 0; i < outer.length; i++) {
        const previous = visible[(i + outer.length - 1) % outer.length];
        if (visible[i] === previous) continue;
        const v = outer[i];
        const bottom = projector.project(v.x, v.y, 0);
        const top = projector.project(v.x, v.y, height);
        raster.line(bottom.x, bottom.y, top.x, top.y, ink);
      }
    }
  }
  function drawWindows(raster, projector, building, face, height, theme, seed) {
    const dx = face.bx - face.ax;
    const dy = face.by - face.ay;
    const length = Math.hypot(dx, dy);
    if (length < 4) return;
    const style = theme.window;
    const floorHeight = 3.2;
    const columnSpacing = 3.6;
    const inset = 1.6;
    const usable = length - inset * 2;
    if (usable < columnSpacing * 0.5) return;
    const columns = Math.max(1, Math.floor(usable / columnSpacing));
    const floors = Math.floor((height - 2.2) / floorHeight);
    if (floors < 1) return;
    const ux = dx / length;
    const uy = dy / length;
    const wPx = Math.max(1, Math.round(1.1 * projector.scale));
    const hPx = Math.max(1, Math.round(1.5 * projector.verticalScale));
    for (let floor = 0; floor < floors; floor++) {
      const z = 1.9 + floor * floorHeight;
      if (z + 1.5 > height - 0.4) break;
      for (let column = 0; column <= columns; column++) {
        const u = inset + usable * column / Math.max(1, columns);
        const key = `${face.index}:${floor}:${column}`;
        const roll = stableUnit(building.id, seed, key);
        const color = style.lit && roll < style.litChance ? style.lit : style.dark;
        if (!style.lit && roll < 0.08) continue;
        const p = projector.project(face.ax + ux * u, face.ay + uy * u, z);
        raster.fillRect(Math.round(p.x - wPx / 2), Math.round(p.y - hPx), wPx, hPx, color);
      }
    }
  }
  function drawTree(raster, projector, tree, theme, seed) {
    const trunkHeight = tree.size * 0.85;
    const base = projector.project(tree.position.x, tree.position.y, 0);
    const crownBase = projector.project(tree.position.x, tree.position.y, trunkHeight);
    const crownCentre = projector.project(tree.position.x, tree.position.y, trunkHeight + tree.size * 0.7);
    raster.line(base.x, base.y, crownBase.x, crownBase.y, theme.tree.trunk);
    const radius = Math.max(1.2, tree.size * projector.scale * 0.85);
    const [light, dark] = theme.tree.canopy;
    const wobble = (stableUnit(tree.id, seed, "crown") - 0.5) * 0.6;
    raster.fillDisc(crownCentre.x, crownCentre.y, radius, dark);
    raster.fillDisc(
      crownCentre.x - radius * 0.28 + wobble,
      crownCentre.y - radius * 0.3,
      radius * 0.72,
      light
    );
  }
  function paintTileSprites(rgba, width, projector, scene, theme, windows) {
    const raster = new Raster(width, width);
    raster.data.set(rgba);
    drawShadows(raster, projector, scene, theme);
    drawSprites(raster, projector, scene, theme, {
      seed: 0,
      windows,
      outlines: true,
      accent: theme.landmarkRoof
    });
    rgba.set(raster.data);
  }
  return __toCommonJS(uchi_exports_exports);
})();
