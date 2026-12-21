#!/usr/bin/env node
"use strict";

// Export du dernier relevé en petits fichiers JSON, pour une IA qui lit GitHub sans exécuter de code.
// Les filtres, les loyers et les points à vérifier viennent de logements.js et de chercher.cjs.
const {copyFileSync,existsSync,mkdirSync,readFileSync,writeFileSync} = require("node:fs");
const path = require("node:path");
const {parseArgs} = require("node:util");
const {charger,chercher,decrire,lireDossier} = require("./chercher.cjs");

const ANNONCES_MAX = 50;
const RESUMES_MAX = 200;
const OCTETS_MAX = 100_000;
const NOUVEAUTES_HEURES = 72;
const NOMS = {casanea:"Casanea",colocs:"La Carte des Colocs",gensdeconfiance:"Gens de Confiance",leboncoin:"Leboncoin",seloger:"SeLoger"};
const ECARTEES = {abonnementObligatoire:"paidAccess",residencePrincipaleExclue:"leaseAccess",pasRevueParCasaneaDepuis30Jours:"staleAccess"};
const COORDONNEES = /\S+@\S+|(?!\d{2}\/\d{2}\/\d{4})(?:\(?\+33\)?|\(33\)|\b0033|(?<![\d\/])\b0|\b[Zz][ée]ro)\s?\(?0?\)?\s?[1-9](?:[\s./-]{0,3}\d{2}){4}\b/g;
const masquer = texte => texte == null ? null : texte.replace(COORDONNEES,"[coordonnée retirée]");
const ORIGINES = {
  observe:"Repris du site : titre, prix affiché, surfaces, pièces, meublé, code postal, lien et dates de publication.",
  luDansLeTexte:"Reconnu dans le texte de l’annonce, avec sa phrase : bail, abonnement, etage, ascenseur, toilettesSurPalier, disponibleLe, dpe, visale, garant, cdd, honoraires, depotDeGarantie. Une phrase peut être mal comprise : la relire avant de conclure.",
  calcule:"Calculé par Uchi : prixM2, metro, stationsProches, classement, travail.metresAVolDOiseau, travail.lignesCommunes.",
  inconnu:"null veut dire que l’information n’est pas connue. Ce n’est ni un oui ni un non.",
};
const DETAILS = {etage:"floor",ascenseur:"elevator",toilettesSurPalier:"sharedToilet",disponibleLe:"availableFrom",dpe:"energy",
  visale:"visale",garant:"guarantor",cdd:"fixedTerm",honoraires:"agencyFees",depotDeGarantie:"deposit"};
const VALEURS = {immediate:"immédiatement",required:"exigé",not_required:"non exigé",not_accepted:"non accepté"};

const arrondi = (valeur, pas = 1) => Math.round(valeur * pas) / pas;
const iso = instant => Number.isFinite(instant) ? new Date(instant).toISOString() : null;
const cheminSimple = nom => nom.normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z0-9]+/g,"-").replace(/^-|-$/g,"") || "recherche";

// Sans adresse ni rue, le site place l’annonce au milieu de l’arrondissement : aucune distance n’a de sens.
const situee = (H, item) => H.mapped(item) && (item.exact === true || ["address","street"].includes(item.locationPrecision));

function lireJournal(releve) {
  const texte = releve.lire("suivi-releves.js")?.trim(), debut = "window.UchiSuiviReleves = ";
  return texte?.startsWith(debut) ? JSON.parse(texte.slice(debut.length).replace(/;$/,"")) : {};
}

function lireProfil(fichier) {
  if (!fichier || !existsSync(fichier)) return null;
  const profil = JSON.parse(readFileSync(fichier,"utf8"));
  if (profil.format !== "uchi-profil" || profil.version !== 1 || !(profil.obligatoire?.loyerMaximumExclu > 0)) throw new Error("Profil de recherche invalide.");
  return profil;
}

