# Deney raporu: çok tipli acil durum araçlarında atama, trafik ve rota

Bu rapor, v2'deki bütün atama politikalarını (P0–P4), trafiği, yol kapatmayı ve v1'den gelen rota
algoritmalarını (Dijkstra, A*, Greedy) aynı tohumlarla karşılaştırır. Bütün sayılar
`python -m acil_dispatch.experiments.report --seeds 20` komutuyla yeniden üretilir; ham sonuçlar
[`sonuclar.json`](sonuclar.json), bütün tablolar [`tablolar.md`](tablolar.md) dosyasındadır.

> **Güncelleme (2026-12-23).** Simülasyondaki hatalar düzeltildi ve bütün deneyler aynı tohumlarla yeniden
> koşuldu. Politikaların sıralaması ve anlamlı bulunan farklar değişmedi, ama bazı sayılar ve bir rota bulgusu
> değişti. Ayrıntı: [Bölüm 9](#9-düzeltmelerden-sonra-ne-değişti).

## Özet

- **Toplu optimal atama (P2 Hungarian, P3 min-cost flow) yoğun yükte açıkça kazandırıyor.** Çağrı
  yoğunluğu 2 katına çıktığında kritik çağrıların hedef sürede (8 dk) karşılanma oranı en yakın araç
  kuralında (P0) %33.5, P2'de %59.8 (+26.3 puan, p < 0.001). P2, yalnızca önceliğe göre sıralayan
  P1'i de geçiyor: +7.7 puan kritik hedefte ve 2.3 dk daha kısa ilk varış (ikisi de p < 0.01).
- **Bedeli düşük öncelikli çağrılar ödüyor.** Yoğun yükte P1 ve P2, kritik çağrıları öne aldığı için
  bütün çağrıların ortalama ilk varışı P0'dan uzun (2×'te 30.3 dk'ya karşı 34.1 dk) ve p90 çok daha
  kötü. Bu bilinçli bir öncelik takasıdır ve raporlanması gerekir.
- **Normal ve düşük yükte politikalar arasında anlamlı fark yok.** 0.5×'te beş politika aynı sonucu
  veriyor, 1×'te P2'nin P0'a kazancı +4.2 puan (p = 0.043).
- **Koordinasyonlu ILP (P4), P2'ye göre hiçbir yükte anlamlı fark üretmiyor.** Nedeni formülasyonda
  değil, problemin yapısında: sürekli (her olayda) karar veren bir sistemde karar anlarının yaklaşık
  %99'unda P4 ile P2 aynı atamayı seçiyor (Bölüm 4).
- **Yoğun yükte olayların önemli bir kısmına tam ekip hiç ulaşamıyor.** 2×'te eksik ekiple başlanan olay oranı
  P0'da %17.2, P2'de %13.3 (−3.8 puan, p = 0.003).
- **Trafik, politikadan daha büyük bir etken.** Akşam zirvesinde (17:00) ilk varış trafiksiz duruma göre
  5.6 dk'dan 10.2 dk'ya çıkıyor, hedefte karşılanma %87'den %57'ye iniyor.
- **A\*, Dijkstra ile aynı (optimal) rotayı %18 daha az düğüm genişleterek buluyor, ama bu küçük ağda daha hızlı
  değil** (süresi yaklaşık %10 daha uzun); Greedy 3.8 kat hızlı ama rotaları ortalama %36, en kötü durumda 2.7 kat daha uzun.

## 1. Sorular

1. Toplu optimal atama (P2, P3) en yakın araç kuralına (P0) ve öncelikli açgözlü kurala (P1) göre ne
   kazandırır? Kazanç yüke göre nasıl değişir?
2. Ekibin tamamlanma süresini en aza indiren koordinasyonlu ILP (P4), P2'ye göre fark yaratır mı?
3. Trafik ve yol kapatma müdahale sürelerini ne kadar etkiler?
4. v1'deki rota algoritmalarının hız ve doğruluk ödünleşimi gerçek İstanbul ağında nasıl?

## 2. Yöntem

**Senaryo.** v1 ile aynı merkezde (41.0082, 28.9784) 2 km'lik İstanbul ağı (OSM, 962 düğüm, 2113
kenar). Bütün istasyonlar OSM'deki gerçek tesisler: iki hastanede 4'er ambulans, 2 itfaiye istasyonu,
5 karakol. 3 saatlik koşu, saatte 12 çağrı (1×), öğlen trafiği. Olay tipleri birden çok araç tipi ister
(ör. yangın: itfaiye + ambulans); iş, ekibin tamamı varınca başlar. Hastaneye nakil, polis devriyesi,
çıkış süresi, büyüyen yangın ve eksik ekiple başlama kuralı açık (README, "Gerçekçi araç davranışları").

