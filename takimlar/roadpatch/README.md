# RoadPatch: Akıllı Yol Sağlığı ve Bakım Karar Sistemi

Araç kamerasından çukur ve çatlakları T3-GEM-O1 üzerinde tespit eder, her hasarı kalıcı bir kimlikle zaman içinde takip eder, büyüme eğilimini tahmin eder ve belediye ekiplerine hangi hasara önce müdahale edilmesi gerektiğini gerekçesiyle önerir. Bunu internete bağlı olmadan yapar.

**Tespit et → Takip et → Tahmin et → Önceliklendir → Müdahale et**

## Problem ve kullanım senaryosu

Belediyeler yol hasarını çoğunlukla şikâyetle öğrenir. Hasar geç fark edilir ve aynı çukur farklı kişilerce defalarca bildirilir. Bakım ekibi ise "hangi hasara önce gidelim?" sorusunu elindeki dağınık listeyle cevaplamak zorunda kalır. Okul önündeki büyüyen bir çatlakla sakin bir sokaktaki sabit bir çatlak aynı satırda durur.

RoadPatch belediye otobüsü, temizlik aracı gibi zaten her gün aynı güzergâhı dolaşan araçlara takılır. Her geçişte:

1. **Tespit:** kamera görüntüsünde çukur/çatlak bulunur (YOLOX-nano, O1 üzerinde).
2. **Takip:** tespit GNSS ve kamera geometrisiyle yere izdüşürülür, kareler arasında tek iz hâline getirilir ve önceki geçişlerden gelen kayıtla eşleştirilir. Aynı hasar ikinci kez kaydedilmez, geçmişine yeni bir gözlem eklenir.
3. **Tahmin:** aynı hasarın farklı tarihlerdeki ölçümleri karşılaştırılır. Kalitesi düşük gözlemler ayıklanır, kalan seriden büyüme hızı ve kritik boyuta kalan süre hesaplanır. Veri yetersizse sistem tahmin yapmaz, neyin eksik olduğunu söyler.
4. **Önceliklendirme:** her hasar için hasar şiddeti, trafik yoğunluğu, okul/hastane/yaya geçidine yakınlık, büyüme eğilimi ve kanıt güveninden 0–100 arası bir skor ve okunabilir bir gerekçe üretilir. Büyüyen çatlak bu sayede otomatik olarak yukarı çıkar.
5. **Müdahale:** ekip sayısı ve vardiya süresine göre yakın işler paketlenir ve uygulanabilir bir günlük plan çıkarılır. Onarım işaretlenince sonraki geçişler onarımı doğrular; hasar yeniden açılırsa yeni bir seri başlar.

**Neden uçta?** Bir otobüs günde saatlerce video üretir; bunu buluta göndermek hem pahalıdır hem de mobil bağlantının zayıf olduğu yerlerde mümkün değildir. Plaka ve yüz içeren ham görüntünün araçtan çıkmaması da gizlilik açısından gereklidir. O1 üzerinde yalnızca hasar kırpıntısı ve ölçümler saklanır. Karar paneli de kartın üzerinde çalışır, araç depoya döndüğünde yerel ağdan açılır.

## Donanım düzeneği

- **Kart:** T3-GEM-O1 (TI AM67A), T3 Gemstone OS Minimal v2026.1.
- **Kamera:** aracın ön camına monte, yola bakan USB/MIPI CSI kamera (yükseklik ve eğim `config/roadpatch.json` içinde). Demo videosunda kart uzaktan erişimle kullanıldığı için kamera yerine kayıtlı yol görüntüleri oynatılır.
- **GNSS:** NMEA çıkışlı GNSS alıcısı (UART/USB). `roadpatch gecis --nmea` ile kayıtlı iz verilir; verilmezse demo güzergâhı kullanılır.

![Düzenek](docs/duzenek.svg)

## Kurulum ve çalıştırma

Referans ortam: T3 Gemstone OS Minimal v2026.1 (Ubuntu 22.04) + t3-gem-o1-edgeai 11.0.

Kurulum tamamlandıktan sonra uygulama internet bağlantısı olmadan çalışmalıdır.

```bash
# Kurulum (requirements.txt, apt.txt, varsa model dosyalarının indirilmesi ve kurulum.sh)
cd takimlar/roadpatch
pip install -r requirements.txt
bash kurulum.sh                      # ortamı denetler, panel için demo veri tabanını kurar

# Uygulamayı çalıştırma
export PYTHONPATH=src
python3 -m roadpatch demo-kur        # SİMÜLASYON geçmişi: aynı güzergâhın 6 haftalık 5 geçişi
python3 -m roadpatch gecis --kaynak test-seti/goruntuler   # yeni geçiş: kareler modelden geçer
python3 -m roadpatch panel --port 8080                     # karar paneli: http://<kart-ip>:8080
python3 -m roadpatch rapor           # öncelik listesini terminale yazar

# test-seti/ ile değerlendirme (repo kök dizininden; degerlendir.sh'ı çalıştırır)
sudo python3 olcum/calistir.py --takim roadpatch
```

