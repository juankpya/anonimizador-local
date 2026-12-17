# -*- coding: utf-8 -*-
"""PDF cifrados minimos para las pruebas. Solo biblioteca estandar.

Manejador de seguridad estandar de PDF, V=2 R=3, RC4 de 128 bits
(ISO 32000-1, 7.6.3, algoritmos 2, 3, 5). Sirve para comprobar que el
anonimizador no deja pasar el texto de un PDF cifrado y que lee el que solo
lleva contrasena de propietario (restricciones de impresion o copia).
"""

from __future__ import annotations

import hashlib
import struct

_RELLENO = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


def _rc4(clave: bytes, datos: bytes) -> bytes:
    s = list(range(256))
    j = 0
    for i in range(256):
        j = (j + s[i] + clave[i % len(clave)]) % 256
        s[i], s[j] = s[j], s[i]
    i = j = 0
    salida = bytearray()
    for b in datos:
        i = (i + 1) % 256
        j = (j + s[i]) % 256
        s[i], s[j] = s[j], s[i]
        salida.append(b ^ s[(s[i] + s[j]) % 256])
    return bytes(salida)


def _rellenar(contrasena: str) -> bytes:
    return (contrasena.encode("latin-1") + _RELLENO)[:32]


def _valor_o(propietario: str, usuario: str) -> bytes:
    h = hashlib.md5(_rellenar(propietario)).digest()
    for _ in range(50):
        h = hashlib.md5(h).digest()
    datos = _rc4(h, _rellenar(usuario))
    for i in range(1, 20):
        datos = _rc4(bytes(b ^ i for b in h), datos)
    return datos


def _clave(usuario: str, o: bytes, permisos: int, ident: bytes) -> bytes:
    h = hashlib.md5(_rellenar(usuario) + o + struct.pack("<i", permisos) + ident).digest()
    for _ in range(50):
        h = hashlib.md5(h).digest()
    return h


def _valor_u(clave: bytes, ident: bytes) -> bytes:
    datos = _rc4(clave, hashlib.md5(_RELLENO + ident).digest())
    for i in range(1, 20):
        datos = _rc4(bytes(b ^ i for b in clave), datos)
    return datos + bytes(16)


def crear(lineas: list[str], usuario: str = "", propietario: str = "propietario") -> bytes:
    """PDF de una pagina con las lineas dadas, cifrado. Con usuario vacio se
    abre sin contrasena (solo restricciones)."""
    ident = hashlib.md5(("".join(lineas) + usuario).encode("utf-8")).digest()
    permisos = -3904 | 4          # solo imprimir
    o = _valor_o(propietario, usuario)
    clave = _clave(usuario, o, permisos, ident)
    u = _valor_u(clave, ident)

    def cifrar(num: int, datos: bytes) -> bytes:
        k = hashlib.md5(clave + struct.pack("<i", num)[:3] + b"\x00\x00").digest()
        return _rc4(k, datos)

    texto = ["BT /F1 11 Tf 72 720 Td 14 TL"]
    for linea in lineas:
        escapada = linea.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(") \
            .replace(b")", b"\\)")
        texto.append("(" + escapada.decode("latin-1") + ") '")
    texto.append("ET")
    contenido = cifrar(4, "\n".join(texto).encode("latin-1"))

    objetos = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
           b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        4: b"<< /Length " + str(len(contenido)).encode() + b" >>\nstream\n" + contenido
           + b"\nendstream",
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        6: b"<< /Filter /Standard /V 2 /R 3 /Length 128 /P " + str(permisos).encode()
           + b" /O <" + o.hex().encode() + b"> /U <" + u.hex().encode() + b"> >>",
    }
    salida = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    desplazamientos = {}
    for num, cuerpo in objetos.items():
        desplazamientos[num] = len(salida)
        salida += f"{num} 0 obj\n".encode() + cuerpo + b"\nendobj\n"
    xref = len(salida)
    salida += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    for num in sorted(objetos):
        salida += f"{desplazamientos[num]:010d} 00000 n \n".encode()
    salida += (f"trailer\n<< /Size {len(objetos) + 1} /Root 1 0 R /Encrypt 6 0 R "
               f"/ID [<{ident.hex()}> <{ident.hex()}>] >>\nstartxref\n{xref}\n%%EOF\n").encode()
    return bytes(salida)
