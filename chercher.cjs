#!/usr/bin/env node
"use strict";

// Recherche en lecture seule dans le dernier relevé, avec les filtres de la carte. Réponse en JSON.
const {existsSync,readFileSync} = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {parseArgs} = require("node:util");

const AIDE = `Usage : node chercher.cjs [recherche] [options]

  recherche              nom d’une recherche enregistrée, par exemple Coloc
  --selection FICHIER    export local explicite de « Ma sélection »
  --nouveautes CHOIX     releve : apparues au dernier relevé ; consultation : depuis le repère de l’export
  --tri CHOIX            price, recent ou area (défaut : tri de la recherche)
  --nombre N             nombre d’annonces détaillées (défaut : 10)
  --ids                  ajoute tous les identifiants trouvés, dans l’ordre
  --catalogue DOSSIER    dossier local (par défaut : demo)
  --liste                montre les recherches disponibles`;

class Refus extends Error {}

function evaluer(contexte, texte, nom) {
  vm.runInContext(texte,contexte,{filename:nom});
}

function lireDossier(dossier) {
  return {lire:nom => existsSync(path.join(dossier,nom)) ? readFileSync(path.join(dossier,nom),"utf8") : null,
    avertissements:[],origine:`dossier ${path.resolve(dossier)}`};
}

function charger(racine, releve) {
  const contexte = vm.createContext({window:{},Intl,URL});
  for (const nom of ["geographie.js","logements.js","selection-locale.js"]) {
    evaluer(contexte,readFileSync(path.join(racine,nom),"utf8"),nom);
  }
  const fichiers = {
    "catalogue.js":"CATALOGUE",
    "catalogue-colocs.js":"UchiColocs",
    "assets/marche-metro.js":"UchiMarcheMetroData"
  };
  for (const [nom, cle] of Object.entries(fichiers)) {
    const texte = releve.lire(nom);
    if (!texte) continue;
    const prefixe = "window." + cle + " = ";
    const contenu = texte.replace(/^\s*\/\/[^\n]*\n/, "").trim();
    if (!contenu.startsWith(prefixe) || !contenu.endsWith(";")) throw new Refus("Format invalide : " + nom);
    contexte.window[cle] = JSON.parse(contenu.slice(prefixe.length, -1));
  }
  const w = contexte.window;
  const collections = {casanea:w.CATALOGUE,colocs:w.UchiColocs};
  if (!Object.values(collections).some(data => data?.asOf)) throw new Refus("Le relevé ne contient aucune annonce.");
  return {H:w.UchiLogements,S:w.UchiSelectionLocale,collections,
    metro:w.UchiLogements.metroIndex(w.GEO_PARIS.stations,w.UchiMarcheMetroData),trajets:Boolean(w.UchiMarcheMetroData)};
}

function lireSelection(S, fichier) {
  // Sans export, seules les recherches proposées par défaut sur le site existent.
  if (!fichier) return {recherches:S.open(() => null).searches,masquees:new Map(),consultations:{},exportee:null};
  let texte, bundle, brut;
  try { texte = readFileSync(fichier,"utf8"); } catch { throw new Refus("Export introuvable : " + fichier); }
  try { bundle = S.decode(texte); brut = JSON.parse(texte); } catch { throw new Refus("Ce fichier n’est pas un export de « Ma sélection »."); }
  return {recherches:new Map(Array.from(bundle.searches,({name,criteria}) => [name,criteria])),
    masquees:new Map(Array.from(bundle.hidden,item => [item.id,item])),
    consultations:brut.consultations || {},exportee:brut.exportedAt || null};
}

// Les champs ajoutés avec la lecture des baux et des candidatures montrent que le texte a été relu depuis.
const texteLu = item => "sourceSeen" in item || "confirmed" in item || Boolean(item.lease || item.application);

function metroDe(H, metro, item, reglages) {
  const choix = {lines:reglages.lines || [],station:reglages.station || ""};
  const {estimate,range} = H.walkMatch(item,choix,metro);
  if (estimate) return {station:estimate.station.name,lignes:[...estimate.lines],entree:estimate.entrance,
    minutesAPied:Math.round(estimate.minutes * 10) / 10,precision:"depuis la position de l’annonce"};
  if (range) return {station:range.station.name,lignes:[...range.lines],aPied:H.walkRangeLabel(range),
    precision:H.streetNote(item)};
  const proche = metro.nearest(item,choix.lines,choix.station);
  return {aPied:null,...(proche && {station:proche.station.name,lignes:[...proche.station.lines],metresAVolDOiseau:Math.round(proche.metres)}),
    precision:"temps à pied inconnu"};
}

