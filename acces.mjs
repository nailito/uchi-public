// Porte du site en ligne, publiée sous le nom _worker.js : toutes les requêtes passent ici.
// Sans mot de passe réglé dans Cloudflare, rien n’est servi.

const LONGUEUR_MINIMALE = 16;
const encodeur = new TextEncoder();

const empreinte = async texte => new Uint8Array(await crypto.subtle.digest("SHA-256", encodeur.encode(texte)));

// La durée de la comparaison ne renseigne pas sur le mot de passe.
async function identiques(a, b) {
  const [x, y] = await Promise.all([empreinte(a), empreinte(b)]);
  return x.reduce((ecart, octet, rang) => ecart | (octet ^ y[rang]), 0) === 0;
}

function motDePasseRecu(requete) {
  const [schema, valeur] = (requete.headers.get("Authorization") || "").split(" ");
  if (schema.toLowerCase() !== "basic" || !valeur) return null;
  try {
    const texte = new TextDecoder().decode(Uint8Array.from(atob(valeur), lettre => lettre.charCodeAt(0)));
    return texte.includes(":") ? texte.slice(texte.indexOf(":") + 1) : null;
  } catch {
    return null;
  }
}

function refuser(statut, message, entetes = {}) {
  return new Response(message, {status: statut, headers: {
    "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", ...entetes
  }});
}

// Chaque liste partagée a son adresse et sa table, dans la même base.
const LISTES = {"/api/favoris": "favoris", "/api/masquees": "masquees"};

const requetes = table => ({
  ajouter: `INSERT INTO ${table} (id, annonce) SELECT value ->> 'id', value -> 'annonce' FROM json_each(?1) WHERE true
    ON CONFLICT (id) DO UPDATE SET annonce = excluded.annonce`,
  // Une ancienne annonce ne revient pas si elle a déjà été retirée depuis un autre appareil.
  reprendre: `INSERT INTO ${table} (id, annonce) SELECT value ->> 'id', value -> 'annonce' FROM json_each(?1) WHERE true
    ON CONFLICT (id) DO NOTHING`,
  // Un retrait laisse une ligne sans annonce : les autres appareils savent ainsi qu’il a eu lieu.
  retirer: `INSERT INTO ${table} (id, annonce) SELECT value ->> 'id', NULL FROM json_each(?1) WHERE true
    ON CONFLICT (id) DO UPDATE SET annonce = NULL`
});
const ACTIONS = Object.keys(requetes(""));

const changementValide = change => change !== null && typeof change === "object" && ACTIONS.includes(change.action) &&
  typeof change.id === "string" && change.id.trim() !== "" && change.id.length <= 300 &&
  (change.action === "retirer" || (change.annonce?.id === change.id && JSON.stringify(change.annonce).length <= 8000));

async function partager(requete, base, table) {
  if (requete.method !== "POST") return refuser(405, "Méthode refusée.", {Allow: "POST"});
  // Le navigateur joint le mot de passe tout seul : un autre site ne doit pas pouvoir modifier la sélection.
  if (requete.headers.get("Origin") !== new URL(requete.url).origin ||
      !(requete.headers.get("Content-Type") || "").startsWith("application/json")) return refuser(403, "Origine refusée.");
  if (!base) return refuser(503, "La synchronisation de la sélection n’est pas réglée.");
  let changements;
  try {
    ({changements} = await requete.json());
  } catch {
    return refuser(400, "Demande illisible.");
  }
  if (!Array.isArray(changements) || changements.length > 2000 || !changements.every(changementValide)) {
    return refuser(400, "Sélection invalide.");
  }
  const etapes = [base.prepare(`CREATE TABLE IF NOT EXISTS ${table} (id TEXT PRIMARY KEY, annonce TEXT)`)];
  for (const [action, sql] of Object.entries(requetes(table))) {
    const lot = changements.filter(change => change.action === action).map(({id, annonce}) => ({id, annonce}));
    if (lot.length) etapes.push(base.prepare(sql).bind(JSON.stringify(lot)));
  }
  etapes.push(base.prepare(`SELECT annonce FROM ${table} WHERE annonce IS NOT NULL ORDER BY rowid`));
  const {results} = (await base.batch(etapes)).at(-1);
  return Response.json({[table]: results.map(ligne => JSON.parse(ligne.annonce))},
    {headers: {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"}});
}

export default {
  async fetch(requete, env) {
    const attendu = env.UCHI_MOT_DE_PASSE || "";
    if (attendu.length < LONGUEUR_MINIMALE) return refuser(503, "Uchi est fermé : son mot de passe n’est pas réglé.");
    const recu = motDePasseRecu(requete);
    if (recu === null || !await identiques(recu, attendu)) {
      return refuser(401, "Mot de passe demandé.", {"WWW-Authenticate": 'Basic realm="Uchi", charset="UTF-8"'});
    }
    const {pathname} = new URL(requete.url);
    if (Object.hasOwn(LISTES, pathname)) return partager(requete, env.FAVORIS, LISTES[pathname]);
    const page = await env.ASSETS.fetch(requete);
    const reponse = new Response(page.body, page);
    reponse.headers.set("Cache-Control", "private, no-cache");
    reponse.headers.set("X-Robots-Tag", "noindex, nofollow");
    reponse.headers.set("Referrer-Policy", "no-referrer");
    reponse.headers.set("X-Frame-Options", "DENY");
    return reponse;
  }
};
