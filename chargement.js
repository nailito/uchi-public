"use strict";

// Fichiers lourds demandés seulement quand on en a besoin. Une balise script fonctionne aussi depuis un dossier ouvert en local.
window.UchiChargement = {
  differe(src, read) {
    let loading;
    return () => {
      if (read()) return Promise.resolve(read());
      loading ||= new Promise((resolve,reject) => {
        const script = document.createElement("script");
        script.src = src;
        script.onload = script.onerror = () => {
          script.remove();
          loading = undefined;
          if (read()) resolve(read());
          else reject(new Error("Fichier indisponible : " + src));
        };
        document.head.append(script);
      });
      return loading;
    };
  }
};
