const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

const page = {window:{}, URL};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../selection-locale.js"), "utf8"), page);
const api = page.window.UchiSelectionLocale;

function storage() {
  const keys = new Map();
  return {
    get length() { return keys.size; },
    key(i) { return [...keys.keys()][i]; },
    setItem(k,v) { keys.set(k, v); },
    getItem(k) { return keys.get(k) ?? null; },
    removeItem(k) { keys.delete(k); }
  };
}
const criteria = {rooms:"2", budget:"1500", radius:"500", sort:"price", advertiserType:"particulier", lines:["1","14"],
  newOnly:true, maxAge:"90", paidAccess:"only", leaseAccess:"all", staleAccess:"all", visibleZone:true, view:{lat:48.859, lon:2.354, zoom:16}};
// La date d’export change à chaque appel.
const contenu = texte => ({...JSON.parse(texte),exportedAt:null});
const listing = {id:"exemple-1", title:"Chambre", type:"colocation", priceScope:"room",
  rentIncludingCharges:720, privateArea:14, totalArea:64, url:"https://example.org/1"};

test("un favori garde le tarif à la nuit et sa mention", () => {
  const disk = storage();
  const chambre = {id:"nuit", title:"Chambre", price:null, quotedPrice:60, pricePeriod:"la nuit", priceNote:"Hors budget mensuel."};
  api.open(() => disk).favorite(chambre);
  const {quotedPrice,pricePeriod,priceNote,price} = api.open(() => disk).favorites.get("nuit");
  assert.deepEqual([quotedPrice,pricePeriod,priceNote,price],[60,"la nuit","Hors budget mensuel.",undefined]);
});

test("les repères de consultation suivent chaque recherche et chaque source", () => {
  const disk = storage();
  const monday = {casanea:1000,colocs:900}, thursday = {casanea:4000,colocs:2700};
  const first = api.open(() => disk);
  first.seedConsultations(monday);
  first.setReview("Appartement");
  const review = api.open(() => disk);
  review.seedConsultations(thursday);
  assert.equal(review.openReview,"Appartement");
  assert.deepEqual({...review.consultations.get("Appartement")},monday);
  review.markConsulted("Appartement",thursday);
  const reopened = api.open(() => disk);
  assert.deepEqual({...reopened.consultations.get("Appartement")},thursday);
  assert.deepEqual({...reopened.consultations.get("Coloc")},monday);
  first.markConsulted("Appartement",{casanea:2000,colocs:1500});
  assert.deepEqual({...api.open(() => disk).consultations.get("Appartement")},thursday);
  reopened.dropSearch("Appartement");
  assert.equal(api.open(() => disk).openReview,undefined);
  assert.equal(api.open(() => disk).consultations.has("Appartement"),false);
});

test("recherches personnalisées et favoris après fermeture et réouverture", () => {
  const disk = storage(), session = api.open(() => disk);
  session.save("Appartement", criteria);
  session.dropSearch("Coloc");
  session.favorite(listing);
  const next = api.open(() => disk);
  assert.equal(next.persistent, true);
  assert.equal(next.searches.has("Coloc"), false);
  assert.deepEqual(JSON.parse(JSON.stringify(next.searches.get("Appartement"))), criteria);
  assert.deepEqual(JSON.parse(JSON.stringify(next.favorites.get(listing.id))), listing);
});

test("le mode marche et le seuil restent dans les recherches exportées et réimportées", () => {
  const disk = storage();
  const session = api.open(() => disk);
  const saved = {metroMode:"walk",walkMinutes:"8.5",station:"Pont Neuf"};
  session.save("À pied",saved);
  const restored = api.open(storage);
  restored.importData(api.open(() => disk).exportData());
  assert.deepEqual(JSON.parse(JSON.stringify(restored.searches.get("À pied"))),saved);
});

