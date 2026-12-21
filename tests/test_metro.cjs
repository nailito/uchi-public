"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const context = vm.createContext({window:{}});
for (const name of ["logements.js","geographie.js"]) {
  vm.runInContext(fs.readFileSync(path.join(__dirname,"..",name),"utf8"),context);
}
const {UchiLogements:H, GEO_PARIS:geo} = context.window;
const metro = H.metroIndex(geo.stations);
// Annonces fictives, placées à une centaine de mètres de stations réelles.
const listings = [
  {id:"ligne-1",lat:48.8561,lon:2.3612,exact:true},                 // Saint-Paul
  {id:"ligne-14",lat:48.8280,lon:2.3675,exact:true},                // Olympiades
  {id:"correspondance",lat:48.8595,lon:2.3472,exact:true},          // Châtelet : lignes 1 et 14
  {id:"hors-lignes",lat:48.8850,lon:2.3382,exact:true},             // Abbesses : ligne 12
  {id:"approximative",lat:48.8595,lon:2.3472,exact:false},          // Châtelet, position approximative
  {id:"sans-position",exact:false},
];
const ids = options => new Set(H.filter(listings,options,metro).map(item => item.id));

test("les lignes 1 et 14 couvrent l’union des annonces et une seule fois les correspondances", () => {
  const expected = new Set([...ids({line:"1",radius:"500"}), ...ids({line:"14",radius:"500"})]);
  const selected = {lines:["1","14"],radius:"500"};
  assert.deepEqual(ids({line:"1",radius:"500"}),new Set(["ligne-1","correspondance"]));
  assert.deepEqual(ids({line:"14",radius:"500"}),new Set(["ligne-14","correspondance"]));
  assert.deepEqual(ids(selected),expected);
  assert.equal(H.filter(listings,selected,metro).length,expected.size);
  const stations = metro.stationsFor(["1","14"]);
  assert.equal(stations.filter(st => st.name === "Châtelet").length,1);
  assert.equal(metro.nearest(metro.byName.get("Châtelet"),["1","14"]).metres,0);
});

test("une station utilise son point réel, y compris au seuil exact", () => {
  const station = metro.byName.get("Chemin Vert");
  const item = {lat:48.85625,lon:2.36539,exact:true};
  const target = {lines:[],station:station.name};
  const expected = H.distance(item,station);
  assert.equal(metro.nearest(item,[],station.name).station,station);
  assert.equal(H.filter([item],{...target,radius:expected},metro).length,1);
  assert.equal(H.filter([item],{...target,radius:expected-1},metro).length,0);
  assert.equal(metro.stationsFor([],station.name).length,1);
  assert.equal(metro.nearest(item,[],"Station inconnue"),null);
  assert.equal(metro.nearest({},[],station.name),null);
});

test("sans rayon les annonces restent présentes, les positions approximatives demandent un choix", () => {
  const st = metro.byName.get("Chemin Vert");
  const data = [{id:"précis",...st,exact:true},{id:"approximatif",...st,exact:false},{id:"sans-point"}];
  const options = {lines:[],station:"Chemin Vert"};
  assert.deepEqual(Array.from(H.filter(data,options,metro),it=>it.id),data.map(it=>it.id));
  assert.deepEqual(Array.from(H.filter(data,{...options,radius:"300"},metro),it=>it.id),["précis"]);
  assert.deepEqual(Array.from(H.filter(data,{...options,radius:"300",includeApprox:true},metro),it=>it.id),["précis","approximatif"]);
});

const walkingPoint = {id:"précise",lat:48.85,lon:2.34,exact:true};
const walkingData = {
  speedKmh:4.5,
  entrances:[
    ["Châtelet",["1"],"Entrée 1 · place du Châtelet","test-1"],
    ["Châtelet",["14"],"Entrée 4 · rue des Halles","test-2"],
    ["Hôtel de Ville",["1"],"Entrée 2 · rue de Rivoli","test-3"],
  ],
  routes:{"488500000,23400000":[300,0,350,2,450,1],"488600000,23400000":[300,0],"488610000,23400000":[700,0]},
  streets:{"75018|Rue Test":["488500000,23400000","488600000,23400000","488610000,23400000"]},
  listingStreets:{"ancienne":"75018|Rue Test"},
};
const walkingMetro = H.metroIndex(geo.stations,walkingData);
const rue = {id:"rue",lat:48.851,lon:2.34,exact:false,locationPrecision:"street",street:"75018|Rue Test"};

