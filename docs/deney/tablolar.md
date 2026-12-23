## Tablo 1. Politikalar ve yük (ortalama ± %95 GA)

| Yük | Politika | İlk varış (dk) | p90 (dk) | Tam ekip (dk) | Hedefte (%) | Kritik hedefte (%) | Karar (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.5× | P0 Açgözlü | 4.05 ± 0.37 | 6.68 ± 0.70 | 5.24 ± 0.48 | 98.05 ± 2.26 | 96.25 ± 4.47 | 4.48 |
| 0.5× | P1 Öncelikli | 4.04 ± 0.36 | 6.67 ± 0.68 | 5.25 ± 0.49 | 98.05 ± 2.26 | 96.25 ± 4.47 | 4.26 |
| 0.5× | P2 Hungarian | 4.04 ± 0.36 | 6.67 ± 0.68 | 5.25 ± 0.49 | 98.05 ± 2.26 | 96.25 ± 4.47 | 4.67 |
| 0.5× | P3 Min-cost flow | 4.04 ± 0.36 | 6.67 ± 0.68 | 5.25 ± 0.49 | 98.05 ± 2.26 | 96.25 ± 4.47 | 4.15 |
| 0.5× | P4 ILP | 4.04 ± 0.36 | 6.67 ± 0.68 | 5.25 ± 0.49 | 98.05 ± 2.26 | 96.25 ± 4.47 | 4.20 |
| 1× | P0 Açgözlü | 6.70 ± 1.78 | 13.91 ± 5.08 | 8.22 ± 2.09 | 83.18 ± 7.44 | 80.60 ± 7.77 | 3.01 |
| 1× | P1 Öncelikli | 6.82 ± 1.89 | 14.05 ± 6.95 | 8.20 ± 2.07 | 84.94 ± 6.08 | 84.18 ± 6.17 | 3.42 |
| 1× | P2 Hungarian | 6.72 ± 1.85 | 13.77 ± 7.27 | 8.05 ± 2.00 | 85.79 ± 5.68 | 84.80 ± 6.10 | 3.22 |
| 1× | P3 Min-cost flow | 6.72 ± 1.85 | 13.78 ± 7.27 | 8.07 ± 2.00 | 85.79 ± 5.68 | 84.80 ± 6.10 | 3.11 |
| 1× | P4 ILP | 6.75 ± 1.87 | 14.06 ± 7.30 | 8.05 ± 2.00 | 85.79 ± 5.68 | 84.80 ± 6.10 | 3.35 |
| 1.5× | P0 Açgözlü | 15.39 ± 2.96 | 35.27 ± 7.10 | 16.86 ± 2.98 | 53.35 ± 6.31 | 57.29 ± 7.78 | 2.82 |
| 1.5× | P1 Öncelikli | 17.43 ± 3.34 | 48.65 ± 13.13 | 18.79 ± 3.37 | 58.59 ± 5.46 | 71.30 ± 7.83 | 2.77 |
| 1.5× | P2 Hungarian | 17.17 ± 3.51 | 49.02 ± 14.17 | 18.49 ± 3.59 | 61.14 ± 4.99 | 72.87 ± 8.05 | 3.67 |
| 1.5× | P3 Min-cost flow | 17.17 ± 3.51 | 49.02 ± 14.17 | 18.49 ± 3.59 | 61.14 ± 4.99 | 72.87 ± 8.05 | 3.59 |
| 1.5× | P4 ILP | 17.17 ± 3.46 | 49.10 ± 14.02 | 18.48 ± 3.52 | 60.93 ± 4.94 | 71.93 ± 7.60 | 4.03 |
| 2× | P0 Açgözlü | 29.81 ± 5.20 | 62.70 ± 10.23 | 31.09 ± 5.28 | 31.80 ± 4.92 | 33.16 ± 7.94 | 4.01 |
| 2× | P1 Öncelikli | 36.01 ± 5.72 | 112.18 ± 19.24 | 37.24 ± 5.70 | 37.43 ± 4.05 | 52.25 ± 4.70 | 3.60 |
| 2× | P2 Hungarian | 33.88 ± 5.67 | 109.16 ± 21.52 | 35.02 ± 5.68 | 43.85 ± 3.93 | 60.21 ± 6.76 | 4.65 |
| 2× | P3 Min-cost flow | 33.90 ± 5.68 | 109.19 ± 21.54 | 35.04 ± 5.68 | 43.85 ± 3.93 | 60.21 ± 6.76 | 4.90 |
| 2× | P4 ILP | 34.19 ± 5.63 | 110.42 ± 20.80 | 35.24 ± 5.61 | 42.69 ± 3.85 | 59.53 ± 6.97 | 4.77 |

## Tablo 2. Eşleştirilmiş Wilcoxon testleri (fark = ikinci − birinci)

| Yük | Karşılaştırma | Ölçüt | Ortalama fark | p |
| --- | --- | --- | --- | --- |
| 0.5× | P0 Açgözlü → P1 Öncelikli | Kritik hedefte (%) | 0.00 | 1.000 |
| 0.5× | P0 Açgözlü → P1 Öncelikli | Tam ekip (dk) | 0.00 | 0.317 |
| 0.5× | P0 Açgözlü → P1 Öncelikli | İlk varış (dk) | -0.00 | 0.317 |
| 0.5× | P0 Açgözlü → P2 Hungarian | Kritik hedefte (%) | 0.00 | 1.000 |
| 0.5× | P0 Açgözlü → P2 Hungarian | Tam ekip (dk) | 0.00 | 0.317 |
| 0.5× | P0 Açgözlü → P2 Hungarian | İlk varış (dk) | -0.00 | 0.317 |
| 0.5× | P1 Öncelikli → P2 Hungarian | Kritik hedefte (%) | 0.00 | 1.000 |
| 0.5× | P1 Öncelikli → P2 Hungarian | Tam ekip (dk) | 0.00 | 1.000 |
| 0.5× | P1 Öncelikli → P2 Hungarian | İlk varış (dk) | 0.00 | 1.000 |
| 0.5× | P2 Hungarian → P4 ILP | Kritik hedefte (%) | 0.00 | 1.000 |
| 0.5× | P2 Hungarian → P4 ILP | Tam ekip (dk) | 0.00 | 1.000 |
| 0.5× | P2 Hungarian → P4 ILP | İlk varış (dk) | 0.00 | 1.000 |
| 1× | P0 Açgözlü → P1 Öncelikli | Kritik hedefte (%) | 3.58 | 0.116 |
| 1× | P0 Açgözlü → P1 Öncelikli | Tam ekip (dk) | -0.02 | 0.861 |
| 1× | P0 Açgözlü → P1 Öncelikli | İlk varış (dk) | 0.12 | 0.382 |
| 1× | P0 Açgözlü → P2 Hungarian | Kritik hedefte (%) | 4.20 | 0.043 |
| 1× | P0 Açgözlü → P2 Hungarian | Tam ekip (dk) | -0.17 | 0.683 |
| 1× | P0 Açgözlü → P2 Hungarian | İlk varış (dk) | 0.02 | 0.245 |
| 1× | P1 Öncelikli → P2 Hungarian | Kritik hedefte (%) | 0.62 | 0.317 |
| 1× | P1 Öncelikli → P2 Hungarian | Tam ekip (dk) | -0.15 | 0.173 |
| 1× | P1 Öncelikli → P2 Hungarian | İlk varış (dk) | -0.11 | 0.878 |
| 1× | P2 Hungarian → P4 ILP | Kritik hedefte (%) | 0.00 | 1.000 |
| 1× | P2 Hungarian → P4 ILP | Tam ekip (dk) | -0.01 | 0.715 |
| 1× | P2 Hungarian → P4 ILP | İlk varış (dk) | 0.03 | 0.593 |
| 1.5× | P0 Açgözlü → P1 Öncelikli | Kritik hedefte (%) | 14.00 | <0.001 |
| 1.5× | P0 Açgözlü → P1 Öncelikli | Tam ekip (dk) | 1.93 | 0.008 |
| 1.5× | P0 Açgözlü → P1 Öncelikli | İlk varış (dk) | 2.04 | 0.002 |
| 1.5× | P0 Açgözlü → P2 Hungarian | Kritik hedefte (%) | 15.57 | <0.001 |
| 1.5× | P0 Açgözlü → P2 Hungarian | Tam ekip (dk) | 1.63 | 0.040 |
| 1.5× | P0 Açgözlü → P2 Hungarian | İlk varış (dk) | 1.78 | 0.009 |
| 1.5× | P1 Öncelikli → P2 Hungarian | Kritik hedefte (%) | 1.57 | 0.507 |
| 1.5× | P1 Öncelikli → P2 Hungarian | Tam ekip (dk) | -0.30 | 0.295 |
| 1.5× | P1 Öncelikli → P2 Hungarian | İlk varış (dk) | -0.27 | 0.355 |
| 1.5× | P2 Hungarian → P4 ILP | Kritik hedefte (%) | -0.93 | 0.273 |
| 1.5× | P2 Hungarian → P4 ILP | Tam ekip (dk) | -0.01 | 1.000 |
| 1.5× | P2 Hungarian → P4 ILP | İlk varış (dk) | -0.00 | 0.953 |
| 2× | P0 Açgözlü → P1 Öncelikli | Kritik hedefte (%) | 19.09 | <0.001 |
| 2× | P0 Açgözlü → P1 Öncelikli | Tam ekip (dk) | 6.15 | <0.001 |
| 2× | P0 Açgözlü → P1 Öncelikli | İlk varış (dk) | 6.20 | <0.001 |
| 2× | P0 Açgözlü → P2 Hungarian | Kritik hedefte (%) | 27.05 | <0.001 |
| 2× | P0 Açgözlü → P2 Hungarian | Tam ekip (dk) | 3.93 | 0.012 |
| 2× | P0 Açgözlü → P2 Hungarian | İlk varış (dk) | 4.07 | 0.006 |
| 2× | P1 Öncelikli → P2 Hungarian | Kritik hedefte (%) | 7.96 | 0.002 |
| 2× | P1 Öncelikli → P2 Hungarian | Tam ekip (dk) | -2.22 | <0.001 |
| 2× | P1 Öncelikli → P2 Hungarian | İlk varış (dk) | -2.13 | <0.001 |
| 2× | P2 Hungarian → P4 ILP | Kritik hedefte (%) | -0.69 | 0.799 |
| 2× | P2 Hungarian → P4 ILP | Tam ekip (dk) | 0.21 | 0.352 |
| 2× | P2 Hungarian → P4 ILP | İlk varış (dk) | 0.31 | 0.215 |

## Tablo 3. Trafik (başlangıç saati), P0 ve P2

| Başlangıç | Politika | İlk varış (dk) | Hedefte (%) | Tam ekip (dk) |
| --- | --- | --- | --- | --- |
| trafik yok | P0 Açgözlü | 5.60 ± 1.62 | 87.03 ± 7.13 | 7.03 |
| trafik yok | P2 Hungarian | 5.26 ± 1.41 | 90.86 ± 4.33 | 6.51 |
| 02:00 | P0 Açgözlü | 5.60 ± 1.62 | 87.03 ± 7.13 | 7.03 |
| 02:00 | P2 Hungarian | 5.26 ± 1.41 | 90.86 ± 4.33 | 6.51 |
| 07:00 | P0 Açgözlü | 8.05 ± 1.78 | 71.07 ± 7.49 | 9.68 |
| 07:00 | P2 Hungarian | 8.06 ± 1.93 | 73.80 ± 6.38 | 9.47 |
| 12:00 | P0 Açgözlü | 6.70 ± 1.78 | 83.18 ± 7.44 | 8.22 |
| 12:00 | P2 Hungarian | 6.72 ± 1.85 | 85.79 ± 5.68 | 8.05 |
| 17:00 | P0 Açgözlü | 9.98 ± 2.16 | 57.87 ± 6.31 | 11.81 |
| 17:00 | P2 Hungarian | 10.16 ± 2.10 | 59.38 ± 5.51 | 11.91 |

## Tablo 4. Karar penceresi Δ (P2 ve P4)

| Yük | Δ (s) | Politika | Kritik hedefte (%) | Tam ekip (dk) | Kuyrukta bekleme (dk) |
| --- | --- | --- | --- | --- | --- |
| 1× | 0 | P2 Hungarian | 84.80 ± 6.10 | 8.05 | 2.63 |
| 1× | 0 | P4 ILP | 84.80 ± 6.10 | 8.05 | 2.68 |
| 1× | 30 | P2 Hungarian | 81.07 ± 8.02 | 8.44 | 3.04 |
| 1× | 30 | P4 ILP | 81.07 ± 8.02 | 8.37 | 3.03 |
| 1× | 60 | P2 Hungarian | 81.73 ± 7.31 | 8.88 | 3.57 |
| 1× | 60 | P4 ILP | 81.18 ± 7.66 | 8.98 | 3.62 |
| 1× | 120 | P2 Hungarian | 72.66 ± 8.45 | 10.03 | 4.66 |
| 1× | 120 | P4 ILP | 72.24 ± 8.74 | 10.05 | 4.70 |
| 1.5× | 0 | P2 Hungarian | 72.87 ± 8.05 | 18.49 | 12.84 |
| 1.5× | 0 | P4 ILP | 71.93 ± 7.60 | 18.48 | 12.85 |
| 1.5× | 30 | P2 Hungarian | 66.92 ± 6.77 | 19.75 | 13.93 |
| 1.5× | 30 | P4 ILP | 66.37 ± 7.03 | 19.88 | 14.13 |
| 1.5× | 60 | P2 Hungarian | 69.25 ± 7.21 | 20.11 | 14.41 |
| 1.5× | 60 | P4 ILP | 69.36 ± 6.59 | 20.53 | 14.94 |
| 1.5× | 120 | P2 Hungarian | 62.58 ± 8.93 | 22.43 | 16.71 |
| 1.5× | 120 | P4 ILP | 62.16 ± 8.79 | 22.53 | 17.00 |

## Tablo 5. Koordinasyon teşhisi (P2 ile koşulup her kararda P4 de çözüldü)

| Yük | Δ (s) | Karar | Araç/karar | Slot/karar | Çok olaylı (%) | Çekişme (%) | P4 ≠ P2 (%) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.5× | 0 | 103 | 5.7 | 1.4 | 1.0 | 0.0 | 0.00 |
| 0.5× | 60 | 91 | 6.1 | 1.5 | 11.0 | 5.5 | 1.10 |
| 1× | 0 | 288 | 2.5 | 2.1 | 39.6 | 0.0 | 0.35 |
| 1× | 60 | 210 | 3.2 | 2.2 | 41.0 | 7.6 | 0.95 |
| 1.5× | 0 | 549 | 1.2 | 5.3 | 74.5 | 0.4 | 0.36 |
| 1.5× | 60 | 359 | 1.7 | 5.4 | 78.8 | 9.2 | 0.84 |
| 2× | 0 | 681 | 1.0 | 9.5 | 89.4 | 0.4 | 0.73 |
| 2× | 60 | 444 | 1.4 | 10.6 | 91.7 | 10.6 | 2.25 |

## Tablo 6. Yol kapatma (P2, kapatma simülasyon boyunca sürer)

| Kapalı ana cadde | İlk varış (dk) | Hedefte (%) | Yeni rotaya geçen araç (koşu başına) |
| --- | --- | --- | --- |
| 0 | 6.72 ± 1.85 | 85.79 | 0.0 |
| 2 | 6.73 ± 1.85 | 85.74 | 0.3 |
| 4 | 7.15 ± 1.75 | 78.54 | 1.6 |
| 8 | 7.20 ± 1.83 | 78.34 | 2.5 |

## Tablo 7. Rota algoritmaları (300 rastgele çift, 962 düğüm)

| Algoritma | Genişletilen düğüm | Süre (ms) | Süre / optimal (ort.) | En kötü oran | Bellek (KB) |
| --- | --- | --- | --- | --- | --- |
| Dijkstra | 447 | 2.383 | 1.000 | 1.00 | 95.6 |
| A* | 367 | 2.289 | 1.000 | 1.00 | 66.2 |
| Greedy | 95 | 0.503 | 1.363 | 2.73 | 16.3 |
