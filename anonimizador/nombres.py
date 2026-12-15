# -*- coding: utf-8 -*-
"""Datos personales en NOMBRES de fichero y de carpeta.

"Plan_Juan_Perez_2024.docx" lleva el dato mas visible del documento en el
propio nombre, y el mapa no lo encuentra: busca "juan perez" separado por
espacios, y en un nombre las palabras van unidas por "_", "-", "." o en
mayusculas pegadas ("PlanJuanPerez").

Aqui el nombre se parte en palabras conservando sus separadores; se buscan en
el mapa las secuencias de palabras mas largas primero y se cambian por su
identificador: "Plan_PERSONA_1_2024.docx". El camino inverso (de un nombre
con identificadores al fichero real) se resuelve comparando con los nombres
que hay de verdad en la carpeta, porque el original no se puede reconstruir
a partir del valor guardado ("Juan Pérez" no dice que iba con "_").

Solo biblioteca estandar: lo usan los hooks.
"""

from __future__ import annotations

import os
import re

from .mapa import TIPOS_COMPACTOS, Mapa, clave, compacta

_TROZO = re.compile(r"([_\-.\s]*)([^_\-.\s]+)")
# Cambios de minuscula a mayuscula ("PlanJuan") y entre letras y cifras
# ("Perez2024"): separadores vacios.
_PEGADO = re.compile(r"(?<=[a-záéíóúüñ])(?=[A-ZÁÉÍÓÚÜÑ])|(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])")
_MAX_PALABRAS = 6


def trocear(tronco: str) -> list[tuple[str, str]]:
    """[(separador previo, palabra), ...]. Unir todo devuelve el tronco; un
    separador final queda como ultima pieza con la palabra vacia."""
    salida: list[tuple[str, str]] = []
    pos = 0
    for m in _TROZO.finditer(tronco):
        pegadas = _pegadas(m.group(2))
        salida.append((m.group(1), pegadas[0][1]))
        salida.extend(pegadas[1:])
        pos = m.end()
    if pos < len(tronco):
        salida.append((tronco[pos:], ""))
    return salida


def _pegadas(trozo: str) -> list[tuple[str, str]]:
    cortes = [0] + [m.start() for m in _PEGADO.finditer(trozo) if m.start()] + [len(trozo)]
    return [("", trozo[a:b]) for a, b in zip(cortes, cortes[1:]) if trozo[a:b]]


def _partir(nombre: str) -> tuple[str, str]:
    """(tronco, extension). Las carpetas y los ficheros ocultos no tienen."""
    tronco, ext = os.path.splitext(nombre)
    if not tronco or len(ext) > 6 or not ext[1:].isalnum():
        return nombre, ""
    return tronco, ext


def espaciado(nombre: str) -> str:
    """Las palabras del nombre separadas por espacios, para el detector:
    "PLAN_JUAN_PEREZ_2024.docx" -> "Plan Juan Perez 2024". Un nombre todo en
    mayusculas se pasa a mayuscula inicial, que es como el reconocedor de
    nombres sabe encontrar personas."""
    return Ocultador(None).para_detector(nombre)


