const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = path.join(__dirname, "..");
const context = vm.createContext({window:{}});
function load(file) {
  vm.runInContext(fs.readFileSync(path.join(root, file), "utf8"), context, {filename:file});
}
load("geographie.js");
load("assets/paris-pixel/manifest.js");
load("assets/paris-pixel/overview.js");
const {UchiPixelData:data, GEO_PARIS:geo} = context.window;
function cell(lon,lat) {
  const x = Math.floor((lon - data.origin[0]) * data.metres[0] / data.size);
  const y = Math.floor((data.origin[1] - lat) * data.metres[1] / data.size);
  return x + "_" + y;
}

test("les contours complets des vingt arrondissements et des bois ont des cellules locales", () => {
  const available = new Set(data.cells);
  for (const key of available) assert.ok(fs.existsSync(path.join(root,"assets/paris-pixel/cells",key+".js")), key);
  assert.equal(geo.districts.length, 20);
  for (const d of geo.districts) {
    const polygons = d.geometry.type === "Polygon" ? [d.geometry.coordinates] : d.geometry.coordinates;
    for (const polygon of polygons) for (const [lon,lat] of polygon[0]) {
      assert.ok(available.has(cell(lon,lat)), "Contour du " + d.number + "e");
    }
    const key = cell(d.lon,d.lat);
    load("assets/paris-pixel/cells/" + key + ".js");
    const features = data.detail[key];
    assert.ok(features.some(([kind]) => kind === "building"), "Bâtiments du " + d.number + "e");
    assert.ok(features.some(([kind,,,,name]) => name && ["street","road","roadMajor"].includes(kind)), "Voies du " + d.number + "e");
  }
});

test("la Seine, les espaces verts et les ponts sont présents aux deux échelles", () => {
  const nearNotreDame = cell(2.35,48.853);
  load("assets/paris-pixel/cells/" + nearNotreDame + ".js");
  for (const features of [data.overview, data.detail[nearNotreDame]]) {
    assert.ok(features.some(([kind,,,,name]) => kind === "water" && name === "La Seine"));
    assert.ok(features.some(([kind]) => kind === "park"));
    assert.ok(features.some(([kind]) => kind === "bridgeMajor" || kind === "bridge"));
  }
});

test("les canevas du fond restent en mémoire pour éviter les relectures du processeur graphique", () => {
  // Un motif créé sur le processeur graphique puis peint dans une tuile en mémoire force Chrome
  // à relire ses pixels à chaque image : environ 2 s de blocage à l’ouverture (mesure du 7 décembre 2026).
  const source = fs.readFileSync(path.join(root,"paris-pixel.js"),"utf8");
  const contexts = [...source.matchAll(/getContext\(([^)]*)\)/g)].map(match => match[1]);
  assert.ok(contexts.length >= 2);
  for (const args of contexts) assert.match(args,/willReadFrequently:\s*true/,args);
});