function ecrivain(sortie) {
  const fichiers = [];
  function ecrire(nom, texte, description, annonces) {
    const cible = path.join(sortie,nom);
    mkdirSync(path.dirname(cible),{recursive:true});
    writeFileSync(cible,texte);
    fichiers.push({chemin:"ia/" + nom,description,...(annonces !== undefined && {annonces}),octets:Buffer.byteLength(texte)});
  }
  // Une annonce par ligne. La page se ferme au premier plafond atteint, en nombre ou en poids.
  function paginer(nom, description, entete, annonces, maximum = ANNONCES_MAX) {
    const chemin = page => nom + "-" + page + ".json", tete = JSON.stringify(entete);
    const pages = [[]], reserve = Buffer.byteLength(tete) + 400;
    let octets = reserve;
    for (const ligne of annonces.map(item => JSON.stringify(item))) {
      const poids = Buffer.byteLength(ligne) + 2;
      if (pages.at(-1).length && (pages.at(-1).length >= maximum || octets + poids > OCTETS_MAX)) { pages.push([]); octets = reserve; }
      pages.at(-1).push(ligne); octets += poids;
    }
    pages.forEach((lignes, rang) => {
      const suite = {total:annonces.length,page:rang + 1,pages:pages.length,suivante:rang + 1 < pages.length ? "ia/" + chemin(rang + 2) : null};
      const texte = JSON.stringify({...entete,...suite}).slice(0,-1) + ',"annonces":[\n' + lignes.join(",\n") + "\n]}\n";
      ecrire(chemin(rang + 1),texte,description,lignes.length);
    });
    return pages.map((lignes, rang) => ({chemin:"ia/" + chemin(rang + 1),nombre:lignes.length}));
  }
  return {fichiers,ecrire,paginer};
}

function fiche(contexte, item) {
  const {donnees,loaded,now} = contexte, {H,metro} = donnees;
  const base = decrire(donnees,item,{},loaded,now), loyer = H.rent(item);
  const surface = H.wholeType(item) ? base.surfaceTotaleM2 : base.surfacePrivativeM2;
  const proches = situee(H,item) ? metro.stationsFor([]).map(station => ({station,metres:H.distance(item,station)}))
    .filter(({metres}) => metres <= 800).sort((a,b) => a.metres - b.metres).slice(0,4) : [];
  const details = Object.fromEntries(Object.entries(DETAILS).map(([nom,cle]) => {
    const detail = item.details?.[cle];
    return [nom,detail ? {valeur:VALEURS[detail.value] ?? detail.value ?? null,phrase:masquer(detail.quote)} : null];
  }));
  const chambres = (item.roomOffers || []).filter(offre => offre.price != null && offre.price === loyer.amount && offre.availableFrom);
  if (!details.disponibleLe && chambres.length) {
    details.disponibleLe = {valeur:chambres.map(offre => offre.availableFrom).sort()[0],phrase:"date indiquée par le site pour cette chambre"};
  }
  const bail = item.lease?.kind;
  return {
    id:item.id,titre:masquer(base.titre),type:base.type,source:NOMS[item.collection] || item.collection,diffuseur:item.source ?? null,
    lien:base.lien,arrondissement:H.districtOf(item),codePostal:item.postalCode || null,rue:item.street?.split("|")[1] ?? null,
    lat:H.mapped(item) ? arrondi(item.lat,1e5) : null,lon:H.mapped(item) ? arrondi(item.lon,1e5) : null,
    positionPrecise:item.exact === true,position:base.position,
    loyerMensuel:base.loyerMensuel,loyerPorteSur:base.loyerPorteSur,loyerDetail:base.loyerDetail,
    chargesComprisesConfirmees:base.chargesComprisesConfirmees,loyerHorsCharges:item.rentExcludingCharges ?? null,charges:item.monthlyCharges ?? null,
    surfacePrivativeM2:base.surfacePrivativeM2,surfaceTotaleM2:base.surfaceTotaleM2,
    prixM2:base.loyerMensuel != null && surface > 0 ? arrondi(base.loyerMensuel / surface,10) : null,
    pieces:item.rooms ?? null,meuble:item.furnished ?? null,
    metro:situee(H,item) ? base.metro : null,stationsProches:proches.map(({station,metres}) => ({station:station.name,lignes:[...station.lines],metresAVolDOiseau:Math.round(metres)})),
    bail:base.conditions.length && bail ? {type:H.conditionNotes({lease:item.lease})[0]?.label ?? null,phrase:masquer(item.lease.quote)} : null,
    residencePrincipaleAcceptee:["main","main_or_other"].includes(bail) ? true : H.excludesMainHome(item) ? false : null,
    abonnement:item.application ? {obligatoire:H.needsSubscription(item) ? true : null,phrase:masquer(item.application.quote)} : null,
    ...details,annonceur:base.annonceur,
    publieeLe:H.diffusion(item).latest || null,premiereDetection:iso(item.firstObservedAt),derniereDetection:iso(item.lastObservedAt),
    vueChezLeDiffuseurLe:item.sourceSeen ?? null,confirmeeLe:item.confirmed ?? null,nouvelleAuDernierReleve:base.nouvelleAuDernierReleve,
    aVerifier:base.aVerifier.map(masquer),
  };
}