test("en mode marche une correspondance utilise les accès de la ligne choisie", () => {
  const {walk} = walkingMetro;
  assert.equal(walk(walkingPoint,["1","14"]).entranceId,"test-1");
  assert.equal(walk(walkingPoint,["14"]).entranceId,"test-2");
  assert.equal(walk(walkingPoint,["14"]).minutes,6);
  assert.equal(walk(walkingPoint,[],"Hôtel de Ville").entranceId,"test-3");
  assert.equal(walk(walkingPoint,[],"Saint-Denis Pleyel"),null);
  assert.equal(walk({...walkingPoint,lat:48.851},[]),null);
});

test("le seuil en minutes reste inclusif et seules les annonces sans estimation sont comptées comme telles", () => {
  const approximate = {...walkingPoint,exact:false,id:"approximative"};
  const uncached = {...walkingPoint,lon:2.341,id:"sans trajet"};
  const hidden = {...walkingPoint,exact:false,id:"masquée"};
  const data = [walkingPoint,approximate,uncached,hidden];
  const options = {metroMode:"walk",walkMinutes:"6",lines:["14"],includeApprox:true};
  const missing = [];
  const exclude = new Set([hidden.id]);
  const result = H.filter(data,options,walkingMetro,exclude,item => missing.push(item.id));
  assert.deepEqual(Array.from(result,item => item.id),[walkingPoint.id]);
  assert.deepEqual(missing,[approximate.id,uncached.id]);
  const tooFar = [];
  assert.equal(H.filter([walkingPoint],{...options,walkMinutes:"5.9"},walkingMetro,null,item => tooFar.push(item.id)).length,0);
  assert.deepEqual(tooFar,[]);
});

test("les anciens rayons et le mode marche sont restaurés dans les contrôles Métro", () => {
  class Control extends EventTarget {
    constructor(value = "") { super(); this.value=value; this.options=[]; }
    add(option) { this.options.push(option); }
    append() {}
    setAttribute() {}
  }
  const controls = new Map();
  const get = id => {
    if (!controls.has(id)) controls.set(id,new Control());
    return controls.get(id);
  };
  class Option { constructor(text,value) { this.value=value; } }
  get("radius").add(new Option("Sans limite",""));
  get("radius").add(new Option("500 m","500"));
  const view = {window:{},Option,document:{getElementById:get,createElement:() => new Control()}};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../metro-choix.js"),"utf8"),view);
  const read = view.window.UchiMetroChoix.bind(metro,() => {});
  read.restore({radius:"500",includeApprox:true,lines:["1","14"]});
  assert.equal(read.read().radius,"500");
  assert.equal(read.read().includeApprox,true);
  assert.equal(get("metro-walk-options").hidden,true);
  read.restore({metroMode:"walk",walkMinutes:"8.5",station:"Pont Neuf"});
  assert.equal(read.read().walkMinutes,"8.5");
  assert.equal(read.read().station,"Pont Neuf");
  assert.equal(get("metro-radius-options").hidden,true);
  assert.notEqual(get("include-approx").disabled,true);
  read.restore({metroMode:"walk",walkMinutes:"10",includeApprox:true});
  assert.equal(read.read().includeApprox,true);
});

test("la fourchette couvre le point le plus proche et le plus lointain de la rue", () => {
  const range = walkingMetro.walkRange(rue,["1"]);
  assert.equal(range.minMinutes,4);
  assert.equal(range.maxMinutes,700 / 75);
  assert.equal(range.entranceId,"test-1");
  assert.equal(H.walkRangeLabel(range),"4 à 10 min à pied");
  assert.equal(H.walkRangeLabel({minMinutes:2.6,maxMinutes:10.2}),"2 à 11 min à pied");
});

test("une chambre sûre passe sans la case, une possible seulement avec", () => {
  const base = {metroMode:"walk",lines:["1"]};
  assert.equal(H.walkMatch(rue,{...base,walkMinutes:"10"},walkingMetro).status,"sure");
  assert.equal(H.walkMatch(rue,{...base,walkMinutes:"5"},walkingMetro).status,"possible");
  assert.equal(H.filter([rue],{...base,walkMinutes:"5"},walkingMetro).length,0);
  assert.equal(H.filter([rue],{...base,walkMinutes:"5",includeApprox:true},walkingMetro).length,1);
  assert.equal(H.walkMatch(rue,{...base,walkMinutes:"3"},walkingMetro).status,"out");
});