Çekirdek kod yalnızca Python standart kütüphanesi, NumPy, OpenCV ve ONNX Runtime kullanır. Panel de Python'un kendi HTTP sunucusuyla çalışır ve dış CDN kullanmaz.

### Panel

| Görünüm | Ne gösterir |
|---|---|
| Öncelik listesi | Sıra, skor, öneri (Acil / Bu hafta planla / İzle / Önce doğrula), büyüme rozeti, skora en çok katkı veren 3 gerekçe |
| Hasar detayı | Skorun bileşenlere ayrılmış hâli, tarih sıralı gözlem kırpıntıları, alan grafiği, büyüme tahmini ya da "gözlem yetersiz" açıklaması, onarım işaretleme |
| Harita | Hasarlar öneriye göre renkli, büyüyenler kesikli halkalı; okul/hastane/yaya geçidi etki alanları |
| Operasyon planı | Ekip sayısı ve vardiya girilir; iş paketleri, ekip ataması, karşılanan risk, sığmayan işler ve nedeni |
| Doğrulama kuyruğu | Kanıtı zayıf, eski ya da son geçişlerde görülmeyen kayıtlar; tahmin yapılamayanlar ve eksikleri |

Demo verisi panelde sarı "SİMÜLASYON" bandıyla gösterilir. Canlı geçişte modelin eklediği kayıtlar "model" etiketi taşır.

### Karar mantığı (özet)

`skor = 100 × (0,30·şiddet + 0,22·trafik + 0,20·yaya/araç güvenliği + 0,18·büyüme + 0,10·kanıt güveni)`

- Ağırlıklar ve eşikler `config/roadpatch.json` içindedir. Başlangıç varsayımıdır, belediyenin bakım politikasıyla kalibre edilmelidir.
- **Güvenlik kuralı:** yaya alanına (okul, hastane, yaya geçidi) 30 m içinde doğrulanmış bir çukur, skorundan bağımsız olarak acil listesine girer.
- **Önce doğrula:** düşük güvenli, eski ya da son iki geçişte görülmeyen kayıtlar ekip göndermek yerine bir sonraki araç geçişinde doğrulanmak üzere ayrı kuyruğa alınır.
- **Büyüme:** en az 3 nitelikli gözlem ve 7 günlük aralık yoksa tahmin yapılmaz. Varsa kalite ağırlıklı Theil–Sen eğimiyle günlük büyüme yüzdesi, güven aralığı ve mevcut hızla kritik alana kalan gün hesaplanır.
- Skor bir iş emri değildir. Her öneri gerekçesiyle gösterilir, son karar yetkili personelindir.

## Model

