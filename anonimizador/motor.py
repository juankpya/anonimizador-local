# -*- coding: utf-8 -*-
"""Motor de deteccion: Presidio + spaCy, en local.

AVISO: la deteccion es probabilistica. Reduce mucho la exposicion de datos
personales, pero no garantiza que no se escape ninguno.
"""

from __future__ import annotations

import re

from .mapa import LONGITUD_MINIMA, Mapa, clave

LETRAS_NIF = "TRWAGMYFPDXBNJZSQVHLCKE"


def _solo_alfanum(texto: str) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", texto).upper()


def _nif_valido(texto: str) -> bool:
    t = _solo_alfanum(texto)
    if len(t) == 9 and t[0] in "XYZ":
        t = str("XYZ".index(t[0])) + t[1:]
    return len(t) == 9 and t[:8].isdigit() and LETRAS_NIF[int(t[:8]) % 23] == t[8]


def _iban_valido(texto: str) -> bool:
    t = _solo_alfanum(texto)
    if len(t) < 15:
        return False
    numero = "".join(str(int(c, 36)) for c in t[4:] + t[:4])
    return int(numero) % 97 == 1


def _telefono_valido(texto: str) -> bool:
    cifras = re.sub(r"\D", "", texto)
    for prefijo in ("0034", "34"):
        if len(cifras) > 9 and cifras.startswith(prefijo):
            cifras = cifras[len(prefijo):]
    return len(cifras) == 9 and cifras[0] in "6789"


def _reconocedores_es(idioma: str) -> list:
    """Formatos espanoles que los reconocedores de Presidio no cubren:
    - telefonos sin prefijo internacional (Presidio no trae la region ES);
    - IBAN con espacios seguido de una palabra (el patron de Presidio se traga
      las primeras letras como un grupo final y la validacion falla);
    - NIF/NIE con puntos, espacios o en minusculas.
    Todos validan el digito de control o la longitud, para no confundir
    importes, referencias o codigos postales."""
    from presidio_analyzer import Pattern, PatternRecognizer

    class Validado(PatternRecognizer):
        def __init__(self, validar, **kw):
            super().__init__(supported_language=idioma, **kw)
            self._validar = validar

        def validate_result(self, pattern_text: str):
            return self._validar(pattern_text)

    separador = r"[ \t.\-]?"
    return [
        Validado(_telefono_valido, supported_entity="PHONE_NUMBER", name="TelefonoES",
                 # Solo se exige que no haya cifras pegadas: el OCR une a veces el
                 # numero con la palabra vecina ("699487221Correo").
                 patterns=[Pattern("telefono_es_prefijo",
                                   r"(?:\+\s?34|\(\+?34\)|(?<!\d)0034)[ .\-]?"
                                   r"[6789](?:" + separador + r"\d){8}(?!\d)", 0.6),
                           Pattern("telefono_es",
                                   r"(?<![\d+])[6789](?:" + separador + r"\d){8}(?!\d)", 0.6)],
                 context=["telefono", "teléfono", "tel", "movil", "móvil", "llamar", "contacto"]),
        Validado(_iban_valido, supported_entity="IBAN_CODE", name="IbanES",
                 patterns=[Pattern("iban_es", r"(?<!\w)ES\d{2}(?:[ \-]?\d{4}){5}(?!\w)", 0.6)]),
        Validado(_nif_valido, supported_entity="ES_NIF", name="NifES",
                 patterns=[Pattern("nif_es", r"(?<![\w.])(?:\d{1,2}\.\d{3}\.\d{3}|\d{8})"
                                             r"[ \-]?[A-Z](?!\w)", 0.6)]),
        Validado(_nif_valido, supported_entity="ES_NIE", name="NieES",
                 patterns=[Pattern("nie_es", r"(?<!\w)[XYZ][ \-]?\d{7}[ \-]?[A-Z](?!\w)", 0.6)]),
    ]


