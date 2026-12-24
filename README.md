# Acil Durum Kaynak Tahsisi Optimizasyonu

Ambulans, itfaiye ve polis araçlarının olaylara gönderimini (dispatch) gerçek yol ağı üzerinde modelleyen,
olay güdümlü bir simülasyon ve atama algoritmaları karşılaştırma çalışması.

- **v1** (Algoritmalar dersi dönem projesi): tek tip araç, tek merkez, Dijkstra / A* / Greedy rota karşılaştırması.
  Orijinal notebook ve rapor [`v1/`](v1/) klasöründe.
- **v2** (geliştirme aşamasında): çok tipli araçlar, olay tipine göre gereken araç kombinasyonları,
  eşzamanlı çoklu araç gönderimi ve Hungarian, min-cost flow ve ILP tabanlı atama politikaları.

## v2 yol haritası

| Faz | İçerik | Durum |
| --- | --- | --- |
| 1 | Paket altyapısı, süre tabanlı yol ağı, kendi Dijkstra/A*, tohumlu motor, P0/P1, testler | Tamam |
| 2 | Ambulans, itfaiye, polis; OSM'den istasyon/hastane/karakol; hastane nakli, devriye | Tamam |
| 3 | P2 Hungarian, P3 min-cost flow, P4 ILP (koordinasyonlu atama) | Tamam |
| 4 | Trafik, yol kapatma, senaryolar, istatistiksel karşılaştırma | Tamam |
| 5 | Harita animasyonu, deney raporu | Tamam: [deney raporu](docs/deney/RAPOR.md) |
| 6 | Konumlandırma (MCLP), yoldaki aracı yeniden yönlendirme | Sırada |

**Deney raporu:** [docs/deney/RAPOR.md](docs/deney/RAPOR.md). 1000 eşleştirilmiş simülasyon koşusu:
yoğun yükte toplu optimal atama (P2) kritik çağrıların hedefte karşılanmasını %33'ten %60'a çıkarıyor;
koordinasyonlu ILP'nin (P4) P2'ye ek katkısı ise ölçülemeyecek kadar küçük ve raporda nedeni gösteriliyor.