test("en stockage indisponible un aller-retour JSON conserve les critères et les favoris", () => {
  function blocked() { throw new Error("stockage désactivé"); }
  const session = api.open(blocked);
  session.save("Mes lignes", criteria);
  session.favorite(listing);
  const other = api.open(blocked);
  other.importData(session.exportData());
  assert.equal(other.persistent, false);
  assert.deepEqual(contenu(other.exportData()), contenu(session.exportData()));
  const before = contenu(other.exportData());
  const invalid = structuredClone(before);
  invalid.searches.push({name:"nouvelle", criteria:{budget:"1200"}});
  invalid.favorites.push({title:"Identifiant absent"});
  assert.throws(() => other.importData(JSON.stringify(invalid)));
  assert.deepEqual(contenu(other.exportData()), before);
});

test("un import interrompu par le quota garde le dernier état persistant complet", () => {
  const disk = storage(), session = api.open(() => disk);
  session.save("Appartement", {budget:"1000"});
  const original = disk.setItem.bind(disk);
  let writes = 0;
  disk.setItem = (key,value) => {
    if (++writes === 4) throw new Error("quota atteint");
    original(key,value);
  };
  session.importData(JSON.stringify({
    format:"uchi-selection", version:1,
    searches:[{name:"Appartement",criteria}, {name:"Nouvelle",criteria}],
    favorites:[{...listing,note:"À visiter"}], hidden:[listing]
  }));
  assert.equal(session.persistent, false);
  assert.equal(session.favorites.get(listing.id).rentIncludingCharges, 720);
  assert.equal(session.favorites.get(listing.id).note, "À visiter");
  assert.equal(session.hidden.has(listing.id), true);
  const reopened = api.open(() => disk);
  assert.equal(reopened.searches.get("Appartement").budget, "1000");
  assert.equal(reopened.searches.has("Nouvelle"), false);
  assert.equal(reopened.favorites.size, 0);
  assert.equal(reopened.hidden.size, 0);
});

test("l’export réimporte notes et annonces masquées et accepte un fichier antérieur", () => {
  const session = api.open(storage);
  const old = JSON.stringify({format:"uchi-selection",version:1,searches:[],favorites:[listing]});
  session.importData(old);
  assert.equal(session.favorites.size,1);
  assert.equal(session.hidden.size,0);
  session.setNote(listing.id,"Visite samedi\nVérifier le bail.");
  session.hide(listing);
  const backup = session.exportData();
  const imported = api.open(storage);
  imported.importData(backup);
  assert.deepEqual(contenu(imported.exportData()),contenu(backup));
  imported.importData(old);
  assert.equal(imported.favorites.get(listing.id).note,"Visite samedi\nVérifier le bail.");
  assert.equal(imported.hidden.has(listing.id),true);
});