- **Mimari:** YOLOX-nano (derinlik 0,33, genişlik 0,25, derinlemesine ayrık konvolüsyonlar), giriş 416×416. TIDL'e uygunluk için SiLU yerine ReLU, Focus yerine 3×3/2 konvolüsyon, SPP'de 5/9/13 max-pool yerine art arda 3×3 max-pool kullanıldı (`training/yolox_roadpatch.py`).
- **Model biçimi:** ONNX (opset 11). Kutu çözme ve NMS `src/roadpatch/detect.py` içinde NumPy ile yapılır.
- **Model dosyaları:** `model/roadpatch_nano.onnx` (repoda).
- **Görev türü:** nesne tespiti, 2 sınıf: `catlak` (RDD2022 D00/D10/D20) ve `cukur` (D40).
- **Başarım metriği ve gerekçesi:** mAP@0.5. Sistemin sonraki adımları (eşleştirme, büyüme, önceliklendirme) hasarın doğru yerde ve doğru sınıfta bulunmasına dayanır. IoU 0,5 eşiği, çatlak gibi sınırı belirsiz nesnelerde etiketleyiciler arası farkı tolere eder. Ek olarak sınıf bazlı AP ve recall raporlanır; kaçırılan çukurun maliyeti yanlış alarmdan yüksek olduğu için recall ayrıca izlenir.
- **Eğitim verisi:** RDD2022 (Crowd sensing-based Road Damage Detection Challenge 2022), Japonya ve Çekya bölümleri, ashmeera/rdd2022-yolo üzerinden YOLO biçiminde. Araç içine yerleştirilmiş telefonla çekilmiş, ileriye bakan sokak görüntüleri. Eğitim için yalnızca `train` bölümü, doğrulama için `val` bölümü kullanıldı. Lisans: CC BY-SA 4.0.
- **Test verisi:** `test-seti/` içinde, RDD2022 Japonya ve Çekya **test** bölümünden sabit tohumla seçilmiş, en az bir hasar içeren 300 görüntü. Eğitimde ve doğrulamada hiç kullanılmadı. Görüntüler 640 px'e küçültüldü, etiketler YOLO biçiminde ([Test Seti Biçimleri](https://docs.t3gemstone.org/tr/competitions/t3-gemstone-challenge/edge-ai/test-set-formats)). Üretim: `training/veri_hazirla.py --test-seti`.
- **Eğitim süreci:** COCO'da eğitilmiş Megvii `yolox_nano.pth` ağırlığından ince ayar yapıldı. Ortam: Ubuntu (WSL2) üzerinde PyTorch, tek RTX 4050 (6 GB), FP16, batch 32, mosaic + HSV + yatay çevirme, son 5 epoch artırmasız. Betikler: `training/egit.sh`, `training/veri_hazirla.py`, `training/yolox_roadpatch.py`. 40 epoch, giriş 416 (eğitimde 384–448 arası çok ölçekli), toplam yaklaşık 1 saat 10 dakika. Doğrulama bölümünde (2.001 görüntü) mAP@0.5: 15. epoch 0,22 → 20. epoch 0,29 → 30. epoch 0,34 → 40. epoch 0,36. En iyi sonuç son epoch'ta alındı.
- **Hızlandırıcıya derleme:** Şu anki teslimde model O1'in ARM çekirdeklerinde ONNX Runtime CPU ile çalışır; TIDL artefaktları henüz üretilmedi. Model TIDL'e uygun katmanlarla tasarlandı. TIDL derlemesi TI edgeai-tidl-tools ile x86 PC'de yapılır, artefaktlar `model/tidl/` altına konur. `detect.py` artefakt bulursa `TIDLExecutionProvider`, bulamazsa `CPUExecutionProvider` kullanır ve hangisinin kullanıldığını `sonuc.json` içinde `ek_metrikler.tidl` alanıyla bildirir.
- **Hızlandırıcıda / CPU'da çalışan kısım:** Şu an tamamı CPU'da. TIDL derlemesi yapıldığında konvolüsyon gövdesi C7x/MMA'ya geçer; ön işleme (letterbox), kutu çözme, NMS, takip, büyüme ve öncelik hesapları CPU'dadır.
- **Hazır model kullanıldıysa:** Megvii YOLOX ve `yolox_nano.pth` başlangıç ağırlığı (https://github.com/Megvii-BaseDetection/YOLOX, Apache-2.0).

## Sonuçlar

`test-seti/` (300 görüntü) üzerinde `degerlendir.sh` çıktısı. Kart sütunu `olcum/calistir.py` ile O1'de ölçülecek; geliştirme bilgisayarı sütunu aynı betiğin x86 dizüstü CPU'sunda (ONNX Runtime, CPU) verdiği sonuçtur.

| | O1 (CPU) | Geliştirme bilgisayarı (CPU) |
|---|---|---|
| mAP@0.5 | _kartta ölçülecek_ | 0,384 |
| AP50 çatlak / çukur | _kartta ölçülecek_ | 0,462 / 0,306 |
| Recall çatlak / çukur | _kartta ölçülecek_ | 0,758 / 0,598 |
| FPS | _kartta ölçülecek_ | 57,6 |
| Gecikme ortalama / p95 (ms) | _kartta ölçülecek_ | 17,4 / 37,0 |

mAP doğruluk ölçüsü olduğu için kartta da aynı çıkmalıdır; FPS ve gecikme karta özgüdür.

Karar katmanı için birim testleri `tests/` altında (`python3 -m pytest tests`): büyüme durumları, yetersiz veride tahmin yapılmaması, aykırı ölçüme dayanıklılık, onarım sonrası kapanma/yeniden açılma, büyümenin önceliği artırması, planlayıcının kapasiteyi aşmaması.

## Demo videosu

_Bağlantı eklenecek._

Videoda: uzaktan erişimle O1 terminali → `degerlendir.sh` ile test seti üzerinde canlı çıkarım → `roadpatch gecis` ile yeni bir geçişin işlenmesi → panelde yeni kayıtların öncelik listesine ve "gözlem yetersiz" kuyruğuna düşmesi, okul önündeki büyüyen çatlağın gerekçesi ve operasyon planı. Test görüntüleri RDD2022'nin eğitimde kullanılmayan test bölümündendir.

## Bu yarışmadaki katkı

Proje bu yarışma için geliştirilmiştir.

## Kullanılan yapay zekâ araçları

Kodun ve dokümantasyonun yazımında yapay zekâ destekli bir kodlama asistanından yararlanıldı. Çıktılar takım tarafından gözden geçirildi, yerelde ve kartta test edildi.

## Takım ve lisans

- **Takım:** RoadPatch
- **Takım Kaptanı:** Omerikendi
- **Üyeler:** _GitHub kullanıcı adları_
- **Danışman:** yok
- **Lisans:** Bu repodaki çalışmalar referans repodaki lisans koşullarına tabidir; [LICENSE](LICENSE) dosyasına bakın.
- **Üçüncü taraf model, veri seti ve kütüphaneler:** Megvii YOLOX (Apache-2.0), RDD2022 veri seti (CC BY-SA 4.0, Arya ve ark., https://doi.org/10.6084/m9.figshare.21431547), ONNX Runtime (MIT), OpenCV (Apache-2.0), NumPy (BSD-3).
