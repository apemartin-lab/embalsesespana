#!/usr/bin/env python3
"""
Genera los datos de embalseses.es a partir del histórico oficial del MITECO.

Descarga BD-Embalses.zip (Boletín Hidrológico: una fila por embalse y semana desde 1988)
y escribe en la carpeta de salida:

  datos.json   boletín más reciente: nivel de cada embalse, de hace un año, media de 10 años,
               cuencas, total nacional y serie semanal (mismo formato compacto que usa la página)
  series.json  nivel semanal de los últimos 10 años para el total, cada cuenca y cada comunidad
  medias.json  media de 10 años de cada embalse por semana del año hidrológico

Después reescribe, dentro de index.html, los bloques incrustados entre marcas
(/*SNAPSHOT_START*/ ... /*SNAPSHOT_END*/ y equivalentes) para que la página abra con los
datos nuevos sin necesidad de red.

Uso:
    pip install access-parser
    python3 scripts/generar.py                 # descarga, genera datos y actualiza index.html
    python3 scripts/generar.py --mdb ruta.mdb  # usa un BD-Embalses.mdb ya descargado
"""
import argparse, io, json, re, sys, tempfile, urllib.request, zipfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
URL = ("https://www.miteco.gob.es/content/dam/miteco/es/agua/temas/evaluacion-de-los-recursos-hidricos/"
       "boletin-hidrologico/Historico-de-embalses/BD-Embalses.zip")
TABLA = "T_Datos Embalses 1988-2026"
DESDE = "2016-10-01"          # inicio de las series (10 años hidrológicos completos + el actual)


# ---------------------------------------------------------------- lectura
def num(s):
    s = str(s).strip()
    if s in ("", "None"):
        return None
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    return float(s)


def leer_mdb(ruta):
    from access_parser import AccessParser
    db = AccessParser(str(ruta))
    nombre = TABLA if TABLA in db.catalog else next(n for n in db.catalog if n.startswith("T_Datos"))
    t = db.parse_table(nombre)
    n = len(t["FECHA"])
    return [(str(t["FECHA"][i])[:10], t["AMBITO_NOMBRE"][i], t["EMBALSE_NOMBRE"][i],
             num(t["AGUA_TOTAL"][i]), num(t["AGUA_ACTUAL"][i]), str(t["ELECTRICO_FLAG"][i]).startswith("1"))
            for i in range(n)]


# ---------------------------------------------------------------- utilidades de fecha
def cercana(fechas_set, objetivo, tol=3):
    """Fecha del boletín más cercana (±3 días) a la fecha objetivo, como hace el MITECO."""
    for d in sorted(range(-tol, tol + 1), key=abs):
        c = (objetivo + timedelta(days=d)).isoformat()
        if c in fechas_set:
            return c
    return None


def hace_anos(d, k):
    try:
        return d.replace(year=d.year - k)
    except ValueError:  # 29 de febrero
        return d.replace(year=d.year - k, day=28)


# ---------------------------------------------------------------- comunidades autónomas
def mk(s):
    """Misma normalización de nombres que usa la página (index.html)."""
    import unicodedata
    t = unicodedata.normalize("NFD", str(s))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower().strip()
    t = re.sub(r",\s*(el|la|los|las|os|as)$", "", t)
    t = re.sub(r"^(el|la|los|las|os|as)\s+", "", t)
    return re.sub(r"[^a-z0-9]", "", t)


def cargar_ccaa():
    j = json.loads((RAIZ / "data" / "ccaa.json").read_text(encoding="utf-8"))
    return j["names"], j["table"]


def comunidad(tabla, nombres, cuenca, embalse, capacidad):
    k0 = mk(cuenca or "") + "/" + mk(embalse)
    k1 = k0 + "#" + str(int(round(capacidad)))
    g = tabla.get(k1) or tabla.get(k0)
    return nombres[g[0]] if g else None


# ---------------------------------------------------------------- cálculo
def agrupar_por_fecha(filas):
    por_fecha = defaultdict(dict)  # fecha -> {(cuenca, embalse): (total, actual, eléctrico)}
    for f, amb, emb, tot, act, el in filas:
        if act is not None and tot:
            por_fecha[f][(amb, emb)] = (tot, act, el)
    return por_fecha


