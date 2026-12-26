---
name: "relatoria-academica"
description: Redacta relatorías o reportes de lectura académicos en español, en prosa continua y primera persona, a partir exclusivamente de los textos que el usuario entrega (PDFs, capítulos, artículos), con citación APA 7 con número de página en cada afirmación y lista de referencias final. Entrega por defecto un archivo Word (.docx) con formato APA; si el usuario pide Markdown (.md), entrega ese archivo en su lugar. Úsalo siempre que el usuario pida una relatoría, reporte de lectura, reseña crítica, texto para exponer en clase, síntesis de lecturas de un seminario, "dar cuenta de la lectura", poner a dialogar varios textos o preparar una exposición a partir de documentos adjuntos, aunque no mencione APA ni la palabra "relatoría".
---

# Relatoría académica de lectura

Este skill convierte uno o varios textos académicos en un texto narrativo continuo que da cuenta de la lectura como lo haría un investigador de ciencias sociales y humanidades que acaba de terminar de leer y deja constancia de lo que entendió. No es un resumen mecánico: es una lectura argumentada, rastreable página por página.

## Parámetros

Antes de escribir, identifica estos parámetros en el mensaje del usuario. Si alguno falta, usa el valor por defecto sin preguntar, salvo que no haya ningún documento adjunto (en ese caso pídelo).

- Documentos y fuentes: los archivos adjuntos o pegados en la conversación. Son la única fuente permitida.
- Extensión: mínimo 2000 palabras si el usuario no indica otra.
- Contexto del ejercicio: por defecto, exposición en clase. Otros posibles: relatoría escrita para entregar, insumo para tesis, reseña.
- Formato de entrega: por defecto, archivo .docx. Si el usuario pide Markdown (".md", "en markdown", "archivo markdown"), entrega un .md. Si pide otro formato (PDF, por ejemplo), genéralo con el skill correspondiente a partir del mismo borrador.
- Datos de encabezado: opcionales (autor, institución, curso, profesor, fecha). Úsalos solo si el usuario los da o están en la conversación; no los inventes.
- Énfasis temático: opcional. Si el usuario indica uno (por ejemplo, "ciencia, secularización y desencantamiento del mundo"), úsalo como eje para hacer dialogar los textos; si no, reconstruye tú el eje más productivo.

## Paso 1: acceso al material y paginación

La trazabilidad por página es el núcleo del encargo, así que resuélvela antes de pensar en el argumento.

1. Lee todo el material completo antes de redactar. No empieces a escribir con lecturas parciales.
2. Determina cómo obtener la paginación según el entorno:
   - Si el documento está visible en el contexto (PDF renderizado, texto pegado), usa los números de página impresos en el propio documento.
   - Si solo tienes la ruta del archivo en disco y hay herramientas de terminal, extrae el texto conservando los cortes de página (por ejemplo `pdftotext -layout archivo.pdf -` y ubicar los saltos `\f`, o pypdf/pdfplumber página por página). Consulta `references/paginacion.md` para el detalle.
3. Distingue página del PDF y página impresa. En APA se cita la paginación de la publicación (la impresa en el texto), no el índice del visor. Si el capítulo empieza en la p. 213 de un libro, la primera página es 213. Si no puedes establecer la correspondencia con seguridad, dilo.
4. Si algún documento no trae paginación (páginas web, documentos digitales), usa número de párrafo (párr. 12) o encabezado de sección abreviado, según APA.
5. Si un PDF no trae paginación o es ilegible (escaneo sin OCR, páginas faltantes), adviértelo al usuario de entrada, antes del texto, en una o dos frases.

## Paso 2: planeación (interna, no se entrega)

Antes de redactar, identifica para cada texto:

- Sus apartados o secciones más importantes.
- Su tesis central. Si el texto no plantea una tesis explícita, anótalo, porque tendrás que decirlo en el escrito y explicar cómo la reconstruyes.
- Los argumentos que sostienen la tesis y la evidencia, casos o datos que moviliza el autor, con sus páginas.
- Las conclusiones del autor.

