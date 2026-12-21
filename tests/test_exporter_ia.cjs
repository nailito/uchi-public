"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {exporter,OCTETS_MAX} = require("../exporter_ia.cjs");
const {chercher} = require("../chercher.cjs");

const racine = path.join(__dirname,"..");
const now = Date.parse("2026-12-21T15:00:00Z");
// Annonces, repères et profil fictifs.
const logement = (id,loyer,extra = {}) => ({id:"demo/" + id,type:"entier",priceScope:"whole",price:loyer,rentIncludingCharges:loyer,
  chargeStatus:"CC",title:"Studio " + id,postalCode:"75018",area:22,totalArea:22,rooms:1,lat:48.8850,lon:2.3382,exact:true,
  published:"2026-12-20",url:"https://example.org/" + id,sourceUrl:"https://example.org/s/" + id,source:"Démo",...extra});
const profil = {format:"uchi-profil",version:1,nom:"Test",
  obligatoire:{loyerMaximumExclu:1300,residencePrincipale:true,toilettesSurPalier:false},
  preferences:{loyerIdeal:[890,1000],surfaceMinimum:18,arrondissements:[18,9],stations:["Abbesses"],distanceStations:600,
    eviterRezDeChaussee:true,disponibleVers:"2027-03-01"},
  travail:{lieu:"Lieu fictif",lat:48.8720,lon:2.3320,trajetMaximumMinutes:25}};

function preparer(t, casanea, {colocs = [],nouvelles = [],avecProfil = profil,journal = {casanea:{successAt:"2026-12-21T12:00:00Z"}}} = {}) {
  const dossier = fs.mkdtempSync(path.join(os.tmpdir(),"uchi-ia-"));
  t.after(() => fs.rmSync(dossier,{recursive:true,force:true}));
  const releve = listings => ({asOf:"2026-12-21",observedAt:"2026-12-21T12:00:00Z",listings,tracking:{newIds:nouvelles,lastSeen:{},
    firstSeen:Object.fromEntries(listings.map(item => [item.id,nouvelles.includes(item.id) ? "2026-12-21T12:00:00Z" : "2026-12-01T12:00:00Z"]))}});
  fs.writeFileSync(path.join(dossier,"catalogue.js"),"window.CATALOGUE = " + JSON.stringify(releve(casanea)) + ";\n");
  if (colocs.length) fs.writeFileSync(path.join(dossier,"catalogue-colocs.js"),"window.UchiColocs = " + JSON.stringify(releve(colocs)) + ";\n");
  fs.writeFileSync(path.join(dossier,"suivi-releves.js"),"window.UchiSuiviReleves = " + JSON.stringify(journal) + ";\n");
  if (avecProfil) fs.writeFileSync(path.join(dossier,"profil.json"),JSON.stringify(avecProfil));
  const sortie = path.join(dossier,"ia");
  exporter(racine,{catalogue:dossier,sortie,profil:path.join(dossier,"profil.json"),now});
  const lire = nom => JSON.parse(fs.readFileSync(path.join(sortie,nom),"utf8"));
  return {dossier,sortie,lire,index:lire("index.json")};
}
const ids = page => page.annonces.map(item => item.id);

