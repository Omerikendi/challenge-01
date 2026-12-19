// RoadPatch panel — harici kütüphane yok, kartta internetsiz çalışır.
const $ = (s, e = document) => e.querySelector(s);
const $$ = (s, e = document) => [...e.querySelectorAll(s)];
const api = (p, o) => fetch(p, o).then(r => r.json());
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const RENK = { acil: "#c62f2f", planla: "#e08a1e", izle: "#4f7fb8", dogrula: "#8a63b8", kapandi: "#8f9a94" };
const SINIF = { catlak: "Çatlak", cukur: "Çukur" };
const BILESEN_RENK = { siddet: "#c0502f", maruziyet: "#e08a1e", hassas_bolge: "#b03a7a", buyume: "#127a5b", guven: "#4f7fb8" };

let liste = [];

function trend(k) {
  let t = k.durum_adi;
  if (k.durum === "buyuyor" && k.egim_yuzde_gun != null) t = `▲ %${k.egim_yuzde_gun.toFixed(1)}/gün`;
  if (k.durum === "buyuyor" && k.kritik_kalan_gun != null)
    t += k.kritik_kalan_gun === 0 ? " · eşik aşıldı" : ` · ~${k.kritik_kalan_gun} gün`;
  if (k.durum === "sabit") t = "■ Sabit";
  if (k.durum === "gozlem_yetersiz") t = `? Gözlem yetersiz (${k.nitelikli}/3)`;
  return `<span class="trend ${k.durum}">${esc(t)}</span>`;
}

function cubuk(katkilar) {
  return `<div class="cubuk">${katkilar.map(c => `<i style="width:${c.puan}%;background:${BILESEN_RENK[c.bilesen]}" title="${esc(c.baslik)} +${c.puan}"></i>`).join("")}</div>`;
}

async function sayaclar() {
  const o = await api("/api/ozet");
  $("#sim-bant").hidden = !o.simulasyon;
  $("#bugun").textContent = `Veri tarihi: ${o.bugun} · ${o.gecis} geçiş`;
  const s = (cls, n, ad) => `<div class="sayac ${cls}"><b>${n}</b><span>${ad}</span></div>`;
  $("#sayaclar").innerHTML = s("acil", o.acil, "Acil müdahale") + s("", o.planla, "Bu hafta planla") +
    s("buyu", o.buyuyen, "Büyüyen hasar") + s("buyu", o.yakinda_kritik, "60 gün içinde kritik") +
    s("dogrula", o.dogrula, "Sahada doğrula") + s("", o.gozlem_yetersiz, "Gözlem yetersiz") +
    s("", o.toplam, "Toplam kayıt");
  window.AGIRLIK = o.agirlik;
}

async function listeyiCiz() {
  liste = await api("/api/oncelik");
  const kapali = $("#kapali-goster").checked;
  $("#liste tbody").innerHTML = liste.filter(k => kapali || k.eylem !== "kapandi").map(k => `
    <tr data-id="${k.id}" class="${k.eylem}">
      <td>${k.sira}</td>
      <td><span class="kod">${k.kod}</span> ${SINIF[k.sinif]}<div class="alt">${esc(k.yol || "")}${k.alan_m2 ? ` · ${k.alan_m2.toFixed(2)} m²` : ""}${k.simulasyon ? " · SİM" : " · model"}</div></td>
      <td><span class="skor">${k.skor.toFixed(0)}</span>${cubuk(k.katkilar)}</td>
      <td><span class="etiket ${k.eylem}">${k.eylem_adi}</span>${k.kural ? `<div class="kural">${esc(k.kural)}</div>` : ""}</td>
      <td>${trend(k)}</td>
      <td>${k.gerekce.slice(0, 3).map(g => `<span class="cip">${esc(g)}</span>`).join("")}</td>
      <td class="alt">${k.son_gozlem || "-"}<br>${k.gozlem} gözlem</td>
    </tr>`).join("");
  $$("#liste tbody tr").forEach(tr => tr.onclick = () => detay(+tr.dataset.id));
  dogrulamaCiz();
  haritaCiz();
}

