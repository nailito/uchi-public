"use strict";

(() => {
  const calendar = new Intl.DateTimeFormat("fr-FR", {
    timeZone:"Europe/Paris", year:"numeric", month:"numeric", day:"numeric"
  });
  const labels = {daylight:"jour", dusk:"crépuscule", night:"nuit"};

  function sunAtParis(noon) {
    return window.SunCalc.getTimes(noon, 48.8566, 2.3522);
  }

  function parisLight(now) {
    const parts = Object.fromEntries(calendar.formatToParts(now).map(part => [part.type, part.value]));
    const noon = new Date(Date.UTC(Number(parts.year), Number(parts.month) - 1, Number(parts.day), 12));
    const {dawn, sunrise, sunset, dusk} = sunAtParis(noon);
    if (now < dawn) return {theme:"night", until:dawn};
    if (now < sunrise) return {theme:"dusk", until:sunrise};
    if (now < sunset) return {theme:"daylight", until:sunset};
    if (now < dusk) return {theme:"dusk", until:dusk};
    noon.setUTCDate(noon.getUTCDate() + 1);
    return {theme:"night", until:sunAtParis(noon).dawn};
  }

  function bind(onTheme) {
    const select = document.getElementById("ambiance");
    const stage = select.closest(".map-stage");
    let timer;
    let applied;

    function update() {
      clearTimeout(timer);
      const light = parisLight(new Date());
      const theme = select.value === "auto" ? light.theme : select.value;
      select.options[0].textContent = "Auto · " + labels[light.theme];
      if (applied !== theme) {
        applied = theme;
        stage.dataset.light = theme;
        onTheme(theme);
      }
      timer = setTimeout(update, Math.max(1, light.until.getTime() - Date.now() + 1));
    }
    function onVisibility() {
      if (!document.hidden) update();
    }

    select.addEventListener("change", update);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pageshow", update);
    update();
    return () => {
      clearTimeout(timer);
      select.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pageshow", update);
    };
  }

  window.UchiAmbiance = {bind};
})();
