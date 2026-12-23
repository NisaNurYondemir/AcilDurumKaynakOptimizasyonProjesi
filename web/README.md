# Acil Dispatch arayüzü

React + TypeScript + Vite + MapLibre ile yazılmış, telefona kurulabilen (PWA) arayüz. Simülasyon motoru
**tarayıcıda Python olarak** (Pyodide, Web Worker içinde) çalışır: depodaki `acil_dispatch` paketinin aynısıdır.
Bu yüzden GitHub Pages'teki herkese açık demo da tamamen etkileşimlidir, sunucu gerekmez.

## Ekranlar

**Simülasyon** (v1'deki menünün tamamı)

| v1 menüsü | Arayüzde |
| --- | --- |
| 1. Bir adım ilerlet | "1 olay" düğmesi |
| 2. 15 dakika ileri sar | "15 dk" düğmesi; ayrıca oynat/duraklat (10×–300×) |
| 3. Elle çağrı oluştur (enlem, boylam, öncelik) | Haritaya dokun ve önceliği seç, ya da enlem/boylam gir (`41.0082` veya `41,0082`) |
| 4. Test koordinatları ekle (5 nokta) | "5 test noktası ekle" |
| 5. Algoritma seç (dijkstra/astar/greedy/auto) | Rota algoritması seçimi, simülasyon sürerken de değişir |
| 6. Performans testi | "Performans" sekmesi |
| 7. Haritayı göster | Gerçek İstanbul haritası, canlı |
| 8. Durum raporu | Sayaçlar ve araç tablosu (durum, son rotanın algoritması, mesafe, olay) |
| 9. Öncelikli kuyruk durumu | "Öncelikli kuyruk" tablosu ve öncelik dağılımı |
| 10. Simülasyonu sıfırla | "Sıfırla" |
| 0. Çıkış ve rapor | "Raporu oluştur" (algoritma performans testi dahil) |

v2 eklentileri: ambulans, itfaiye ve polis; olay tipine göre çok araçlı ekip; atama politikası seçimi; tohumla
tekrarlanabilir otomatik çağrılar (kapatılabilir); istasyon başına araç sayısı ve çağrı yoğunluğu ayarı.

**Geri sarma:** zaman çubuğu geri çekilince sayaçlar, kuyruk ve araçlar o ana göre gösterilir. O anda bir işlem
yapılırsa (ör. yeni çağrı) motor aynı komutları baştan oynatıp o ana döner ve simülasyon oradan devam eder.

**Karşılaştır:** aynı tohumlarda politikaların metrikleri (ortalama ± %95 GA), eşleştirilmiş Wilcoxon testi, iki
politikanın yan yana senkron oynatılması. 30 tohumluk sonuç derlemede hesaplanır, istenirse tarayıcıda yeniden hesaplanır.
Tarayıcıdaki hesap ayrı işçilerde sürer: simülasyon bu sırada kullanılabilir, hesap iptal edilebilir.

**Performans:** v1'deki 50 denemelik test: Dijkstra, A* ve Greedy için ortalama süre, rota mesafesi ve bellek;
ek olarak genişletilen düğüm sayısı ve en kısa rotaya oran (%95 GA ile).

## Geliştirme

```bash
pip install -e .[dev]      # depo kökünde; networkx ve PyYAML tarayıcı paketine buradan kopyalanır
cd web
npm install
npm run dev                # http://localhost:5173
```

`npm run dev` ve `npm run build` önce `scripts/prepare-python.mjs` çalıştırır: Pyodide çekirdeğini `public/pyodide/`
altına kopyalar ve `python -m acil_dispatch.web.bundle` ile `public/py/app.zip` (paket + senaryolar + yol ağı) üretir.

## Yol ağı

`data/networks/istanbul_1km.json`: v1 ile aynı bölge (41.0082, 28.9784, 1 km), OSM sürüş ağı. Yeniden indirmek için:
`python -m acil_dispatch.network.download --center 41.0082 28.9784 --dist 1000 --out data/networks/istanbul_1km.json`
(`pip install -e .[osm]` gerekir) ya da GitHub'da "Yol ağı verisi (OSM)" iş akışını elle çalıştırın.

## Yayın

`.github/workflows/pages.yml` main'e her push'ta testleri koşar, karşılaştırmayı hesaplar ve siteyi GitHub Pages'e
yayınlar.
