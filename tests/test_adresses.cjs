const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {pathToFileURL} = require("node:url");

const root = path.join(__dirname, "..");
const asset = path.join(root, "assets/adresses-paris.js");
const source = fs.readFileSync(path.join(root, "adresses.js"), "utf8");
const index = fs.readFileSync(asset, "utf8");

function page({failFirst = false} = {}) {
  let loads = 0;
  const document = {
    baseURI:pathToFileURL(path.join(root,"index.html")).href,
    createElement() { return {remove() {}}; },
    head:{append(script) {
      loads++;
      assert.equal(script.src,pathToFileURL(asset).href);
      queueMicrotask(() => {
        if (failFirst && loads === 1) { script.onerror(); return; }
        vm.runInContext(index,env);
        script.onload();
      });
    }}
  };
  const env = vm.createContext({window:{},document,URL});
  vm.runInContext(source,env);
  return {search:env.window.UchiAdresses.search, window:env.window, get loads() {return loads;}};
}

test("première recherche locale, requêtes simultanées et réessai après une panne", async () => {
  const ui = page({failFirst:true});
  assert.equal((await ui.search("")).length,0);
  assert.equal(ui.loads,0);
  await assert.rejects(ui.search("Rivoli"), /indisponible/);
  const hits = await Promise.all([ui.search("Rivoli"),ui.search("Rue de la Paix")]);
  assert.equal(ui.loads,2);
  assert.ok(hits.every(rows => rows.length));
  assert.equal((await ui.search("Rue du Bac"))[0].kind,"street");
  assert.equal(ui.loads,2);
});

test("numéro, code postal, accents, ponctuation, suffixes et précision de la BAN", async () => {
  const ui = page();
  const queries = ["99 R. de Rivoli, 75001 PARIS", "99 rue de Rivoli, Paris 1er arrondissement"];
  for (const q of queries) {
    const [hit] = await ui.search(q);
    assert.equal(hit.label,"99 Rue de Rivoli, 75001 Paris");
    assert.equal(hit.kind,"address");
    assert.ok(Math.abs(hit.lat - 48.862725) < 0.0003 && Math.abs(hit.lon - 2.334832) < 0.0003);
  }
  assert.equal((await ui.search("1 rue de l’hotel-de-ville 75004"))[0].street,"Rue de l'Hôtel de Ville");
  assert.equal((await ui.search("48bis rue de rivoli 4e"))[0].number,"48 B");
  assert.equal((await ui.search("25 ter Rue de Rivoli 4ème arrondissement de Paris"))[0].number,"25 T");
  assert.equal((await ui.search("99999 Rue de Rivoli")).length,0);
  assert.equal((await ui.search("999 rue de Rivoli")).length,0);
  assert.equal((await ui.search("99 rue de Rivoli 75011")).length,0);
});

test("une adresse sur une voie inconnue ne renvoie aucun résultat", async () => {
  const ui = page();
  assert.equal((await ui.search("12 rue du Hibou Invisible, 75001 Paris")).length,0);
});

test("voies et secteurs distincts, vingt arrondissements, aucun numéro interpolé", async () => {
  const ui = page();
  const hits = await ui.search("Rue de Rivoli");
  assert.deepEqual([...hits].map(hit => hit.postcode).sort(), ["75001","75004"]);
  assert.ok(hits.every(hit => hit.kind === "street" && !hit.number));
  assert.equal((await ui.search("Rue de la Pompe Paris 16e"))[0].postcode,"75116");
  const data = ui.window.UchiAdressesParis;
  const districts = new Set(data.streets.map(r => +r[1].slice(-2)));
  assert.equal(districts.size,20);
  assert.ok(data.count > 140000);
  assert.equal(data.streets.reduce((n,r) => n + r[4].length / 3, 0),data.count);
});
