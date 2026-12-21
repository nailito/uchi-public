"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

const root = path.join(__dirname,"..");
const read = name => fs.readFileSync(path.join(root,name),"utf8");

// Page minimale : « servir » décide de ce que chaque fichier demandé dépose dans window.
function page(servir) {
  const window = {}, demandes = [];
  const document = {createElement:() => ({remove() {}}),head:{append(script) {
    demandes.push(script.src);
    queueMicrotask(() => servir(window,demandes.length) ? script.onload() : script.onerror());
  }}};
  vm.runInContext(read("chargement.js"),vm.createContext({window,document,Promise,Error}));
  return {window,demandes};
}

test("la liste n’attend ni les temps à pied ni le dessin général de Paris", () => {
  const scripts = [...read("index.html").matchAll(/<script[^>]+src="([^"]+)"/g)].map(match => match[1]);
  assert.ok(scripts.includes("chargement.js"));
  assert.ok(!scripts.includes("assets/marche-metro.js"));
  assert.ok(!scripts.includes("assets/paris-pixel/overview.js"));
  assert.ok(fs.statSync(path.join(root,"assets/paris-pixel/manifest.js")).size < 100_000);
});

test("un fichier différé n’est demandé qu’une fois, même par plusieurs appels", async () => {
  const {window,demandes} = page(w => { w.Trajets = {routes:{}}; return true; });
  const charger = window.UchiChargement.differe("trajets.js",() => window.Trajets);
  const [a,b] = await Promise.all([charger(),charger()]);
  assert.equal(a,window.Trajets);
  assert.equal(b,a);
  assert.equal(await charger(),a);
  assert.deepEqual(demandes,["trajets.js"]);
});

test("un échec est signalé puis l’appel suivant réessaie", async () => {
  const {window,demandes} = page((w,essai) => { if (essai > 1) w.Trajets = {}; return essai > 1; });
  const charger = window.UchiChargement.differe("trajets.js",() => window.Trajets);
  await assert.rejects(charger(),/trajets\.js/);
  assert.equal(await charger(),window.Trajets);
  assert.equal(demandes.length,2);
});

test("un fichier reçu sans ses données compte comme un échec", async () => {
  const {window} = page(() => true);
  await assert.rejects(window.UchiChargement.differe("trajets.js",() => window.Trajets)(),/trajets\.js/);
});
