#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Pruebas de extremo a extremo de los hooks, con los documentos de ejemplo.

    python pruebas/test_plugin.py

Cada hook se lanza como lo lanza Claude Code: un proceso que recibe JSON por
la entrada estandar. Usa una carpeta temporal como ~/.anonimizador, asi que no
toca tus datos. Las pruebas de lectura necesitan el entorno instalado
(python instalar.py); si no lo esta, se saltan.

Todos los datos de ejemplos/ son ficticios.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from anonimizador import config  # noqa: E402

ENTORNO = config.python_del_entorno()
REALES = ["Maria Fernandez Lopez", "12345678Z", "maria.fernandez@example.com",
          "ES9121000418450200051332", "Pedro Ruiz Gomez"]


class Base(unittest.TestCase):
    CONFIG: dict = {}

    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="anonimizador-pruebas-"))
        cls.home = cls.tmp / "home"
        cls.proyecto = cls.tmp / "proyecto"
        (cls.proyecto / "originales").mkdir(parents=True)
        for nombre in ("contrato.docx", "contrato.pdf", "clientes.xlsx",
                       "contrato_foto.png", "contrato_escaneado.pdf", "sin_texto.png"):
            shutil.copy(RAIZ / "ejemplos" / nombre, cls.proyecto / nombre)
        for nombre in ("contrato.txt", "ficha.json", "sin_texto.png"):
            shutil.copy(RAIZ / "ejemplos" / nombre, cls.proyecto / "originales" / nombre)
        (cls.proyecto / "notas.md").write_text("# Notas\nNada sensible.\n", encoding="utf-8")
        (cls.proyecto / "foto.png").write_bytes(b"\x89PNG\r\n")
        if cls.CONFIG:
            (cls.proyecto / ".anonimizador.json").write_text(
                json.dumps(cls.CONFIG), encoding="utf-8")
        cls.env = dict(os.environ, ANONIMIZADOR_HOME=str(cls.home),
                       CLAUDE_PROJECT_DIR=str(cls.proyecto), PYTHONUTF8="1")
        if ENTORNO:
            cls.env["ANONIMIZADOR_PYTHON"] = str(ENTORNO)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def hook(self, nombre: str, carga: dict) -> dict:
        carga.setdefault("cwd", str(self.proyecto))
        p = subprocess.run([sys.executable, str(RAIZ / "hooks" / nombre)],
                           input=json.dumps(carga), capture_output=True, text=True,
                           encoding="utf-8", env=self.env, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout) if p.stdout.strip() else {}

    def guardia(self, herramienta: str, **entrada) -> dict:
        salida = self.hook("guardia.py", {"hook_event_name": "PreToolUse",
                                          "tool_name": herramienta, "tool_input": entrada})
        return salida.get("hookSpecificOutput", {})

    def ruta(self, *partes: str) -> str:
        return str(self.proyecto.joinpath(*partes))


class A_Guardia(Base):
    """Decisiones que no necesitan el entorno pesado."""

    CONFIG = {"imagenes": "preguntar"}

    def test_fichero_normal_pasa(self):
        self.assertEqual(self.guardia("Read", file_path=self.ruta("notas.md")), {})

    def test_imagen_pregunta(self):
        self.assertEqual(self.guardia("Read", file_path=self.ruta("foto.png"))
                         .get("permissionDecision"), "ask")

    def test_carpeta_privada_denegada(self):
        mapa = str(self.home / "proyectos" / "x" / "mapa.json")
        self.assertEqual(self.guardia("Read", file_path=mapa).get("permissionDecision"), "deny")

    def test_revelado_denegado(self):
        self.assertEqual(self.guardia("Read", file_path=self.ruta("x.revelado.md"))
                         .get("permissionDecision"), "deny")

    def test_editar_original_denegado(self):
        self.assertEqual(self.guardia("Edit", file_path=self.ruta("originales", "contrato.txt"))
                         .get("permissionDecision"), "deny")

    def test_editar_config_denegado(self):
        self.assertEqual(self.guardia("Write", file_path=self.ruta(".anonimizador.json"))
                         .get("permissionDecision"), "deny")

    def test_escribir_fichero_nuevo_pasa(self):
        self.assertEqual(self.guardia("Write", file_path=self.ruta("resumen.md")), {})

    def test_glob_en_carpeta_protegida_denegado(self):
        # Glob devuelve nombres de fichero, y los nombres llevan datos.
        for entrada in ({"pattern": "originales/*"}, {"pattern": "**/*.txt"},
                        {"pattern": "*", "path": self.ruta("originales")},
                        {"pattern": self.ruta("originales").replace("\\", "/") + "/*.json"},
                        {"pattern": "orig*/*"}, {"pattern": "**/*", "path": str(self.home)}):
            salida = self.guardia("Glob", **entrada)
            self.assertEqual(salida.get("permissionDecision"), "deny", entrada)
            if entrada.get("path") != str(self.home):
                self.assertIn("--listar", salida["permissionDecisionReason"])
        for entrada in ({"pattern": "*.md"}, {"pattern": "otra/**/*"}):
            self.assertEqual(self.guardia("Glob", **entrada), {}, entrada)

    def test_grep_sobre_protegida_denegado(self):
        self.assertEqual(self.guardia("Grep", pattern="NIF", path=str(self.proyecto))
                         .get("permissionDecision"), "deny")
        self.assertEqual(self.guardia("Grep", pattern="NIF", path=self.ruta("originales"))
                         .get("permissionDecision"), "deny")

    def test_bash_sobre_protegida_denegado(self):
        for orden in ("cat originales/contrato.txt", "type originales\\ficha.json",
                      "ls ~/.anonimizador/proyectos", "cat informe.revelado.md"):
            self.assertEqual(self.guardia("Bash", command=orden).get("permissionDecision"),
                             "deny", orden)

    def test_bash_sobre_documento_pregunta(self):
        self.assertEqual(self.guardia("Bash", command="pandoc contrato.docx -t plain")
                         .get("permissionDecision"), "ask")

    def test_bash_normal_pasa(self):
        for orden in ("git status", "ls -la", "python script.py > informe.pdf"):
            self.assertEqual(self.guardia("Bash", command=orden), {}, orden)

    def test_orden_propia_pasa_solo_sin_encadenar(self):
        self.assertEqual(self.guardia("Bash", command='python "x/anonimizar.py" --revelar a.md'), {})
        self.assertEqual(self.guardia(
            "Bash", command="python anonimizar.py --estado; cat originales/contrato.txt")
            .get("permissionDecision"), "deny")


