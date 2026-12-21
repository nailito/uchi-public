# Uchi | Finding a rental near the Paris Métro

A room in a shared apartment can be listed with the floor area of the entire flat. A station across the river may look close even when the nearest bridge is several blocks away. Uchi puts monthly cost, usable space and walking access to the Métro on the same map.

## Try it locally

Use Python 3.12+ on macOS or Linux. The interface is in French. The demo builds from bundled geographic data and eight fictional rentals. It runs offline after checkout, with no account, API key or cloud service required.

```sh
python3 -B build_demo.py
python3 -m http.server 8080 --bind 127.0.0.1 --directory demo
```

Open [the map](http://127.0.0.1:8080/). Choose **Chambre en colocation**, enter **800** under **Budget maximum**, then try **Métro** and **À pied jusqu’au métro**. Compare the rooms in **Ma sélection**. The build creates a fresh directory and refuses to replace an existing one. Serve only that directory.

With Node.js 24 you can query the same examples from a second terminal.

```sh
node chercher.cjs --liste
node chercher.cjs Coloc --tri price --nombre 3
```

The example results are ordered by monthly rent. Three of the four rooms cost at most €800. The examples include a missing route so the interface can show incomplete coverage. Saved searches, hidden listings, notes and favourites use browser storage in this demo.

## How it works

| Stage | Implementation | Decision it supports |
| --- | --- | --- |
| Acquisition | Python adapters for Casanea and La Carte des Colocs, pagination checks and separate snapshots | Keep the latest successful observation when retrieval fails |
| Normalisation | Rules for charges, rent period, accommodation type, room size and application conditions | Compare monthly rent on a consistent basis |
| Location | Local Base Adresse Nationale lookup by street, district and house number | Distinguish a reported position from a street estimate |
| Routing | OpenStreetMap walking graph and Île-de-France Mobilités entrances | Filter by walking time to a station or a set of lines |
| Exploration | Leaflet, Canvas, a local address index and shared JavaScript filters | Move from a city overview to street detail, or query the same data in Node.js |

The daily run also writes small JSON pages to private storage, so an assistant that can only read files gets the same filters, ranked results and open questions as the map. [IA_DISTANTE.md](IA_DISTANTE.md) (in French) explains how to read them.

The optional acquisition pipeline writes local snapshots. It tracks first and last observations, new listings and comparable rent reductions. Partial coverage is distinguished from confirmed removal. Room listings are fully reread every seven days to detect removals. Apartments that the aggregator has not seen at their publisher for 30 days are set aside by default and stay one click away. The demo builds its own examples independently of these files. Its dates and novelty flags are illustrative.

### Distance and uncertainty

The radius filter measures straight-line distance to a station point. Walking estimates use pedestrian-accessible ways and station entrances open for entry. A spatial index connects positions to nearby edges. SciPy computes shortest paths on a sparse graph. Duration assumes 4.5 km/h. For an approximate street location, the pipeline samples addresses along the street and reports a range. A threshold can therefore match every sampled position or just some of them.

The list opens before the city drawing arrives, and walking routes load only when that filter is used. Listings published at exactly the same point can be browsed one by one, with a reminder when that point is approximate.

An unconnected position has no estimate. The model omits platform access, waiting time and live closures. Street samples approximate a range and the source can mention a street other than the property's actual location. Listings can remain online after a rental is taken.

## Reproduce the analysis

The default tests use synthetic rental inputs, local geographic references and a simulated storage service.

```sh
python3 -B -m unittest discover -s tests
node --test tests/*.cjs
```

To recompute the example routes, install [uv](https://docs.astral.sh/uv/) and run this after building the demo. The first run downloads NumPy, SciPy, Shapely and pyosmium. It reads no rental websites.

```sh
uv run --no-project --python 3.12 --script preparer_marche_metro.py assets/marche-metro.osm.pbf \\
  --idfm assets/marche-metro-idfm.json.gz --catalogue demo/catalogue.js \\
  --colocs demo/catalogue-colocs.js --sortie demo/assets/marche-metro.js
```

For authorised use only, run the adapters in a dedicated private copy with Python, curl and uv. `python3 actualiser.py --veille` runs one collection cycle. It does not install a scheduler. The upstream HTML and access policies can change. Run `node chercher.cjs Coloc --catalogue .` inside that private copy to query the results. Keep exports, real data and credentials outside public repositories. No permission granted to one operator transfers to others.

## Release boundary

The demo workflow runs tests and builds the synthetic demo on changes. Publishing the demo to GitHub Pages requires configuring Pages for Actions, setting the repository variable `PUBLISH_DEMO` to `yes`, and manually running the workflow on `main`. Only the generated demo directory is packaged. Production snapshots stay in private storage. The optional Cloudflare access handler is tested against simulated requests.

[Data sources, third-party notices and licensing](NOTICE.md) · [Public file manifest](public-files.txt)

## Daily build and publication

The separate **Build rental map** workflow runs on a standard Ubuntu runner in this public project at 06:43 Europe/Paris. GitHub may start it several hours later. It restores a private snapshot, refreshes the two authorised sources, builds the map, exercises both search profiles, saves the snapshot and publishes the map to a password-protected Cloudflare Pages site. Only counts and fixed status messages are printed. Neither live catalogues nor the built map are uploaded as public artifacts.

`publish.py` sends listings only after an anonymous request receives the password challenge, and checks again after sending. If the check fails, an empty page replaces the map. When one source fails, its previous listings are kept, the map is still published and the run is reported as failed.

The job uses a main-only environment named `collection` with four secrets:

| Secret | Scope |
| --- | --- |
| `UCHI_DATA_TOKEN` | Fine-grained token limited to the owner's private `uchi` repository, Contents read/write |
| `CLOUDFLARE_API_TOKEN` | Cloudflare token limited to Account, Cloudflare Pages, Edit |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account identifier |
| `CLOUDFLARE_PAGES_PROJECT` | Name of the existing Pages project |

A missing secret fails the run. The data step stops before contacting any source. The workflow updates four files in a fast-forward commit on the existing `donnees` branch. No credentials are passed to the collectors, and each step receives only its own secrets. Keep write access to this project restricted and review workflow and dependency changes before merging them. Pull requests run synthetic tests only.

For an authorised one-off integration check, select **Temporary live build** in the manual workflow. This uses the recent room listings window, skips private storage and publication, and discards results after validation.