// ---------- detay ----------
async function detay(id) {
  const k = await api(`/api/hasar/${id}`);
  const g = k.buyume;
  const katki = k.katkilar.map(c => `
    <div class="katki"><span>${esc(c.baslik)}</span><div class="bar"><i style="width:${c.deger * 100}%;background:${BILESEN_RENK[c.bilesen]}"></i></div><b>+${c.puan.toFixed(0)}</b>
    <small>${esc(c.metin)} · ağırlık ${c.agirlik}</small></div>`).join("");
  const seri = [];
  for (const o of g.zaman_cizelgesi) seri.push({ ...o, tip: "gozlem" });
  for (const c of k.kapsamalar) seri.push({ zaman: c.zaman, tarih: c.tarih, tip: "bos" });
  for (const m of k.mudahaleler) seri.push({ zaman: m.zaman, tarih: m.tarih, tip: m.tur === "onarim" ? "onarim" : "not", aciklama: m.aciklama });
  seri.sort((a, b) => a.zaman - b.zaman);
  const serit = seri.map(o => {
    if (o.tip === "bos") return `<div class="gozlem bos"><div class="resim">görülmedi</div>${o.tarih}</div>`;
    if (o.tip === "onarim") return `<div class="gozlem onarim"><div class="resim">ONARIM</div>${o.tarih}</div>`;
    if (o.tip === "not") return "";
    const res = o.kirpinti ? `style="background-image:url('/kirpinti/${encodeURIComponent(o.kirpinti)}')"` : "";
    return `<div class="gozlem ${o.kullanildi ? "" : "dusuk"}"><div class="resim" ${res}>${o.kirpinti ? "" : "görüntü yok"}</div>
      ${o.tarih}<br>${o.alan_m2 ? o.alan_m2.toFixed(2) + " m²" : "-"} · k ${(o.kalite ?? 0).toFixed(2)}${o.kullanildi ? "" : "<br><b style='color:#b44'>trende alınmadı</b>"}</div>`;
  }).join("");

  $("#detay-icerik").innerHTML = `
    <div class="alt">${k.simulasyon ? "SİMÜLASYON KAYDI" : "Model tespiti"} · ${esc(k.yol || "")}</div>
    <h2>${k.kod} · ${SINIF[k.sinif]}</h2>
    <div style="display:flex;gap:10px;align-items:center;margin:6px 0 10px">
      <span class="skor" style="font-size:28px">${k.skor.toFixed(0)}</span><span class="etiket ${k.eylem}">${k.eylem_adi}</span>${trend(k)}
    </div>
    <div class="not-kutu">${esc(k.ozet)}</div>
    ${k.not ? `<p class="alt">Not: ${esc(k.not)}</p>` : ""}
    <h3>Bu öncelik neden verildi?</h3>${katki}
    ${k.kural ? `<p class="kural">${esc(k.kural)}</p>` : ""}
    <h3>Gözlem geçmişi</h3><div class="serit">${serit}</div>
    <h3>Büyüme analizi</h3>
    <div class="not-kutu ${g.tahmin_var ? "" : "eksik"}">${esc(g.aciklama)}</div>
    ${grafik(g)}
    ${g.tahmin_var ? `<p class="alt">Eğim: ${g.egim_m2_gun.toFixed(4)} m²/gün (%${g.egim_yuzde_gun}/gün, güven aralığı %${g.egim_aralik_yuzde_gun[0]}…%${g.egim_aralik_yuzde_gun[1]}). Kalite ağırlıklı Theil–Sen; kalite eşiğinin altındaki gözlemler dahil edilmez.</p>` : ""}
    <div class="eylemler">
      ${k.eylem !== "kapandi" ? `<button class="ana" data-tur="onarim">Onarıldı olarak işaretle</button>` : ""}
      <button data-tur="inceleme">Saha incelemesi notu ekle</button>
    </div>`;
  $$("#detay-icerik .eylemler button").forEach(b => b.onclick = async () => {
    const aciklama = b.dataset.tur === "onarim" ? "Panelden onarım kaydı" : (prompt("Not:") || "");
    await api("/api/mudahale", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ id, tur: b.dataset.tur, aciklama }) });
    await yenile(); detay(id);
  });
  $("#detay").hidden = false;
}