## Kurulum

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e .[dev]        # testler ve istatistik için
pip install -e .[osm]        # gerçek OSM ağı için (osmnx)
```

## Kullanım

Politika karşılaştırması (aynı tohumlu çağrı dizileri, %95 güven aralığı, eşleştirilmiş Wilcoxon testi):

```bash
python -m acil_dispatch.experiments --config configs/ornek_grid_yogun.yaml --policies p0 p1 --seeds 30 --out results/yogun.csv
```

Rota algoritmaları karşılaştırması (v1 deneyinin düzeltilmiş hali):

```bash
python -m acil_dispatch.experiments.routing_benchmark --config configs/ornek_grid.yaml --pairs 300
```

Gerçek ağ için `configs/kadikoy_osm.yaml` kullanılır. İlk çalıştırmada internet gerekir; ağ `cache/` altına
kaydedilir ve sonraki koşular internetsiz çalışır.

Testler:

```bash
pytest
```

## Arayüz (web ve mobil)

v1'deki etkileşimli menünün tamamı (adım adım ilerletme, 15 dk ileri sarma, enlem/boylamla elle çağrı, 5 test
noktası, Dijkstra / A* / Greedy / otomatik seçimi, 50 denemelik performans testi, öncelikli kuyruk, durum raporu,
sıfırlama, rapor) gerçek İstanbul haritası üzerinde, telefona da kurulabilen bir arayüzde. Simülasyon tarayıcıda
Python olarak (Pyodide) çalışır, bu yüzden GitHub Pages'teki demo da tamamen etkileşimlidir.

```bash
pip install -e .[dev]
cd web && npm install && npm run dev
```

Ayrıntılar ve v1 menüsü ile karşılaştırma: [`web/README.md`](web/README.md).

## Yapı

```
acil_dispatch/
  network/      yol ağı (OSM veya sentetik ızgara), süre ağırlıkları, Dijkstra / A* / açgözlü arama, varış süresi kahini
  model/        araç, olay, yolculuk (Trip) veri yapıları
  sim/          olay güdümlü motor, senaryo ve çağrı üretici
  policies/     atama politikaları (P0, P1; P2–P4 Faz 3'te)
  experiments/  deney koşucusu, metrikler, rota karşılaştırması
  web/          arayüz için FastAPI ve statik demo dışa aktarımı
configs/        senaryo dosyaları (YAML)
web/            React + MapLibre arayüzü (PWA)
tests/          pytest
v1/             geçen yılın notebook'u ve raporu
```

## Model

- Kenar ağırlığı metre değil **saniye**: hız yol tipine göre atanır (OSM `highway` etiketi).
- Her olay tipi bir **gereksinim vektörü** taşır (ör. `{fire: 2, ambulance: 1}`). Olay yerindeki iş, gereken
  ekibin tamamı varınca başlar; bu yüzden hem ilk aracın hem de tam ekibin varış süresi ölçülür.
- Dönüş yolundaki araç yeniden atanabilir; araç bulunduğu kenarın sonundaki düğümden yeni rotaya geçer.
- Atama için her olaydan **ters yönde tek Dijkstra** çalıştırılır ve önbelleğe alınır: tüm araçların o olaya
  varış süreleri, araç sayısından bağımsız olarak tek aramayla bulunur.
- A* sezgiseli = kuş uçuşu mesafe / ağdaki en yüksek kuş uçuşu hız. Kabul edilebilir ve tutarlıdır,
  bu yüzden A* Dijkstra ile aynı (optimal) sonucu daha az düğüm genişleterek bulur.

### Gerçekçi araç davranışları

- **Çıkış süresi:** istasyonda bekleyen araç yola hemen çıkmaz (ambulans 60 s, itfaiye 90 s, polis 30 s);
  dönüşteki veya devriyedeki araç zaten yolda olduğu için bu süre eklenmez. Varış tahmini de bunu hesaba katar.
- **Hastaneye nakil:** olay tipine göre olasılıkla hasta nakledilir. Olaya ilk varan ambulans hastayı taşır; hastane
  `varış süresi + beklenen devir sırası` en kısa ve gereken birimi (ör. yanık) olan hastanelerden seçilir. Hastanenin
  aynı anda kaç ambulanstan hasta devralabileceği (`capacity`) sınırlıdır; fazlası sırada bekler.
- **Polis devriyesi:** boştaki polis aracı istasyonunun çevresinde (`patrol.radius_m`) rastgele noktalar arasında
  dolaşır ve oradan atanabilir; devriye "meşgul" sayılmaz.
- **Büyüyen olay:** yangın belli olasılıkla olay yerinde büyür ve ek araç ister.
- **Eksik ekiple başlama:** ekip `partial_start_min` (20 dk) içinde tamamlanmazsa olay yerindekiler işe başlar, yoldaki
  ek araçlar geri çağrılır. Olay büyürse süre baştan başlar. Bu olaylar tam ekip ortalamasına girmez, "eksik ekiple
  başlanan" oranı olarak ayrıca raporlanır. Bu kural, araçların birbirini bekleyip kilitlendiği (hold-and-wait) durumu önler.
- Bu davranışlar ayrı bir rastgele sayı akışından çekilir; aynı tohum, eski çağrı dizisini değiştirmeden üretir.

### Trafik ve yol kapatma

- **Saate bağlı trafik:** ana caddeler (serbest akış > 40 km/s) ve ara sokaklar için ayrı saatlik hız çarpanları
  (`traffic: {preset: istanbul, start_hour: 12}`). Bütün yollar aynı oranda yavaşlasaydı en kısa yollar hiç değişmezdi;
  yoğun saatte ana cadde ara sokaktan çok daha fazla yavaşladığı için rotalar ara sokaklara kayabilir. Atama ve rotalar
  o anın trafiğiyle hesaplanır; A* sezgiseli o saatin en yüksek hızına göre kabul edilebilir kalır. İstanbul senaryosu
  öğlen başlar; Ayarlar'dan başlangıç saati (ör. 07 sabah, 17 akşam zirvesi) seçilebilir veya trafik kapatılabilir.
- **Yol kapatma:** haritada yola dokunup "Yolu kapat" (30 dk, 60 dk, süresiz) ya da yapılandırmada planlı kapatma
  (`closures: [{latlon, start_min, duration_min}]`). Rotası o yoldan geçen araçlar bir sonraki kavşakta yeni rotaya geçer.
  Bir noktayı tamamen ulaşılamaz bırakacak kapatma (ör. çıkmaz sokağın tek girişi) reddedilir; 150 m içinde
  yol yoksa da kapatma yapılmaz. Aynı yol yeniden kapatılırsa son kapatmanın süresi geçerlidir. Kapatma yalnızca o
  simülasyonun ağ kopyasını değiştirir.

### Atama politikaları

| Kod | Politika | Fikir |
| --- | --- | --- |
| P0 | En yakın araç | Olaylar geliş sırasıyla; her eksik slota varış süresi en kısa uygun araç |
| P1 | Öncelikli en yakın araç | Önce yüksek öncelikli olaylar; slot başına en yakın araç |
| P2 | Hungarian | Bekleyen tüm olayların eksik slotları ile uygun araçlar tek seferde eşleşir; amaç öncelik ağırlıklı toplam varış süresi (kendi O(n³) en kısa artıran yol uygulaması) |
| P3 | Min-cost flow | Aynı problem bir akış ağı olarak: kaynak → araç → olay tipi slotu → hedef; ardışık en kısa yollar ve potansiyelli Dijkstra |
| P4 | Koordinasyonlu ILP | Ekibin *tamamlanma* süresi (olaya son varan araç, önceden gönderilmiş yoldaki araçlar dahil) en aza indirilir; probleme özel dal-sınır çözücü, başlangıç çözümü P2 |

P2 ve P3 aynı optimumu bulmalı; testlerde ikisi de kaba kuvvetle, P4 ise kaba kuvvet ve SciPy `milp` (HiGHS) ile
doğrulanır. Hiçbiri dış çözücüye ihtiyaç duymaz, bu yüzden hepsi tarayıcıdaki (Pyodide) demoda da çalışır.
Atanamayan slot için büyük bir ceza (3600 s) vardır; öncelik ağırlıkları düşük/orta/yüksek/kritik = 1/2/4/8.

Varsayılan olarak her değişiklikte (yeni çağrı, boşalan araç) hemen karar verilir. Yapılandırmada
`decision_interval_s: 60` gibi bir **karar penceresi** verilirse kararlar biriktirilip toplu verilir
(deney raporunda incelendi: çekişmeyi artırıyor ama bekletmenin maliyeti kazancı aşıyor).

### v1'e göre düzeltmeler

- v1'de araç adayları arasından rotası en hızlı *hesaplanan* araç seçiliyordu (`execution_time`);
  v2'de seçim tahmini varış süresine göre yapılır.
- v1'de bekleyen çağrı ancak bir araç merkeze varınca ele alınıyordu; v2'de dönüş yolundaki araç atanabilir.
- v1'de "keşfedilen düğüm" sayıları tahmindi; v2'deki algoritmalar genişletilen düğümleri gerçekten sayar.
- Tüm koşular tohumludur ve interaktif menü yerine komut satırından toplu çalışır.