def crear_analizador(idioma: str, modelo: str):
    """AnalyzerEngine con spaCy local (patron de la documentacion de Presidio)."""
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider

    motor_nlp = NlpEngineProvider(nlp_configuration={
        "nlp_engine_name": "spacy",
        "models": [{"lang_code": idioma, "model_name": modelo}],
    }).create_engine()
    analizador = AnalyzerEngine(nlp_engine=motor_nlp, supported_languages=[idioma])
    if idioma == "es":
        for r in _reconocedores_es(idioma):
            analizador.registry.add_recognizer(r)
    return analizador


# Marcas de Markdown que el reconocedor de nombres arrastra dentro de la entidad.
_BORDES = " \t*_|#>`[]()\"'“”«».,;:"

# Tipos que salen del reconocedor estadistico (los demas son patrones exactos).
_TIPOS_NER = {"PERSON", "LOCATION", "NRP"}

# Separadores que una entidad de nombre no debe cruzar: celdas de CSV o de
# tabla, tabuladores, y el doble espacio con el que el OCR une columnas.
_CORTES = re.compile(r"[;|\t]|\s{2,}")

# Un apellido mas pegado al nombre detectado: "Maria Jose Ibanez" + " Pena".
_APELLIDO_MAS = re.compile(
    r"^((?:\s+(?:de|del|la|las|los|y))*\s+[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+(?:-[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+)?)"
    r"(?![\w:])")

# Formularios y documentos de identidad: una linea-etiqueta y, debajo, el valor
# en mayusculas ("APELLIDOS" / "GARCIA LOPEZ"). El reconocedor de nombres
# apenas reconoce texto todo en mayusculas.
_ETIQUETA_NOMBRE = re.compile(r"(?i)(apellido|nombre|surname|name|cognome|nome\b|titular)")
_VALOR_MAYUSCULAS = re.compile(r"^[A-ZÁÉÍÓÚÑÜÇ][A-ZÁÉÍÓÚÑÜÇ'\- ]{1,48}$")
_OTRAS_ETIQUETAS = {
    "NACIONALIDAD", "NATIONALITY", "SEXO", "SEX", "FECHA", "DATE", "LUGAR", "PLACE", "DOMICILIO",
    "DIRECCION", "DIRECCIÓN", "DNI", "NIF", "NIE", "DOCUMENTO", "DOCUMENT", "NACIMIENTO", "BIRTH",
    "FIRMA", "SIGNATURE", "CONDICION", "CONDICIÓN", "CIUDADANA", "CIUDADANO", "HOMBRE", "MUJER",
    "VALIDEZ", "EXPEDICION", "EXPEDICIÓN", "CADUCIDAD", "SCADENZA", "EXPIRY", "EMISSIONE", "ISSUING",
    "CITTADINANZA", "SESSO", "STATURA", "HEIGHT", "COMUNE", "MUNICIPALITY", "NUMERO", "NÚMERO",
    "SOCIO", "EQUIPO", "NACIMENTO", "LUOGO", "DATA",
}

# Tratamientos y tipos de via que convierten en dato lo que venga detras
# ("Sra. Paz", "Calle del Almendro"), aunque sea una palabra comun.
_VIAS = (r"(?:calle|c/|avenida|avda|av|plaza|pza|paseo|camino|carretera|ronda|travesía"
         r"|travesia|urbanización|urbanizacion|urb|barrio|glorieta|pasaje|callejón|callejon)\.?")
_TRATAMIENTO = re.compile(
    r"(?i)(?:\b(?:sr|sra|srta|dr|dra|don|doña|dña|d\.ª)\.?\s+"
    rf"|\b{_VIAS}(?:\s+(?:de|del|de la|de los|de las|la|las|los|el))?\s+)$")
_VIA_DENTRO = re.compile(rf"(?i)^{_VIAS}(?:\s|$)")