function grafik(g) {
  const pts = g.zaman_cizelgesi.filter(o => o.alan_m2);
  if (!pts.length) return "";
  const proj = g.projeksiyon || [];
  const tum = [...pts, ...proj];
  const W = 500, H = 190, P = 36;
  const t0 = Math.min(...tum.map(p => p.zaman)), t1 = Math.max(...tum.map(p => p.zaman)) || t0 + 1;
  const ymax = Math.max(g.kritik_alan_m2 || 0, ...tum.map(p => p.alan_m2)) * 1.15;
  const x = t => P + (W - P - 10) * (t - t0) / Math.max(t1 - t0, 1);
  const y = v => H - 24 - (H - 40) * v / ymax;
  let s = `<svg viewBox="0 0 ${W} ${H}" style="width:100%;background:#fafbf9;border:1px solid #e3e7e3;border-radius:8px;margin-top:8px">`;
  for (let i = 0; i <= 3; i++) { const v = ymax * i / 3; s += `<line x1="${P}" x2="${W - 10}" y1="${y(v)}" y2="${y(v)}" stroke="#e8ebe8"/><text x="4" y="${y(v) + 4}" font-size="10" fill="#7a857f">${v.toFixed(2)}</text>`; }
  if (g.kritik_alan_m2) s += `<line x1="${P}" x2="${W - 10}" y1="${y(g.kritik_alan_m2)}" y2="${y(g.kritik_alan_m2)}" stroke="#c62f2f" stroke-dasharray="5 4"/><text x="${W - 12}" y="${y(g.kritik_alan_m2) - 4}" font-size="10" text-anchor="end" fill="#c62f2f">kritik ${g.kritik_alan_m2} m²</text>`;
  if (g.onarim_zamani && g.onarim_zamani >= t0) s += `<line x1="${x(g.onarim_zamani)}" x2="${x(g.onarim_zamani)}" y1="10" y2="${H - 24}" stroke="#127a5b" stroke-dasharray="3 3"/><text x="${x(g.onarim_zamani) + 3}" y="20" font-size="10" fill="#127a5b">onarım</text>`;
  if (g.model) {
    const m = g.model, son = pts[pts.length - 1].zaman;
    const yv = t => m.kesisim_m2 + m.egim_m2_gun * (t - m.t0) / 86400;
    const ilk = pts.find(p => p.kullanildi)?.zaman ?? t0;
    s += `<line x1="${x(ilk)}" y1="${y(yv(ilk))}" x2="${x(son)}" y2="${y(yv(son))}" stroke="#127a5b" stroke-width="2"/>`;
  }
  if (proj.length) s += `<polyline fill="none" stroke="#c62f2f" stroke-width="2" stroke-dasharray="6 4" points="${proj.map(p => `${x(p.zaman)},${y(p.alan_m2)}`).join(" ")}"/><text x="${x(proj[proj.length - 1].zaman) - 2}" y="${y(proj[proj.length - 1].alan_m2) - 6}" font-size="10" text-anchor="end" fill="#c62f2f">tahmin</text>`;
  for (const p of pts) s += `<circle cx="${x(p.zaman)}" cy="${y(p.alan_m2)}" r="5" fill="${p.kullanildi ? "#127a5b" : "#fff"}" stroke="${p.kullanildi ? "#127a5b" : "#b44"}" stroke-width="2"><title>${p.tarih}: ${p.alan_m2.toFixed(2)} m², kalite ${p.kalite}</title></circle>`;
  s += `<text x="${P}" y="${H - 6}" font-size="10" fill="#7a857f">${pts[0].tarih?.slice(0, 10)}</text><text x="${W - 10}" y="${H - 6}" font-size="10" text-anchor="end" fill="#7a857f">${(proj.length ? proj[proj.length - 1] : pts[pts.length - 1]).tarih?.slice(0, 10)}</text></svg>
  <div class="alt">● trende alınan gözlem · ○ düşük kalite (dışarıda) · kesikli kırmızı: mevcut hızla tahmin</div>`;
  return s;
}

