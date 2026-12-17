# Maskdown

**Usa Claude con documentos de clientes sin enviarle sus datos personales.**

Maskdown (antes «Anonimizador local») es un plugin de
[Claude Code](https://code.claude.com) y una extensión para Claude Desktop que
convierte tus documentos a Markdown y enmascara sus datos personales en tu
propio equipo, antes de que Claude los lea.

Cuando Claude va a leer un documento, el plugin lo **convierte a Markdown y lo
anonimiza en tu equipo**: los nombres, NIF, correos, teléfonos, IBAN… se
sustituyen por identificadores (`PERSONA_1`, `NIF_1`, `IBAN_1`). Claude solo
recibe esa copia. Cuando responde, el plugin **vuelve a poner los datos reales
en tu pantalla**, de modo que tú lees «María Fernández» y Claude solo ha visto
`PERSONA_1`.

> **¿Solo quieres usarlo?** Empieza por la [guía de uso](GUIA.md): instalación
> paso a paso, uso diario y problemas frecuentes.

> **Estado: versión 1.0.** La detección es probabilística: reduce mucho
> la exposición de datos personales, pero **no garantiza** que no se escape
> ninguno. Lee el apartado [Límites](#límites) antes de usarlo con datos reales.

## Qué hace

| Situación | Qué ocurre |
|---|---|
| Claude lee un Word, PDF o Excel (`.docx` `.pdf` `.xlsx`), en cualquier carpeta | Se convierte a Markdown, se anonimiza y Claude recibe la copia |
| Claude lee un fichero de texto (`.txt` `.md` `.json` `.xml` `.csv`…) de una carpeta protegida | Se anonimiza tal cual, sin convertir |
| Claude responde | Ves los datos reales; la conversación guardada conserva los identificadores |
| Escribes un NIF, IBAN, tarjeta, correo, teléfono o un nombre ya conocido en el mensaje | El mensaje se detiene y **tú decides**: modificarlo o reenviarlo tal cual |
| Citas un documento con `@` | Igual: se detiene y tú decides |
| Adjuntas una imagen al mensaje | **No siempre se detecta**: ver [Límites](#límites) |
| Claude lee una imagen (`.png` `.jpg` `.webp` `.bmp` `.tif`) o un PDF escaneado | Se extrae el texto por OCR en local, se anonimiza y Claude recibe ese texto, **no la imagen** |
| La imagen no tiene texto (una foto, un logotipo) | Se te pregunta antes de que Claude la vea |
| Claude intenta abrir un original por otro camino (`cat`, `grep`, editar…) | Se deniega o se te pide confirmación |

Todo el proceso es local. La única vez que el plugin usa la red es durante la
instalación, para descargar las dependencias.

## Instalación

Requisitos: Claude Code, un `python` en el PATH (los hooks funcionan con
cualquier versión reciente) y un Python 3.10 – 3.13 instalado para el motor de
detección (el instalador lo busca solo).

Dentro de Claude Code:

```
/plugin marketplace add juankpya/maskdown
/plugin install maskdown@maskdown
/maskdown:instalar
```

**Si tenías instalada la versión anterior («anonimizador»)**, desinstálala
primero; tus mapas y tus carpetas de confianza se conservan:

```
/plugin uninstall anonimizador@anonimizador-local
/plugin marketplace remove anonimizador-local
```

El último paso crea un entorno en `~/.anonimizador/venv` y descarga alrededor
de 1 GB (Presidio, spaCy con el modelo de español, MarkItDown y RapidOCR). Solo se hace
una vez.

## Uso

Trabaja con normalidad y pide los documentos **por su ruta**:

```
Resume contrato.docx y dime qué plazos tiene
```

- No arrastres el documento al chat ni lo cites con `@`: así se adjunta sin
  pasar por el anonimizado (el plugin te avisará).
- Para proteger también ficheros de texto, déjalos en una carpeta protegida:
  por defecto `originales/`, `privado/` o `confidencial/`.
- Los ficheros que escriba Claude contendrán identificadores. Para obtener una
  copia con los datos reales:

  ```
  /maskdown:revelar informe.md
  ```

  Crea `informe.revelado.md`, que Claude no puede leer.
- `/maskdown:estado` muestra la configuración y cuántos datos hay en el mapa.
- Para saber qué hay en una carpeta protegida, Claude usa
  `anonimizar.py --listar`, que muestra los nombres de fichero con
  identificadores (`Plan_PERSONA_1.docx`). Glob sobre esas carpetas se deniega.

### Cuando el plugin detiene un mensaje

```
🔒 Maskdown: mensaje NO enviado.
Contiene datos que no se pueden anonimizar porque van en el propio mensaje:
  • NIF: 12…8Z
Tú decides:
  1. Modificarlo…
  2. Enviarlo igualmente: reenvía exactamente el mismo mensaje…
```

Claude Code no permite que un plugin reescriba lo que escribes, así que no hay
forma de anonimizarlo: solo de avisarte. Si reenvías el mismo texto en los
siguientes 10 minutos, pasa sin cambios.

## Configuración

Opcional. Crea `.anonimizador.json` en la raíz del proyecto (o
`~/.anonimizador/config.json` para todos):

```json
{
  "carpetas_protegidas": ["originales", "clientes"],
  "documentos_en_todas_partes": true,
  "imagenes": "ocr",
  "avisar_prompt": true,
  "revelar_en_pantalla": true,
  "permitidos": ["Acme S.L.", "soporte@miempresa.com"],
  "terminos": ["Proyecto Halcón", "EXP-2024-0042"],
  "modelo": "es_core_news_lg",
  "umbral": 0.35
}
```

| Clave | Para qué |
|---|---|
| `carpetas_protegidas` | Carpetas donde se anonimiza todo, también el texto plano |
| `documentos_en_todas_partes` | Si es `false`, Word/PDF/Excel solo se anonimizan en carpetas protegidas |
| `imagenes` | Fuera de carpetas protegidas: `ocr` (por defecto: Claude recibe el texto anonimizado), `preguntar`, `permitir` (Claude ve la imagen original; útil si trabajas con capturas de interfaz) o `bloquear`. Dentro de una carpeta protegida siempre es `ocr` |
| `avisar_prompt` | Detener los mensajes con datos sensibles o adjuntos |
| `revelar_en_pantalla` | Mostrar los datos reales en las respuestas |
| `permitidos` | Textos que nunca deben anonimizarse ni provocar avisos |
| `terminos` | Textos que deben anonimizarse siempre (clientes, proyectos, códigos) |
| `modelo`, `umbral`, `idioma`, `entidades` | Ajustes del motor de detección |

`terminos` es lo que más fugas evita: el detector no puede saber que el nombre
de tu cliente o un código de expediente son confidenciales.

## Uso sin Claude Code

El mismo motor funciona desde la terminal:

```
python instalar.py
python anonimizar.py contrato.docx          # -> anonimizados/contrato.docx.md
python anonimizar.py carpeta_de_documentos
python anonimizar.py --revelar respuesta.md # -> respuesta.revelado.md
python anonimizar.py --estado
python servidor_mcp.py --carpeta DIR         # servidor MCP (lo lanza el cliente)
```

## Claude Desktop (servidor MCP)

La app de escritorio no tiene hooks, así que allí el plugin no puede
interceptar lecturas ni cambiar lo que se muestra. En su lugar hay un servidor
MCP con herramientas que Claude usa para leer los documentos ya anonimizados.

### Instalación como extensión (recomendada)

1. Descarga `maskdown-<versión>.mcpb` de la página de
   [versiones publicadas](https://github.com/juankpya/maskdown/releases)
   o genéralo tú con `python mcpb/empaquetar.py` (queda en `dist/`).
2. En Claude Desktop, abre **Ajustes → Extensiones**, arrastra el fichero a
   esa ventana y pulsa **Instalar**. Opcionalmente, elige carpetas con acceso
   directo. (El doble clic solo funciona si tu instalación asocia los `.mcpb`
   a Claude; la versión de Microsoft Store no lo hace.)
3. La primera vez que Claude lea un documento, una ventana te pregunta si
   instalar el motor (~1 GB, una sola vez). Al terminar, reinicia Claude
   Desktop. Si ya lo tenías instalado por el plugin o con `instalar.py`, se
   usa ese y no se pregunta nada.

La extensión necesita un `python` 3.10 – 3.13 accesible en el PATH (Claude
Desktop no trae Python). El paquete solo lleva el servidor, de unos 40 KB: el
motor tiene binarios distintos por sistema y no cabe en un paquete portable.

Si antes lo configuraste a mano en `claude_desktop_config.json`, quita esa
entrada (con la app cerrada) para no tener las herramientas duplicadas.

### Instalación manual

1. Clona este repositorio en una carpeta fija y ejecuta `python instalar.py`.
2. Genera la configuración:

   ```
   python anonimizar.py --config-escritorio
   ```

3. Copia el bloque que imprime en `claude_desktop_config.json` (Ajustes →
   Desarrollador → Editar configuración) y reinicia Claude Desktop.

Después pide los documentos por su ruta completa, estén donde estén: «lee
C:\Clientes\contrato.docx y resúmelo». Dentro de la misma carpeta ya basta con
el nombre.

### Carpetas de confianza

La primera vez que Claude pide algo de una carpeta, el anonimizador abre **una
ventana de tu sistema** preguntándote si confías en ella, igual que al abrir un
proyecto nuevo:

- **Sí**: se recuerda en `~/.anonimizador/confianza.json` y no se vuelve a
  preguntar, ni para esa carpeta ni para sus subcarpetas. Para retirar la
  confianza, borra la línea de ese fichero.
- **No**, o si no respondes en dos minutos: Claude recibe un rechazo.

La ventana la muestra el anonimizador, no Claude: el modelo no puede
contestarla por ti. Nunca se ofrece confiar en una raíz de disco, en tu carpeta
personal entera ni en carpetas del sistema; son demasiado amplias.

Si prefieres dar acceso de antemano y sin ventana, indica las carpetas al
generar la configuración: `python anonimizar.py --config-escritorio "C:\Clientes"`.
La primera hace además de carpeta principal y comparte el mapa de
identificadores con el plugin de Claude Code cuando se usa en ella. Sin ninguna,
el servidor usa un único mapa para todas las carpetas.

| Herramienta | Qué hace |
|---|---|
| `leer_documento` | Convierte (o pasa por OCR), anonimiza y devuelve el texto con identificadores |
| `listar_carpeta` | Lista ficheros; los datos ya conocidos salen como identificadores también en los nombres |
| `guardar_revelado` | Guarda un texto escrito por Claude **con los datos reales** en `<nombre>.revelado.md`; Claude solo recibe un recuento |
| `revelar_fichero` | Lo mismo para un fichero de texto que ya existe |
| `estado` | Carpetas accesibles e identificadores registrados |

Diferencias con el plugin de Claude Code, que conviene tener claras:

- **Las respuestas del chat muestran identificadores** (`PERSONA_1`), no los
  datos reales. Para un resultado legible, pide a Claude que lo guarde («guarda
  el resumen en resumen.md») y abre el fichero `.revelado` en tu equipo.
- **Nada impide adjuntar o pegar.** Si arrastras el documento al chat o pegas
  su contenido, llega a Claude sin anonimizar y el servidor no se entera. No
  hay aviso en el mensaje, como sí lo hay en Claude Code.
- **Solo protege lo que pasa por sus herramientas.** Si tienes otros conectores
  con acceso a los mismos ficheros (un servidor de sistema de archivos, por
  ejemplo), Claude puede leer el original por ahí.
- El servidor solo accede a las carpetas en las que confíes, y dentro de ellas
  anonimiza también el texto plano.

Probado en Claude Desktop para Windows (5.1231) y con Claude Code como cliente
MCP.

> **Si el servidor no aparece tras reiniciar**, comprueba que el bloque sigue en
> el fichero: la app puede reescribirlo al cerrarse y perder una edición hecha
> mientras estaba abierta. En la versión de Microsoft Store el fichero no está
> en `%APPDATA%\Claude`, sino en `%LOCALAPPDATA%\Claude-Data\<id>\`; el botón
> «Editar configuración» abre siempre la carpeta correcta.

## Dónde se guardan los datos

| Qué | Dónde | ¿Sensible? |
|---|---|---|
| Mapa identificador ↔ dato real | `~/.anonimizador/proyectos/<id>/mapa.json` | **Sí**, sin cifrar |
| Informes de detección | `~/.anonimizador/proyectos/<id>/detecciones/` | **Sí** |
| Copias anonimizadas | `~/.anonimizador/proyectos/<id>/cache/` | No |

Nada de esto se guarda en tu proyecto ni en el plugin, y Claude tiene
bloqueado el acceso a todo salvo a las copias anonimizadas. El mapa es por
proyecto: la misma persona recibe el mismo identificador en todos los
documentos. Quien tenga el mapa puede deshacer el anonimizado: técnicamente
esto es **seudonimización**, no anonimización en el sentido del RGPD.

## Límites

Léelos: un plugin de Claude Code no puede cerrar todas las vías.

- **La detección falla a veces.** Se le escapan datos (sobre todo nombres poco
  comunes, direcciones y códigos internos) y a veces sustituye palabras
  normales. Revisa los informes de detección y usa
  `terminos` y `permitidos`. Desde la 0.7, una supuesta persona o lugar cuyas
  palabras son vocabulario común («Avena», «Wok», «Cúrcuma y Jengibre») no se
  sustituye: el modelo de lenguaje las ve más en minúscula que con mayúscula,
  al revés que los nombres. El coste: un nombre de pila que también es palabra
  común («Luz», «Paz», «Soledad») escrito suelto se queda visible, salvo que
  vaya tras «Sr.»/«Sra.» o forme parte de un nombre completo ya conocido. Los
  mapas anteriores dejan de sustituir esas palabras, pero las conservan para
  poder revelar lo ya escrito. Para los teléfonos españoles basta con que haya
  nueve cifras seguidas que empiecen por 6, 7, 8 o 9, así que una referencia
  o un importe con esa forma también se sustituirá. Desde la 0.9, las fechas
  de nacimiento pasan a `FECHA_n`: las que llevan al lado «nacimiento»,
  «nacido/a», «F. nac.» o «DOB» (en la línea o en la cabecera de la tabla), y
  cualquier fecha completa de hace 14 años o más, aunque vaya sin etiqueta. Las
  fechas recientes (visitas, planes, facturas) siguen visibles; una fecha
  antigua que no es de nacimiento (la de una escritura) también se sustituye, y
  una de nacimiento reciente sin etiqueta (un bebé) puede escaparse. Desde la
  1.0, una palabra con mayúscula pegada a una persona ya conocida también se
  sustituye si forma parte del nombre: entre dos partes del nombre
  («Ana Molero Ruiz»), delante de «Apellido, Nombre» («Molero Ruiz, Ana») o si
  el modelo no la conoce como vocabulario («Zuriñe Ruiz»). Las palabras de
  documento («Informe», «Paciente», «Dra.») quedan fuera. La
  [batería de fugas](#batería-de-fugas) mide todo esto con documentos de prueba.
- **Lo que escribes o pegas en el mensaje no se anonimiza**, solo se avisa. Y el
  aviso solo reconoce NIF/NIE, IBAN, tarjetas, correos, teléfonos y nombres
  completos que ya hayan aparecido en un documento. Un nombre nuevo escrito a
  mano no se detecta.
- **Los adjuntos no se anonimizan, y las imágenes adjuntas pueden no
  detectarse.** Las menciones con `@` sí se detienen (comprobado). Pero Claude
  Code solo entrega al plugin el texto del mensaje: una imagen adjunta por la
  API o el SDK llega a Claude sin que el plugin la vea (comprobado en la
  versión 2.1.284). El plugin busca el marcador `[Image #N]` que deja la
  terminal al pegar una imagen, sin garantía de que aparezca. **No adjuntes
  capturas ni fotos de documentos con datos personales.**
- **Nombres de fichero: protegidos solo en parte.** Desde la 0.8, los datos de
  los nombres se sustituyen aunque vayan unidos por `_`, `-` o mayúsculas
  pegadas (`Plan_Juan_Perez_2024.docx` → `Plan_PERSONA_1_2024.docx`), y el
  detector también busca en los nombres datos que aún no conoce. Esto se
  aplica en `listar_carpeta` (Claude Desktop), en `anonimizar.py --listar` y en
  las copias de `anonimizar.py`. En Claude Code, Glob sobre una carpeta
  protegida se deniega y Claude usa `--listar`; Read y `--preparar` aceptan el
  nombre con identificadores. Pero **fuera de las carpetas protegidas, Glob,
  `ls` o `dir` muestran los nombres reales**, y una ruta que escribas tú en el
  mensaje viaja tal cual (el plugin te avisa si contiene un nombre ya
  conocido). Un nombre de pila suelto («Informe Lucía») o una fecha en el
  nombre pueden escaparse. Guarda los documentos de clientes en una carpeta
  protegida.
- **El OCR comete erratas, y una errata es una fuga posible.** Si lee
  `1234567BZ` donde ponía `12345678Z`, el detector ya no lo reconoce como NIF y
  pasa sin anonimizar. Ocurre sobre todo con fotos torcidas, borrosas, de baja
  resolución o manuscritas. El OCR tampoco conserva tablas ni maquetación, y
  Claude no ve gráficos, firmas ni sellos. Desde la 1.0, las imágenes grandes
  (al menos el 10 % de la página) dentro de un PDF con texto, como tablas
  pegadas como imagen o gráficas, se pasan por OCR y se añaden al final de la
  copia; las de un Word todavía no se leen.
- **PDF con contraseña de apertura**: no se pueden leer ni anonimizar, así que
  Claude recibe un rechazo, nunca el original. Guarda una copia sin contraseña.
  Los PDF cifrados solo con restricciones (de impresión o de copia) se leen con
  normalidad.
- **Con `imagenes: "ocr"` Claude nunca ve la imagen**, solo su texto. Si
  necesitas que vea capturas de pantalla o diseños, usa `permitir` o
  `preguntar` en ese proyecto.
- **Órdenes de terminal**: la guardia sobre Bash/PowerShell es de mejor esfuerzo.
  Una orden rebuscada puede leer un original sin que el plugin lo note.
- **Word con control de cambios, comentarios o cuadros de texto**: puede que la
  conversión no los incluya, o que incluya texto que creías eliminado.
- **El plugin es solo para Claude Code.** En Claude Desktop se usa el servidor
  MCP, con [menos garantías](#claude-desktop-servidor-mcp); en el chat web de
  claude.ai no funciona nada de esto. El revelado en pantalla depende del
  evento `MessageDisplay`, que requiere una versión reciente de Claude Code;
  donde no esté disponible verás los identificadores.
- **Fallo cerrado**: si el plugin no puede anonimizar un fichero, Claude no lo
  lee. Si Python no está disponible, las lecturas quedan bloqueadas.
- La telemetría y los registros locales de Claude Code quedan fuera del
  control del plugin.

## Cómo funciona

| Evento de Claude Code | Fichero | Función |
|---|---|---|
| `PreToolUse` | [hooks/guardia.py](hooks/guardia.py) | Anonimiza y redirige la lectura (`updatedInput`); deniega los atajos |
| `UserPromptSubmit` | [hooks/prompt.py](hooks/prompt.py) | Detiene mensajes con datos sensibles o adjuntos |
| `MessageDisplay` | [hooks/pantalla.py](hooks/pantalla.py) | Muestra los datos reales (`displayContent`) |
| `SessionStart` | [hooks/sesion.py](hooks/sesion.py) | Explica las reglas a Claude |

Word y Excel dan un paso más que el PDF: la herramienta de lectura de Claude
Code los rechaza como «binarios» antes de consultar a ningún hook, así que no
se pueden redirigir. Para ellos Claude ejecuta
`anonimizar.py --preparar <documento>` (el plugin autoriza esa orden sin
preguntarte), que deja la copia anonimizada en la caché, y después lee esa
copia. Verás esa orden en la sesión; es el comportamiento previsto.

Los hooks solo usan la biblioteca estándar de Python y responden en
milisegundos; la conversión y la detección corren en un proceso aparte dentro
del entorno virtual. Detección:
[Microsoft Presidio](https://github.com/microsoft/presidio) con
[spaCy](https://spacy.io). Conversión:
[MarkItDown](https://github.com/microsoft/markitdown). OCR:
[RapidOCR](https://github.com/RapidAI/RapidOCR) sobre ONNX Runtime, en CPU
(unos 3-5 segundos por página), con
[pypdfium2](https://github.com/pypdfium2-team/pypdfium2) para convertir en
imagen las páginas escaneadas de un PDF.

## Pruebas

```
python pruebas/test_plugin.py
```

Ejecuta cada hook como lo hace Claude Code, con los documentos de `ejemplos/`
(datos ficticios) y una carpeta temporal en lugar de `~/.anonimizador`.

### Batería de fugas

Mide cuántos datos se escapan con documentos más difíciles: unos 25 ficheros
generados con datos ficticios (correos, CSV, Word con control de cambios, Excel
con hojas ocultas, PDF escaneados, fotos de móvil torcidas, imágenes borrosas,
letra manuscrita, capturas de correo, hoja de cálculo y chat) y, opcionalmente,
documentos de identidad *specimen* de Wikimedia Commons.

```
python pruebas/bateria/generar.py     # crea pruebas/bateria/casos/
python pruebas/bateria/descargar.py   # opcional: specimen reales (Argentina, Ecuador, Italia)
python pruebas/bateria/lanzar.py      # informe en pruebas/bateria/resultados/<fecha>/
python pruebas/bateria/lanzar.py foto # solo los casos cuyo nombre contiene «foto»
```

Para cada dato indica si se sustituyó, si se escapó entero (**FUGA**), en
parte (**FUGA PARCIAL**) o con una errata del OCR que lo hace irreconocible
para el detector pero no para quien lo lea (**ERRATA**). También cuenta las
palabras normales que desaparecen por exceso de celo. Los ficheros de
`casos/` sirven además para probar el plugin a mano en Claude Code o Claude
Desktop.

## Qué ejecuta, qué envía y qué descarga

- **Ejecuta** Python en tu equipo: los hooks (solo biblioteca estándar) y, en
  un entorno virtual propio (`~/.anonimizador/venv`), el motor de detección,
  conversión y OCR.
- **Descarga** solo durante la instalación (`/maskdown:instalar`,
  `instalar.py` o la ventana de la extensión): las dependencias de
  `requirements.txt` desde PyPI, el modelo de español de spaCy y los modelos
  de OCR de RapidOCR.
- **No envía nada** a ningún servicio. No hay telemetría ni llamadas de red
  durante el uso; lo único que sale de tu equipo es lo que Claude ya recibe:
  la copia con identificadores.

## Aviso al instalar la extensión en Claude Desktop

Al instalar el `.mcpb`, Claude Desktop avisa de que la extensión no está
verificada: el paquete no lleva firma y no viene del directorio de Anthropic.
Es el aviso habitual para cualquier extensión instalada a mano, y el directorio
ya no admite extensiones `.mcpb` sueltas, solo plugins. Puedes comprobar que el paquete es el publicado
comparando su SHA-256 con el de la página de la versión.

## Hoja de ruta

- Firmar el `.mcpb` con un certificado de firma de código.
- Enviar el plugin al directorio de plugins de Anthropic.
- Leer las imágenes incrustadas en Word, cifrar el mapa, revelar ficheros `.docx`.

## Licencia

MIT. Las dependencias se instalan aparte y conservan sus propias licencias.
