# -*- coding: utf-8 -*-
"""Conversion de documentos e imagenes a Markdown, todo en local.

- Word, Excel y PDF con texto: MarkItDown (MIT).
- Imagenes y PDF escaneados: OCR con RapidOCR (Apache-2.0) sobre ONNX Runtime,
  en CPU. Los modelos se descargan una sola vez, durante la instalacion.

Ninguna de las dos rutas hace llamadas de red al convertir.
"""

from __future__ import annotations

from pathlib import Path

# Formatos de imagen que sabe abrir el OCR.
EXT_OCR = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}

# Por debajo de esta confianza el texto reconocido suele ser ruido.
CONFIANZA_MINIMA = 0.5
# Una pagina de PDF con menos caracteres que esto se considera escaneada.
MIN_CARACTERES_PAGINA = 25
# Resolucion al convertir una pagina de PDF en imagen (2 = ~144 ppp).
ESCALA_PDF = 2.0
# Una imagen dentro de una pagina con texto se pasa por OCR si ocupa al menos
# esta fraccion de la pagina (deja fuera logotipos e iconos).
FRACCION_IMAGEN = 0.10


class SinTexto(Exception):
    """El documento no contiene texto, ni extraible ni reconocible por OCR."""


class Protegido(Exception):
    """PDF con contrasena de apertura: no se puede leer, y por tanto tampoco
    anonimizar. Nunca se entrega el original."""

    def __init__(self) -> None:
        super().__init__(
            "el PDF esta protegido con contrasena y no se puede anonimizar. Abrelo con tu "
            "lector de PDF, guarda una copia sin contrasena (o imprimelo a PDF) y pide esa copia.")


# --------------------------------------------------------------------------- #
# OCR
# --------------------------------------------------------------------------- #

_motor_ocr = None


def _ocr():
    global _motor_ocr
    if _motor_ocr is None:
        from rapidocr import RapidOCR
        _motor_ocr = RapidOCR(params={"Global.log_level": "error"})
    return _motor_ocr


def _componer(cajas, textos, confianzas) -> str:
    """Ordena los fragmentos reconocidos en lineas y parrafos de lectura."""
    piezas = []
    for caja, texto, confianza in zip(cajas, textos, confianzas):
        if not texto or not texto.strip() or confianza < CONFIANZA_MINIMA:
            continue
        xs, ys = [p[0] for p in caja], [p[1] for p in caja]
        piezas.append({"x": min(xs), "arriba": min(ys), "abajo": max(ys),
                       "centro": (min(ys) + max(ys)) / 2, "texto": texto.strip()})
    if not piezas:
        return ""

    piezas.sort(key=lambda p: p["centro"])
    lineas: list[list[dict]] = []
    for pieza in piezas:
        ultima = lineas[-1] if lineas else None
        alto = pieza["abajo"] - pieza["arriba"]
        # Misma linea si su centro cae dentro de la altura de la linea actual.
        if ultima and abs(pieza["centro"] - ultima[0]["centro"]) < 0.6 * max(
                alto, ultima[0]["abajo"] - ultima[0]["arriba"]):
            ultima.append(pieza)
        else:
            lineas.append([pieza])

    salida: list[str] = []
    previa = None
    for linea in lineas:
        linea.sort(key=lambda p: p["x"])
        arriba = min(p["arriba"] for p in linea)
        abajo = max(p["abajo"] for p in linea)
        # Un hueco vertical mayor que una linea separa parrafos.
        if previa is not None and arriba - previa > 0.9 * (abajo - arriba):
            salida.append("")
        salida.append("  ".join(p["texto"] for p in linea))
        previa = abajo
    return "\n".join(salida)


def _leido(resultado) -> tuple[str, int, float]:
    """(texto, caracteres fiables, fraccion de cajas verticales)."""
    if resultado is None or not getattr(resultado, "txts", None):
        return "", 0, 0.0
    fiables = sum(len(t) for t, s in zip(resultado.txts, resultado.scores) if s >= CONFIANZA_MINIMA)
    verticales = 0
    for caja in resultado.boxes:
        xs, ys = [p[0] for p in caja], [p[1] for p in caja]
        if (max(ys) - min(ys)) > 1.5 * (max(xs) - min(xs)):
            verticales += 1
    return (_componer(resultado.boxes, resultado.txts, resultado.scores), fiables,
            verticales / len(resultado.boxes))


