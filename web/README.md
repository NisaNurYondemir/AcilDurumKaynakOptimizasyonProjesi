# Acil Dispatch arayüzü

React + TypeScript + Vite + MapLibre ile yazılmış, telefona kurulabilen (PWA) arayüz.

- **Simülasyon:** harita üzerinde istasyonlar, olaylar ve hareket eden araçlar; oynat/duraklat, 10×–300× hız, zaman çubuğu, olay günlüğü, olay ayrıntısı.
- **Karşılaştır:** aynı tohumlarda politikaların metrikleri (ortalama ± %95 GA), eşleştirilmiş Wilcoxon testi, iki politikanın yan yana senkron oynatılması.
- **Ayarlar:** senaryo, politika, tohum; canlı modda çağrı yoğunluğu, süre ve istasyon başına araç sayısı.

## İki çalışma modu

| Mod | Ne zaman | Nasıl |
| --- | --- | --- |
| Canlı | Python API çalışıyorsa | Her ayar değişikliği sunucuda yeni simülasyon koşar |
| Demo | API yoksa (ör. GitHub Pages) | `public/data/` altındaki önceden hesaplanmış kayıtlar oynatılır |

Arayüz açılışta `/api/health` adresini dener, cevap yoksa demo moduna geçer.

## Geliştirme

```bash
# depo kökünde
pip install -e .[web]
uvicorn acil_dispatch.web.api:app --port 8000

# başka bir terminalde
cd web
npm install
npm run dev          # http://localhost:5173, /api istekleri 8000'e yönlenir
```

Tek sunucuyla: `npm run build` sonrası `uvicorn acil_dispatch.web.api:app` hem API'yi hem `web/dist`'i sunar.

Demo verisini yerelde üretmek için: `python -m acil_dispatch.web.export --out web/public/data`

## Yayın

`.github/workflows/pages.yml` main'e her push'ta testleri koşar, demo verisini üretir ve siteyi GitHub Pages'e
yayınlar. Depo ayarlarında bir kez **Settings → Pages → Source: GitHub Actions** seçilmelidir.

## Kayıt (trace) biçimi

`acil_dispatch/sim/trace.py` her yolculuğu `[araç, olay, düğüm listesi, varış zamanları]` olarak yazar; arayüz
aracın konumunu iki düğüm arasında doğrusal enterpolasyonla bulur (`src/playback.ts`). Böylece simülasyon
bir kez koşar, oynatma tamamen tarayıcıda ve istenen hızda olur.