**Tasarım.** Her ayar 20 tohumla koşuldu. Aynı tohum aynı çağrı dizisini üretir; bir deneyde yalnızca
incelenen ayar (politika, yük, saat…) değişir. Bu eşleştirilmiş tasarım, çağrı dizisinden gelen büyük
varyansı karşılaştırmadan çıkarır: ortalamaların güven aralıkları geniş olsa da (tohumlar arası fark
büyük) eşleştirilmiş farklar dardır. Toplam 1000 simülasyon koşusu, 3 paralel işlemle 150 saniye.

**Ölçütler.** İlk araç varışı (çağrıdan ilk aracın olaya varışına), tam ekip varışı (gereken son
aracın varışına; yalnızca ekibi gerçekten tamamlanan olaylarda), eksik ekip oranı (20 dakikada tamamlanamadığı
için eldeki araçlarla başlanan olaylar), hedefte oranı (ilk araç ≤ 8 dk), kritik çağrılarda hedefte oranı, kuyrukta bekleme,
karar süresi.

**İstatistik.** Ortalamalar t dağılımıyla %95 güven aralığıyla verildi. Politika farkları
eşleştirilmiş Wilcoxon işaretli sıra testiyle sınandı (normallik varsayımı yok). Çoklu karşılaştırma
düzeltmesi yapılmadı; p değerleri bu gözle okunmalı.

## 3. Politikalar ve yük

![Yük ve politikalar](1_yuk.png)

| Yük | Ölçüt | P0 | P1 | P2 | P4 |
| --- | --- | --- | --- | --- | --- |
| 1× | Kritik hedefte (%) | 80.6 | 84.2 | 84.8 | 84.8 |
| 1× | İlk varış (dk) | 6.76 | 6.83 | 6.74 | 6.78 |
| 1.5× | Kritik hedefte (%) | 57.3 | 71.0 | 72.6 | 71.3 |
| 1.5× | İlk varış (dk) | 15.5 | 17.5 | 17.3 | 17.3 |
| 2× | Kritik hedefte (%) | 33.5 | 52.1 | 59.8 | 59.5 |
| 2× | Tüm çağrılarda hedefte (%) | 31.9 | 37.5 | 43.5 | 42.5 |
| 2× | İlk varış (dk) | 30.3 | 36.4 | 34.1 | 34.6 |
| 2× | İlk varış p90 (dk) | 64.3 | 112.3 | 109.6 | 110.5 |
| 2× | Tam ekip, tamamlananlar (dk) | 34.2 | 41.2 | 38.6 | 39.0 |
| 2× | Eksik ekiple başlanan (%) | 17.2 | 13.8 | 13.3 | 13.1 |

**Okuma.**

- Yük arttıkça bekleyen olay ve kıt araç aynı anda çoğalır; atama kararının önemi de o zaman ortaya
  çıkar. 0.5×'te her çağrıya hemen boş araç bulunduğu için beş politika pratikte aynı sonucu veriyor.
