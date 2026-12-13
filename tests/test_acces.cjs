const test = require("node:test");
const assert = require("node:assert/strict");

const MOT_DE_PASSE = require("node:crypto").randomUUID();
const ouvrir = async (autorisation, motDePasse = MOT_DE_PASSE) => {
  const {default: porte} = await import("../acces.mjs");
  let servi = 0;
  const env = {UCHI_MOT_DE_PASSE: motDePasse, ASSETS: {fetch: async () => { servi++; return new Response("annonces"); }}};
  const reponse = await porte.fetch(new Request("https://uchi.test/catalogue.js",
    autorisation ? {headers: {Authorization: autorisation}} : {}), env);
  return {reponse, texte: await reponse.text(), servi};
};
const basic = texte => "Basic " + Buffer.from(texte).toString("base64");

test("le bon mot de passe ouvre le site, quel que soit l’identifiant", async () => {
  for (const nom of ["uchi", ""]) {
    const {reponse, texte} = await ouvrir(basic(nom + ":" + MOT_DE_PASSE));
    assert.equal(reponse.status, 200);
    assert.equal(texte, "annonces");
    assert.equal(reponse.headers.get("Cache-Control"), "private, no-cache");
  }
});

test("sans le bon mot de passe, aucun fichier n’est lu", async () => {
  for (const autorisation of [null, "Basic", "Basic %%%", "Bearer jeton", basic("sans-separateur"),
    basic("uchi:"), basic("uchi:" + MOT_DE_PASSE + " "), basic("uchi:" + MOT_DE_PASSE.slice(0, -1))]) {
    const {reponse, servi} = await ouvrir(autorisation);
    assert.equal(reponse.status, 401);
    assert.match(reponse.headers.get("WWW-Authenticate"), /^Basic realm="Uchi"/);
    assert.equal(servi, 0);
  }
});

test("le site reste fermé si le mot de passe est absent ou trop court", async () => {
  for (const motDePasse of [null, "", "trop court"]) {
    const {reponse, servi} = await ouvrir(basic("uchi:" + (motDePasse || "")), motDePasse);
    assert.equal(reponse.status, 503);
    assert.equal(servi, 0);
  }
});