function favoritesView(disk, listings, tracking) {
  class Element {
    children = [];
    dataset = {};
    constructor(tag) { this.tag = tag; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    setAttribute() {}
    focus() {}
    querySelectorAll(selector) {
      const descendants = this.children.filter(child => child instanceof Element);
      return descendants.flatMap(child => {
        const matches = selector.startsWith(".") ? child.className === selector.slice(1) : child.tag === selector;
        return [...(matches ? [child] : []),...child.querySelectorAll(selector)];
      });
    }
    get firstChild() { return this.children[0]; }
    get textContent() { return (this.text || "") + this.children.map(child => child.textContent ?? child).join(""); }
    set textContent(text) { this.text = text; }
    insertRow() { const row = new Element(); this.append(row); return row; }
    createTHead() { return this.insertRow(); }
    createTBody() { return this.insertRow(); }
    insertCell() { return this.insertRow(); }
  }
  const elements = new Map();
  const byId = id => {
    if (!elements.has(id)) elements.set(id,new Element());
    return elements.get(id);
  };
  const document = {getElementById:byId,createElement:tag => new Element(tag),createTextNode:text => text,querySelectorAll:() => []};
  const view = {document,Option:class {},window:{localStorage:disk,UchiSelectionLocale:api,addEventListener() {}}};
  for (const file of ["logements.js","personnel.js"]) {
    vm.runInNewContext(fs.readFileSync(path.join(__dirname,"..",file),"utf8"),view);
  }
  const {favoriteButton,hideButton} = view.window.UchiPersonnel.create({listings,tracking,metroNote:() => "",
    typeBadge:item => view.window.UchiLogements.familyLabel(item),advertButton:() => "",sourceVerification:() => ""});
  return {favoriteButton,hideButton,byId, compare() {
    byId("perso-tab-favorites").onclick();
    return byId("perso-favorites").textContent;
  }};
}

test("le favori garde sa note pendant le masquage, son absence et son retour", () => {
  const disk = storage();
  const open = favoritesView(disk,[listing]);
  open.favoriteButton(listing).onclick();
  open.compare();
  const compare = open.byId("perso-favorites");
  const note = compare.querySelectorAll("textarea")[0];
  const form = compare.querySelectorAll("form")[0];
  note.value="Appeler jeudi";
  form.onsubmit({preventDefault() {}});
  assert.match(compare.textContent,/Appeler jeudi/);
  note.value="Visite samedi";
  form.onsubmit({preventDefault() {}});
  open.hideButton(listing).onclick();

  const absent = favoritesView(disk,[]);
  assert.match(absent.compare(),/Annonce masquée.*Visite samedi/);
  absent.byId("perso-tab-hidden").onclick();
  const hidden = absent.byId("perso-hidden");
  assert.match(hidden.textContent,/Chambre.*Réafficher/);
  hidden.querySelectorAll(".perso-restore")[0].onclick();
  assert.match(hidden.textContent,/Aucune annonce masquée/);

  const returned = favoritesView(disk,[listing]);
  assert.match(returned.compare(),/Visite samedi/);
  assert.doesNotMatch(returned.byId("perso-favorites").textContent,/Annonce masquée/);
  assert.equal(api.open(() => disk).favorites.has(listing.id),true);
  returned.byId("perso-favorites").querySelectorAll(".perso-clear-note")[0].onclick();
  assert.equal(api.open(() => disk).favorites.get(listing.id).note,"");
  assert.doesNotMatch(favoritesView(disk,[listing]).compare(),/Visite samedi/);
});

test("un favori absent garde la date du dernier relevé où il figurait et son loyer mémorisé", () => {
  const disk = storage();
  const start = favoritesView(disk,[listing]);
  start.favoriteButton(listing).onclick();
  assert.match(start.compare(),/720 €/);

  const tracking = {firstSeen:{[listing.id]:"2026-11-29T12:00:00Z"},
    lastSeen:{[listing.id]:"2026-12-01T23:30:00Z"},unavailable:{[listing.id]:"absent"}};
  const absent = favoritesView(disk,[],tracking).compare();
  assert.match(absent,/Absente du dernier relevé/);
  assert.match(absent,/Dernière observation le 2 décembre 2026/);
  assert.match(absent,/720 €/);
  assert.doesNotMatch(absent,/Retirée/);

  const returned = favoritesView(disk,[{...listing,rentIncludingCharges:750}],{...tracking,unavailable:{}}).compare();
  assert.match(returned,/750 €/);
  assert.doesNotMatch(returned,/Absente du dernier relevé/);
  assert.equal(api.open(() => disk).favorites.size,1);
});

test("le libellé de retrait est réservé au statut explicite", () => {
  const disk = storage();
  api.open(() => disk).favorite(listing);
  const text = favoritesView(disk,[],{unavailable:{[listing.id]:"withdrawn"}}).compare();
  assert.match(text,/Retirée/);
  assert.doesNotMatch(text,/Absente du dernier relevé/);
});

test("l’export date les critères et joint les repères, que l’import laisse intacts", () => {
  const disk = storage(), session = api.open(() => disk);
  session.seedConsultations({casanea:1000,colocs:900});
  const copie = JSON.parse(session.exportData());
  assert.ok(Number.isFinite(Date.parse(copie.exportedAt)));
  assert.deepEqual(copie.consultations.Coloc,{casanea:1000,colocs:900});
  const ailleurs = storage(), autre = api.open(() => ailleurs);
  autre.seedConsultations({casanea:5000,colocs:5000});
  autre.importData(JSON.stringify(copie));
  assert.deepEqual({...api.open(() => ailleurs).consultations.get("Coloc")},{casanea:5000,colocs:5000});
});
