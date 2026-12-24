# Çiz Bakalım

Quick, Draw! veri setiyle eğitilmiş iki modelle oynanan Türkçe çizim oyunu. BMT448 Derin Öğrenmeye Giriş dönem projesi.

![Ana sayfa](gorseller/ana_sayfa.png)

## Oyun modları

- **Sen çiz:** Verilen kelimeyi 20 saniyede çizersin, model çizerken canlı tahmin eder. Yeterince emin olmadan ve aynı tahminde art arda karar kılmadan söylemez.
- **Model çizsin:** Model çizer, sen ne olduğunu yazarsın. Türkçe ve İngilizce cevap kabul edilir.
- **İki kişi yarışsın:** İki oyuncu aynı kelimeyi sırayla çizer, modele daha kısa sürede bildiren turu alır. 5 tur sürer.

## Modeller

| | Tahmin eden | Çizen |
|---|---|---|
| Mimari | Artık bağlantılı CNN | LSTM + karışım yoğunluk ağı (Sketch-RNN kod çözücüsü mantığı) |
| Girdi | 32×32 gri görüntü | Sınıf ve önceki kalem hareketi |
| Çıktı | 300 sınıf için olasılık | Bir sonraki kalem hareketi (dx, dy, kalem durumu) |
| Eğitim verisi | Sınıf başına 10.000 çizim, toplam 3 milyon | Sınıf başına en fazla 4.000 çizim |
| Epoch | 8 | 8 |

Tahmin modelinin eğitim çizimlerinin %30'u yarım bırakıldı, çünkü oyunda model bitmemiş çizimleri de görüyor. 345 sınıftan tek hamlede biten şekiller ve birbirine çok benzeyen 45 sınıf çıkarıldı.

## Sonuçlar

Eğitimde kullanılmayan 150.000 çizimde (sınıf başına 500):

| Ölçüt | Doğruluk |
|---|---|
| İlk tahmin | %81,4 |
| İlk üç tahmin | %94,0 |

![Eğitim grafiği](gorseller/egitim_grafigi.png)

Model bitmemiş çizimde ne kadar doğru biliyor:

![Yarım çizimde doğruluk](gorseller/yarim_cizim_dogrulugu.png)

Çizen modelin ürettiği örnekler:

![Modelin çizimleri](gorseller/model_cizimleri.png)

Her sınıf için 40 çizim üretildi, tahmin modelinin en çok benzettiği 10 tanesi seçildi. Oyunda bunların en fazla 4'ü kullanılıyor. Anlaşılması zor 31 sınıf "Model çizsin" modundan çıkarıldı.

## Çalıştırma

Sunucu ya da kurulum gerekmez, tahmin tarayıcının içinde çalışır. Yerelde denemek için:

```
python -m http.server 8000
```

Sonra `http://localhost:8000` adresini aç. `index.html` dosyasına çift tıklamak yetmez, tarayıcı model dosyalarını yüklemez.

Modelleri yeniden eğitmek için `egitim/quickdraw_300_kaggle.ipynb` dosyasını Kaggle'da GPU T4 x2 ve internet açıkken çalıştır.

## Klasörler

- `index.html`: site ve oyun
- `model/`: sitenin kullandığı model, sınıf listesi ve çizimler
- `egitim/`: eğitim defteri, ölçüm defteri ve ONNX modeli
- `gorseller/`: grafikler ve ekran görüntüleri

## Hazırlayanlar

[Işıl Cemre](https://github.com/isilcemre) ve [Nisa Nur Yondemir](https://github.com/NisaNurYondemir)

## Veri

[Quick, Draw! veri seti](https://github.com/googlecreativelab/quickdraw-dataset), Google, CC BY 4.0.