Luego define el eje que permite poner los textos a conversar (o, si es uno solo, el problema que organiza la lectura). Decide el orden de exposición más productivo para el argumento; no tiene que ser el orden original de los textos.

## Paso 3: redacción

El texto debe cubrir, integrado en prosa y no como secciones separadas:

1. Los apartados más importantes de cada documento.
2. La tesis central de cada texto, formulada con precisión.
3. Los argumentos principales con la evidencia, casos o datos que cada autor moviliza.
4. Las conclusiones de cada autor.
5. Las discusiones que se suscitan: tensiones, convergencias, desacuerdos implícitos entre los textos, vacíos que dejan abiertos, problemas que se derivan de sus planteamientos. Esta parte es lectura propia y es donde el texto gana valor para una exposición; dale espacio real, no un párrafo final de trámite.

### Voz y estilo

- Primera persona del singular ("leo que", "me interesa", "encuentro problemático", "lo que Fulano propone me parece..."). Debe leerse como escrito por alguien que piensa mientras escribe.
- Registro académico pero natural: prosa fluida, ni telegráfica ni engolada.
- Prosa continua. Sin viñetas, listas numeradas, subtítulos, negritas ni tablas. Las transiciones se hacen con lenguaje, no con formato.
- Párrafos y frases de extensión variable.
- Prioriza la paráfrasis. Las citas textuales deben ser breves, entre comillas y con página. Las de más de 40 palabras van en bloque (párrafo aparte con sangría, sin comillas), según APA.
- Distingue siempre qué dice cada autor y qué es interpretación tuya; la redacción debe hacerlo evidente ("Weber sostiene...", frente a "me parece que aquí...").

### Referenciación APA 7 (obligatoria)

Cada afirmación que provenga del material lleva referencia con página. Referenciar solo por documento no basta: cada tramo debe poder rastrearse a su página.

- Parentética: (Apellido, año, p. 45); rango: (Apellido, año, pp. 45-47).
- Narrativa, cuando el autor es sujeto de la frase: Apellido (año) sostiene que... (p. 45).
- Si un párrafo usa ideas de páginas distintas, referencia cada una donde aparece, no todas al final.
- Si varias oraciones seguidas vienen de la misma página, referencia al inicio y vuelve a hacerlo al cambiar de página o fuente.
- Alterna citas narrativas y parentéticas para que el texto se lea bien y no sea una sucesión de paréntesis.
- Las afirmaciones propias (inferencias, objeciones, relaciones entre textos) no llevan referencia.
- Nunca inventes números de página. Si no puedes determinar la página de una afirmación, omítela o adviértelo explícitamente en el texto.
- Cierra con la lista de referencias completa en APA 7, orden alfabético, con sangría francesa. Es la única parte que puede tener formato distinto a la prosa. Construye cada referencia solo con los datos que aparecen en el material (portada, página legal, encabezados); si falta un dato (editorial, DOI, ciudad), no lo inventes: omítelo o márcalo como no disponible en el material.

### Restricciones estrictas

- Nada de datos, citas, páginas, autores o afirmaciones que no estén en el material.
- Nada de bibliografía externa. Si un autor cita a otro, puedes mencionarlo como citado en el texto (Apellido, año, citado en Autor, año, p. X), pero no lo agregues como fuente propia.
- Si un texto no tiene tesis explícita, dilo y explica cómo la reconstruyes.

### Evita (marcas de escritura automática)

Estas fórmulas delatan texto generado y le restan credibilidad al escrito ante un profesor:

- Cierres tipo "en conclusión", "en definitiva", "en última instancia".
- "No solo... sino también", "más que X, se trata de Y", "es importante destacar/resaltar/mencionar".
- Enumeraciones de tres elementos usadas como recurso retórico.
- Adjetivos evaluativos vacíos: "fascinante", "crucial", "fundamental", "profundo".
- Párrafos que abren anunciando lo que van a decir y cierran repitiéndolo.
- Simetría excesiva entre párrafos (mismo largo, misma estructura).

## Paso 4: revisión antes de entregar

Relee el borrador contra esta lista y corrige lo que falle:

