const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const {DatabaseSync} = require("node:sqlite");

const page = {window:{}, URL};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../selection-locale.js"), "utf8"), page);
const {open} = page.window.UchiSelectionLocale;
const MOT_DE_PASSE = require("node:crypto").randomUUID();
const annonce = (id, note) => ({id, title:"Annonce " + id, price:900, ...(note ? {note} : {})});

function disque() {
  const cles = new Map();
  return {
    get length() { return cles.size; },
    key: i => [...cles.keys()][i],
    setItem(k, v) { cles.set(k, v); },
    getItem: k => cles.get(k) ?? null,
    removeItem(k) { cles.delete(k); }
  };
}

// Même interface que la base D1 de Cloudflare, sur une vraie base SQLite en mémoire.
function base() {
  const sqlite = new DatabaseSync(":memory:");
  const prepare = (sql, valeurs = []) => ({bind: (...v) => prepare(sql, v), all: () => ({results: sqlite.prepare(sql).all(...valeurs)})});
  return {prepare, batch: async etapes => etapes.map(etape => etape.all())};
}

async function demander(env, corps, options = {}, liste = "favoris") {
  const {default: porte} = await import("../acces.mjs");
  return porte.fetch(new Request("https://uchi.test/api/" + liste, {method:"POST", body:corps, ...options, headers:{
    Authorization:"Basic " + Buffer.from("uchi:" + MOT_DE_PASSE).toString("base64"),
    Origin:"https://uchi.test", "Content-Type":"application/json", ...options.headers}}), env);
}
const site = () => ({UCHI_MOT_DE_PASSE:MOT_DE_PASSE, FAVORIS:base()});

// Comme la page, chaque échange porte sur les favoris et sur les annonces masquées.
async function echanger(env, appareil, pendant = () => {}) {
  const recus = await Promise.all(["favoris", "masquees"].map(async liste => {
    const envoi = appareil.aEnvoyer(liste);
    const reponse = await demander(env, JSON.stringify({changements:envoi}), {}, liste);
    assert.equal(reponse.status, 200);
    return [liste, (await reponse.json())[liste], envoi];
  }));
  pendant();
  return recus.map(recu => appareil.recevoir(...recu)).some(Boolean);
}
const ids = appareil => [...appareil.favorites.keys()].sort().join();
const masquees = appareil => [...appareil.hidden.keys()].sort().join();
const ancien = (...annonces) => {
  const stockage = disque(), avant = open(() => stockage);
  annonces.forEach(avant.favorite);
  return {stockage, ouvrir: () => open(() => stockage, {partage:true})};
};
const ancienMasquage = (...annonces) => {
  const appareil = ancien(), avant = open(() => appareil.stockage);
  annonces.forEach(avant.hide);
  return appareil;
};

test("les anciens favoris des deux appareils sont réunis, chacun gardant ses notes", async () => {
  const env = site(), tel = ancien(annonce("a"), annonce("b", "note du téléphone")).ouvrir(), mac = ancien(annonce("b"), annonce("c")).ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  await echanger(env, tel);
  assert.equal(ids(tel), "a,b,c");
  assert.equal(ids(mac), "a,b,c");
  assert.equal(tel.favorites.get("b").note, "note du téléphone");
  assert.equal(mac.favorites.get("b").note, undefined);
  assert.equal(await echanger(env, mac), false);
});

test("un retrait sur le Mac ne réapparaît pas, même si le téléphone n’a encore rien partagé", async () => {
  for (const dejaPartage of [true, false]) {
    const env = site(), telephone = ancien(annonce("a"), annonce("b")), mac = ancien(annonce("a")).ouvrir();
    if (dejaPartage) await echanger(env, telephone.ouvrir());
    await echanger(env, mac);
    mac.unfavorite("a");
    await echanger(env, mac);
    const tel = telephone.ouvrir();
    await echanger(env, tel);
    await echanger(env, mac);
    assert.equal(ids(telephone.ouvrir()), "b");
    assert.equal(ids(mac), "b");
    tel.favorite(annonce("a"));
    await echanger(env, tel);
    await echanger(env, mac);
    assert.equal(ids(mac), "a,b");
  }
});

test("deux ajouts simultanés et les changements faits hors connexion sont conservés", async () => {
  const env = site(), telephone = ancien(annonce("x")), tel = telephone.ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  tel.favorite(annonce("t"));
  tel.unfavorite("x");
  mac.favorite(annonce("m"));
  await Promise.all([echanger(env, telephone.ouvrir()), echanger(env, mac)]);
  const rouvert = telephone.ouvrir();
  await echanger(env, rouvert);
  await echanger(env, mac);
  assert.equal(ids(rouvert), "m,t");
  assert.equal(ids(mac), "m,t");
});

test("un changement fait pendant l’échange n’est pas écrasé par la réponse", async () => {
  const env = site(), tel = ancien(annonce("a")).ouvrir();
  await echanger(env, tel, () => { tel.unfavorite("a"); tel.favorite(annonce("b")); });
  assert.equal(ids(tel), "b");
  await echanger(env, tel);
  assert.equal(ids(tel), "b");
  const mac = ancien().ouvrir();
  await echanger(env, mac);
  assert.equal(ids(mac), "b");
});

test("une note survit au retrait fait ailleurs et revient avec le favori", async () => {
  const env = site(), telephone = ancien(annonce("a", "à visiter")), tel = telephone.ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  mac.unfavorite("a");
  await echanger(env, mac);
  await echanger(env, tel);
  assert.equal(ids(tel), "");
  mac.favorite(annonce("a"));
  await echanger(env, mac);
  const rouvert = telephone.ouvrir();
  await echanger(env, rouvert);
  assert.equal(rouvert.favorites.get("a").note, "à visiter");
});