test("l’index donne la fraîcheur de chaque source et mène à tous les fichiers", t => {
  const {index,sortie} = preparer(t,[logement("a",900)],{colocs:[logement("c",600,{type:"colocation",priceScope:"room",privateArea:12})],
    journal:{casanea:{successAt:"2026-12-21T12:00:00Z"},
      colocs:{successAt:"2026-12-19T12:00:00Z",failure:{at:"2026-12-21T12:01:00Z",detail:"https://exemple.fr a refusé"}},
      autre:{failure:{at:"2026-12-12T12:00:00Z",detail:"HTTP 403"}}}});
  assert.equal(index.format,"uchi-ia");
  assert.equal(index.genereLe,"2026-12-21T15:00:00.000Z");
  const etats = Object.fromEntries(index.sources.map(source => [source.cle,source]));
  assert.equal(etats.casanea.etat,"ok");
  assert.equal(etats.colocs.etat,"en erreur");
  assert.equal(etats.colocs.dernierReleveReussi,"2026-12-19T12:00:00Z");
  assert.equal(etats.autre.etat,"sans données");
  assert.match(index.avertissements.join(" "),/La Carte des Colocs.*2026-12-19/);
  for (const fichier of index.fichiers) assert.ok(fs.existsSync(path.join(sortie,fichier.chemin.replace(/^ia\//,""))),fichier.chemin);
  assert.ok(fs.existsSync(path.join(sortie,"LISEZMOI.md")));
});

test("les pages couvrent chaque annonce visible une seule fois et restent légères", t => {
  const phrase = "Bail selon profil. ".repeat(12);
  const casanea = Array.from({length:130},(_,i) => logement("n" + i,900 + i,{lease:{kind:"unsure",quote:phrase}}));
  casanea.push(logement("abonnement",900,{application:{access:"required",quote:"Abonnement obligatoire."}}));
  const {index,lire,sortie} = preparer(t,casanea);
  const pages = index.fichiers.filter(f => f.chemin.startsWith("ia/annonces/")).map(f => lire(f.chemin.slice(3)));
  const vus = pages.flatMap(ids);
  assert.equal(vus.length,130);
  assert.equal(new Set(vus).size,130);
  assert.ok(pages.every(page => page.annonces.length <= 50));
  assert.equal(pages[0].suivante,"ia/annonces/entiers/18-2.json");
  assert.equal(pages.at(-1).suivante,null);
  assert.equal(index.annoncesVisibles,130);
  assert.equal(index.ecarteesParDefaut.abonnementObligatoire,1);
  for (const f of index.fichiers) assert.ok(fs.statSync(path.join(sortie,f.chemin.slice(3))).size <= OCTETS_MAX,f.chemin);
});

test("une fiche garde les inconnues à null, sans nom ni coordonnées d’annonceur", t => {
  const {lire,sortie} = preparer(t,[logement("a",900,{advertiser:"Prénom Privé",title:"Studio 06 12 34 56 78 ou (33)612345678 ou zero612345678",chargeStatus:null,
    rentIncludingCharges:null,details:{floor:{value:2,quote:"au 2e étage"}}})]);
  const [fiche] = lire("annonces/entiers/18-1.json").annonces;
  assert.equal(fiche.loyerMensuel,900);
  assert.equal(fiche.chargesComprisesConfirmees,false);
  assert.equal(fiche.prixM2,40.9);
  assert.deepEqual(fiche.etage,{valeur:2,phrase:"au 2e étage"});
  for (const champ of ["ascenseur","toilettesSurPalier","disponibleLe","dpe","visale","residencePrincipaleAcceptee","charges"]) assert.equal(fiche[champ],null,champ);
  const tout = fs.readFileSync(path.join(sortie,"annonces/entiers/18-1.json"),"utf8");
  assert.doesNotMatch(tout,/Prénom Privé|06 12|612345678/);
});

test("le profil écarte selon l’obligatoire et garde les charges inconnues à vérifier", t => {
  const palier = {details:{sharedToilet:{value:true,quote:"WC sur le palier"}}};
  const {lire,index} = preparer(t,[logement("bon",900),logement("limite",1300),logement("juste",1299),logement("palier",700,palier),
    logement("flou",950,{chargeStatus:null,rentIncludingCharges:null}),logement("sans-prix",null,{price:null}),
    logement("banlieue",800,{postalCode:"94200"})],
    {colocs:[logement("chambre",650,{type:"colocation",priceScope:"room",privateArea:12})]});
  const entiers = lire("profil/entiers-1.json");
  assert.deepEqual(new Set(ids(entiers)),new Set(["demo/bon","demo/juste","demo/flou"]));
  const [chambre] = lire("profil/chambres-1.json").annonces;
  assert.equal(chambre.id,"demo/chambre");
  assert.equal(chambre.fichier,"ia/annonces/chambres/18-1.json");
  assert.equal(typeof chambre.classement.score,"number");
  assert.deepEqual(entiers.ecartees,{loyerTropEleve:1,loyerInconnu:1,horsParis:1,toilettesSurPalier:1});
  const verifier = Object.fromEntries(entiers.annonces.map(item => [item.id,item.aVerifier.join(" ")]));
  assert.match(verifier["demo/flou"],/charges comprises n’est pas confirmé/);
  assert.match(verifier["demo/bon"],/Toilettes sur le palier/);
  assert.equal(index.profil.entiers,3);
});

test("le classement suit les préférences et s’explique", t => {
  const {lire} = preparer(t,[logement("ailleurs",900,{postalCode:"75015",lat:48.8420,lon:2.2990}),logement("ideal",900),
    logement("rdc",900,{details:{floor:{value:0,quote:"en rez-de-chaussée"}}}),logement("petit",900,{area:12,totalArea:12})]);
  const annonces = lire("profil/entiers-1.json").annonces;
  assert.equal(annonces[0].id,"demo/ideal");
  assert.equal(annonces.at(-1).id,"demo/ailleurs");
  const {score,motifs} = annonces[0].classement;
  assert.equal(score,motifs.reduce((total,motif) => total + motif.points,0));
  assert.match(motifs.map(motif => motif.raison).join(" "),/18e.*Abbesses/);
  assert.ok(annonces.find(item => item.id === "demo/rdc").classement.motifs.some(motif => motif.points < 0));
});

test("le trajet jusqu’au travail reste inconnu, seule la distance est donnée", t => {
  const {lire} = preparer(t,[logement("a",900),logement("rue",900,{exact:false,locationPrecision:"street",street:"75018|Rue fictive"})]);
  const [a,rue] = ["demo/a","demo/rue"].map(id => lire("profil/entiers-1.json").annonces.find(item => item.id === id).travail);
  assert.equal(a.trajetMinutes,null);
  assert.ok(a.metresAVolDOiseau > 1450 && a.metresAVolDOiseau < 1600);
  assert.equal(a.positionPrecise,true);
  assert.equal(rue.metresAVolDOiseau,a.metresAVolDOiseau);
  assert.equal(rue.positionPrecise,false);
});

test("un point posé au milieu de l’arrondissement ne donne ni distance ni bonus de quartier", t => {
  const {lire} = preparer(t,[logement("centre",900,{exact:false})]);
  const [centre] = lire("profil/entiers-1.json").annonces;
  assert.equal(centre.metro,null);
  assert.deepEqual(centre.stationsProches,[]);
  assert.equal(centre.travail.metresAVolDOiseau,null);
  assert.deepEqual(centre.travail.lignesCommunes,[]);
  assert.doesNotMatch(JSON.stringify(centre.classement),/vol d’oiseau/);
  assert.match(centre.aVerifier.join(" "),/Métro : temps à pied inconnu, position approximative/);
});

test("sans profil, le reste de l’export existe et l’absence est signalée", t => {
  const {index,sortie} = preparer(t,[logement("a",900)],{avecProfil:null});
  assert.equal(index.profil,null);
  assert.ok(!fs.existsSync(path.join(sortie,"profil")));
  assert.match(index.avertissements.join(" "),/profil/i);
  assert.match(index.avertissements.join(" "),/recherches proposées par défaut/);
});

test("les recherches donnent le même résultat que chercher.cjs", t => {
  const {dossier,lire,index} = preparer(t,[logement("a",900),logement("b",1500)],
    {colocs:[logement("c",600,{type:"colocation",priceScope:"room",privateArea:12,totalArea:80})],nouvelles:["demo/b"]});
  for (const {nom,chemin} of index.recherches) {
    const page = lire(chemin.slice(3)), attendu = chercher(racine,{recherche:nom,catalogue:dossier,tri:"price",nombre:1,ids:true,now});
    assert.equal(page.total,attendu.total);
    assert.deepEqual(ids(page),Array.from(attendu.ids));
    assert.deepEqual(page.avertissements,attendu.avertissements);
  }
  const appartement = lire("recherches/appartement-1.json");
  assert.equal(lire("recherches/coloc-1.json").annonces[0].surfaceM2,12);
  assert.deepEqual(appartement.annonces.map(item => [item.loyerMensuel,item.fichier]),
    [[900,"ia/annonces/entiers/18-1.json"],[1500,"ia/annonces/entiers/18-1.json"]]);
});

test("une recherche vide garde les pistes de chercher.cjs", t => {
  const {lire} = preparer(t,[logement("a",900)]);
  const coloc = lire("recherches/coloc-1.json");
  assert.equal(coloc.total,0);
  assert.deepEqual(coloc.totalSansUnCritere,{kind:1});
});

test("les nouveautés réunissent les trois derniers jours et marquent le dernier relevé", t => {
  const {lire} = preparer(t,[logement("ancienne",900),logement("neuve",950)],{nouvelles:["demo/neuve"]});
  const page = lire("nouveautes-1.json");
  assert.deepEqual(ids(page),["demo/neuve"]);
  assert.equal(page.annonces[0].nouvelleAuDernierReleve,true);
});

test("un relevé sans annonce n’écrit rien", t => {
  assert.throws(() => preparer(t,[]),/aucune annonce/i);
});
