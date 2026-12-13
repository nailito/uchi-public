"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const context = {window:{}};
vm.runInNewContext(fs.readFileSync(path.join(__dirname,"../releves-ui.js"),"utf8"),context);
const {lines} = context.window.UchiRelevesUI;

test("l’alerte du dernier relevé réussi est affichée à part de l’échec", () => {
  const report = {successAt:"2026-12-06T22:00:00Z",warning:"Listes T1 à T5 supérieures au total."};
  const result = lines({}, report);
  assert.match(result.success,/^Dernier relevé réussi le /);
  assert.equal(result.warning,"Alerte · Listes T1 à T5 supérieures au total.");
  assert.equal(result.error,"");
});

test("sans alerte enregistrée, la ligne d’alerte reste vide", () => {
  assert.equal(lines({}, {successAt:"2026-12-06T22:00:00Z"}).warning,"");
  assert.equal(lines(null, undefined).warning,"");
});