function decrire({H,metro}, item, reglages, loaded, now) {
  const loyer = H.rent(item), chambre = item.priceScope === "room", trajet = metroDe(H,metro,item,reglages);
  const notes = H.conditionNotes(item).map(({label,quote}) => ({condition:label,phrase:quote}));
  const ages = H.ageNotes(item,now).map(({text}) => text), {url,place} = H.advert(item);
  const doutes = [];
  if (loyer.amount == null) doutes.push("Loyer mensuel inconnu" + (item.priceNote ? " : " + item.priceNote : "."));
  else if (!loyer.confirmed) doutes.push("Loyer à vérifier : le total charges comprises n’est pas confirmé.");
  if (loyer.amount != null && item.priceNote) doutes.push("Loyer : " + item.priceNote);
  if (!chambre) doutes.push("Loyer par personne inconnu : le prix porte sur le logement" + (H.wholeType(item) ? " entier." : ", sans part individuelle confirmée."));
  if (trajet.minutesAPied == null) doutes.push(trajet.aPied ? "Métro : fourchette calculée, " + trajet.precision + "." :
    "Métro : temps à pied inconnu" + (item.exact ? ", trajet non calculé." : ", position approximative."));
  if (!texteLu(item)) doutes.push("Bail et candidature : conditions pas encore lues dans ce relevé.");
  else if (!item.lease) doutes.push("Bail : rien n’est écrit dans l’annonce.");
  else if (item.lease.kind === "unsure") doutes.push("Bail : conditions à confirmer.");
  if (item.application?.access === "paid") doutes.push("Candidature : service payant, obligation à confirmer.");
  if (ages.length > 1 && ages.some(text => text.startsWith("Pas revue"))) doutes.push("Disponibilité : " + ages.find(text => text.startsWith("Pas revue")) + ".");
  return {
    id:item.id,titre:item.title || null,type:H.familyLabel(item),lieu:H.location(item),
    loyerParPersonne:chambre ? loyer.amount ?? null : null,
    loyerMensuel:loyer.amount ?? null,loyerPorteSur:chambre ? "la chambre" : "le logement",
    loyerDetail:loyer.amount != null ? H.rentLabel(loyer) : null,chargesComprisesConfirmees:loyer.confirmed,
    surfacePrivativeM2:item.privateArea ?? null,surfaceTotaleM2:item.totalArea ?? item.area ?? null,
    metro:trajet,position:H.locationLabel(item),annonceur:H.advertiserLabel(item),
    conditions:notes,dates:ages,nouvelleAuDernierReleve:Boolean(item.newInLatest),
    releve:loaded[item.collection] ? new Date(loaded[item.collection]).toISOString() : null,
    lien:url,lienOuvre:place,aVerifier:doutes,
  };
}

// Pour chaque critère, ce que donnerait la recherche sans lui.
function pistes(H, listings, reglages, metro, masquees) {
  const neutres = {budget:"",strictBudget:false,area:"",privateArea:false,rooms:"",district:"",kind:"",source:"",advertiserType:"",
    maxAge:"",newOnly:false,consultation:undefined,station:"",lines:[],radius:"",metroMode:"radius"};
  const actifs = Object.keys(neutres).filter(key => key === "metroMode" ? reglages.metroMode === "walk" :
    Array.isArray(reglages[key]) ? reglages[key].length : Boolean(reglages[key]));
  return Object.fromEntries(actifs.map(key => [key,H.filter(listings,{...reglages,[key]:neutres[key]},metro,masquees).length])
    .filter(([,count]) => count));
}