function etatDesSources(contexte, journal, listings) {
  const {collections} = contexte.donnees, cles = Object.keys({...collections,...journal});
  return cles.filter(cle => collections[cle]?.asOf || journal[cle]).map(cle => {
    const data = collections[cle], {successAt,failure,warning} = journal[cle] || {};
    const enErreur = failure && (!successAt || Date.parse(failure.at) > Date.parse(successAt));
    return {cle,nom:NOMS[cle] || cle,etat:!data?.asOf ? "sans données" : enErreur ? "en erreur" : warning ? "partiel" : "ok",
      dernierReleveReussi:successAt || data?.observedAt || null,...(data?.lastFullAt && {derniereLectureComplete:data.lastFullAt}),
      erreur:enErreur ? {le:failure.at,detail:failure.detail} : null,avertissement:warning || null,
      annonces:listings.filter(item => item.collection === cle).length};
  });
}

// Un critère obligatoire inconnu ne fait pas disparaître l’annonce : il part dans les points à vérifier.
function motifDeRejet(H, item, obligatoire) {
  if (H.districtOf(item) === null) return "horsParis";
  const {amount} = H.rent(item);
  if (amount == null) return "loyerInconnu";
  if (amount >= obligatoire.loyerMaximumExclu) return "loyerTropEleve";
  if (obligatoire.toilettesSurPalier === false && item.details?.sharedToilet?.value === true) return "toilettesSurPalier";
  return null;
}

