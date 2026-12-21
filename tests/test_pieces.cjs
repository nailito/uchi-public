"use strict";

const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {runInNewContext} = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");

const context = {window:{}};
runInNewContext(readFileSync(join(__dirname,"..","logements.js"),"utf8"),context);
const H = context.window.UchiLogements;
const {filter,roomLabel} = H;

const listings = [
  {id:"studio", type:"entier", rooms:1, rentIncludingCharges:930, priceScope:"whole", area:25, totalArea:25},
  {id:"appartement", type:"entier_colocation", rooms:3, rentIncludingCharges:890, priceScope:"whole", area:73, totalArea:73},
  {id:"chambre", type:"colocation", rooms:3, rentIncludingCharges:780, priceScope:"room", area:80, privateArea:12},
  {id:"chambre-seule", type:"chambre", rooms:1, price:690, priceScope:"room", area:12, privateArea:12},
  {id:"quatre", type:"entier", rooms:4},
  {id:"cinq", type:"entier", rooms:5},
  {id:"sept", type:"entier", rooms:7},
  {id:"inconnu", type:"entier", rooms:null, title:"3 pièces"},
];

const ids = settings => Array.from(filter(listings,settings), item => item.id);

test("sélection exacte et seuil inclusif, quel que soit le type", () => {
  assert.deepEqual(ids({rooms:"1"}),["studio","chambre-seule"]);
  assert.deepEqual(ids({rooms:"3"}),["appartement","chambre"]);
  assert.deepEqual(ids({rooms:"4"}),["quatre"]);
  assert.deepEqual(ids({rooms:"5+"}),["cinq","sept"]);
});

test("compatibilité avec les anciens relevés et les nombres inconnus", () => {
  assert.deepEqual(ids({rooms:""}),listings.map(item => item.id));
  assert.deepEqual(ids({}),listings.map(item => item.id));
  assert.deepEqual(Array.from(filter([{id:"ancienne"}],{rooms:"1"})),[]);
  assert.equal(roomLabel(listings.at(-1)),"Nombre de pièces non renseigné");
  assert.equal(roomLabel(listings[0]),"1 pièce");
  assert.equal(roomLabel(listings[2]),"3 pièces selon l’annonce");
});

test("intersection avec le total du loyer, la surface et le type de logement", () => {
  assert.deepEqual(ids({rooms:"1",budget:"900"}),["chambre-seule"]);
  assert.deepEqual(ids({rooms:"1",budget:"900",strictBudget:true}),[]);
  const options = {rooms:"3",budget:"900",strictBudget:true,area:"15"};
  assert.deepEqual(ids(options),["appartement","chambre"]);
  assert.deepEqual(ids({...options,privateArea:true}),["appartement"]);
  assert.deepEqual(ids({...options,kind:"entier"}),["appartement"]);
  // 80 m² pour l’appartement, 12 m² pour la chambre : seule la chambre compte.
  assert.deepEqual(ids({...options,kind:"colocation"}),[]);
  assert.deepEqual(ids({...options,kind:"colocation",area:"12"}),["chambre"]);
  assert.deepEqual(ids({...options,kind:"colocation",privateArea:true}),[]);
});

test("en colocation, la surface demandée est toujours celle de la chambre", () => {
  const annonces = [
    {id:"petite",type:"colocation",area:80,totalArea:80,privateArea:9},
    {id:"grande",type:"colocation",area:60,totalArea:60,privateArea:14},
    {id:"inconnue",type:"colocation",area:70,totalArea:70,privateArea:null},
    {id:"hote",type:"chez_habitant",area:90,totalArea:90,privateArea:12},
    {id:"studio",type:"entier",area:20,totalArea:20},
  ];
  const liste = settings => Array.from(H.filter(annonces,settings),item => item.id);
  assert.deepEqual(liste({kind:"colocation",area:"10"}),["grande"]);
  assert.deepEqual(liste({kind:"chez_habitant",area:"13"}),[]);
  assert.deepEqual(liste({kind:"colocation"}),["petite","grande","inconnue"]);
  // Tous types confondus, la surface publiée reste la règle sans la case « Surface privative ».
  assert.deepEqual(liste({area:"10"}),["petite","grande","inconnue","hote","studio"]);
  assert.deepEqual(Array.from(H.sort(annonces.slice(0,3),"area",{kind:"colocation"}),item => item.id),["grande","petite","inconnue"]);
  assert.equal(H.ownRoomSearch("colocation"),true);
  assert.equal(H.ownRoomSearch("chambre"),false);
  assert.equal(H.ownRoomSearch(""),false);
});

