"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = {window:{}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../logements.js"),"utf8"),context);
const {filter, sort, priceLabel, rentDropLabel} = context.window.UchiLogements;

test("les nouveautés se combinent avec le budget et laissent les anciens catalogues lisibles", () => {
  const listings = [
    {id:"déjà-vue",price:700},
    {id:"nouvelle",price:800,newInLatest:true},
    {id:"hors-budget",price:900,newInLatest:true},
  ];
  const ids = settings => Array.from(filter(listings,settings), item => item.id);
  assert.deepEqual(ids({}),["déjà-vue","nouvelle","hors-budget"]);
  assert.deepEqual(ids({newOnly:true}),["nouvelle","hors-budget"]);
  assert.deepEqual(ids({newOnly:true,budget:"850"}),["nouvelle"]);
  assert.equal(filter([listings[0]],{newOnly:true}).length,0);
  const hidden = new Map([["nouvelle",listings[1]]]);
  assert.deepEqual(Array.from(filter(listings,{newOnly:true},null,hidden), item => item.id),["hors-budget"]);
});

test("la revue lit la première observation et s’arrête au relevé affiché de la source", () => {
  const listing = (id, collection, firstObservedAt, more = {}) => ({id,collection,firstObservedAt,price:700,...more});
  const items = [
    listing("republie","casanea",100,{newInLatest:true}),
    listing("mardi","casanea",200),
    listing("mercredi","casanea",300,{newInLatest:true,advertiserType:"professionnel"}),
    listing("coloc","colocs",240,{advertiserType:"particulier"}),
    listing("releve-non-affiche","colocs",280),
    listing("hors-budget","casanea",300,{price:900}),
  ];
  const settings = {budget:"800",consultation:{previous:{casanea:100,colocs:180},loaded:{casanea:300,colocs:260}}};
  assert.deepEqual(Array.from(filter(items,settings),item => item.id),["mardi","mercredi","coloc"]);
  assert.deepEqual(Array.from(filter(items,{...settings,advertiserType:"professionnel"}),item => item.id),["mercredi"]);
  assert.deepEqual(Array.from(filter(items,{...settings,advertiserType:"non_renseigne"}),item => item.id),["mardi"]);
  const consultation = {...settings.consultation,baseline:{colocs:240}};
  const future = listing("apres-stock","colocs",250);
  assert.deepEqual(Array.from(filter([...items,future],{...settings,consultation}),item => item.id),
    ["mardi","mercredi","apres-stock"]);
});

test("la fiche affiche les deux montants comparables et la date du précédent", () => {
  const drop = {previousAmount:950,amount:875,status:"CC",scope:"whole",previousAsOf:"2026-11-29"};
  const item = {priceScope:"whole",rentIncludingCharges:875};
  assert.equal(rentDropLabel(item,drop),
    "Baisse de 950 € à 875 € / mois charges comprises (loyer précédent relevé le 29 nov. 2026)");
  assert.equal(rentDropLabel({...item,rentIncludingCharges:900},drop),"");
  assert.equal(rentDropLabel({...item,priceScope:"room"},drop),"");
  assert.equal(rentDropLabel({priceScope:"whole",price:875,chargeStatus:"HC"},drop),"");
  assert.equal(rentDropLabel(item),"");
});

test("source directe : le montant à vérifier reste consultable et sort du filtre mensuel", () => {
  const base = {collection:"colocs",source:"Source test",type:"entier",postalCode:"75018"};
  const annonces = [
    {...base,id:"mensuel",price:1250,rentIncludingCharges:1250,priceScope:"whole",firstObservedAt:120},
    {...base,id:"sejour",quotedPrice:100,price:null,firstObservedAt:110},
  ];
  const ids = options => Array.from(filter(annonces,options), row => row.id);
  assert.deepEqual(ids({source:base.source}),["mensuel","sejour"]);
  assert.deepEqual(ids({source:base.source,budget:"1250",strictBudget:true}),["mensuel"]);
  assert.deepEqual(ids({source:base.source,budget:"1249"}),[]);
  assert.deepEqual(ids({consultation:{previous:{},baseline:{colocs:110},loaded:{colocs:120}}}),["mensuel"]);
});

test("un tarif à la nuit ou à vérifier sort du budget et du classement mensuels", () => {
  const annonces = [
    {id:"nuit",type:"colocation",price:null,quotedPrice:60,pricePeriod:"la nuit",published:"2026-12-11"},
    {id:"douteuse",type:"colocation",price:null,quotedPrice:700,published:"2026-12-10"},
    {id:"chere",type:"colocation",price:900,published:"2026-12-09"},
    {id:"mensuelle",type:"colocation",price:450,published:"2026-12-08"},
    {id:"inconnue",type:"colocation",price:null,published:"2026-12-07"},
  ];
  const ids = liste => Array.from(liste, item => item.id);
  assert.deepEqual(ids(sort(annonces,"price")),["mensuelle","chere","nuit","douteuse","inconnue"]);
  assert.deepEqual(ids(filter(annonces,{budget:"1100"})),["chere","mensuelle"]);
  assert.deepEqual(ids(filter(annonces,{kind:"colocation"})).length,5);
  assert.deepEqual(Array.from(annonces, item => { const {amount,period} = priceLabel(item); return amount + period; }),
    ["60 € la nuit","700 € · à vérifier","900 € / mois","450 € / mois","Prix non indiqué"]);
});