function classer(contexte, item, profil) {
  const {H,metro} = contexte.donnees, {obligatoire,preferences = {}} = profil, motifs = [];
  const noter = (points, raison) => motifs.push({points,raison});
  const arrondissement = H.districtOf(item), rang = (preferences.arrondissements || []).indexOf(arrondissement);
  if (rang >= 0) noter(30 - 2 * rang,"Paris " + H.ordinal(arrondissement) + ", secteur souhaité n° " + (rang + 1));
  const loyer = H.rent(item), [bas,haut] = preferences.loyerIdeal || [];
  if (bas != null) {
    if (loyer.amount >= bas && loyer.amount <= haut) noter(20,"Loyer dans la fourchette idéale");
    else if (loyer.amount < bas) noter(15,"Loyer sous la fourchette idéale");
    else noter(8,"Loyer au-dessus de l’idéal, sous le maximum");
  }
  if (!loyer.confirmed) noter(-5,"Total charges comprises non confirmé");
  const surface = H.wholeType(item) ? item.totalArea ?? item.area : item.privateArea;
  if (H.wholeType(item) && preferences.surfaceMinimum && surface != null) {
    if (surface >= preferences.surfaceMinimum) noter(15,"Surface d’au moins " + preferences.surfaceMinimum + " m²");
    else noter(-5,"Surface sous " + preferences.surfaceMinimum + " m²");
  }
  const voisines = (preferences.stations || []).map(nom => metro.byName.get(nom)).filter(station => station && situee(H,item))
    .map(station => ({station,metres:H.distance(item,station)})).filter(({metres}) => metres <= (preferences.distanceStations || 600))
    .sort((a,b) => a.metres - b.metres);
  if (voisines.length) noter(10,"Quartier souhaité, à " + Math.round(voisines[0].metres) + " m à vol d’oiseau de " + voisines[0].station.name +
    (item.exact ? "" : " (position approximative)"));
  if (preferences.eviterRezDeChaussee && item.details?.floor?.value === 0) noter(-15,"Rez-de-chaussée");
  const {disponibleVers} = preferences, libre = item.details?.availableFrom?.value;
  if (disponibleVers && libre && libre !== "immediate") {
    const ecart = (Date.parse(libre.length === 7 ? libre + "-01" : libre) - Date.parse(disponibleVers)) / 86_400_000;
    if (Math.abs(ecart) <= 31) noter(5,"Disponible autour de la date souhaitée");
    else if (ecart > 31) noter(-10,"Disponible plus d’un mois après la date souhaitée");
  }
  const travail = versLeTravail(contexte,item,profil);
  if (travail?.metresAVolDOiseau != null && travail.metresAVolDOiseau <= 2000) noter(10,"À moins de 2 km du travail à vol d’oiseau");
  else if (travail?.metresAVolDOiseau != null && travail.metresAVolDOiseau <= 4000) noter(5,"À moins de 4 km du travail à vol d’oiseau");
  const aVerifier = [];
  if (obligatoire.toilettesSurPalier === false && item.details?.sharedToilet?.value !== false) aVerifier.push("Toilettes sur le palier : l’annonce ne permet pas de le savoir.");
  if (obligatoire.residencePrincipale && ["mobility","mobility_or_not_main"].includes(item.lease?.kind)) aVerifier.push("Bail mobilité : durée limitée, à confirmer pour une résidence principale.");
  if (preferences.eviterRezDeChaussee && !item.details?.floor) aVerifier.push("Étage inconnu.");
  if (disponibleVers && !libre) aVerifier.push("Date de disponibilité inconnue.");
  return {classement:{score:motifs.reduce((total,{points}) => total + points,0),motifs},travail,aVerifier};
}

function versLeTravail({donnees:{H,metro}}, item, {travail}) {
  if (!travail) return null;
  const lignes = point => new Set(metro.stationsFor([]).filter(station => H.distance(point,station) <= 800).flatMap(station => [...station.lines]));
  if (!situee(H,item)) return {metresAVolDOiseau:null,positionPrecise:false,lignesCommunes:[],trajetMinutes:null};
  const autour = lignes(travail);
  return {metresAVolDOiseau:Math.round(H.distance(item,travail)),positionPrecise:item.exact === true,
    lignesCommunes:[...lignes(item)].filter(ligne => autour.has(ligne)),trajetMinutes:null};
}