// ---------- harita ----------
let baglam = null;
async function haritaCiz() {
  baglam = baglam || await api("/api/baglam");
  const svg = $("#harita-svg");
  const koord = [];
  baglam.features.forEach(f => { const c = f.geometry.coordinates; (f.geometry.type === "Point" ? [c] : c).forEach(p => koord.push(p)); });
  liste.forEach(k => koord.push([k.lon, k.lat]));
  if (!koord.length) { svg.innerHTML = `<text x="20" y="40">Harita verisi yok</text>`; return; }
  const lons = koord.map(c => c[0]), lats = koord.map(c => c[1]);
  const [x0, x1, y0, y1] = [Math.min(...lons), Math.max(...lons), Math.min(...lats), Math.max(...lats)];
  const kx = Math.cos((y0 + y1) / 2 * Math.PI / 180);
  const olcek = Math.min(940 / ((x1 - x0) * kx || 1), 640 / ((y1 - y0) || 1));
  const X = lon => 30 + (lon - x0) * kx * olcek, Y = lat => 670 - (lat - y0) * olcek;
  let s = "";
  const kalinlik = { ana_arter: 16, toplayici: 11, yerel: 7 };
  baglam.features.filter(f => f.properties.tur === "yol").forEach(f => {
    const d = f.geometry.coordinates.map((c, i) => `${i ? "L" : "M"}${X(c[0])},${Y(c[1])}`).join("");
    s += `<path d="${d}" stroke="#d5dad6" stroke-width="${kalinlik[f.properties.sinif] || 8}" fill="none" stroke-linecap="round"/>`;
    const c = f.geometry.coordinates[0];
    s += `<text x="${X(c[0]) + 4}" y="${Y(c[1]) - 12}" font-size="12" fill="#7a857f">${esc(f.properties.ad)}${f.properties.otobus ? " · otobüs" : ""}</text>`;
  });
  const ikon = { okul: "🏫", hastane: "🏥", yaya_gecidi: "🚸", durak: "🚏", park: "🌳", kavsak: "✚", bisiklet_yolu: "🚲" };
  baglam.features.filter(f => f.geometry.type === "Point").forEach(f => {
    const [lon, lat] = f.geometry.coordinates;
    s += `<circle cx="${X(lon)}" cy="${Y(lat)}" r="${75 * olcek / 111320}" fill="rgba(176,58,122,.06)" stroke="rgba(176,58,122,.25)"/>`;
    s += `<text x="${X(lon)}" y="${Y(lat) + 5}" font-size="16" text-anchor="middle">${ikon[f.properties.tur] || "•"}</text>`;
    s += `<text x="${X(lon)}" y="${Y(lat) + 22}" font-size="10" text-anchor="middle" fill="#8a4a6a">${esc(f.properties.ad || "")}</text>`;
  });
  liste.forEach(k => {
    const r = 6 + k.skor / 12;
    if (k.durum === "buyuyor") s += `<circle cx="${X(k.lon)}" cy="${Y(k.lat)}" r="${r + 6}" fill="none" stroke="#c62f2f" stroke-dasharray="3 3" stroke-width="2"/>`;
    s += `<g class="nokta" data-id="${k.id}" style="cursor:pointer"><circle cx="${X(k.lon)}" cy="${Y(k.lat)}" r="${r}" fill="${RENK[k.eylem]}" stroke="#fff" stroke-width="2"><title>${k.kod} · ${k.skor.toFixed(0)} · ${k.eylem_adi}</title></circle>
      <text x="${X(k.lon)}" y="${Y(k.lat) - r - 4}" font-size="11" text-anchor="middle" font-weight="700">${k.kod.slice(3)}</text></g>`;
  });
  svg.innerHTML = s;
  $$("g.nokta", svg).forEach(g => g.onclick = () => detay(+g.dataset.id));
}

