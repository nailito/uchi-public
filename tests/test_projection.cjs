const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

// Charger les calculs du Leaflet livré avec Uchi, sans ouvrir de navigateur.
const context = {navigator:{userAgent:"test",platform:"node"},screen:{},setTimeout,clearTimeout,
  document:{documentElement:{style:{}},addEventListener(){},createElement(){return {};},createElementNS(){return {};}}};
context.window = context;
vm.createContext(context);
for (const file of ["assets/leaflet.js","projection-pixel.js","geographie.js"]) {
  vm.runInContext(fs.readFileSync(path.join(__dirname,"..",file),"utf8"),context,{filename:file});
}
const {L,UchiProjection:geo,GEO_PARIS} = context;
const paris = L.latLng(48.8566,2.3522);

test("le plan garde le nord en haut et le relief commence avec les tuiles de niveau 15", () => {
  const north = L.latLng(paris.lat + 0.001,paris.lng);
  for (const z of [12,14,14.25,14.5,15,17]) {
    const here = geo.crs.latLngToPoint(paris,z);
    const ahead = geo.crs.latLngToPoint(north,z);
    assert.ok(ahead.y < here.y);
    if (z < 14.5) assert.equal(ahead.x,here.x);
    else assert.ok(ahead.x > here.x);
    assert.ok(geo.crs.pointToLatLng(ahead,z).distanceTo(north) < 0.001);
  }
});

test("le recadrage englobe chaque sommet du secteur dans la projection retenue", () => {
  const map = {getMinZoom:() => 10,getMaxZoom:() => 19,getSize:() => L.point(700,500),
    options:{zoomSnap:1},setView(center,zoom){return {center,zoom};}};
  for (const d of GEO_PARIS.districts) {
    const outline = d.geometry.coordinates[0].map(([lon,lat]) => [lat,lon]);
    const {center,zoom} = geo.fit(map,geo.extent(outline),16,16);
    const middle = geo.crs.latLngToPoint(center,zoom);
    for (const ll of outline) {
      const offset = geo.crs.latLngToPoint(L.latLng(ll),zoom).subtract(middle);
      assert.ok(Math.abs(offset.x) <= 334 && Math.abs(offset.y) <= 234, d.name);
    }
  }
});

test("au téléphone, Paris sans les bois remplit la largeur en vue de dessus", () => {
  const map = {getMinZoom:() => 10,getMaxZoom:() => 19,getSize:() => L.point(390,540),
    options:{zoomSnap:.25},setView(center,zoom){return {center,zoom};}};
  const outline = GEO_PARIS.districts.flatMap(d => d.geometry.coordinates[0].map(([lon,lat]) => [lat,lon]));
  const before = geo.fit(map,geo.extent(outline),18,14), after = geo.fit(map,geo.extent(geo.builtCity),10,14);
  assert.ok(after.zoom >= before.zoom + .5, `${before.zoom} puis ${after.zoom}`);
  assert.equal(geo.mode(after.zoom),"plan");
  const middle = geo.crs.latLngToPoint(after.center,after.zoom);
  // Seuls les 12e et 16e, agrandis par leur bois, peuvent dépasser.
  for (const d of GEO_PARIS.districts.filter(d => d.number !== 12 && d.number !== 16)) {
    for (const [lon,lat] of d.geometry.coordinates[0]) {
      const offset = geo.crs.latLngToPoint(L.latLng(lat,lon),after.zoom).subtract(middle);
      assert.ok(Math.abs(offset.x) <= 195 && Math.abs(offset.y) <= 270,d.name);
    }
  }
});