function exporter(racine, options) {
  const now = options.now ?? Date.now(), releve = lireDossier(options.catalogue), donnees = charger(racine,releve);
  const {H,collections,metro} = donnees, {listings,loaded} = H.assemble(collections);
  if (!listings.length) throw new Error("Le relevé ne contient aucune annonce.");
  const contexte = {donnees,loaded,now}, tri = {...H.defaultConditions,now};
  const filtrer = reglages => H.filter(listings,{...tri,...reglages},metro,new Map());
  const visibles = H.sort(filtrer({}),"recent"), profil = lireProfil(options.profil);
  const fiches = new Map(visibles.map(item => [item.id,fiche(contexte,item)]));
  const {fichiers,ecrire,paginer} = ecrivain(options.sortie), genere = {genereLe:iso(now)};
  const sources = etatDesSources(contexte,lireJournal(releve),listings), avertissements = [];
  for (const {nom,etat,dernierReleveReussi} of sources) {
    if (etat === "en erreur") avertissements.push(`${nom} : le dernier relevé a échoué. Ses annonces datent du relevé réussi du ${dernierReleveReussi}.`);
    if (etat === "partiel") avertissements.push(`${nom} : le dernier relevé est partiel.`);
    if (etat === "sans données") avertissements.push(`${nom} : aucune annonce disponible pour l’instant.`);
  }
  avertissements.push("Une annonce présente dans le relevé peut déjà être louée.",
    "Un même logement publié sur deux sites apparaît deux fois : les doublons entre sites ne sont pas réunis.");

  const emplacements = new Map(), familles = {entiers:H.wholeType,chambres:item => !H.wholeType(item)};
  for (const [famille,garder] of Object.entries(familles)) {
    const parArrondissement = Map.groupBy(visibles.filter(garder),item => H.districtOf(item) ?? "inconnu");
    for (const [arrondissement,items] of [...parArrondissement].sort(([a],[b]) => (a === "inconnu") - (b === "inconnu") || a - b)) {
      const lieu = arrondissement === "inconnu" ? "arrondissement inconnu" : "Paris " + H.ordinal(arrondissement);
      const libelle = (famille === "entiers" ? "Logements entiers, " : "Chambres et colocations, ") + lieu;
      let debut = 0;
      for (const {chemin,nombre} of paginer(`annonces/${famille}/${arrondissement}`,libelle,{...genere,contenu:libelle,tri:"plus récentes d’abord"},items.map(item => fiches.get(item.id)))) {
        for (const item of items.slice(debut,debut + nombre)) emplacements.set(item.id,chemin);
        debut += nombre;
      }
    }
  }

  const resumer = annonce => ({id:annonce.id,titre:annonce.titre,loyerMensuel:annonce.loyerMensuel,
    chargesComprisesConfirmees:annonce.chargesComprisesConfirmees,surfaceM2:annonce.loyerPorteSur === "la chambre" ? annonce.surfacePrivativeM2 : annonce.surfaceTotaleM2,
    arrondissement:annonce.arrondissement,publieeLe:annonce.publieeLe,nouvelleAuDernierReleve:annonce.nouvelleAuDernierReleve,
    fichier:emplacements.get(annonce.id) ?? null});
  const recentes = visibles.filter(item => item.newInLatest || (item.firstObservedAt > now - NOUVEAUTES_HEURES * 3_600_000 &&
    !(item.firstObservedAt <= Date.parse(collections[item.collection]?.firstFullWatchAt ?? collections[item.collection]?.baselineAt))))
    .sort((a,b) => b.firstObservedAt - a.firstObservedAt);
  paginer("nouveautes",`Annonces détectées depuis ${NOUVEAUTES_HEURES} heures`,{...genere,contenu:`Annonces détectées pour la première fois depuis ${NOUVEAUTES_HEURES} heures. « nouvelleAuDernierReleve » marque celles du dernier relevé.`},
    recentes.map(item => fiches.get(item.id)));

  const {recherches:noms,criteresDe,exporteeLe} = chercher(racine,{liste:true,catalogue:options.catalogue,selection:options.selection});
  if (!options.selection) avertissements.push("Les recherches sont les recherches proposées par défaut : celles enregistrées sur le site ne sont pas partagées.");
  const prises = new Set(), recherches = Object.keys(noms).map(nom => {
    let cle = cheminSimple(nom);
    for (let rang = 2; prises.has(cle); rang++) cle = cheminSimple(nom) + "-n" + rang;
    prises.add(cle);
    const {annonces,ids,origine,...resultat} = chercher(racine,{recherche:nom,catalogue:options.catalogue,selection:options.selection,tri:"price",nombre:1,ids:true,now});
    const lignes = ids.map(id => resumer(fiches.get(id) ?? fiche(contexte,listings.find(item => item.id === id))));
    const pages = paginer("recherches/" + cle,`Recherche « ${nom} », résumés par loyer croissant`,{...genere,contenu:"Résumés. « fichier » mène à la fiche complète.",criteresDe,...resultat},lignes,RESUMES_MAX);
    return {nom,total:lignes.length,nouveautes:lignes.filter(ligne => ligne.nouvelleAuDernierReleve).length,chemin:pages[0].chemin};
  });

  let resume = null;
  if (profil) {
    const ecartees = {entiers:{},chambres:{}}, retenues = {entiers:[],chambres:[]};
    for (const item of visibles) {
      const famille = H.wholeType(item) ? "entiers" : "chambres", rejet = motifDeRejet(H,item,profil.obligatoire);
      if (rejet) { ecartees[famille][rejet] = (ecartees[famille][rejet] || 0) + 1; continue; }
      const {aVerifier,...evaluation} = classer(contexte,item,profil), base = fiches.get(item.id);
      retenues[famille].push({...evaluation,...base,aVerifier:[...base.aVerifier,...aVerifier]});
    }
    resume = {nom:profil.nom};
    for (const [famille,annonces] of Object.entries(retenues)) {
      annonces.sort((a,b) => b.classement.score - a.classement.score || (b.publieeLe || "").localeCompare(a.publieeLe || "") || a.id.localeCompare(b.id));
      const libelle = famille === "entiers" ? "Profil : logements entiers, solution prioritaire" : "Profil : chambres et colocations, solution de repli";
      // Le repli compte des centaines de chambres : un résumé suffit, avec le chemin de la fiche complète.
      const complet = famille === "entiers", contenu = libelle + (complet ? "" : ". Résumés : « fichier » mène à la fiche complète.");
      const pages = paginer("profil/" + famille,libelle,{...genere,contenu,tri:"meilleur classement d’abord",ecartees:ecartees[famille]},
        complet ? annonces : annonces.map(annonce => ({classement:annonce.classement,travail:annonce.travail,...resumer(annonce)})),complet ? ANNONCES_MAX : RESUMES_MAX);
      resume[famille] = annonces.length;
      resume[famille + "Chemin"] = pages[0].chemin;
    }
    ecrire("profil/criteres.json",JSON.stringify({...genere,...profil},null,1) + "\n","Critères obligatoires et préférences du profil");
  } else avertissements.push("Aucun profil de recherche n’est enregistré.");

  copyFileSync(path.join(racine,"IA_DISTANTE.md"),path.join(options.sortie,"LISEZMOI.md"));
  const compter = cle => filtrer({[cle]:"only"}).length;
  const index = {format:"uchi-ia",version:1,releve:iso(Math.max(...Object.values(loaded))),...genere,modeDEmploi:"ia/LISEZMOI.md",
    sources,annoncesAuCatalogue:listings.length,annoncesVisibles:visibles.length,
    ecarteesParDefaut:Object.fromEntries(Object.entries(ECARTEES).map(([nom,cle]) => [nom,compter(cle)])),
    nouveautesDuDernierReleve:visibles.filter(item => item.newInLatest).length,nouveautes:{heures:NOUVEAUTES_HEURES,total:recentes.length,chemin:"ia/nouveautes-1.json"},
    profil:resume,criteresPersonnels:Boolean(options.selection),preferencesDu:exporteeLe ?? null,recherches,avertissements,origineDesChamps:ORIGINES,fichiers};
  writeFileSync(path.join(options.sortie,"index.json"),JSON.stringify(index,null,1) + "\n");
  return index;
}

if (require.main === module) {
  const {values} = parseArgs({options:{catalogue:{type:"string"},sortie:{type:"string"},profil:{type:"string"},selection:{type:"string"}}});
  if (!values.catalogue || !values.sortie) {
    console.error("Usage : node exporter_ia.cjs --catalogue DOSSIER --sortie DOSSIER [--profil FICHIER] [--selection FICHIER]");
    process.exitCode = 1;
  } else exporter(__dirname,values);
}

module.exports = {exporter,OCTETS_MAX};
