# Embalses España

Web con el nivel de los embalses de España por cuencas hidrográficas y comunidades autónomas.
Publicada en https://embalsesespana.es. Es una página estática (un solo `index.html`) y se
actualiza sola cada semana con el Boletín Hidrológico del MITECO.

## Cómo funciona

- `index.html`: la página completa (mapa, gráficos y datos). No necesita ninguna librería.
- `scripts/generar.py`: descarga `BD-Embalses.zip` del MITECO, calcula el último boletín y reescribe
  los datos incrustados en `index.html` y los ficheros de `data/`.
- `.github/workflows/actualizar.yml`: ejecuta el script martes, miércoles y jueves y publica el
  cambio solo si hay un boletín nuevo.
- `data/datos.json`: el boletín más reciente. La página lo vuelve a pedir al abrirse, así que una
  copia antigua en la caché del navegador también se actualiza.
- `data/ccaa.json`: comunidad autónoma de cada embalse (dato fijo; solo cambia si hay embalses nuevos).

## Probar en local

```bash
pip install access-parser
python3 scripts/generar.py          # actualiza index.html y data/
python3 -m http.server 8000         # abre http://localhost:8000
```

## Fuentes y licencias

- Elementos originales (selección y presentación de la información, diseño y textos): © 2026 apemartin-lab,
  todos los derechos reservados. Elaborada con asistencia de inteligencia artificial, bajo la dirección y selección
  de su autor (ver `LICENSE`).
- Datos: Boletín Hidrológico y Inventario de Presas y Embalses del MITECO, reutilizados según su aviso legal y la
  Ley 37/2007. Elaboración propia; no es una publicación oficial ni cuenta con el respaldo del MITECO.
- Límites autonómicos: obra derivada de datos del IGN, CC BY 4.0 ign.es, procesados con es-atlas (MIT).
- Costa: Natural Earth (dominio público). Tipografía: Barlow y Barlow Condensed (SIL OFL 1.1).
- Detalle y textos de licencia en `THIRD-PARTY-NOTICES.md` y `licenses/`.