// ---------- plan ----------
async function planCiz(e) {
  e && e.preventDefault();
  const p = await api(`/api/plan?ekip=${$("#ekip").value}&saat=${$("#saat").value}`);
  const kutu = (n, ad) => `<div class="sayac"><b>${n}</b><span>${ad}</span></div>`;
  const paket = (x, disari) => `<div class="paket ${disari ? "disari" : ""}"><h4>${x.paket}${x.ekip ? ` · ${x.ekip}` : ""} <span class="alt">${x.isler.length} iş · ${x.saat.toFixed(1)} saat · risk ${x.risk.toFixed(0)}${x.acil ? ` · ${x.acil} acil` : ""}</span></h4>
    ${disari ? `<div class="alt">${esc(x.neden)}</div>` : ""}${x.not ? `<div class="alt">${esc(x.not)}</div>` : ""}
    <ol>${x.isler.map(i => `<li><a href="#" data-id="${i.id}">${i.kod}</a> ${SINIF[i.sinif]} · skor ${i.skor.toFixed(0)} · <span class="etiket ${i.eylem}">${i.eylem}</span> · ~${i.tahmini_saat} sa</li>`).join("")}</ol></div>`;
  $("#plan-sonuc").innerHTML = `
    ${p.uyari ? `<div class="uyari">${esc(p.uyari)}</div>` : ""}
    <div class="plan-ozet">${kutu(`${p.kullanilan_saat}/${p.kapasite_saat}`, "Kullanılan ekip-saat")}${kutu(`%${p.kapsanan_risk_yuzde}`, "Karşılanan risk")}${kutu(`${p.acil_karsilanan}/${p.acil_toplam}`, "Acil iş karşılandı")}${kutu(p.dogrulama.length, "Doğrulama için sonraki geçiş")}</div>
    <div class="kolon2"><div><h3>Seçilen iş paketleri</h3>${p.secilen.map(x => paket(x)).join("") || "<p class='alt'>Paket yok</p>"}</div>
    <div><h3>Bu vardiyada yapılamayanlar</h3>${p.disarida.map(x => paket(x, true)).join("") || "<p class='alt'>Hepsi sığdı</p>"}</div></div>`;
  $$("#plan-sonuc a[data-id]").forEach(a => a.onclick = ev => { ev.preventDefault(); detay(+a.dataset.id); });
}

function dogrulamaCiz() {
  const kart = k => `<div class="kart" data-id="${k.id}"><b>${k.kod}</b> ${SINIF[k.sinif]} · ${trend(k)}<div class="alt">${esc(k.ozet)}</div>${k.eksik ? `<div class="alt">Eksik: ${esc(k.eksik)}</div>` : ""}</div>`;
  $("#dogrula-liste").innerHTML = liste.filter(k => k.eylem === "dogrula").map(kart).join("") || "<p class='alt'>Doğrulama bekleyen kayıt yok.</p>";
  $("#yetersiz-liste").innerHTML = liste.filter(k => k.durum === "gozlem_yetersiz").map(kart).join("") || "<p class='alt'>Yok.</p>";
  $$("#dogrula .kart").forEach(k => k.onclick = () => detay(+k.dataset.id));
}