def construir(por_fecha):
    """Boletín más reciente en el formato compacto de la página."""
    fechas = sorted(por_fecha)
    fs = set(fechas)
    ultima = fechas[-1]
    d0 = date.fromisoformat(ultima)
    previa = fechas[-2]
    ant = cercana(fs, hace_anos(d0, 1))
    medias = [c for k in range(1, 11) if (c := cercana(fs, hace_anos(d0, k)))]

    def suma(fecha, claves=None, i=1):
        return sum(v[i] for k, v in por_fecha[fecha].items() if claves is None or k in claves)

    def pct(fecha, claves=None):
        tot = suma(fecha, claves, 0)
        return suma(fecha, claves, 1) / tot * 100 if tot else None

    actual = por_fecha[ultima]
    embalses = []
    for (amb, emb), (tot, act, el) in sorted(actual.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        y = por_fecha[ant].get((amb, emb)) if ant else None
        ms = [por_fecha[c][(amb, emb)][1] for c in medias if (amb, emb) in por_fecha[c]]
        p = por_fecha[previa].get((amb, emb))
        embalses.append({
            "n": emb, "c": amb, "a": act, "t": tot, "p": round(act / tot * 100, 1),
            "s": round(act - p[1], 1) if p else None,
            "y": round(y[1] / y[0] * 100, 1) if y else None,
            "m": round(sum(ms) / len(ms), 1) if len(ms) >= 3 else None,
            "e": el,
        })

    def agrupa(claves):
        a_pct = pct(ant, claves) if ant else None
        m_vals = [pct(c, claves) for c in medias if suma(c, claves, 0)]
        m_pct = sum(m_vals) / len(m_vals) if len(m_vals) >= 3 else None
        return {"a": round(suma(ultima, claves)), "t": round(suma(ultima, claves, 0)),
                "p": round(pct(ultima, claves), 1),
                "y": round(a_pct, 1) if a_pct is not None else None,
                "m10": round(m_pct, 1) if m_pct is not None else None}

    cuencas = []
    for amb in sorted({k[0] for k in actual}):
        claves = {k for k in actual if k[0] == amb}
        g = agrupa(claves); g["n"] = amb; cuencas.append(g)
    nac = agrupa(None)
    nac["s"] = round(suma(ultima) - suma(previa))
    serie = [[f, round(pct(f), 1)] for f in fechas if f >= DESDE]
    return {"fecha": ultima, "fechaAnyo": ant, "nacional": nac, "cuencas": cuencas,
            "embalses": embalses, "serie": serie}


def construir_series(por_fecha, tabla, nombres):
    """Nivel (%) semanal del total, de cada cuenca y de cada comunidad autónoma."""
    fechas = [f for f in sorted(por_fecha) if f >= DESDE]
    pertenece = {}  # (cuenca, embalse) -> comunidad; solo los embalses del último boletín
    for (amb, emb), (tot, act, el) in por_fecha[fechas[-1]].items():
        pertenece[(amb, emb)] = comunidad(tabla, nombres, amb, emb, tot)
    claves = ["all"] + ["cuenca:" + c for c in sorted({k[0] for k in pertenece})] \
             + ["ccaa:" + c for c in sorted({v for v in pertenece.values() if v})]
    g = {k: [] for k in claves}
    for f in fechas:
        acc = defaultdict(lambda: [0.0, 0.0])
        for (amb, emb), (tot, act, el) in por_fecha[f].items():
            if (amb, emb) not in pertenece:
                continue
            for k in ("all", "cuenca:" + amb, "ccaa:" + str(pertenece[(amb, emb)])):
                acc[k][0] += act; acc[k][1] += tot
        for k in claves:
            a = acc.get(k)
            g[k].append(round(a[0] / a[1] * 100, 1) if a and a[1] else None)
    return {"d": fechas, "g": g}


def indice_semana(d):
    """Semana (0-51) del año hidrológico, que empieza el 1 de octubre."""
    y = d.year if d.month >= 10 else d.year - 1
    return y, (d - date(y, 10, 1)).days // 7    # 0-52; la 52 (días 364-365) no se usa


def construir_medias(por_fecha):
    """Media de 10 años de cada embalse por semana del año hidrológico (décimas de hm³)."""
    ultima = date.fromisoformat(max(por_fecha))
    y_act, _ = indice_semana(ultima)
    vigentes = set(por_fecha[max(por_fecha)])   # embalses del último boletín
    acc = {a + "|" + e: [[0.0, 0] for _ in range(52)] for a, e in vigentes}
    for f in sorted(por_fecha):
        d = date.fromisoformat(f)
        y, i = indice_semana(d)
        if not (y_act - 10 <= y <= y_act - 1) or i > 51:
            continue
        for (amb, emb), (tot, act, el) in por_fecha[f].items():
            if (amb, emb) not in vigentes:
                continue
            c = acc[amb + "|" + emb][i]
            c[0] += act; c[1] += 1
    return {k: [round(c[0] / c[1] * 10) if c[1] else None for c in v] for k, v in acc.items()}


# ---------------------------------------------------------------- escritura
def compacto(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def incrustar(html, marca, const, obj):
    patron = rf"/\*{marca}_START\*/.*?/\*{marca}_END\*/"
    nuevo, n = re.subn(patron, lambda m: f"/*{marca}_START*/const {const} = {compacto(obj)};/*{marca}_END*/",
                       html, flags=re.S)
    if n != 1:
        sys.exit(f"No encuentro el bloque {marca} en index.html")
    return nuevo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mdb", help="ruta a un BD-Embalses.mdb ya descargado")
    ap.add_argument("--salida", default=str(RAIZ / "data"), help="carpeta donde escribir datos.json y el resto")
    ap.add_argument("--sin-html", action="store_true", help="no reescribir index.html")
    a = ap.parse_args()
    salida = Path(a.salida)
    with tempfile.TemporaryDirectory() as tmp:
        if a.mdb:
            ruta = a.mdb
        else:
            print("Descargando BD-Embalses.zip ...")
            req = urllib.request.Request(URL, headers={"User-Agent": "embalsesespana.es (actualizacion semanal)"})
            data = urllib.request.urlopen(req, timeout=180).read()
            z = zipfile.ZipFile(io.BytesIO(data)); z.extract("BD-Embalses.mdb", tmp); ruta = Path(tmp) / "BD-Embalses.mdb"
        print("Leyendo la base de datos ...")
        filas = leer_mdb(ruta)
    por_fecha = agrupar_por_fecha(filas)
    nombres, tabla = cargar_ccaa()
    datos = construir(por_fecha)
    series = construir_series(por_fecha, tabla, nombres)
    medias = construir_medias(por_fecha)
    # comprobaciones mínimas antes de publicar
    if len(datos["embalses"]) < 300 or not (10_000 < datos["nacional"]["t"] < 100_000):
        sys.exit("Datos sospechosos (pocos embalses o capacidad fuera de rango): no se publica.")
    salida.mkdir(parents=True, exist_ok=True)
    (salida / "datos.json").write_text(compacto(datos), encoding="utf-8")
    (salida / "series.json").write_text(compacto(series), encoding="utf-8")
    (salida / "medias.json").write_text(compacto(medias), encoding="utf-8")
    if not a.sin_html:
        h = RAIZ / "index.html"
        html = h.read_text(encoding="utf-8")
        html = incrustar(html, "SNAPSHOT", "SNAPSHOT", datos)
        html = incrustar(html, "GS", "GSERIES", series)
        html = incrustar(html, "EMED", "EMED", medias)
        # fecha visible para buscadores y personas, sin esperar a que cargue el script
        html = re.sub(r"<!--FECHA-->.*?<!--/FECHA-->",
                      lambda m: "<!--FECHA-->" + resumen_texto(datos) + "<!--/FECHA-->", html, flags=re.S)
        h.write_text(html, encoding="utf-8")
        (RAIZ / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'  <url><loc>https://embalsesespana.es/</loc><lastmod>{datos["fecha"]}</lastmod>'
            '<changefreq>weekly</changefreq></url>\n</urlset>\n', encoding="utf-8")
    nac = datos["nacional"]
    print(f"Listo: boletín del {datos['fecha']}, {len(datos['embalses'])} embalses, "
          f"{nac['a']} de {nac['t']} hm3 ({nac['p']} %).")


MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_larga(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def es(x, dec=1):
    """Número con formato español: 32.792 y 58,5."""
    s = f"{x:,.{dec}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def resumen_texto(datos):
    n = datos["nacional"]
    s = (f"Boletín del {fecha_larga(datos['fecha'])}: los embalses de España están al {es(n['p'])} % de su capacidad "
         f"({es(n['a'], 0)} de {es(n['t'], 0)} hm³)")
    if n.get("y") is not None:
        s += f"; hace un año estaban al {es(n['y'])} %"
    if n.get("m10") is not None:
        s += f" y la media de los últimos 10 años para estas fechas es del {es(n['m10'])} %"
    return s + "."


if __name__ == "__main__":
    main()