test("un fichier importé rejoint les favoris partagés sans envoyer les notes", async () => {
  const env = site(), local = ancien(annonce("local", "secret")), tel = ancien(annonce("tel")).ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  mac.importData(open(() => local.stockage).exportData());
  assert.doesNotMatch(JSON.stringify(mac.aEnvoyer("favoris")), /secret/);
  await echanger(env, mac);
  await echanger(env, tel);
  assert.equal(ids(tel), "local,tel");
  assert.equal(ids(mac), "local,tel");
  assert.equal(mac.favorites.get("local").note, "secret");
});

test("les annonces déjà masquées sur les deux appareils sont réunies", async () => {
  const env = site(), telephone = ancienMasquage(annonce("a"), annonce("b")), mac = ancienMasquage(annonce("b"), annonce("c")).ouvrir();
  await echanger(env, telephone.ouvrir());
  assert.equal(await echanger(env, mac), true);
  const tel = telephone.ouvrir();
  assert.equal(await echanger(env, tel), true);
  assert.equal(masquees(tel), "a,b,c");
  assert.equal(masquees(mac), "a,b,c");
  assert.equal(masquees(telephone.ouvrir()), "a,b,c");
  assert.equal(mac.hidden.get("a").title, "Annonce a");
  assert.equal(ids(mac), "");
  assert.equal(await echanger(env, mac), false);
});

test("une annonce réaffichée sur le Mac redevient visible sur le téléphone, toujours en favori", async () => {
  const env = site(), telephone = ancien(annonce("a", "à visiter")), tel = telephone.ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  tel.hide(annonce("a"));
  await echanger(env, tel);
  await echanger(env, mac);
  assert.equal(masquees(mac), "a");
  assert.equal(ids(mac), "a");
  mac.unhide("a");
  await echanger(env, mac);
  const rouvert = telephone.ouvrir();
  await echanger(env, rouvert);
  assert.equal(masquees(rouvert), "");
  assert.equal(rouvert.favorites.get("a").note, "à visiter");
  assert.equal(ids(mac), "a");
});

test("une annonce réaffichée n’est pas masquée à nouveau par un appareil qui n’avait rien partagé", async () => {
  const env = site(), tel = ancienMasquage(annonce("a"), annonce("b")).ouvrir(), mac = ancienMasquage(annonce("a")).ouvrir();
  await echanger(env, mac);
  mac.unhide("a");
  await echanger(env, mac);
  await echanger(env, tel);
  await echanger(env, mac);
  assert.equal(masquees(tel), "b");
  assert.equal(masquees(mac), "b");
});

test("deux masquages faits sur des appareils différents sont conservés, même hors connexion", async () => {
  const env = site(), telephone = ancien(), tel = telephone.ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel);
  await echanger(env, mac);
  tel.hide(annonce("t"));
  mac.hide(annonce("m"));
  const rouvert = telephone.ouvrir();
  await Promise.all([echanger(env, rouvert), echanger(env, mac)]);
  await echanger(env, rouvert);
  await echanger(env, mac);
  assert.equal(masquees(rouvert), "m,t");
  assert.equal(masquees(mac), "m,t");
});

test("un masquage fait pendant l’échange n’est pas écrasé par la réponse", async () => {
  const env = site(), tel = ancienMasquage(annonce("a")).ouvrir(), mac = ancien().ouvrir();
  await echanger(env, tel, () => { tel.unhide("a"); tel.hide(annonce("b")); });
  assert.equal(masquees(tel), "b");
  await echanger(env, tel);
  await echanger(env, mac);
  assert.equal(masquees(mac), "b");
});

test("les annonces masquées d’un fichier importé rejoignent l’autre appareil", async () => {
  const env = site(), local = ancienMasquage(annonce("local")), tel = ancien().ouvrir(), mac = ancien().ouvrir();
  await echanger(env, mac);
  mac.importData(open(() => local.stockage).exportData());
  await echanger(env, mac);
  await echanger(env, tel);
  assert.equal(masquees(mac), "local");
  assert.equal(masquees(tel), "local");
});

test("la sélection partagée reste derrière le mot de passe et refuse un autre site", async () => {
  for (const liste of ["favoris", "masquees"]) {
    const demande = (env, corps, options) => demander(env, corps, options, liste);
    const vide = JSON.stringify({changements:[]}), env = site();
    assert.equal((await demande(env, vide, {headers:{Authorization:"Basic " + btoa("uchi:faux")}})).status, 401);
    assert.equal((await demande(env, vide, {headers:{Origin:"https://autre.test"}})).status, 403);
    assert.equal((await demande(env, vide, {headers:{"Content-Type":"text/plain"}})).status, 403);
    assert.equal((await demande(env, undefined, {method:"GET"})).status, 405);
    assert.equal((await demande({UCHI_MOT_DE_PASSE:MOT_DE_PASSE}, vide)).status, 503);
    for (const corps of ["{", "{}", "null", ...[null, {id:"a"}, {id:"a", action:"ajouter"}, {id:"a", action:"ajouter", annonce:{id:"b"}},
      {id:"", action:"retirer"}, {id:"a", action:"constructor"}].map(c => JSON.stringify({changements:[c]}))]) {
      assert.equal((await demande(env, corps)).status, 400, corps);
    }
  }
});