def ocr_imagen(imagen) -> str:
    """Texto de una imagen (ruta o imagen PIL). Cadena vacia si no hay texto.

    Si la imagen parece girada 90 grados (muchas cajas de texto verticales, o
    casi nada legible), se prueba tambien girada a cada lado y se queda la
    lectura con mas texto fiable. El motor de OCR solo endereza 180 grados."""
    texto, fiables, verticales = _leido(_ocr()(imagen))
    if verticales < 0.3 and fiables >= 40:
        return texto
    from PIL import Image
    original = Image.open(imagen) if isinstance(imagen, (str, Path)) else imagen
    original = original.convert("RGB")
    for angulo in (90, 270):
        otro, otros_fiables, _ = _leido(_ocr()(original.rotate(angulo, expand=True)))
        if otros_fiables > fiables * 1.2:
            texto, fiables = otro, otros_fiables
    return texto


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #

def _paginas_escaneadas(fichero: Path) -> tuple[list[int], int]:
    """Indices de las paginas sin capa de texto, y numero total de paginas."""
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(str(fichero))
    except pdfium.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise Protegido() from None
        raise
    try:
        vacias = []
        for i in range(len(pdf)):
            capa = pdf[i].get_textpage()
            if len(capa.get_text_range().strip()) < MIN_CARACTERES_PAGINA:
                vacias.append(i)
        return vacias, len(pdf)
    finally:
        pdf.close()


def _ocr_paginas(fichero: Path, indices: list[int]) -> str:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(fichero))
    try:
        bloques = []
        for i in indices:
            imagen = pdf[i].render(scale=ESCALA_PDF).to_pil().convert("RGB")
            texto = ocr_imagen(imagen)
            if texto:
                bloques.append(f"## Página {i + 1}\n\n{texto}")
        return "\n\n".join(bloques)
    finally:
        pdf.close()


def _ocr_imagenes(fichero: Path, omitir: list[int]) -> str:
    """Texto de las imagenes grandes de las paginas con texto: tablas pegadas
    como imagen, graficas, capturas. La extraccion de texto no las ve."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    pdf = pdfium.PdfDocument(str(fichero))
    try:
        bloques = []
        for i in range(len(pdf)):
            if i in omitir:
                continue
            pagina = pdf[i]
            ancho, alto = pagina.get_size()
            n = 0
            for objeto in pagina.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
                izq, abajo, der, arriba = objeto.get_bounds()
                if (der - izq) * (arriba - abajo) < FRACCION_IMAGEN * ancho * alto:
                    continue  # logotipos, iconos, firmas pequenas
                try:
                    imagen = objeto.get_bitmap(render=True).to_pil().convert("RGB")
                except Exception:  # noqa: BLE001 - una imagen ilegible no para el resto
                    continue
                texto = ocr_imagen(imagen)
                if texto.strip():
                    n += 1
                    bloques.append(f"## Página {i + 1}, imagen {n}\n\n{texto}")
        return "\n\n".join(bloques)
    finally:
        pdf.close()


def _pdf(fichero: Path) -> tuple[str, bool]:
    escaneadas, total = _paginas_escaneadas(fichero)
    if total and len(escaneadas) == total:
        return _ocr_paginas(fichero, escaneadas), True
    texto = _markitdown(fichero)
    ocr = False
    if escaneadas:  # documento mixto: paginas con texto y paginas escaneadas
        extra = _ocr_paginas(fichero, escaneadas)
        if extra:
            texto += f"\n\n---\n\n# Páginas escaneadas (texto obtenido por OCR)\n\n{extra}"
            ocr = True
    imagenes = _ocr_imagenes(fichero, escaneadas)
    if imagenes:
        texto += f"\n\n---\n\n# Imágenes dentro del PDF (texto obtenido por OCR)\n\n{imagenes}"
        ocr = True
    return texto, ocr


# --------------------------------------------------------------------------- #

def _markitdown(fichero: Path) -> str:
    from markitdown import MarkItDown

    # enable_plugins=False: sin extensiones de terceros. No se le pasa ningun
    # cliente de LLM, asi que no puede hacer ninguna llamada de red.
    return (MarkItDown(enable_plugins=False).convert(str(fichero)).text_content or "").strip()


def a_markdown(fichero: Path) -> tuple[str, bool]:
    """Devuelve (markdown, se_uso_ocr)."""
    sufijo = fichero.suffix.lower()
    if sufijo in EXT_OCR:
        texto, ocr = ocr_imagen(str(fichero)), True
    elif sufijo == ".pdf":
        texto, ocr = _pdf(fichero)
    else:
        texto, ocr = _markitdown(fichero), False

    if len(texto.strip()) < 3:
        raise SinTexto(f"'{fichero.name}' no contiene texto"
                       f"{' reconocible' if ocr else ' extraible'}.")
    return texto.strip() + "\n", ocr


def leer_texto(fichero: Path) -> str:
    datos = fichero.read_bytes()
    for codificacion in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return datos.decode(codificacion)
        except UnicodeError:
            continue
    return datos.decode("utf-8", errors="replace")