# Palabras de enlace dentro de un nombre: no identifican a nadie.
_CONECTORES = {"de", "del", "la", "las", "los", "el", "y", "e", "i", "con", "al", "a",
               "en", "sin", "por", "para", "o", "u", "da", "das", "do", "dos", "di", "van", "von"}

# Siglas con terminacion en minuscula ("FODMAPs", "ONGs"): no son nombres
# aunque el modelo no las conozca. Los apellidos con mayuscula interior
# ("McDonald", "DeLuca") no encajan: llevan minuscula entre las mayusculas.
_SIGLA = re.compile(r"[A-ZÁÉÍÓÚÑ]{2,}[a-záéíóúñ]{1,2}")

# Palabras que pueden ir pegadas a un nombre sin formar parte de el
# ("Informe Perez, Juan", "Dra. Ana Gil Molero").
_NO_APELLIDO = {"informe", "plan", "planificacion", "planificación", "paciente", "cliente",
                "clienta", "nombre", "apellidos", "apellido", "titular", "hola", "estimado",
                "estimada", "querido", "querida", "atentamente", "firmado", "fdo", "att",
                "sr", "sra", "srta", "dr", "dra", "don", "doña", "dña", "consulta", "visita",
                "dietista", "nutricionista", "doctor", "doctora", "factura", "contrato", "recibo"}

# Zona de lectura mecanica (MRZ) de pasaportes y documentos de identidad.
_MRZ = re.compile(r"^[A-Z0-9<]{28,44}$")

# Fechas completas (dia, mes y anio). Solo se sustituyen las de nacimiento:
# las de visitas, planes o facturas son utiles para trabajar y no identifican.
_MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
          "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
          "noviembre": 11, "diciembre": 12}
_FECHA = re.compile(
    r"(?<![\d/.\-])(?:"
    r"(?P<d>\d{1,2})\s?(?P<s>[/.\-])\s?(?P<m>\d{1,2})\s?(?P=s)\s?(?P<a>\d{4}|\d{2})"
    r"|(?P<a2>\d{4})-(?P<m2>\d{1,2})-(?P<d2>\d{1,2})"
    r"|(?P<d3>\d{1,2})\s+de\s+(?P<m3>" + "|".join(_MESES) + r")\s+(?:de|del)\s+(?P<a3>\d{4})"
    r")(?!\d)(?![/.\-]\d)", re.IGNORECASE)
# Contexto de nacimiento en la misma linea o en las dos anteriores (la
# cabecera de una tabla).
_NACIMIENTO = re.compile(r"(?i)nacim|\bnaci[dó]|\bf(?:ec(?:ha)?)?\.?\s?(?:de\s)?nac\b|\bnac\.|\bdob\b"
                         r"|birth|\bborn\b|cumpleaños")
# Sin contexto, una fecha de hace tantos anios o mas es casi siempre de
# nacimiento (en el primer uso real iba sola bajo el nombre del paciente).
ANIOS_NACIMIENTO = 14


