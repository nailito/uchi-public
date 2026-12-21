"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {chercher,options} = require("../chercher.cjs");

const racine = path.join(__dirname,"..");
const now = Date.parse("2026-12-11T15:00:00Z");
const chambre = (id,rentIncludingCharges,extra = {}) => ({id,type:"colocation",priceScope:"room",rentIncludingCharges,chargeStatus:"CC",
  title:"Chambre " + id,lat:48.8846,lon:2.338,exact:true,published:"2026-12-10",url:"https://example.org/" + id,
  origin:"La Carte des Colocs",source:"La Carte des Colocs",confirmed:"2026-12-10",...extra});

function preparer(t, listings, newIds = []) {
  const dossier = fs.mkdtempSync(path.join(os.tmpdir(),"uchi-recherche-"));
  t.after(() => fs.rmSync(dossier,{recursive:true,force:true}));
  const vues = Object.fromEntries(listings.map(item => [item.id,newIds.includes(item.id) ? "2026-12-11T12:00:00Z" : "2026-12-10T12:00:00Z"]));
  const releve = {asOf:"2026-12-11",observedAt:"2026-12-11T12:00:00Z",firstFullWatchAt:"2026-12-09T12:00:00Z",listings,
    tracking:{firstSeen:vues,lastSeen:{},newIds}};
  fs.writeFileSync(path.join(dossier,"catalogue-colocs.js"),"window.UchiColocs = " + JSON.stringify(releve) + ";\n");
  const selection = path.join(dossier,"selection.json");
  const exporter = (criteria,extra = {}) => fs.writeFileSync(selection,JSON.stringify({format:"uchi-selection",version:1,
    exportedAt:"2026-12-11T14:00:00Z",searches:[{name:"Coloc",criteria}],favorites:[],hidden:[],...extra}));
  return {dossier,selection,exporter,lancer:(extra = {}) => chercher(racine,{recherche:"coloc",catalogue:dossier,nombre:10,ids:true,now,...extra})};
}

test("les nouveautés les moins chères suivent la recherche et gardent les incertitudes", t => {
  const {lancer,exporter,selection} = preparer(t,[chambre("a",700),chambre("b",500),chambre("c",400),chambre("masquee",300),
    chambre("floue",null,{price:450,chargeStatus:null,exact:false,lease:{kind:"unsure",quote:"Bail selon profil."}}),chambre("chere",900)],
    ["a","b","masquee","floue","chere"]);
  exporter({kind:"colocation",budget:"800"},{hidden:[{id:"masquee"}]});
  const resultat = lancer({selection,nouveautes:"releve",tri:"price",nombre:2});
  assert.deepEqual(resultat.ids,["floue","b","a"]);
  assert.equal(resultat.total,3);
  assert.equal(resultat.annonces.length,2);
  const [floue,b] = resultat.annonces;
  assert.equal(b.loyerParPersonne,500);
  assert.equal(b.lien,"https://example.org/b");
  assert.equal(b.releve,"2026-12-11T12:00:00.000Z");
  assert.match(floue.aVerifier.join(" "),/Loyer à vérifier.*position approximative.*conditions à confirmer/);
});

test("le loyer d’un logement entier n’est jamais présenté comme un loyer par personne", t => {
  const {lancer,exporter,selection} = preparer(t,[chambre("t3",1800,{type:"entier_colocation",priceScope:"whole"})]);
  exporter({});
  const [annonce] = lancer({selection}).annonces;
  assert.equal(annonce.loyerParPersonne,null);
  assert.equal(annonce.loyerMensuel,1800);
  assert.match(annonce.aVerifier.join(" "),/Loyer par personne inconnu/);
});

test("les annonces que Casanea ne revoit plus sont écartées et comptées", t => {
  const {lancer,exporter,selection} = preparer(t,[chambre("a",700),chambre("perimee",400,{sourceSeen:"2026-10-28",lastSeenAt:"2026-12-11T12:00:00Z"})]);
  exporter({kind:"colocation"});
  const defaut = lancer({selection});
  assert.deepEqual(defaut.ids,["a"]);
  assert.equal(defaut.ecarteesParDefaut.pasRevueParCasaneaDepuis30Jours,1);
  exporter({kind:"colocation",staleAccess:"all"});
  const tout = lancer({selection,tri:"price"});
  assert.deepEqual(tout.ids,["perimee","a"]);
  assert.equal(tout.ecarteesParDefaut.pasRevueParCasaneaDepuis30Jours,0);
});

test("sans résultat, la réponse nomme les critères qui bloquent", t => {
  const {lancer,exporter,selection} = preparer(t,[chambre("a",700,{postalCode:"75018"})]);
  exporter({kind:"colocation",budget:"300",district:"18"});
  const resultat = lancer({selection});
  assert.equal(resultat.total,0);
  assert.equal(resultat.message,"Aucune annonce ne correspond à ces critères.");
  assert.deepEqual({...resultat.totalSansUnCritere},{budget:1});
});

test("les nouveautés depuis la consultation demandent un repère et ne le déplacent pas", t => {
  const {lancer,exporter,selection} = preparer(t,[chambre("a",700),chambre("b",500)],["b"]);
  exporter({kind:"colocation"});
  assert.throws(() => lancer({selection,nouveautes:"consultation"}),/repère de consultation/);
  exporter({kind:"colocation"},{consultations:{Coloc:{colocs:Date.parse("2026-12-10T18:00:00Z")}}});
  const avant = fs.readFileSync(selection,"utf8");
  assert.deepEqual(lancer({selection,nouveautes:"consultation"}).ids,["b"]);
  assert.equal(fs.readFileSync(selection,"utf8"),avant);
});

test("les limites de l’outil sont dites, pas devinées", t => {
  const ancienne = chambre("a",700); delete ancienne.confirmed;
  const {lancer,exporter,selection} = preparer(t,[ancienne]);
  exporter({visibleZone:true});
  const resultat = lancer({selection});
  assert.match(resultat.avertissements.join(" "),/zone visible/);
  assert.match(resultat.avertissements.join(" "),/lecture antérieure/);
  assert.match(resultat.annonces[0].aVerifier.join(" "),/pas encore lues/);
  assert.throws(() => lancer({selection,recherche:"Absente"}),/introuvable. Disponibles : Coloc/);
  assert.throws(() => options(["Coloc","--nombre","0"]),/entier positif/);
  assert.throws(() => options(["Coloc","--tri","prix"]),/--tri attend/);
});
