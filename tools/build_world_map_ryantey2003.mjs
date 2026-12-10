// ryantey2003 · regenerates assets/world_ryantey2003.json (country outlines for the home-page map)
// Source: Natural Earth 1:110m (public domain) via the world-atlas package; Chinese names from i18n-iso-countries.
// Antarctica is left out; Taiwan is drawn and counted with China. Copy this file into an empty scratch folder, then there:
//   npm install world-atlas@2 topojson-client@3 d3-geo@3 i18n-iso-countries@7
//   node build_world_map_ryantey2003.mjs <repo>/assets/world_ryantey2003.json
import fs from "fs";
import * as topo from "topojson-client";
import {geoNaturalEarth1, geoPath} from "d3-geo";
import countries from "i18n-iso-countries";
import zh from "i18n-iso-countries/langs/zh.json" with {type: "json"};
countries.registerLocale(zh);
const w = JSON.parse(fs.readFileSync("node_modules/world-atlas/countries-110m.json"));
const all = topo.feature(w, w.objects.countries).features.filter(f => f.id !== "010");
const fix = {"N. Cyprus": ["CYP"], "Somaliland": ["SOM"], "Kosovo": ["XKX", "科索沃"]};
const W = 1000;
const proj = geoNaturalEarth1().fitWidth(W, {type: "FeatureCollection", features: all});
const path = geoPath(proj).digits(1);
const [[, y0], [, y1]] = path.bounds({type: "FeatureCollection", features: all});
proj.translate([proj.translate()[0], proj.translate()[1] - y0 + 2]);
const H = Math.ceil(y1 - y0 + 4);
const out = [];
for (const f of all) {
  let a3 = f.id ? countries.numericToAlpha3(f.id) : null, n = a3 ? countries.getName(a3, "zh") : null;
  if (!a3 && fix[f.properties.name]) { [a3, n] = fix[f.properties.name]; n = n || countries.getName(a3, "zh"); }
  if (a3 === "TWN") { a3 = "CHN"; n = countries.getName("CHN", "zh"); }
  const d = path(f);
  const a2 = a3 === "XKX" ? "XK" : countries.alpha3ToAlpha2(a3);
  if (d) out.push({i: a3, a: a2 || "", n: n || f.properties.name, d});
}
const doc = {generator: "ryantey2003-world-map", source: "Natural Earth 1:110m (public domain) via world-atlas; projection Natural Earth I", w: W, h: H, countries: out};
fs.writeFileSync(process.argv[2], JSON.stringify(doc));
console.log("countries", out.length, "size", JSON.stringify(doc).length, "h", H, "missing names", out.filter(c => !/[一-鿿]/.test(c.n)).map(c => c.i + ":" + c.n).join(","));