function yontemCiz() {
  const w = window.AGIRLIK || {};
  $("#yontem").innerHTML = `
  <h2>Nasıl karar veriyor?</h2>
  <p>Her açık hasar için 0–100 arası bir <b>bakım önceliği</b> hesaplanır. Skor beş bileşenin ağırlıklı toplamıdır ve her bileşenin katkısı kayıt detayında ayrı ayrı gösterilir. Skor bir iş emri değildir: öneri ve gerekçesi ekibin önüne konur, son karar yetkilidedir.</p>
  <table><thead><tr><th>Bileşen</th><th>Ağırlık</th><th>Neye bakar</th></tr></thead><tbody>
  <tr><td>Hasar şiddeti</td><td>${w.siddet}</td><td>Sınıf (çukur > çatlak) ve ölçülen alanın kritik alana oranı</td></tr>
  <tr><td>Trafik ve kullanım</td><td>${w.maruziyet}</td><td>Yol sınıfı, günlük araç sayısı, otobüs güzergâhı</td></tr>
  <tr><td>Yaya/araç güvenliği</td><td>${w.hassas_bolge}</td><td>Okul, hastane, yaya geçidi, durak ve parka yakınlık (75 m)</td></tr>
  <tr><td>Büyüme eğilimi</td><td>${w.buyume}</td><td>Gözlem geçmişinden hesaplanan büyüme hızı ve kritik eşiğe kalan süre</td></tr>
  <tr><td>Kanıt güveni</td><td>${w.guven}</td><td>Gözlem sayısı, tespit güveni, konum belirsizliği, güncellik</td></tr></tbody></table>
  <p><b>Güvenlik kuralı:</b> yaya alanına (okul, hastane, yaya geçidi) 30 m içinde doğrulanmış bir çukur, skorundan bağımsız olarak acil listesine alınır.</p>
  <p><b>Önce doğrula:</b> kanıtı zayıf (düşük güven, tek ve eski gözlem) ya da son geçişlerde görülmeyen kayıtlar puanla yarışmaz; bir sonraki araç geçişinde doğrulanmak üzere ayrı kuyruğa alınır. Böylece belirsiz bir tespit için ekip gönderilmez.</p>
  <h3>Büyüme tahmini</h3>
  <p>Aynı hasarın farklı tarihli gözlemleri, konum yakınlığı ve görsel imza benzerliğiyle tek bir kayıt altında toplanır. Bulanık, karanlık ya da çok uzaktan çekilmiş gözlemler zaman çizelgesinde görünür ama trende katılmaz. En az <b>3 nitelikli gözlem</b> ve <b>7 günlük</b> aralık yoksa sistem tahmin yapmaz, neyin eksik olduğunu söyler. Yeterli veri varsa kalite ağırlıklı Theil–Sen eğimiyle büyüme hızı ve bu hızla kritik alana kalan gün hesaplanır; büyüyen hasar öncelik skorunda yukarı çıkar.</p>
  <p><b>Ölçüm sınırı:</b> tek RGB kameradan derinlik ölçülmez. Alan, düz yol ve bilinen kamera montajı varsayımıyla yaklaşık hesaplanır; bu yüzden mutlak değerden çok aynı hasarın zaman içindeki <i>değişimi</i> kullanılır. Ağırlıklar ve eşikler <code>config/roadpatch.json</code> içindedir ve belediyenin bakım politikasına göre ayarlanmalıdır.</p>`;
}

async function yenile() { await sayaclar(); await listeyiCiz(); }

$$("nav button").forEach(b => b.onclick = () => {
  $$("nav button").forEach(x => x.classList.toggle("aktif", x === b));
  $$(".sekme").forEach(s => s.classList.toggle("aktif", s.id === b.dataset.sekme));
  if (b.dataset.sekme === "plan") planCiz();
  if (b.dataset.sekme === "yontem") yontemCiz();
  if (b.dataset.sekme === "harita") haritaCiz();
});
$("#kapali-goster").onchange = listeyiCiz;
$("#plan-form").onsubmit = planCiz;
$("#detay .kapat").onclick = () => $("#detay").hidden = true;
yenile();
setInterval(yenile, 15000); // canlı geçiş sırasında yeni kayıtlar kendiliğinden görünsün
