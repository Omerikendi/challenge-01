# src/

Kart üzerinde çalışan uygulama ve çıkarım kodu. Kurulumdan sonra internet gerektirmez.

| Dosya | Görev |
|---|---|
| `degerlendir.py` | `test-seti/` üzerinde mAP@0.5, FPS ve gecikme ölçer, `sonuc.json` yazar |
| `roadpatch/detect.py` | ONNX Runtime ile YOLOX çıkarımı (TIDL varsa offload), gözlem kalitesi, görsel imza |
| `roadpatch/geo.py` | NMEA okuma, zaman eşleme, pikselden yere izdüşüm ve konum belirsizliği |
| `roadpatch/track.py` | Kareler arası takip, kalıcı hasar kimliğine eşleştirme, kapsama (görülmeme) tespiti |
| `roadpatch/store.py` | SQLite şeması: hasar, gözlem, geçiş, kapsama, müdahale |
| `roadpatch/growth.py` | Büyüme analizi ve tahmin; yetersiz veride tahmin yapmaz |
| `roadpatch/priority.py` | 0–100 öncelik skoru, bileşen katkıları ve gerekçe |
| `roadpatch/planner.py` | Ekip/vardiya kısıtıyla iş paketleri |
| `roadpatch/pipeline.py` | Hepsini bağlayan akış |
| `roadpatch/web/` | Yerel karar paneli (standart kütüphane HTTP sunucusu + statik sayfa) |
| `roadpatch/demo.py` | SİMÜLASYON etiketli demo senaryosu |