test("une fourchette d’un seul temps s’affiche comme un temps unique", () => {
  assert.equal(H.walkRangeLabel({minMinutes:4.3,maxMinutes:4.3}),"4,3 min à pied");
  assert.equal(H.walkRangeLabel({minMinutes:4,maxMinutes:4}),"4 min à pied");
});

test("une chambre à confirmer masquée par la case est signalée", () => {
  const hidden = [];
  const settings = {metroMode:"walk",lines:["1"],walkMinutes:"5"};
  assert.equal(H.filter([rue],settings,walkingMetro,null,null,i => hidden.push(i.id)).length,0);
  assert.deepEqual(hidden,["rue"]);
  H.filter([rue],{...settings,includeApprox:true},walkingMetro,null,null,i => hidden.push(i.id));
  H.filter([rue],{...settings,walkMinutes:"10"},walkingMetro,null,null,i => hidden.push(i.id));
  assert.deepEqual(hidden,["rue"]);
});

test("une rue citée dans l’annonce est signalée comme telle, avec son nom", () => {
  const citee = {id:"cas",exact:false,lat:48.86,lon:2.37,locationPrecision:"street",
    street:"75011|Boulevard Voltaire",streetSource:"description"};
  const site = {...citee,streetSource:undefined};
  assert.equal(H.locationLabel(citee),"Rue citée dans l’annonce : boulevard Voltaire (position approximative)");
  assert.equal(H.streetNote(citee),"rue citée dans l’annonce");
  assert.equal(H.locationLabel(site),"Repère de rue (position approximative)");
  assert.equal(H.streetNote(site),"rue connue, numéro inconnu");
  assert.equal(H.locationLabel({...citee,locationPrecision:"address"}),"Adresse géocodée au numéro (BAN)");
  assert.equal(H.locationLabel({id:"p",exact:true,lat:48.86,lon:2.37}),"Position précise selon la source");
  assert.equal(H.locationLabel({id:"a",exact:false,lat:48.86,lon:2.37}),"Position approximative selon la source");
  assert.equal(H.locationLabel({id:"n",exact:false}),"Position non communiquée");
});

test("une rue hors de portée de la station choisie est sans estimation", () => {
  const missing = [];
  assert.equal(H.filter([rue],{metroMode:"walk",station:"Saint-Denis Pleyel",walkMinutes:"10"},walkingMetro,null,i => missing.push(i.id)).length,0);
  assert.deepEqual(missing,["rue"]);
});

test("un point sans trajet rend le maximum infini et la chambre jamais sûre sous seuil", () => {
  const partiel = H.metroIndex(geo.stations,{...walkingData,
    streets:{"75018|Rue Test":["488500000,23400000","489990000,23400000"]}});
  const range = partiel.walkRange(rue,["1"]);
  assert.equal(range.maxMinutes,Infinity);
  assert.equal(H.walkRangeLabel(range),"4 min ou plus à pied");
  assert.equal(H.walkMatch(rue,{metroMode:"walk",lines:["1"],walkMinutes:"10"},partiel).status,"possible");
});

test("une fiche sans voie connue est sans estimation", () => {
  const sansVoie = {...rue,id:"sans-voie",street:undefined};
  assert.equal(walkingMetro.walkRange(sansVoie,["1"]),null);
  assert.equal(H.walkMatch(sansVoie,{metroMode:"walk",lines:["1"],walkMinutes:"10"},walkingMetro).status,"missing");
  assert.equal(walkingMetro.walkRange({...sansVoie,id:"ancienne"},["1"]).minMinutes,4);
});

test("sans seuil, une fourchette suffit", () => {
  assert.equal(H.filter([rue],{metroMode:"walk",lines:["1"],walkMinutes:""},walkingMetro).length,1);
});

test("les temps à pied reçus après l’ouverture donnent les mêmes résultats", () => {
  const late = H.metroIndex(geo.stations);
  assert.equal(late.hasWalkingData(),false);
  assert.equal(late.walk(walkingPoint,[]),null);
  late.setWalkingData(walkingData);
  assert.equal(late.hasWalkingData(),true);
  assert.deepEqual(late.walk(walkingPoint,[]),H.metroIndex(geo.stations,walkingData).walk(walkingPoint,[]));
  assert.notEqual(late.walk(walkingPoint,[]),null);
});