- ¿Cada afirmación tomada del material tiene página? ¿Alguna página es una suposición? (Si lo es, quítala o advierte.)
- ¿Se distingue en cada párrafo lo que dice el autor de lo que interpreto yo?
- ¿Hay alguna de las fórmulas de la lista "Evita"? Búscalas literalmente.
- ¿Hay formato (viñetas, subtítulos, negritas) fuera de la lista de referencias?
- ¿Se alcanza la extensión mínima? Cuenta palabras si tienes cómo (sin contar la lista de referencias).
- ¿La lista de referencias incluye todas las fuentes citadas y solo esas?
- ¿Los títulos de libros y revistas en las referencias están en *cursiva* con asteriscos bien cerrados (para que el .docx los muestre en cursiva)?

## Paso 5: generar el archivo

Escribe siempre el texto primero en un archivo Markdown de trabajo; de ahí sale el .md o el .docx, así que ambos formatos quedan con el mismo contenido. Usa esta estructura mínima, que es la que entiende el script de conversión:

```markdown
---
autor: Nombre Apellido
curso: Seminario ...
profesor: ...
fecha: 25 de septiembre de 2026
---
# Título de la relatoría

Primer párrafo...

Segundo párrafo, con *cursiva* para títulos de obras cuando corresponda...

> Cita de más de 40 palabras, sin comillas, con su referencia al final (Apellido, año, p. 45).

## Referencias

Apellido, A. (año). *Título del libro*. Editorial.

Apellido, B. (año). Título del artículo. *Nombre de la revista*, *12*(3), 45-67.
```

El bloque `---` de datos es opcional: inclúyelo solo con los datos que el usuario haya dado. Cada referencia va en su propio párrafo. No uses ningún otro formato (ni viñetas ni subtítulos), porque la relatoría es prosa continua.

Nombra el archivo con un nombre corto y descriptivo en minúsculas y sin tildes, por ejemplo `relatoria_weber_secularizacion`.

### Por defecto: .docx

Convierte el Markdown con el script incluido en este skill, que aplica el formato APA 7 de trabajos de estudiante (Times New Roman 12, interlineado doble, márgenes de 2,54 cm, sangría de primera línea, número de página arriba a la derecha, citas en bloque con sangría, referencias en página nueva con sangría francesa, tamaño carta):

```bash
node <ruta-del-skill>/scripts/md_a_docx.js relatoria.md <carpeta-de-salida>/relatoria_tema.docx
```

La carpeta de salida depende del entorno: en claude.ai es `/mnt/user-data/outputs/`; en Claude Code, el directorio de trabajo actual (o el que indique el usuario).

Agrega `--papel a4` solo si el usuario pide tamaño A4. El paquete `docx` de npm suele venir instalado; si `require('docx')` falla, instálalo con `npm install docx`.

Después de generarlo, verifica que se vea bien: conviértelo a PDF y revisa una o dos páginas como imagen (por ejemplo con `soffice --headless --convert-to pdf` y `pdftoppm -jpeg -r 70`). Fíjate en que no haya asteriscos sueltos (cursivas mal cerradas), que las referencias tengan sangría francesa y que el título esté centrado. Si el entorno tiene el skill `docx`, puedes consultarlo para la verificación.

### Si el usuario pide Markdown: .md

Entrega el archivo Markdown de trabajo tal cual, copiado a la carpeta de salida con extensión `.md`. No generes el .docx en ese caso.

### Si no se pueden crear archivos

Si el entorno no permite crear archivos, entrega el texto directamente en la respuesta y avisa en una frase que no fue posible generar el archivo.

## Entrega

- Si hubo problemas de paginación o de lectura de algún archivo, avísalo en una o dos frases antes de entregar.
- Presenta el archivo al usuario (con `present_files` o la herramienta equivalente del entorno). No pegues el texto completo en la respuesta: el archivo es el entregable. Basta con una línea que diga qué se entrega y la extensión aproximada en palabras.
- No agregues comentarios sobre el proceso, salvo una línea breve si quedó alguna advertencia pendiente.