- Kazancın çoğu **öncelikten** geliyor (P0 → P1, 1.5×'te +13.7 puan kritik hedefte). P2'nin P1'e ek
  katkısı en yoğun yükte belirgin: aynı anda birden çok olay ve araç olduğunda Hungarian, P1'in
  "sırayla en yakın" kuralının kaçırdığı eşleşmeleri buluyor (2×'te +7.7 puan kritik hedefte,
  −2.3 dk ilk varış; p < 0.01).
- P2 ve P3 aynı amaç fonksiyonunun optimumunu bulur. Sonuçlar hemen hemen aynıdır; küçük farklar, eşit
  maliyetli birden çok optimum olduğunda iki algoritmanın farklı birini seçmesinden geliyor.
- **Açlık (starvation) takası:** yoğun yükte öncelikli politikalar düşük öncelikli çağrıları uzun
  bekletiyor (p90 P0'da 64 dk, P2'de 110 dk). Gerçek bir sistemde bekleme süresiyle artan öncelik
  (aging) bu takası dengelemek için doğal bir eklenti olur.
- **Tam ekip süresi tek başına okunmamalı.** Yalnızca ekibi tamamlanan olayları kapsar; bu yüzden eksik ekip
  oranıyla birlikte verilir. 2×'te P2'nin tam ekip ortalaması P0'dan 4.4 dk uzun, ama P2 daha çok olaya tam ekip
  yetiştiriyor (eksik ekip %13.3'e karşı %17.2).
- Karar süresi bütün politikalarda 1–2 ms (varış süresi hesapları dahil). P4'ün dal-sınır çözücüsü de
  bu sürede kalıyor; gerçek zamanlı kullanım için sorun yok.

Bütün Wilcoxon testleri Tablo 2'de ([`tablolar.md`](tablolar.md)).

## 4. Koordinasyon (P4) neden fark yaratmıyor?

P4, P2'den farklı bir amaç fonksiyonu çözer: olay başına ekibin **tamamlanma** anını (son varan aracı)
cezalandırır. Formülasyonlar eşdeğer değildir. Aşağıdaki küçük örnekte farklı karar verirler:

> Yangına giden itfaiye zaten yolda ve 10 dk sonra varacak. Yangın bir ambulans daha istiyor. Aynı anda
> kritik bir tıbbi çağrı var. Ambulans A yangına 2, tıbbi çağrıya 3 dk; ambulans B yangına 9, tıbbi
> çağrıya 8 dk uzakta.
>
> - **P2** toplam varış süresini küçültür: A → yangın, B → tıbbi (2 + 8 = 10 dk). Yangın ekibi yine 10.
>   dakikada tamamlanır, tıbbi hasta 8 dk bekler.
> - **P4** yangın ekibinin itfaiyeyi beklediğini görür: B → yangın (9 dk, ekip yine 10. dakikada tamam),
>   A → tıbbi (3 dk). Tıbbi hasta 5 dk erken yardım alır.

(Bu örnek `tests/test_assignment.py` içinde `test_coordinated_uses_vehicles_already_en_route` testi
olarak duruyor. P4'ün olaya önceden gönderilmiş, yoldaki araçların varışını hesaba katması bu aşamada
eklendi; ILP'de `T_i ≥ F_i` kısıtı.)

Fark yaratması için aynı karar anında üç şeyin birlikte olması gerekir: (1) aynı tipte en az iki boş
araç, (2) o tipi isteyen en az iki olay, (3) olaylardan birinde başka bir aracın darboğaz olması. Bunun
ne sıklıkla olduğunu ölçmek için simülasyonu P2 ile koşup her karar anında P4'ü de çözdük:

![Koordinasyon teşhisi](4_koordinasyon_teshis.png)

| Yük | Karar anı | Boş araç / karar | Açık slot / karar | Birden çok olay (%) | Çekişme (%) | P4 ≠ P2 (%) |
| --- | --- | --- | --- | --- | --- | --- |
| 0.5× | 103 | 5.7 | 1.4 | 1.0 | 0.0 | 0.00 |
| 1× | 288 | 2.5 | 2.1 | 39.6 | 0.0 | 0.35 |
| 1.5× | 549 | 1.2 | 5.4 | 74.5 | 0.4 | 0.55 |
| 2× | 683 | 1.0 | 9.8 | 89.6 | 0.7 | 1.02 |

Tablo, durumu açıkça gösteriyor:

- **Düşük yükte** boş araç çok ama bekleyen olay tek: seçilecek bir şey yok.
- **Yüksek yükte** bekleyen olay çok ama karar anında boş araç ortalama 1: bir araç boşalır boşalmaz
  karar verildiği için problem "tek aracı en iyi slota ver" problemine iniyor. Bunu P2 de P4 de aynı
  çözer.
- Aynı tipten birden çok boş aracın birden çok olay için çekiştiği karar anı yalnızca %0–0.7 düzeyinde.
  P4'ün P2'den farklı karar verdiği anlar da %0–1.0. Bu kadar seyrek farkın 20 tohumda ölçülebilir
  bir etki üretmesi beklenemez.

**Karar penceresiyle deneme.** Kararları Δ saniye biriktirip toplu vermek, çekişmeyi yapay olarak
artırır (Δ = 60 s'de çekişme %5–11, P4 ≠ P2 %0.5–2). Ama bekletmenin maliyeti, toplu kararın kazancından
çok daha büyük:

![Karar penceresi](3_karar_penceresi.png)

1× yükte Δ = 120 s, P2'nin kritik hedefte oranını %84.8'den %73.7'ye düşürüyor. P4'ün kritik hedefte
ortalaması hiçbir Δ değerinde P2'yi geçmiyor.

**Sonuç.** Bu sistemde (sürekli karar, karar anında ortalama 1–2 boş araç) koordinasyon teriminin
değeri ölçülemeyecek kadar küçük. Koordinasyonun gerçekten kazandıracağı durumlar şunlardır, her biri
iyi bir sonraki adım:

1. **Yoldaki aracı yeniden yönlendirme (preemption):** kritik bir çağrı geldiğinde düşük öncelikli olaya
   giden aracı geri almak. Karar anındaki aday araç sayısını artırır.
2. **İleriye bakan amaç:** bölgede kapsama (coverage) bırakan atamayı tercih etmek; ör. bir ilçedeki son
   boş ambulansı göndermek yerine biraz daha uzaktakini göndermek.
3. **Büyük olay (çoklu araç, eşzamanlı) senaryoları:** deprem gibi bir anda çok sayıda olayın açıldığı
   durumlar, karar anında çok sayıda boş aracın çok sayıda olaya dağıtıldığı tek yer.

## 5. Trafik

![Trafik](2_trafik.png)

| Başlangıç | P0 ilk varış (dk) | P2 ilk varış (dk) | P0 hedefte (%) | P2 hedefte (%) |
| --- | --- | --- | --- | --- |
| Trafik yok | 5.64 | 5.31 | 87.0 | 90.9 |
| 07:00 (sabah zirvesi) | 8.15 | 8.05 | 71.0 | 73.9 |
| 12:00 (öğlen) | 6.76 | 6.74 | 83.1 | 85.8 |
| 17:00 (akşam zirvesi) | 10.16 | 10.22 | 57.3 | 59.1 |

- 02:00 başlangıcı, trafiksiz koşuyla birebir aynı (gece çarpanları 1.0): modelin doğru davrandığına
  dair bir sağlama.
- Akşam zirvesi ilk varışı %80 uzatıyor (P0). Aynı filoyla hedefte karşılanma 30 puan düşüyor. Bu etki,
  aynı (1×) yükte herhangi iki politika arasındaki farktan çok daha büyük. Filo boyutu ve istasyon yeri kararlarının
  zirve saate göre verilmesi gerektiğini gösteriyor.
- Trafik, ana caddeleri ara sokaklardan çok daha fazla yavaşlattığı için en kısa rotalar değişiyor;
  rotalar ve varış tahminleri o saatin ağırlığıyla yeniden hesaplanıyor.

## 6. Yol kapatma

![Yol kapatma](5_yol_kapatma.png)

Ağı bölmeyen ana cadde parçaları (iki yön) simülasyon boyunca kapatıldı (P2):

| Kapalı ana cadde | İlk varış (dk) | Hedefte (%) | Yeni rotaya geçen araç / koşu |
| --- | --- | --- | --- |
| 0 | 6.74 | 85.8 | 0.0 |
| 2 | 6.75 | 85.7 | 0.3 |
| 4 | 7.16 | 78.8 | 1.6 |
| 8 | 7.22 | 78.5 | 2.5 |

Ağ, birkaç kapatmayı alternatif yollarla emebiliyor. Etki, kapanan parçanın yerine bağlı: 4 kapatmada
eklenen parça hedefte oranını 7 puan düşürüyor, 4'ten 8'e çıkmak ise hemen hiçbir şey değiştirmiyor.
Bu, kritik bağlantıların (ör. bir hastanenin ana çıkışı) ayrıca belirlenmesi gerektiğini gösteriyor.

## 7. Rota algoritmaları (v1'in devamı)

![Rota algoritmaları](6_rota.png)

300 rastgele başlangıç–hedef çifti, 962 düğümlük İstanbul ağı:

| Algoritma | Genişletilen düğüm | Süre (ms) | Süre / optimal | En kötü | Bellek (KB) |
| --- | --- | --- | --- | --- | --- |
| Dijkstra | 447 | 0.76 | 1.000 | 1.00 | 95.4 |
| A* | 367 | 0.84 | 1.000 | 1.00 | 64.7 |
| Greedy | 95 | 0.20 | 1.363 | 2.73 | 14.8 |

- A\* sezgiseli (kuş uçuşu mesafe / ağdaki en yüksek hız) kabul edilebilir olduğu için A\* her zaman
  optimal. %18 daha az düğüm genişletiyor, ama her düğümde sezgisel hesaplamanın maliyeti bu kazancı
  aşıyor: süresi Dijkstra'dan yaklaşık %10 uzun (dört ayrı ölçümde de %10–12). Daha büyük bir ağda
  durumun değişmesi beklenir, ama burada ölçülmedi.
- Greedy en hızlı ama optimal değil: rotalar ortalama %36 daha uzun. Acil durumda bu, birkaç dakika
  demek. v1'deki "Greedy daha hızlı" gözlemi doğru ama tek başına yanıltıcı.
- v1'de araç seçimi rotanın **hesaplanma süresine** göre yapılıyordu. v2'de seçim, tahmini **varış
  süresine** göre yapılıyor; rota algoritması yalnızca aracın izlediği yolu belirliyor.

## 8. Geçerlilik tehditleri

- **Çağrı üretimi sentetik.** Olay yerleri ağ düğümlerinden, geliş zamanları Poisson sürecinden
  çekiliyor. Gerçek İstanbul 112 verisi kullanılmadı.
- **Trafik profili varsayım.** Saatlik hız çarpanları tipik İstanbul örüntüsünü yansıtacak biçimde
  seçildi, ölçülmüş veri değil. Sonuçlar oransal okunmalı.
- **Hastane kapasitesi varsayım** (aynı anda 2 ambulanstan hasta devri); OSM'de bu bilgi yok.
- **Alan küçük** (2 km). Daha büyük ağda hem politika farkları hem de A\* ile Dijkstra'nın süre farkı değişebilir.
- **Çoklu karşılaştırma düzeltmesi yapılmadı.** 64 testin 20'sinde p < 0.05, bunların 14'ünde p < 0.01.
  Sınırdaki 6 sonuç (ör. 1×'te P0 → P2 kritik hedefte, p = 0.043) temkinli yorumlanmalı.

## 9. Düzeltmelerden sonra ne değişti

Raporun ilk sürümünden sonra yapılan hata taramasında, bu sayıları etkileyen üç sorun bulundu:

1. **Eksik ekipler "tam ekip" sayılıyordu.** 20 dakikada tamamlanamayan ekip eldeki araçlarla işe başladığında, o an
   tam ekip varışı olarak ölçülüyordu. Artık bu olaylar tam ekip ortalamasına girmiyor ve ayrı bir oranla veriliyor.
2. **Büyüyen olayda eski sayaç çalışıyordu.** Yangın büyüyüp yeni araç istediğinde 20 dakikalık süre baştan
   başlaması gerekirken eskisi geçerli kalıyordu.
3. **Rota aramasında gereksiz işlem vardı.** Komşu tarama hızlandırıldı; bulunan rotalar aynı kaldı.

| Sonuç | Eski | Yeni | Yorum |
| --- | --- | --- | --- |
| 2×, kritik hedefte, P0 → P2 | %33.2 → %60.2 | %33.5 → %59.8 | Aynı sonuç |
| 2×, tam ekip, P0 / P2 (dk) | 31.1 / 35.0 | 34.2 / 38.6 | **Eski değerler yaklaşık %10 iyimserdi** |
| 1.5×, tam ekip, P0 / P2 (dk) | 16.9 / 18.5 | 18.3 / 20.1 | **Eski değerler yaklaşık %8 iyimserdi** |
| 2×, eksik ekip, P0 / P2 (%) | ölçülmüyordu | 17.2 / 13.3 | **Yeni bulgu** |
| 17:00 trafiğinin ilk varışa etkisi (P0) | +%78 | +%80 | Aynı sonuç |
| P4 ile P2 farkı | anlamsız | anlamsız | Aynı sonuç |
| A\* / Dijkstra süresi | %4 daha kısa | yaklaşık %10 daha uzun | **Sonuç tersine döndü** |
| Karar süresi (ms) | 3–5 | 1–2 | Daha hızlı |

İlk sürümdeki 48 testin aynıları yeniden yapıldığında yine 16'sında p < 0.05, 13'ünde p < 0.01 çıktı.

## 10. Yeniden üretme

```bash
pip install -e .[rapor]
python -m acil_dispatch.experiments.report --seeds 20 --out docs/deney
# yalnızca grafik ve tabloları sonuclar.json'dan yeniden çizmek için:
python -m acil_dispatch.experiments.report --plot-only --out docs/deney
```
