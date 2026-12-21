"use strict";

const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const {runInNewContext} = require("node:vm");
const assert = require("node:assert/strict");
const test = require("node:test");

const context = {window:{}};
runInNewContext(readFileSync(join(__dirname,"..","logements.js"),"utf8"),context);
const H = context.window.UchiLogements;

const listings = [
  {id:"a",lat:48.85,lon:2.34,exact:false},
  {id:"ailleurs",lat:48.86,lon:2.34,exact:false},
  {id:"b",lat:48.85,lon:2.34,exact:false},
  {id:"voisine",lat:48.85001,lon:2.34,exact:false},
  {id:"sans-position"},
  {id:"c",lat:48.85,lon:2.34,exact:false},
];
const ids = pile => Array.from(pile.items,item => item.id);

test("la pile réunit les annonces du même point, dans l’ordre de la liste", () => {
  const pile = H.pile(listings,listings[2]);
  assert.deepEqual(ids(pile),["a","b","c"]);
  assert.equal(pile.index,1);
});

test("une annonce seule à son point ou sans position n’a pas de pile", () => {
  assert.equal(H.pile(listings,listings[1]),null);
  assert.equal(H.pile(listings,listings[4]),null);
});

test("on parcourt la pile en boucle", () => {
  assert.equal(H.pile(listings,listings[0]).previous.id,"c");
  assert.equal(H.pile(listings,listings[0]).next.id,"b");
  assert.equal(H.pile(listings,listings[5]).next.id,"a");
});

test("une pile approximative ne laisse pas croire à une même adresse", () => {
  assert.equal(H.pile(listings,listings[0]).note,"Point approximatif : ces logements peuvent être à des adresses différentes.");
  const mixed = listings.map(item => ({...item,exact:item.id === "a"}));
  assert.match(H.pile(mixed,mixed[0]).note,/approximatif/);
});

test("une pile de positions précises le dit aussi", () => {
  const exact = listings.map(item => ({...item,exact:true}));
  assert.equal(H.pile(exact,exact[0]).note,"Ces annonces donnent la même position précise.");
});

test("une annonce sortie des résultats ne bloque pas la fiche ouverte", () => {
  assert.equal(H.pile(listings.slice(1),listings[0]),null);
});