test("le budget sépare les totaux charges comprises confirmés des charges à vérifier", () => {
  const annonces = [
    {id:"cc",type:"colocation",price:700,rentIncludingCharges:700,priceScope:"room"},
    {id:"hc",type:"colocation",price:600,chargeStatus:"HC",priceScope:"room"},
    {id:"flou",type:"entier",price:900,priceScope:"whole"},
    {id:"global",type:"colocation",rentIncludingCharges:900,priceScope:"whole"},
  ];
  assert.deepEqual({...H.budgetSplit(annonces)},{confirmed:1,toCheck:3});
  assert.match(H.rentLabel(H.rent(annonces[2])),/^charges à vérifier/);
});

test("l’annonceur est nommé à part du diffuseur", () => {
  assert.equal(H.advertiserLine({source:"La Carte des Colocs",advertiser:"Lou",advertiserType:"particulier"}),"Annonceur · Lou (particulier)");
  assert.equal(H.advertiserLine({source:"ParuVendu",advertiser:"LOCService",advertiserType:null}),"Annonceur · LOCService");
  assert.equal(H.advertiserLine({source:"Foncia",advertiser:"Foncia",advertiserType:"professionnel"}),"Annonceur · Professionnel");
  assert.equal(H.advertiserLine({source:"Foncia"}),"Annonceur · Non renseigné");
});

test("un abonnement obligatoire écarte l’annonce, sans toucher aux annonces masquées à la main", () => {
  const annonces = [
    {id:"libre",type:"entier"},
    {id:"service",type:"entier",application:{access:"paid",quote:"Vous réglez 29 €/mois"}},
    {id:"abonnement",type:"entier",application:{access:"required",quote:"L'accès aux candidatures nécessite un abonnement Loximo."}},
    {id:"masquee",type:"entier",application:{access:"required",quote:"…"}},
  ];
  const liste = (settings, hidden = new Map([["masquee",{}]])) => Array.from(H.filter(annonces,settings,null,hidden),item => item.id);
  assert.deepEqual(liste({}),["libre","service"]);
  assert.deepEqual(liste({paidAccess:""}),["libre","service"]);
  assert.deepEqual(liste({paidAccess:"only"}),["abonnement"]);
  assert.deepEqual(liste({paidAccess:"all"}),["libre","service","abonnement"]);
  assert.match(H.applicationLabel(annonces[2]),/^Abonnement obligatoire/);
  assert.match(H.applicationLabel(annonces[1]),/à confirmer$/);
  assert.equal(H.applicationLabel(annonces[0]),"");
});

test("un bail sans résidence principale est écarté, les cas à confirmer restent visibles", () => {
  const annonces = ["secondary","company","secondary_or_company","mobility","mobility_or_not_main","main","main_or_other","unsure"]
    .map(kind => ({id:kind,type:"entier",lease:{kind,quote:"…"}}));
  annonces.push({id:"muette",type:"entier"},{id:"deux",type:"entier",lease:{kind:"company",quote:"…"},application:{access:"required",quote:"…"}});
  const liste = settings => Array.from(H.filter(annonces,settings,null),item => item.id);
  const visibles = ["mobility","mobility_or_not_main","main","main_or_other","unsure","muette"];
  assert.deepEqual(liste({}),visibles);
  assert.deepEqual(liste({leaseAccess:"only"}),["secondary","company","secondary_or_company","deux"]);
  // Une annonce écartée pour deux motifs se retrouve dans chacun, et ne revient que si les deux sont levés.
  assert.deepEqual(liste({paidAccess:"only"}),["deux"]);
  assert.equal(liste({leaseAccess:"all"}).includes("deux"),false);
  assert.equal(liste({leaseAccess:"all",paidAccess:"all"}).length,annonces.length);
  for (const item of annonces.slice(0,8)) assert.ok(H.leaseLabel(item),item.id);
  assert.equal(H.conditionNotes(annonces.at(-1)).length,2);
  assert.equal(H.conditionNotes(annonces.at(-2)).length,0);
});

test("une annonce que Casanea ne revoit plus depuis 30 jours est écartée, avec retour possible", () => {
  const releve = Date.parse("2026-12-12T21:04:00Z");
  const annonces = [{id:"figaro",sourceSeen:"2026-10-28"},{id:"limite",sourceSeen:"2026-11-12"},{id:"veille",sourceSeen:"2026-11-13"},
    {id:"jour",sourceSeen:"2026-12-12"},{id:"coloc",confirmed:"2026-10-01"},{id:"deux",sourceSeen:"2026-10-28",lease:{kind:"company",quote:"…"}}]
    .map(item => ({type:"entier",lastObservedAt:releve,...item}));
  const liste = settings => Array.from(H.filter(annonces,settings,null),item => item.id);
  // Sans date de dernière vue chez le diffuseur, rien ne permet d’écarter l’annonce.
  assert.deepEqual(liste({}),["veille","jour","coloc"]);
  assert.deepEqual(liste({staleAccess:"only"}),["figaro","limite","deux"]);
  assert.deepEqual(liste({staleAccess:"all"}),["figaro","limite","veille","jour","coloc"]);
  assert.equal(liste({staleAccess:"all",leaseAccess:"all"}).length,annonces.length);
  // L’écart se mesure au relevé : un site resté sans mise à jour n’écarte pas tout son catalogue.
  assert.deepEqual(liste({now:Date.parse("2027-03-01T12:00:00Z")}),["veille","jour","coloc"]);
});