function chercher(racine, options) {
  const now = options.now ?? Date.now();
  const releve = lireDossier(options.catalogue || path.join(racine,"demo"));
  const donnees = charger(racine,releve), {H,S,collections,metro} = donnees;
  const fichier = options.selection;
  const selection = lireSelection(S,fichier), avertissements = [...releve.avertissements];
  const noms = [...selection.recherches.keys()];
  if (options.liste || !options.recherche) {
    return {recherches:Object.fromEntries([...selection.recherches].map(([nom,criteres]) => [nom,{...criteres}])),
      criteresDe:fichier ? "export du site" : "recherches proposées par défaut",exporteeLe:selection.exportee};
  }
  const nom = noms.find(n => n === options.recherche) || noms.find(n => n.toLowerCase() === options.recherche.toLowerCase());
  if (!nom) throw new Refus(`Recherche « ${options.recherche} » introuvable. Disponibles : ${noms.join(", ")}.`);
  const criteres = {...selection.recherches.get(nom)};
  const {listings,loaded} = H.assemble(collections);
  const reglages = {...criteres,now};
  // Comme sur la carte, une station choisie remplace les lignes, et le mode à pied remplace le rayon.
  if (!metro.byName.has(reglages.station)) reglages.station = "";
  if (reglages.station) reglages.lines = [];
  if (reglages.metroMode === "walk") reglages.radius = "";
  if (!fichier) avertissements.push("Aucun export de sélection : critères proposés par défaut sur le site, sans tes réglages ni tes annonces masquées.");
  else avertissements.push("Les critères et les annonces masquées sont ceux de l’export" +
    (selection.exportee ? " du " + selection.exportee : ", dont la date est inconnue") + ".");
  if (criteres.visibleZone) avertissements.push("La recherche était limitée à la zone visible de la carte. Cette limite dépend de l’écran et n’est pas appliquée ici.");
  if (!donnees.trajets) avertissements.push("Les trajets à pied ne sont pas disponibles dans ce relevé.");
  const nonLues = listings.filter(item => !texteLu(item)).length;
  if (nonLues) avertissements.push(`${nonLues} annonces sur ${listings.length} viennent d’une lecture antérieure à la détection des baux et des abonnements : ces exclusions peuvent manquer jusqu’au prochain relevé complet.`);
  if (options.nouveautes === "releve") reglages.newOnly = true;
  if (options.nouveautes === "consultation") {
    const repere = S.cleanConsultation(selection.consultations[nom]);
    if (!Object.keys(repere).length) throw new Refus("L’export ne contient pas de repère de consultation pour cette recherche. Refais un export, ou utilise --nouveautes releve.");
    reglages.newOnly = false;
    reglages.consultation = H.consultation(repere,loaded,collections);
  }
  const tri = options.tri || criteres.sort || "recent";
  const trouvees = H.sort(H.filter(listings,reglages,metro,selection.masquees),tri,reglages);
  const ecartees = cle => H.filter(listings,{...reglages,...H.defaultConditions,[cle]:"only"},metro,selection.masquees).length;
  const resultat = {
    recherche:nom,criteres,nouveautes:options.nouveautes || (criteres.newOnly ? "releve" : null),tri,
    releves:Object.fromEntries(Object.entries(loaded).map(([source,date]) => [source,new Date(date).toISOString()])),
    origine:releve.origine,total:trouvees.length,
    ecarteesParDefaut:{abonnementObligatoire:criteres.paidAccess ? 0 : ecartees("paidAccess"),
      residencePrincipaleExclue:criteres.leaseAccess ? 0 : ecartees("leaseAccess"),
      pasRevueParCasaneaDepuis30Jours:criteres.staleAccess ? 0 : ecartees("staleAccess")},
    avertissements,
    annonces:trouvees.slice(0,options.nombre).map(item => decrire(donnees,item,reglages,loaded,now)),
  };
  if (options.ids) resultat.ids = Array.from(trouvees,item => item.id);
  if (!trouvees.length) {
    resultat.message = "Aucune annonce ne correspond à ces critères.";
    resultat.totalSansUnCritere = pistes(H,listings,reglages,metro,selection.masquees);
  }
  return resultat;
}

function options(arguments_) {
  let lu;
  try {
    lu = parseArgs({args:arguments_,allowPositionals:true,options:{selection:{type:"string"},nouveautes:{type:"string"},tri:{type:"string"},
      nombre:{type:"string"},ids:{type:"boolean"},catalogue:{type:"string"},liste:{type:"boolean"},aide:{type:"boolean"}}});
  } catch (error) { throw new Refus(error.message + "\n\n" + AIDE); }
  const {values,positionals} = lu, nombre = Number(values.nombre ?? 10);
  if (positionals.length > 1) throw new Refus("Une seule recherche à la fois. Mets un nom composé entre guillemets.");
  if (!Number.isInteger(nombre) || nombre < 1) throw new Refus("--nombre attend un entier positif.");
  if (values.nouveautes && !["releve","consultation"].includes(values.nouveautes)) throw new Refus("--nouveautes attend releve ou consultation.");
  if (values.tri && !["price","recent","area"].includes(values.tri)) throw new Refus("--tri attend price, recent ou area.");
  return {...values,nombre,recherche:positionals[0]};
}

if (require.main === module) {
  try {
    const choix = options(process.argv.slice(2));
    console.log(choix.aide ? AIDE : JSON.stringify(chercher(__dirname,choix),null,2));
  } catch (error) {
    if (!(error instanceof Refus)) throw error;
    console.error(error.message);
    process.exitCode = 1;
  }
}

module.exports = {chercher,options,charger,decrire,lireDossier};
