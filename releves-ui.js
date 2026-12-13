"use strict";

window.UchiRelevesUI = (() => {
  const dateTime = new Intl.DateTimeFormat("fr-FR", {
    dateStyle:"long", timeStyle:"short", timeZone:"Europe/Paris"
  });
  const dateOnly = new Intl.DateTimeFormat("fr-FR", {dateStyle:"long", timeZone:"Europe/Paris"});

  function lines(data, report) {
    const successes = [data?.observedAt,report?.successAt].map(value => Date.parse(value)).filter(Number.isFinite);
    const success = Math.max(...successes);
    const fallback = Date.parse(data?.asOf + "T12:00:00Z");
    const lastDate = Number.isFinite(success) ? dateTime.format(success) :
      Number.isFinite(fallback) ? dateOnly.format(fallback) : "";
    const warning = typeof report?.warning === "string" && report.warning ? "Alerte · " + report.warning : "";
    const failure = report?.failure;
    const failedAt = Date.parse(failure?.at);
    return {
      success:lastDate ? "Dernier relevé réussi le " + lastDate + "." : "Aucun relevé réussi.",
      warning,
      error:Number.isFinite(failedAt) && failedAt >= success
        ? "Échec le " + dateTime.format(failedAt) + (failure.detail ? " · " + failure.detail : ".") : ""
    };
  }

  return {lines};
})();