test("chaque type de logement a une famille et un libellé, même inconnu", () => {
  const famille = type => [H.familyOf({type}),H.familyLabel({type})].join(" : ");
  assert.equal(famille("entier"),"entier : Logement entier");
  assert.equal(famille("entier_colocation"),"entier : Logement entier, coloc acceptée");
  assert.equal(famille("colocation"),"coloc : Chambre en coloc");
  assert.equal(famille("chez_habitant"),"habitant : Chambre chez l’habitant");
  assert.equal(famille("chambre"),"chambre : Chambre");
  assert.equal(famille("indetermine"),"inconnu : Type à confirmer");
  assert.equal(famille(undefined),"inconnu : Type à confirmer");
  const groupe = H.familyCounts(["colocation","entier","colocation","entier_colocation"].map(type => ({type})));
  assert.deepEqual(Array.from(groupe,({key,count}) => [key,count]),[["entier",2],["coloc",2]]);
});

test("le bouton vise l’annonce d’origine et annonce Casanea quand elle est la seule", () => {
  const lien = item => { const {url,place} = H.advert(item); return url + " " + place; };
  assert.equal(lien({url:"casanea",sourceUrl:"foncia",source:"Foncia"}),"foncia chez Foncia");
  assert.equal(lien({url:"coloc",origin:"La Carte des Colocs"}),"coloc chez La Carte des Colocs");
  assert.equal(lien({url:"casanea",source:"Foncia"}),"casanea sur Casanea seulement");
  assert.equal(H.advert({url:"casanea",source:"Foncia"}).casaneaOnly,true);
});

test("l’âge distingue diffusion, remontée, suivi d’Uchi et dernière vue à la source", () => {
  const now = Date.parse("2026-12-11T12:00:00Z"), vue = Date.parse("2026-12-11T06:00:00Z");
  const textes = item => Array.from(H.ageNotes({lastObservedAt:vue,...item},now),note => note.text + (note.strong ? " !" : ""));
  assert.deepEqual(textes({published:"2025-11-06"}),["Diffusée il y a 13 mois · vue par Uchi aujourd’hui !"]);
  assert.deepEqual(textes({published:"2026-12-10",createdAt:"2026-02-12T16:17:02+01:00"}),
    ["Remontée hier · première diffusion il y a 9 mois · vue par Uchi aujourd’hui"]);
  assert.deepEqual(textes({published:"2026-12-11",firstPublished:"2026-12-10"}),["Diffusée aujourd’hui · vue par Uchi aujourd’hui"]);
  assert.deepEqual(textes({published:null,firstObservedAt:Date.parse("2026-12-10T19:00:00Z")}),
    ["Suivie par Uchi depuis le 10 décembre 2026 · vue par Uchi aujourd’hui"]);
  assert.deepEqual(textes({published:"2026-11-01",source:"Figaro Immobilier",sourceSeen:"2026-11-08"}),
    ["Diffusée il y a 40 jours · vue par Uchi aujourd’hui","Pas revue par Casanea chez Figaro Immobilier depuis le 8 novembre 2026 !"]);
  assert.equal(textes({published:"2026-12-01",sourceSeen:"2026-12-10"}).length,1);
  // Un relevé ancien ne se présente pas comme celui du jour.
  assert.match(textes({published:"2026-12-01",lastObservedAt:Date.parse("2026-12-08T12:00:00Z")})[0],/vue par Uchi il y a 3 jours/);
  for (const [jour,texte] of [["2026-10-12","60 jours"],["2026-10-11","2 mois"],["2024-12-12","23 mois"],["2024-12-11","2 ans"]]) {
    assert.equal(H.ago(jour,"2026-12-11"),"il y a " + texte,jour);
  }
});

test("l’ancienneté ne filtre que sur demande et garde les dates inconnues", () => {
  const now = Date.parse("2026-12-11T12:00:00Z");
  const annonces = [{id:"recente",published:"2026-12-01"},{id:"limite",published:"2026-09-12"},{id:"vieille",published:"2016-09-06"},
    {id:"remontee",published:"2026-12-10",createdAt:"2016-09-06T10:00:00Z"},{id:"sans-date",published:null}];
  const ids = maxAge => Array.from(H.filter(annonces,{maxAge,now},null),item => item.id);
  assert.equal(ids("").length,5);
  assert.deepEqual(ids("90"),["recente","limite","remontee","sans-date"]);
  assert.deepEqual(ids("30"),["recente","remontee","sans-date"]);
});