class Ocultador:
    """Sustituye en nombres los datos ya conocidos por el mapa."""

    def __init__(self, mapa: Mapa | None):
        self.claves = dict(mapa.claves) if mapa else {}
        self.compactas: dict[str, str] = {}
        if mapa:
            for k, pseudo in mapa.claves.items():
                if mapa.tipos.get(pseudo) in TIPOS_COMPACTOS:
                    self.compactas.setdefault(compacta(k), pseudo)

    def _buscar(self, palabras: list[str]) -> str | None:
        k = clave(" ".join(palabras))
        pseudo = self.claves.get(k)
        if pseudo is None and any(c.isdigit() for c in k):
            pseudo = self.compactas.get(compacta(k).replace(" ", ""))
        return pseudo

    def tramos(self, tronco: str) -> list[tuple[str, str, str | None]]:
        """[(separador, texto, identificador o None)]: las palabras del
        tronco, con las secuencias conocidas agrupadas (la mas larga gana)."""
        piezas = trocear(tronco)
        salida: list[tuple[str, str, str | None]] = []
        i = 0
        while i < len(piezas):
            sep, palabra = piezas[i]
            hallado = None
            if palabra and self.claves:
                for j in range(min(len(piezas), i + _MAX_PALABRAS), i, -1):
                    tramo = [p for _, p in piezas[i:j]]
                    if all(tramo):
                        pseudo = self._buscar(tramo)
                        if pseudo:
                            hallado = (j, pseudo)
                            break
            if hallado:
                texto = "".join(s + p for s, p in piezas[i:hallado[0]])[len(sep):]
                salida.append((sep, texto, hallado[1]))
                i = hallado[0]
            else:
                salida.append((sep, palabra, None))
                i += 1
        return salida

    def nombre(self, nombre: str) -> str:
        if not self.claves:
            return nombre
        tronco, ext = _partir(nombre)
        salida, pegar = [], False
        for sep, texto, pseudo in self.tramos(tronco):
            # Un identificador pegado a otra palabra ("PlanPERSONA_12024")
            # seria ambiguo: se separa con "_".
            if pseudo:
                salida.append((sep or ("_" if salida else "")) + pseudo)
            else:
                salida.append((sep or ("_" if pegar and texto else "")) + texto)
            pegar = bool(pseudo)
        return "".join(salida) + ext

    def para_detector(self, nombre: str) -> str:
        """Como espaciado(), pero con los datos ya conocidos fuera: si no,
        el detector juntaria "Plan" con un nombre ya registrado y crearia
        otra persona, "Plan Juan Perez". Una coma los separa."""
        tronco, _ = _partir(nombre)
        mayusculas = tronco.isupper()
        partes = []
        for _, texto, pseudo in self.tramos(tronco):
            if pseudo:
                partes.append(",")
            elif texto:
                partes.append(texto.capitalize() if mayusculas else texto)
        return " ".join(partes).replace(" ,", ",").strip(", ")

    def ruta(self, ruta: str) -> str:
        """Cada componente de la ruta por separado; la unidad se conserva."""
        if not self.claves:
            return ruta
        unidad, resto = os.path.splitdrive(ruta)
        partes = re.split(r"([\\/]+)", resto)
        return unidad + "".join(p if re.fullmatch(r"[\\/]*", p) else self.nombre(p)
                                for p in partes)


def ocultar(nombre: str, mapa: Mapa | None) -> str:
    return Ocultador(mapa).nombre(nombre)


def ocultar_ruta(ruta: str, mapa: Mapa | None) -> str:
    return Ocultador(mapa).ruta(ruta)


def resolver(ruta: str, mapa: Mapa | None) -> str | None:
    """Ruta real de una ruta escrita con identificadores, tal como la muestra
    un listado ("C:/Clientes/PERSONA_1/Plan_PERSONA_1.docx"). Recorre los
    componentes y en cada carpeta busca la entrada cuyo nombre oculto
    coincide. None si no hay ninguna (o hay varias: ambiguo)."""
    if mapa is None or not re.search(r"[A-Z]+_\d+", ruta):
        return None
    ocultador = Ocultador(mapa)
    unidad, resto = os.path.splitdrive(os.path.abspath(ruta))
    partes = [p for p in re.split(r"[\\/]+", resto) if p]
    actual = unidad + os.sep
    for parte in partes:
        candidata = os.path.join(actual, parte)
        if os.path.exists(candidata):
            actual = candidata
            continue
        try:
            entradas = os.listdir(actual)
        except OSError:
            return None
        iguales = [e for e in entradas
                   if ocultador.nombre(e).casefold() == parte.casefold()]
        if len(iguales) != 1:
            return None
        actual = os.path.join(actual, iguales[0])
    return actual