@unittest.skipUnless(ENTORNO, "entorno no instalado (python instalar.py)")
class B_Lectura(Base):
    """Read -> conversion -> anonimizado -> redireccion; despues prompt y pantalla."""

    def leer(self, *partes: str) -> tuple[dict, str]:
        salida = self.guardia("Read", file_path=self.ruta(*partes), pages="1-2")
        self.assertEqual(salida.get("permissionDecision"), "allow", salida)
        nueva = salida["updatedInput"]
        self.assertNotIn("pages", nueva)
        return salida, Path(nueva["file_path"]).read_text(encoding="utf-8")

    def comprobar_sin_fugas(self, texto: str):
        for real in REALES:
            self.assertNotIn(real, texto)
            self.assertNotIn(real.upper(), texto)

    def test_1_docx(self):
        salida, texto = self.leer("contrato.docx")
        self.assertTrue(salida["updatedInput"]["file_path"].endswith(".md"))
        self.assertIn("PERSONA_", texto)
        self.assertIn("NIF_", texto)
        self.comprobar_sin_fugas(texto)
        self.assertNotIn("contrato", Path(salida["updatedInput"]["file_path"]).name)

    def test_2_pdf_y_xlsx(self):
        for nombre in ("contrato.pdf", "clientes.xlsx"):
            _, texto = self.leer(nombre)
            self.comprobar_sin_fugas(texto)

    def test_3_texto_protegido_conserva_formato(self):
        salida, texto = self.leer("originales", "ficha.json")
        self.assertTrue(salida["updatedInput"]["file_path"].endswith(".json"))
        json.loads(texto)
        self.comprobar_sin_fugas(texto)
        _, texto = self.leer("originales", "contrato.txt")
        self.comprobar_sin_fugas(texto)

    def test_4_mismo_pseudonimo_en_todos_los_documentos(self):
        os.environ["ANONIMIZADOR_HOME"] = str(self.home)
        try:
            from anonimizador.mapa import Mapa
            mapa = Mapa(str(self.proyecto))
        finally:
            os.environ.pop("ANONIMIZADOR_HOME", None)
        personas = [r for p, r in mapa.reales.items() if mapa.tipos[p] == "PERSON"]
        self.assertEqual(len([r for r in personas if "maria fernandez" in r.lower()]), 1)

    def test_42_nombres_de_fichero_en_claude_code(self):
        # Un nombre que solo esta en el nombre del fichero: --listar lo oculta,
        # y Read y --preparar aceptan el nombre oculto.
        protegida = self.proyecto / "originales"
        (protegida / "Ficha_Rosa_Quintana_Vidal.txt").write_text(
            "Revision anual.", encoding="utf-8")
        (protegida / "Rosa_Quintana_Vidal.docx").write_bytes(
            (RAIZ / "ejemplos" / "contrato.docx").read_bytes())
        p = subprocess.run([str(ENTORNO), str(RAIZ / "anonimizar.py"), "--proyecto",
                            str(self.proyecto), "--listar", str(protegida)],
                           capture_output=True, text=True, encoding="utf-8", env=self.env,
                           timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        for real in ("Rosa", "Quintana"):
            self.assertNotIn(real, p.stdout)
        oculto = next(l.strip() for l in p.stdout.splitlines() if l.strip().startswith("Ficha_"))
        self.assertTrue(oculto.startswith("Ficha_PERSONA_"), oculto)
        _, texto = self.leer("originales", oculto)
        self.assertIn("Revision anual", texto)
        docx = next(l.strip() for l in p.stdout.splitlines() if l.strip().endswith(".docx"))
        p = subprocess.run([str(ENTORNO), str(RAIZ / "anonimizar.py"), "--proyecto",
                            str(self.proyecto), "--preparar", str(protegida / docx)],
                           capture_output=True, text=True, encoding="utf-8", env=self.env,
                           timeout=300)
        self.assertIn("COPIA ANONIMIZADA:", p.stdout, p.stdout + p.stderr)
        self.assertNotIn("Rosa", p.stdout)
        # Y el aviso de prompt reconoce el dato escrito como nombre de fichero.
        salida = self.hook("prompt.py", {"hook_event_name": "UserPromptSubmit",
                                         "prompt": "Lee originales/Rosa_Quintana_Vidal.docx"})
        self.assertEqual(salida.get("decision"), "block")

    def test_41_mismo_dato_con_otros_separadores(self):
        from anonimizador.mapa import Mapa
        os.environ["ANONIMIZADOR_HOME"] = str(self.tmp / "home-mapa")
        try:
            mapa = Mapa(str(self.proyecto))
            a = mapa.registrar("ES9121000418450200051332", "IBAN_CODE")
            b = mapa.registrar("ES91 2100 0418 4502 0005 1332", "IBAN_CODE")
            c = mapa.registrar("ES91 2100 0418 4502 0005 9999", "IBAN_CODE")
            self.assertEqual(a, b)
            self.assertNotEqual(a, c)
            self.assertEqual(mapa.sustituir("Cuenta ES91 2100 0418 4502 0005 1332."),
                             f"Cuenta {a}.")
            # Un mapa antiguo con el dato duplicado se unifica al cargarlo.
            mapa.claves["es91 2100 0418 4502 0005 1332"] = "IBAN_7"
            mapa.reales["IBAN_7"] = "ES91 2100 0418 4502 0005 1332"
            mapa.tipos["IBAN_7"] = "IBAN_CODE"
            mapa.guardar()
            viejo = Mapa(str(self.proyecto))
            self.assertEqual(viejo.sustituir("ES91 2100 0418 4502 0005 1332"), a)
            self.assertEqual(viejo.revelar("IBAN_7")[1], 1)
            # Un nombre no se compacta: "Ana Belen" no es "Anabelen".
            self.assertNotEqual(mapa.registrar("Ana Belen", "PERSON"),
                                mapa.registrar("Anabelen", "PERSON"))
        finally:
            os.environ.pop("ANONIMIZADOR_HOME", None)

    def test_5_cache(self):
        a, _ = self.leer("contrato.docx")
        b, _ = self.leer("contrato.docx")
        self.assertEqual(a["updatedInput"]["file_path"], b["updatedInput"]["file_path"])

    def test_6_pantalla_revela(self):
        salida = self.hook("pantalla.py", {
            "hook_event_name": "MessageDisplay",
            "delta": "La arrendataria es **PERSONA_1** (NIF\\_1). PERSONA_999 no existe.\n"})
        texto = salida["hookSpecificOutput"]["displayContent"]
        self.assertIn("Maria Fernandez Lopez", texto)
        self.assertIn("12345678Z", texto)
        self.assertIn("PERSONA_999", texto)
        self.assertEqual(self.hook("pantalla.py", {"delta": "Sin identificadores.\n"}), {})

    def test_7_prompt_bloquea_y_deja_reenviar(self):
        limpio = self.hook("prompt.py", {"prompt": "Resume contrato.docx en tres puntos"})
        self.assertEqual(limpio, {})
        for prompt in ("Mi NIF es 12345678Z",
                       "Escribe a Pedro Ruiz Gomez para avisarle",
                       "Mira esto [Image #1]",
                       "Resume @contrato.docx",
                       "Llama al 612 345 678 o escribe a ana@example.org"):
            primero = self.hook("prompt.py", {"prompt": prompt})
            self.assertEqual(primero.get("decision"), "block", prompt)
            self.assertNotIn("12345678Z", primero["reason"])
            otro = self.hook("prompt.py", {"prompt": prompt + " (editado: IBAN ES9121000418450200051332)"})
            self.assertEqual(otro.get("decision"), "block")
            self.hook("prompt.py", {"prompt": prompt})  # vuelve a quedar pendiente
            self.assertEqual(self.hook("prompt.py", {"prompt": prompt}), {}, prompt)

    def test_8_falsos_positivos_del_prompt(self):
        for prompt in ("El NIF 12345678A no es valido",            # letra incorrecta
                       "Version 4111 1111 1111 1112 del producto",  # no pasa Luhn
                       "Vive en Cordoba"):                          # lugar suelto
            self.assertEqual(self.hook("prompt.py", {"prompt": prompt}), {}, prompt)

    def test_92_ocr_de_imagen(self):
        salida, texto = self.leer("contrato_foto.png")
        self.assertTrue(salida["updatedInput"]["file_path"].endswith(".md"))
        self.assertIn("OCR", salida["additionalContext"])
        self.assertIn("PERSONA_", texto)
        self.assertIn("NIF_", texto)
        self.assertIn("IBAN_", texto)
        self.assertIn("Contrato de arrendamiento", texto)  # el texto normal se conserva
        for real in ("María Fernández López", "12345678Z", "maria.fernandez@example.com",
                     "ES91 2100 0418 4502 0005 1332", "612 345 678", "Pedro Ruiz Gómez"):
            self.assertNotIn(real, texto)

        # Con y sin tildes es la misma persona: mismo identificador que en el .docx.
        _, docx = self.leer("contrato.docx")
        persona = texto.split("Arrendataria: ")[1].split(",")[0]
        self.assertTrue(persona.startswith("PERSONA_"), persona)
        self.assertIn(persona, docx)

    def test_93_ocr_de_pdf_escaneado(self):
        salida, texto = self.leer("contrato_escaneado.pdf")
        self.assertIn("OCR", salida["additionalContext"])
        self.assertIn("## Página 1", texto)
        self.assertIn("PERSONA_", texto)
        self.comprobar_sin_fugas(texto)

    def test_95_formatos_dificiles(self):
        """Fugas que encontro la bateria de pruebas (pruebas/bateria)."""
        datos = ["699 487 221", "612-345-678", "957.412.380", "699487221", "+34612345678",
                 "ES64 0081 0216 0073 0001 2345", "48.291.736-Q", "48291736 Q", "Y-4567890-N", "30561278M",
                 "Peña", "ETXEBERRIA GOIKOETXEA", "ROSSI", "GONZALEZ<RODRIGUEZ<<MARIANA"]
        (self.proyecto / "originales" / "dificil.txt").write_text(
            "Teléfonos: 699 487 221, 612-345-678 y fijo 957.412.380.\n"
            "Teléfono: 699487221Correo: x@example.com\nnota a1+34612345678\n"
            "Pago a la cuenta ES64 0081 0216 0073 0001 2345 antes del día 5.\n"
            "NIF 48.291.736-Q, también escrito 48291736 Q; NIE Y-4567890-N.\n"
            "\"María José Ibáñez Peña\";30561278M;mj@example.net;699 487 221\n"
            "APELLIDOS\nETXEBERRIA GOIKOETXEA\nNOMBRE\nXABIER\n"
            "COGNOME/SURNAME\nROSSI\n"
            "IDARG99999999<4<<<<<<<<<<<<<<<\nGONZALEZ<RODRIGUEZ<<MARIANA<FL\n"
            "Control: el pedido 2026-0417 por 1.240,00 euros vence en 30 días.\n",
            encoding="utf-8")
        _, texto = self.leer("originales", "dificil.txt")
        for dato in datos:
            self.assertNotIn(dato, texto)
        self.assertIn("2026-0417", texto)       # sin exceso de celo en referencias
        self.assertIn("1.240,00", texto)
        self.assertIn("NOMBRE", texto)          # la etiqueta se queda

    def test_97_vocabulario_comun(self):
        """Exceso de celo del primer uso real (planes de nutricion): ingredientes
        y verbos con mayuscula no son personas ni lugares. Los nombres, si."""
        (self.proyecto / "originales" / "recetas.md").write_text(
            "# Plan de Lucía Martín Sanz\n\n**Porridge de avena** con kéfir.\n"
            "- Wok de verduras con pollo.\n- Lentejas con Cúrcuma y Jengibre.\n"
            "Mayonesa casera. Toma 1 cucharada de chía.\n"
            "La Sra. Paz Robles revisa el plan.\n"
            "Lucía, recuerda pesar la Avena en crudo.\n", encoding="utf-8")
        _, texto = self.leer("originales", "recetas.md")
        for palabra in ("Porridge", "avena", "Wok", "Cúrcuma", "Jengibre", "Mayonesa",
                        "Toma", "Avena", "Lentejas"):
            self.assertIn(palabra, texto)
        for dato in ("Lucía", "Martín", "Sanz", "Paz Robles"):
            self.assertNotIn(dato, texto)

    def test_98_fechas_de_nacimiento_y_telefono(self):
        """Primer uso real (informes de nutricion): la fecha de nacimiento iba
        sola bajo el encabezado, sin etiqueta, y un telefono con un parentesis
        suelto. Las fechas de visita y de plan deben seguir visibles."""
        (self.proyecto / "originales" / "informe.md").write_text(
            "Informe de visita del 10/02/2026\n\n# Informe - Lucía Martín Sanz\n\n"
            "14/03/1986\n\nContacto: (611 23 45 67\n"
            "Fecha de nacimiento: 2 de mayo de 2015\n"
            "Fecha de visita: 21/04/2025\n"
            "| Nombre | F. nac. |\n|---|---|\n| Hijo | 05-09-2018 |\n"
            "Próxima revisión el 2026-03-10. Hermano nacido el 7.6.19.\n", encoding="utf-8")
        _, texto = self.leer("originales", "informe.md")
        for dato in ("14/03/1986", "2 de mayo de 2015", "05-09-2018", "7.6.19", "611 23 45 67"):
            self.assertNotIn(dato, texto)
        for fecha in ("10/02/2026", "21/04/2025", "2026-03-10"):
            self.assertIn(fecha, texto)
        self.assertIn("FECHA_", texto)
        self.assertIn("TELEFONO_", texto)

    def test_99_pdf_cifrados(self):
        """Un PDF cifrado solo con restricciones se lee anonimizado; uno con
        contrasena de apertura se deniega con un mensaje claro, nunca se
        entrega el original."""
        from pruebas import pdf_cifrado
        lineas = ["Contrato de arrendamiento", "Arrendataria: María Fernández López",
                  "NIF: 12345678Z", "Correo: maria.fernandez@example.com"]
        protegida = self.proyecto / "originales"
        (protegida / "restringido.pdf").write_bytes(pdf_cifrado.crear(lineas))
        (protegida / "con_clave.pdf").write_bytes(pdf_cifrado.crear(lineas, usuario="abrir123"))
        _, texto = self.leer("originales", "restringido.pdf")
        self.assertIn("PERSONA_", texto)
        self.assertNotIn("Fernández", texto)
        self.assertNotIn("12345678Z", texto)
        salida = self.guardia("Read", file_path=self.ruta("originales", "con_clave.pdf"))
        self.assertEqual(salida.get("permissionDecision"), "deny", salida)
        self.assertIn("contrasena", salida["permissionDecisionReason"])

    def test_96_ocr_imagen_girada(self):
        from PIL import Image
        imagen = Image.open(self.proyecto / "contrato_foto.png").rotate(90, expand=True)
        imagen.save(self.proyecto / "originales" / "girada.png")
        _, texto = self.leer("originales", "girada.png")
        self.assertIn("PERSONA_", texto)
        self.assertIn("NIF_", texto)
        self.comprobar_sin_fugas(texto)

    def test_94_imagen_sin_texto(self):
        fuera = self.guardia("Read", file_path=self.ruta("sin_texto.png"))
        self.assertEqual(fuera.get("permissionDecision"), "ask")
        dentro = self.guardia("Read", file_path=self.ruta("originales", "sin_texto.png"))
        self.assertEqual(dentro.get("permissionDecision"), "deny")

    def test_91_preparar_autorizado_y_sin_fugas(self):
        guion = str(RAIZ / "anonimizar.py").replace("\\", "/")
        orden = f'python "{guion}" --proyecto "{self.proyecto}" --preparar "clientes.xlsx"'
        self.assertEqual(self.guardia("Bash", command=orden).get("permissionDecision"), "allow")
        self.assertEqual(self.guardia("PowerShell", command=orden).get("permissionDecision"), "allow")
        self.assertNotEqual(self.guardia("Bash", command=orden + " > x.txt")
                            .get("permissionDecision"), "allow")
        p = subprocess.run([sys.executable, guion, "--proyecto", str(self.proyecto),
                            "--preparar", "clientes.xlsx", "notas.md"], cwd=self.proyecto,
                           env=self.env, capture_output=True, text=True, encoding="utf-8")
        self.assertIn("COPIA ANONIMIZADA:", p.stdout)
        self.assertIn("ERROR", p.stdout)  # notas.md no es un documento protegido
        self.comprobar_sin_fugas(p.stdout)
        copia = p.stdout.split("COPIA ANONIMIZADA: ")[1].split("  (")[0]
        # La copia esta fuera del proyecto: el plugin la autoriza para que Claude
        # Code no pida permiso en cada lectura.
        permiso = self.guardia("Read", file_path=copia)
        self.assertEqual(permiso.get("permissionDecision"), "allow")
        self.assertNotIn("updatedInput", permiso)
        meta = self.guardia("Read", file_path=copia + ".meta.json")
        self.assertNotEqual(meta.get("permissionDecision"), "allow")
        self.comprobar_sin_fugas(Path(copia).read_text(encoding="utf-8"))

    def test_9_cli_revelar(self):
        informe = self.proyecto / "informe.md"
        informe.write_text("Titular: PERSONA_1, cuenta IBAN_1.\n", encoding="utf-8")
        p = subprocess.run([sys.executable, str(RAIZ / "anonimizar.py"), "--revelar",
                            "informe.md"], cwd=self.proyecto, env=self.env,
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertNotIn("Maria", p.stdout)  # la salida no debe llevar datos reales
        revelado = (self.proyecto / "informe.revelado.md").read_text(encoding="utf-8")
        self.assertIn("Maria Fernandez Lopez", revelado)
        self.assertIn("ES9121000418450200051332", revelado)


@unittest.skipUnless(ENTORNO, "falta el entorno: ejecuta python instalar.py")
class D_ServidorMCP(Base):
    """El servidor MCP, hablando JSON-RPC por la entrada y la salida estandar.
    Aqui el usuario responde NO a la ventana de confianza."""

    CONFIANZA = "no"
    CON_CARPETA = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.fuera = cls.tmp / "fuera"
        cls.fuera.mkdir()
        (cls.fuera / "secreto.txt").write_text("Maria Fernandez Lopez", encoding="utf-8")
        orden = [str(ENTORNO), str(RAIZ / "servidor_mcp.py")]
        if cls.CON_CARPETA:
            orden += ["--carpeta", str(cls.proyecto)]
        cls.proceso = subprocess.Popen(
            orden, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(cls.env, ANONIMIZADOR_CONFIANZA=cls.CONFIANZA))
        cls.n = 0

    @classmethod
    def tearDownClass(cls):
        cls.proceso.stdin.close()
        cls.proceso.wait(timeout=30)
        cls.proceso.stdout.close()
        super().tearDownClass()

    def pedir(self, metodo: str, **params) -> dict:
        type(self).n += 1
        mensaje = {"jsonrpc": "2.0", "id": self.n, "method": metodo, "params": params}
        self.proceso.stdin.write(json.dumps(mensaje).encode("utf-8") + b"\n")
        self.proceso.stdin.flush()
        respuesta = json.loads(self.proceso.stdout.readline().decode("utf-8"))
        self.assertEqual(respuesta["id"], self.n)
        return respuesta

    def usar(self, nombre: str, **argumentos) -> tuple[str, bool]:
        r = self.pedir("tools/call", name=nombre, arguments=argumentos)["result"]
        return r["content"][0]["text"], r["isError"]

    def sin_fugas(self, texto: str):
        for real in REALES:
            self.assertNotIn(real, texto)

    def test_1_protocolo(self):
        r = self.pedir("initialize", protocolVersion="2025-06-18", capabilities={},
                       clientInfo={"name": "pruebas", "version": "0"})["result"]
        self.assertEqual(r["protocolVersion"], "2025-06-18")
        self.assertIn("leer_documento", r["instructions"])
        # Las notificaciones no tienen respuesta: la siguiente linea es la de la lista.
        self.proceso.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        nombres = [h["name"] for h in self.pedir("tools/list")["result"]["tools"]]
        self.assertEqual(sorted(nombres), ["estado", "guardar_revelado", "leer_documento",
                                           "listar_carpeta", "revelar_fichero"])
        self.assertIn("error", self.pedir("recursos/inventados"))

    def test_2_leer_documentos(self):
        for nombre in ("contrato.docx", "contrato.pdf", "clientes.xlsx",
                       "contrato_foto.png", "originales/contrato.txt"):
            texto, error = self.usar("leer_documento", ruta=nombre)
            self.assertFalse(error, texto)
            self.assertIn("PERSONA_", texto)
            self.sin_fugas(texto)
        # El texto plano se anonimiza aunque no este en una carpeta protegida.
        (self.proyecto / "nota.txt").write_text(
            "Llamar a Maria Fernandez Lopez, NIF 12345678Z.", encoding="utf-8")
        texto, error = self.usar("leer_documento", ruta=self.ruta("nota.txt"))
        self.assertFalse(error, texto)
        self.sin_fugas(texto)

    def test_3_rutas_prohibidas(self):
        mapa = next((self.home / "proyectos").glob("*/mapa.json"))
        (self.proyecto / "x.revelado.md").write_text("Maria Fernandez Lopez", encoding="utf-8")
        for ruta in (str(self.fuera / "secreto.txt"), "../fuera/secreto.txt", str(mapa),
                     "x.revelado.md", ".anonimizador.json", "sin_texto.png", "no_existe.pdf"):
            texto, error = self.usar("leer_documento", ruta=ruta)
            self.assertTrue(error, ruta)
            self.sin_fugas(texto)

    def test_4_guardar_revelado(self):
        texto, error = self.usar("guardar_revelado", ruta="resumen.md",
                                 texto="La arrendataria es PERSONA_1 (NIF_1).")
        self.assertFalse(error, texto)
        self.sin_fugas(texto)
        guardado = (self.proyecto / "resumen.revelado.md").read_text(encoding="utf-8")
        self.assertIn("Maria Fernandez Lopez", guardado)
        self.assertIn("12345678Z", guardado)
        self.assertTrue(self.usar("leer_documento", ruta="resumen.revelado.md")[1])
        self.assertTrue(self.usar("guardar_revelado", texto="PERSONA_1",
                                  ruta=str(self.fuera / "robo.md"))[1])
        self.assertFalse((self.fuera / "robo.revelado.md").exists())
        self.assertTrue(self.usar("guardar_revelado", ruta="guion.py", texto="PERSONA_1")[1])

    def test_5_nombres_de_fichero(self):
        (self.proyecto / "Carta Maria Fernandez Lopez.txt").write_text(
            "Estimada Maria Fernandez Lopez:", encoding="utf-8")
        # Con "_", con mayusculas pegadas, y con un nombre que el contenido no
        # menciona: solo el detector, al listar, puede saber que es una persona.
        (self.proyecto / "Plan_Maria_Fernandez_Lopez_2024.txt").write_text(
            "Plan semanal.", encoding="utf-8")
        (self.proyecto / "ReciboMariaFernandezLopez.txt").write_text("Recibo.", encoding="utf-8")
        (self.proyecto / "Informe_Rosa_Quintana_Vidal.txt").write_text(
            "Sin datos personales.", encoding="utf-8")
        (self.proyecto / "Rosa Quintana Vidal").mkdir()
        (self.proyecto / "Rosa Quintana Vidal" / "nota.txt").write_text("Nota.", encoding="utf-8")
        lista, error = self.usar("listar_carpeta")
        self.assertFalse(error, lista)
        self.sin_fugas(lista)
        for real in ("Rosa", "Quintana", "Fernandez"):
            self.assertNotIn(real, lista)
        self.assertNotIn(".revelado.", lista)
        lineas = [l.split("  (")[0] for l in lista.splitlines()]
        self.assertIn("Plan_PERSONA_1_2024.txt", lineas)
        for prefijo in ("Carta ", "Plan_", "Recibo", "Informe_"):
            oculto = next(l for l in lineas if l.startswith(prefijo))
            texto, error = self.usar("leer_documento", ruta=oculto)
            self.assertFalse(error, (oculto, texto))
            self.sin_fugas(texto)
        carpeta = next(l for l in lineas if l.endswith("/") and "PERSONA_" in l)
        sub, error = self.usar("listar_carpeta", ruta=carpeta.rstrip("/"))
        self.assertFalse(error, sub)
        self.assertIn("nota.txt", sub)
        texto, error = self.usar("leer_documento", ruta=self.ruta(carpeta + "nota.txt"))
        self.assertFalse(error, texto)
        self.assertFalse(self.usar("listar_carpeta", ruta=str(self.proyecto))[1])
        texto, _ = self.usar("estado")
        self.assertNotIn("Rosa", texto)

    def test_6_revelar_y_estado(self):
        (self.proyecto / "informe.md").write_text("Titular: PERSONA_1.", encoding="utf-8")
        texto, error = self.usar("revelar_fichero", ruta="informe.md")
        self.assertFalse(error, texto)
        self.sin_fugas(texto)
        self.assertIn("Maria Fernandez Lopez",
                      (self.proyecto / "informe.revelado.md").read_text(encoding="utf-8"))
        texto, error = self.usar("estado")
        self.assertFalse(error, texto)
        self.assertIn("Identificadores en el mapa", texto)
        self.sin_fugas(texto)


@unittest.skipUnless(ENTORNO and Path(sys.executable).resolve() == Path(ENTORNO).resolve()
                     or __import__("importlib.util").util.find_spec("presidio_analyzer"),
                     "ejecuta las pruebas con el Python del entorno para probar el detector")
class G_MapaAntiguo(unittest.TestCase):
    """Un mapa de antes de la 0.7 con palabras comunes registradas como
    personas: dejan de sustituirse, pero se pueden seguir revelando."""

    def test_olvida_palabras_comunes(self):
        from anonimizador import config as cfg_mod
        from anonimizador.mapa import Mapa
        from anonimizador.motor import Detector, crear_analizador
        tmp = Path(tempfile.mkdtemp(prefix="anonimizador-mapa-"))
        anterior = os.environ.get("ANONIMIZADOR_HOME")
        os.environ["ANONIMIZADOR_HOME"] = str(tmp / "home")
        try:
            mapa = Mapa(tmp / "proyecto")
            # "Juan y Ana Pérez" lleva el conector "y": no debe proteger a
            # "Calabacín y Puerro" (fallo visto en el mapa real de Desktop).
            ids = {t: mapa.registrar(t, "PERSON") for t in
                   ("Avena", "Wok", "Cúrcuma y Jengibre", "Lucía Martín", "Luz Marín", "Luz",
                    "Juan y Ana Pérez", "McDonald", "Ana Gil calabacín", "ana gil calabacín")}
            for t in ("Calle del Almendro", "Calabacín y Puerro", "FODMAPs"):
                ids[t] = mapa.registrar(t, "LOCATION")
            cfg = cfg_mod.cargar(str(tmp))
            Detector(crear_analizador("es", cfg["modelo"]), mapa, cfg)
            texto = mapa.sustituir("Avena, Wok, Cúrcuma y Jengibre; Lucía Martín; Luz; "
                                   "Calle del Almendro; Calabacín y Puerro; FODMAPs; "
                                   "Juan y Ana Pérez; McDonald")
            for dato in ("Juan y Ana Pérez", "McDonald"):
                self.assertNotIn(dato, texto)
            for comun in ("Avena", "Wok", "Cúrcuma y Jengibre", "Calabacín y Puerro", "FODMAPs"):
                self.assertIn(comun, texto)
                self.assertEqual(mapa.revelar(ids[comun])[0], comun)  # se sigue revelando
            for dato in ("Lucía Martín", "Luz", "Calle del Almendro"):
                self.assertNotIn(dato, texto)
        finally:
            if anterior is None:
                os.environ.pop("ANONIMIZADOR_HOME", None)
            else:
                os.environ["ANONIMIZADOR_HOME"] = anterior
            shutil.rmtree(tmp, ignore_errors=True)

    def test_apellido_que_es_palabra_comun(self):
        """Primer uso real: con el nombre y el segundo apellido ya conocidos
        por separado, el primer apellido, que es palabra comun ("Molero"), se
        quedaba a la vista en "MOLERO X, Y" y en "Y MOLERO X - Informe.pdf"."""
        from anonimizador import config as cfg_mod
        from anonimizador import nombres
        from anonimizador.mapa import Mapa
        from anonimizador.motor import Detector, crear_analizador
        tmp = Path(tempfile.mkdtemp(prefix="anonimizador-mapa-"))
        anterior = os.environ.get("ANONIMIZADOR_HOME")
        os.environ["ANONIMIZADOR_HOME"] = str(tmp / "home")
        try:
            mapa = Mapa(tmp / "proyecto")
            for t in ("Ibarguren", "Itziar"):
                mapa.registrar(t, "PERSON")
            cfg = cfg_mod.cargar(str(tmp))
            det = Detector(crear_analizador("es", cfg["modelo"]), mapa, cfg)
            texto = ("| Paciente | HERRERO IBARGUREN, ITZIAR |\n"
                     "Informe Ibarguren, Itziar: sin cambios.\n"
                     "El herrero del pueblo forja hierro.\n"
                     "Dietista-nutricionista colegiada Zuriñe Ibarguren y equipo.\n")
            det.observar(texto)
            fichero = "ITZIAR HERRERO IBARGUREN - Informe del 10-02-2026.pdf"
            det.observar_nombre(fichero)
            limpio = mapa.sustituir(texto)
            for real in ("HERRERO", "IBARGUREN", "ITZIAR", "Ibarguren", "Itziar", "Zuriñe"):
                self.assertNotIn(real, limpio)
            self.assertIn("Informe PERSONA_", limpio)          # "Informe" no es apellido
            self.assertIn("El herrero del pueblo", limpio)     # la palabra comun, si
            oculto = nombres.ocultar(fichero, mapa)
            self.assertNotIn("HERRERO", oculto.upper())
            self.assertTrue(oculto.startswith("PERSONA_"), oculto)
        finally:
            if anterior is None:
                os.environ.pop("ANONIMIZADOR_HOME", None)
            else:
                os.environ["ANONIMIZADOR_HOME"] = anterior
            shutil.rmtree(tmp, ignore_errors=True)


def _python_sin_motor() -> str | None:
    """Un interprete sin el motor, como el del sistema que usa la extension."""
    for candidato in (sys.executable, getattr(sys, "_base_executable", None)):
        if candidato and subprocess.run(
                [candidato, "-c", "import importlib.util as u, sys; "
                 "sys.exit(u.find_spec('presidio_analyzer') is not None)"],
                capture_output=True).returncode == 0:
            return candidato
    return None


@unittest.skipUnless(ENTORNO, "falta el entorno: ejecuta python instalar.py")
class F_ExtensionMCPB(Base):
    """La extension .mcpb de Claude Desktop: paquete, manifiesto y arranque
    con un Python sin el motor."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import zipfile
        paquete = cls.tmp / "anonimizador.mcpb"
        subprocess.run([sys.executable, str(RAIZ / "mcpb" / "empaquetar.py"), str(paquete)],
                       check=True, capture_output=True)
        cls.ext = cls.tmp / "extension"
        with zipfile.ZipFile(paquete) as z:
            z.extractall(cls.ext)
        cls.manifiesto = json.loads((cls.ext / "manifest.json").read_text(encoding="utf-8"))
        cls.python = _python_sin_motor()

    def servidor(self, args: list[str], llamadas: list[tuple[str, dict]], **entorno):
        if self.python is None:
            self.skipTest("no hay un Python sin el motor para simular la extension")
        mensajes = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}}]
        mensajes += [{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                      "params": {"name": n, "arguments": a}}
                     for i, (n, a) in enumerate(llamadas, 1)]
        p = subprocess.run([self.python, str(self.ext / "servidor_mcp.py"), *args],
                           input="\n".join(json.dumps(m) for m in mensajes) + "\n",
                           capture_output=True, text=True, encoding="utf-8", timeout=300,
                           env=dict(self.env, **entorno))
        self.assertEqual(p.returncode, 0, p.stderr)
        respuestas = [json.loads(l) for l in p.stdout.splitlines()]
        return [(r["result"]["content"][0]["text"], r["result"]["isError"])
                for r in respuestas[1:]]

    def test_1_manifiesto(self):
        from anonimizador import __version__
        m = self.manifiesto
        for campo in ("manifest_version", "name", "version", "description", "author", "server"):
            self.assertIn(campo, m)
        self.assertEqual(m["version"], __version__)
        self.assertTrue((self.ext / m["server"]["entry_point"]).is_file())
        self.assertTrue((self.ext / m["icon"]).is_file())
        self.assertEqual(sorted(t["name"] for t in m["tools"]),
                         ["estado", "guardar_revelado", "leer_documento",
                          "listar_carpeta", "revelar_fichero"])
        # Ningun dato ni fichero de desarrollo dentro del paquete.
        nombres = {p.name for p in self.ext.rglob("*")}
        for prohibido in ("mapa.json", "confianza.json", ".venv", "originales", "pruebas"):
            self.assertNotIn(prohibido, nombres)

    def test_2_usa_el_motor_instalado(self):
        # Carpeta como argumento suelto, y opciones vacias o sin sustituir.
        (texto, error), = self.servidor(
            ["", "${user_config.carpetas}", str(self.proyecto)],
            [("leer_documento", {"ruta": "contrato.docx"})])
        self.assertFalse(error, texto)
        self.assertIn("PERSONA_", texto)
        for real in REALES:
            self.assertNotIn(real, texto)

    def test_3_sin_motor_ofrece_instalar(self):
        resultados = self.servidor(
            [str(self.proyecto)], [("estado", {}), ("leer_documento", {"ruta": "contrato.docx"})],
            ANONIMIZADOR_PYTHON=str(self.tmp / "no_existe"), ANONIMIZADOR_INSTALAR="no")
        (estado, _), (texto, error) = resultados
        self.assertIn("NO instalado", estado)
        self.assertTrue(error)
        self.assertIn("no ha aceptado instalarlo", texto)


@unittest.skipUnless(ENTORNO, "falta el entorno: ejecuta python instalar.py")
class E_ServidorSinCarpeta(D_ServidorMCP):
    """Servidor sin --carpeta: el usuario acepta la ventana de confianza."""

    CONFIANZA = "si"
    CON_CARPETA = False

    def test_1_protocolo(self):
        texto, error = self.usar("estado")
        self.assertFalse(error, texto)
        self.assertIn("ninguna todavia", texto)

    def test_2_leer_documentos(self):
        # Sin carpeta de trabajo, una ruta relativa no dice nada.
        self.assertTrue(self.usar("leer_documento", ruta="contrato.docx")[1])
        self.assertTrue(self.usar("listar_carpeta")[1])
        # Con la ruta completa se pide confianza (aceptada) y se lee.
        texto, error = self.usar("leer_documento", ruta=self.ruta("contrato.docx"))
        self.assertFalse(error, texto)
        self.assertIn("PERSONA_", texto)
        self.sin_fugas(texto)
        confianza = json.loads((self.home / "confianza.json").read_text(encoding="utf-8"))
        self.assertEqual([config.normalizar(c) for c in confianza["carpetas"]],
                         [config.normalizar(self.proyecto)])
        # Desde ahi ya valen las rutas relativas, y la otra carpeta tambien se acepta.
        self.assertFalse(self.usar("leer_documento", ruta="contrato.pdf")[1])
        texto, error = self.usar("leer_documento", ruta=str(self.fuera / "secreto.txt"))
        self.assertFalse(error, texto)
        self.sin_fugas(texto)

    def test_3_rutas_prohibidas(self):
        # Ni con la confianza aceptada: carpetas demasiado amplias e internas.
        mapa = next((self.home / "proyectos").glob("*/mapa.json"))
        for ruta in (str(Path.home()), str(Path.home().parent), Path.home().anchor,
                     str(mapa), str(self.home / "confianza.json"),
                     self.ruta("x.revelado.md")):
            texto, error = self.usar("listar_carpeta" if os.path.isdir(ruta)
                                     else "leer_documento", ruta=ruta)
            self.assertTrue(error, ruta)
        confianza = json.loads((self.home / "confianza.json").read_text(encoding="utf-8"))
        self.assertEqual(len(confianza["carpetas"]), 2)

    def test_4_guardar_revelado(self):
        texto, error = self.usar("guardar_revelado", ruta=self.ruta("resumen.md"),
                                 texto="La arrendataria es PERSONA_1.")
        self.assertFalse(error, texto)
        self.assertIn("Maria Fernandez Lopez",
                      (self.proyecto / "resumen.revelado.md").read_text(encoding="utf-8"))

    def test_5_nombres_de_fichero(self):
        pass

    def test_6_revelar_y_estado(self):
        texto, _ = self.usar("estado")
        self.assertEqual(texto.count("  - "), 2)


class C_Sesion(Base):
    def test_contexto_inicial(self):
        salida = self.hook("sesion.py", {"hook_event_name": "SessionStart"})
        self.assertIn("PERSONA_1", salida["hookSpecificOutput"]["additionalContext"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