class Detector:
    """Analiza texto y registra lo que encuentra en el mapa del proyecto."""

    def __init__(self, analizador, mapa: Mapa, cfg: dict):
        self.analizador = analizador
        self.mapa = mapa
        self.idioma = cfg["idioma"]
        self.entidades = cfg["entidades"]
        self.umbral = float(cfg["umbral"])
        self.permitidos = {p.casefold() for p in cfg.get("permitidos", [])}
        self.terminos = [
            re.compile(r"(?i)(?<!\w)" + re.escape(t.strip()) + r"(?!\w)")
            for t in cfg.get("terminos", []) if t.strip()
        ]
        self.detecciones: list[dict] = []
        self.vectores = self._vectores()
        self._comunes: dict[str, bool] = {}
        self._olvidar_comunes()

    def _olvidar_comunes(self) -> None:
        """Mapas anteriores a la 0.7 guardan como persona o lugar palabras
        comunes ("Avena", "Wok"), y el mapa las sustituye en TODOS los textos
        del proyecto. Se dejan de sustituir: se quitan sus claves y se
        conserva el valor real, para poder seguir revelando los textos ya
        generados con ese identificador."""
        if self.vectores is None:
            return
        por_pseudo: dict[str, list[str]] = {}
        for k, pseudo in self.mapa.claves.items():
            por_pseudo.setdefault(pseudo, []).append(k)
        for pseudo, claves in por_pseudo.items():
            real = self.mapa.reales.get(pseudo, "")
            if self.mapa.tipos.get(pseudo) not in _TIPOS_NER or not real:
                continue
            palabras = [p for p in re.split(r"[\s\-]+", real) if p.strip(_BORDES)]
            if (not palabras or not all(self._palabra_comun(p) for p in palabras)
                    or _VIA_DENTRO.match(real.strip(_BORDES))
                    or re.match(r"(?i)(sr|sra|srta|dr|dra|don|doña|dña)\b", real.strip(_BORDES))):
                continue
            conocidos = self._nombres_conocidos(excluir=pseudo)
            if any(clave(p.strip(_BORDES)) in conocidos for p in palabras):
                continue
            for k in claves:
                del self.mapa.claves[k]
            self.mapa._patron_sustituir = None

    def _vectores(self):
        """Tabla de vectores del modelo de spaCy, cuyas filas van ordenadas por
        frecuencia. None si el modelo no tiene (los pequenos)."""
        try:
            nlp = self.analizador.nlp_engine.nlp[self.idioma]
            vectores = nlp.vocab.vectors
            return (nlp.vocab.strings, vectores) if vectores.shape[0] else None
        except (AttributeError, KeyError, TypeError):
            return None

    def _palabra_comun(self, palabra: str) -> bool:
        """Si una palabra es vocabulario comun y no un nombre propio: en el
        corpus del modelo aparece mas en minuscula ("avena", "toma") que con
        mayuscula inicial. Con los nombres y apellidos pasa al reves ("Lucia",
        "Lopez"). Una palabra que el modelo no conoce cuenta como nombre."""
        palabra = palabra.strip(_BORDES + "'’-")
        if not palabra or not palabra.isalpha():
            return False
        if _SIGLA.fullmatch(palabra):
            return True
        minus = palabra.casefold()
        if minus not in self._comunes:
            cadenas, vectores = self.vectores

            def fila(forma: str) -> int | None:
                try:
                    return vectores.find(key=cadenas.add(forma))
                except KeyError:
                    return None

            minuscula, mayuscula = fila(minus), fila(minus[:1].upper() + minus[1:])
            minuscula = None if minuscula is None or minuscula < 0 else minuscula
            mayuscula = None if mayuscula is None or mayuscula < 0 else mayuscula
            self._comunes[minus] = minuscula is not None and (mayuscula is None
                                                             or minuscula < mayuscula)
        return self._comunes[minus]

    def _vocabulario_comun(self, linea: str, inicio: int, literal: str) -> bool:
        """Si una supuesta persona o lugar del reconocedor estadistico es en
        realidad vocabulario comun ("Porridge", "Curcuma y Jengibre", "Dudas").
        Se conserva como dato si va tras un tratamiento ("Sra. Paz") o si sus
        palabras forman parte de un nombre ya registrado ("Luz" de "Luz Marin")."""
        if self.vectores is None:
            return False
        palabras = [p for p in re.split(r"[\s\-]+", literal) if p.strip(_BORDES)]
        if not palabras or not all(self._palabra_comun(p) for p in palabras):
            return False
        if _TRATAMIENTO.search(linea[:inicio]) or _VIA_DENTRO.match(literal.strip(_BORDES)):
            return False
        conocidas = self._nombres_conocidos()
        return not any(clave(p.strip(_BORDES)) in conocidas for p in palabras)

    def _nombres_conocidos(self, excluir: str | None = None) -> set[str]:
        """Palabras (en forma canonica) de los nombres completos ya
        registrados: "luz" y "marin" de "Luz Marin". Sin conectores ("y",
        "de"), que no identifican a nadie, ni entradas que son todo
        vocabulario comun (un "Curcuma y Jengibre" antiguo no protege nada)."""
        salida: set[str] = set()
        for k, pseudo in self.mapa.claves.items():
            if pseudo == excluir or self.mapa.tipos.get(pseudo) != "PERSON" or " " not in k:
                continue
            real = self.mapa.reales.get(pseudo, k)
            palabras = [p.strip(_BORDES) for p in re.split(r"[\s\-]+", real) if p.strip(_BORDES)]
            if all(self._palabra_comun(p) for p in palabras):
                continue
            # Una palabra comun escrita en minuscula no es parte del nombre:
            # "calabacin" en "Ana Gil calabacin" (entidad alargada de mas).
            # Con mayuscula si lo es: "Luz" en "Luz Marin".
            salida.update(clave(p) for p in palabras
                          if clave(p) not in _CONECTORES
                          and (p[:1].isupper() or not self._palabra_comun(p)))
        return salida

    def observar(self, texto: str, procedencia: str = "cuerpo") -> None:
        """Se analiza LINEA A LINEA a proposito: con el bloque entero el
        reconocedor produce entidades que cruzan el salto de linea ("Maria
        Lopez\\nNIF" como una sola persona) y se traga la etiqueta siguiente.
        El contexto que usan los reconocedores ("NIF:", "Cuenta:") vive en la
        misma linea, asi que no se pierde nada relevante."""
        lineas = texto.splitlines()
        for linea in lineas:
            if not linea.strip():
                continue
            for r in self.analizador.analyze(text=linea, language=self.idioma,
                                             entities=self.entidades,
                                             score_threshold=self.umbral):
                if r.entity_type in _TIPOS_NER:
                    self._nombre(linea, r, procedencia)
                else:
                    self._registrar(linea[r.start:r.end], r.entity_type, r.score, procedencia)
            for patron in self.terminos:
                for m in patron.finditer(linea):
                    self._registrar(m.group(0), "TERMINO_PROPIO", 1.0, procedencia)
        self._formularios(lineas, procedencia)
        self._mrz(lineas, procedencia)
        self._fechas_nacimiento(lineas, procedencia)
        self._apellidos_sueltos(lineas, procedencia)

    def observar_nombre(self, nombre: str) -> None:
        """Nombre de fichero o carpeta: el detector lo ve con espacios y sin los
        datos ya conocidos; despues se buscan apellidos sueltos entre ellos."""
        from . import nombres
        self.observar(nombres.Ocultador(self.mapa).para_detector(nombre), "nombre de fichero")
        self._apellidos_sueltos([nombres.espaciado(nombre)], "nombre de fichero")

    # -- nombres -------------------------------------------------------------- #

    def _apellidos_sueltos(self, lineas: list[str], procedencia: str) -> None:
        """Un apellido que tambien es palabra comun ("Molero", "Herrero") se
        queda fuera del filtro de vocabulario y a la vista, aunque este junto
        a partes del nombre ya conocidas. Tres casos:
          "Juan MOLERO Perez"  entre dos personas conocidas -> nombre completo;
          "Molero Perez, Juan" delante de "Apellido, Nombre" -> los apellidos;
          "Zuriñe Perez"       palabra que el modelo no conoce, pegada a una
                               persona conocida -> parte del nombre."""
        patron = self.mapa._compilar_sustituir()
        if patron is None:
            return

        def apellido(palabra: str) -> bool:
            return (palabra[:1].isupper() and palabra.casefold() not in _NO_APELLIDO
                    and palabra.upper() not in _OTRAS_ETIQUETAS)

        def desconocida(palabra: str) -> bool:
            # Un nombre de pila o apellido que el modelo no conoce como
            # vocabulario ("Itxaso", "Iñigo") junto a una persona conocida.
            return (apellido(palabra) and self.vectores is not None
                    and not self._palabra_comun(palabra) and not palabra.isupper())

        for linea in lineas:
            personas = [(m.start(), m.end()) for m in patron.finditer(linea)
                        if self.mapa.tipos.get(self.mapa.claves.get(clave(m.group(0)))) == "PERSON"]
            for a, b in personas:
                antes = re.search(r"(?<![\w@.])([^\W\d_]{3,})[ \t]+$", linea[:a])
                if antes and desconocida(antes.group(1)):
                    self._registrar(linea[antes.start(1):b], "PERSON", 0.5, procedencia)
                despues = re.match(r"[ \t]+([^\W\d_]{3,})(?![\w@])", linea[b:])
                if despues and desconocida(despues.group(1)):
                    self._registrar(linea[a:b + despues.end(1)], "PERSON", 0.5, procedencia)
            for (a1, b1), (a2, b2) in zip(personas, personas[1:]):
                hueco = linea[b1:a2]
                m = re.fullmatch(r"[ \t_\-]+([^\W\d_]{3,})[ \t_\-]+", hueco)
                if m and apellido(m.group(1)):
                    self._registrar(linea[a1:b2], "PERSON", 0.6, procedencia)
                elif re.fullmatch(r"[ \t]*,[ \t]*", hueco):
                    antes = re.search(r"([^\W\d_]{3,})[ \t]+$", linea[:a1])
                    if antes and apellido(antes.group(1)):
                        self._registrar(linea[antes.start(1):b1], "PERSON", 0.6, procedencia)

    def _nombre(self, linea: str, r, procedencia: str) -> None:
        literal = linea[r.start:r.end]
        # "Arrendataria: Maria Lopez": el reconocedor de nombres toma a menudo
        # la etiqueta (una palabra con mayuscula seguida de dos puntos) por una
        # persona o un lugar. Una etiqueta no es un dato.
        if len(literal.split()) == 1 and linea[r.end:].lstrip(" *_").startswith(":"):
            return
        # Vocabulario comun ("# Plan de", "Porridge"): fuera antes de alargarlo,
        # o "Plan de" + " Lucia" taparia el principio de "Lucia Martin Sanz"
        # y dejaria los apellidos a la vista.
        if self._vocabulario_comun(linea, r.start, literal):
            return
        if r.entity_type == "PERSON":
            # El reconocedor a veces se deja el ultimo apellido.
            extra = _APELLIDO_MAS.match(linea[r.end:])
            if extra and not _CORTES.search(extra.group(1)):
                literal += extra.group(1)
        piezas = _CORTES.split(literal)
        for i, pieza in enumerate(piezas):
            # Dentro de cada pieza, nada a partir de la primera palabra con
            # cifras o arroba: eso es otro dato (un NIF, un correo...).
            palabras = []
            for palabra in pieza.split():
                if re.search(r"[\d@]", palabra):
                    break
                palabras.append(palabra)
            pieza = " ".join(palabras)
            # En una tabla, la primera celda de una sola palabra suele ser la
            # etiqueta ("Titular | Maria Lopez").
            if len(piezas) > 1 and i == 0 and len(pieza.split()) == 1:
                continue
            # Y la ultima, si es una sola palabra seguida de ":", otra etiqueta
            # que el OCR ha pegado ("Juan Perez  Asunto: ...").
            if (len(piezas) > 1 and i == len(piezas) - 1 and len(pieza.split()) == 1
                    and linea[r.end:].lstrip(" *_").startswith(":")):
                continue
            if pieza and not self._vocabulario_comun(linea, r.start, pieza):
                self._registrar(pieza, r.entity_type, r.score, procedencia)

    def _formularios(self, lineas: list[str], procedencia: str) -> None:
        limpias = [l.strip().strip(_BORDES) for l in lineas]
        for i, etiqueta in enumerate(limpias):
            if not etiqueta or len(etiqueta) > 32 or not _ETIQUETA_NOMBRE.search(etiqueta):
                continue
            # El valor, en la misma linea tras ":" o en las lineas siguientes
            # (los apellidos ocupan a veces dos).
            candidatos = []
            if ":" in lineas[i]:
                candidatos.append(lineas[i].split(":", 1)[1].strip().strip(_BORDES))
            candidatos += [l for l in limpias[i + 1:i + 3] if l]
            for n, valor in enumerate(candidatos):
                palabras = valor.split()
                if (not _VALOR_MAYUSCULAS.match(valor) or not 1 <= len(palabras) <= 4
                        or any(p.strip("'-") in _OTRAS_ETIQUETAS for p in palabras)
                        or _ETIQUETA_NOMBRE.search(valor)):
                    break
                self._registrar(valor, "PERSON", 0.6, procedencia)
                if not re.search(r"(?i)apellido|surname|cognome", etiqueta) or n >= 1:
                    break

    def _mrz(self, lineas: list[str], procedencia: str) -> None:
        for linea in lineas:
            compacta = linea.replace(" ", "")
            if not _MRZ.match(compacta) or compacta.count("<") < 4:
                continue
            nombres = re.search(r"([A-Z]+(?:<[A-Z]+)*<<[A-Z]+(?:<[A-Z]+)*)", compacta)
            if nombres and not re.search(r"\d", compacta):
                self._registrar(nombres.group(1), "PERSON", 0.9, procedencia)
            else:
                # Lineas con numero de documento, fechas y nacionalidad.
                self._registrar(compacta.rstrip("<"), "MRZ", 0.9, procedencia)

    def _fechas_nacimiento(self, lineas: list[str], procedencia: str) -> None:
        """Fechas de nacimiento: con contexto ("Fecha de nacimiento", "nacida
        el") o, sin el, si son de hace ANIOS_NACIMIENTO anios o mas. Coste: una
        fecha antigua de otro tipo (la de una escritura) tambien se sustituye."""
        import datetime
        hoy = datetime.date.today()
        previas: list[str] = []
        for linea in lineas:
            for m in _FECHA.finditer(linea):
                dia = m.group("d") or m.group("d2") or m.group("d3")
                mes = m.group("m") or m.group("m2") or _MESES.get((m.group("m3") or "").lower())
                anio = m.group("a") or m.group("a2") or m.group("a3")
                anio_n = int(anio)
                if len(anio) == 2:
                    anio_n += 1900 if anio_n > hoy.year % 100 else 2000
                try:
                    fecha = datetime.date(anio_n, int(mes), int(dia))
                except ValueError:
                    continue
                if fecha > hoy or fecha.year < 1900:
                    continue
                antes = linea[:m.start()]
                # Con etiqueta propia ("Fecha de visita: ...") no cuenta la
                # linea anterior, aunque sea "Fecha de nacimiento: ...".
                propia = re.search(r"[^\W\d_]{3,}\s*\**\s*:", antes)
                contexto = _NACIMIENTO.search(antes) or (
                    not propia and any(_NACIMIENTO.search(p) for p in previas))
                if contexto or fecha.year <= hoy.year - ANIOS_NACIMIENTO:
                    self._registrar(m.group(0), "DATE_TIME", 0.6, procedencia)
            if linea.strip():
                previas = (previas + [linea])[-2:]

    # -- registro ------------------------------------------------------------- #

    def _registrar(self, literal: str, tipo: str, confianza: float, procedencia: str) -> None:
        literal = literal.strip(_BORDES)
        if len(literal) < LONGITUD_MINIMA or literal.casefold() in self.permitidos:
            return
        pseudo = self.mapa.registrar(literal, tipo)
        if pseudo:
            self.detecciones.append({
                "pseudonimo": pseudo, "tipo": tipo,
                "confianza": round(float(confianza), 3),
                "original": literal, "procedencia": procedencia,
            })
