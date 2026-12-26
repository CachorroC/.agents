#!/usr/bin/env node
/*
 * Convierte una relatoría escrita en Markdown simple a un .docx con formato APA 7.
 *
 * Uso:
 *   node md_a_docx.js entrada.md salida.docx [--papel carta|a4]
 *
 * Markdown aceptado (deliberadamente mínimo, porque la relatoría es prosa continua):
 *   ---                      Bloque opcional de datos al inicio (una clave por línea):
 *   autor: Nombre            autor, curso, profesor, institucion, fecha.
 *   curso: Seminario ...     Se imprimen centrados bajo el título.
 *   ---
 *   # Título                 Título del texto (centrado, negrita).
 *   Párrafo...               Párrafos separados por una línea en blanco (sangría 1,27 cm).
 *   > Cita en bloque...      Cita de más de 40 palabras (sangría izquierda 1,27 cm, sin comillas).
 *   ## Referencias           Encabezado de la lista (nueva página, centrado, negrita).
 *   Apellido, A. (año)...    Cada referencia es un párrafo; sangría francesa 1,27 cm.
 *   *cursiva*  **negrita**   Énfasis en línea (la cursiva se usa para títulos de obras).
 *
 * Formato aplicado: Times New Roman 12, interlineado doble, márgenes de 2,54 cm,
 * número de página arriba a la derecha, sin espacio extra entre párrafos.
 */
const fs = require("fs");
const {
  Document, Packer, Paragraph, TextRun, AlignmentType, Header,
  PageNumber, LineRuleType,
} = require("docx");

const args = process.argv.slice(2);
if (args.length < 2) {
  console.error("Uso: node md_a_docx.js entrada.md salida.docx [--papel carta|a4]");
  process.exit(1);
}
const [entrada, salida] = args;
const papelIdx = args.indexOf("--papel");
const papel = papelIdx >= 0 ? (args[papelIdx + 1] || "carta").toLowerCase() : "carta";
const PAGE = papel === "a4"
  ? { width: 11906, height: 16838 }
  : { width: 12240, height: 15840 }; // carta (Letter), lo más común en Colombia

const INCH = 1440;
const HALF_INCH = 720;
const DOBLE = { line: 480, lineRule: LineRuleType.AUTO, before: 0, after: 0 };

let md = fs.readFileSync(entrada, "utf8").replace(/\r\n/g, "\n");

// Bloque de metadatos opcional
const meta = {};
const metaMatch = md.match(/^---\n([\s\S]*?)\n---\n/);
if (metaMatch) {
  for (const linea of metaMatch[1].split("\n")) {
    const m = linea.match(/^\s*([A-Za-zÁÉÍÓÚáéíóúñÑ_]+)\s*:\s*(.+)\s*$/);
    if (m) meta[m[1].toLowerCase()] = m[2];
  }
  md = md.slice(metaMatch[0].length);
}

// Inline: **negrita** y *cursiva*
function runs(texto, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*)/g;
  let last = 0, m;
  while ((m = re.exec(texto)) !== null) {
    if (m.index > last) out.push(new TextRun({ text: texto.slice(last, m.index), ...base }));
    const tok = m[0];
    if (tok.startsWith("**")) out.push(new TextRun({ text: tok.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: tok.slice(1, -1), italics: true, ...base }));
    last = m.index + tok.length;
  }
  if (last < texto.length) out.push(new TextRun({ text: texto.slice(last), ...base }));
  return out;
}

// Agrupar en bloques separados por líneas en blanco
const bloques = md.split(/\n\s*\n/).map(b => b.trim()).filter(Boolean);

const children = [];
let enReferencias = false;
let tituloPuesto = false;

for (const bloque of bloques) {
  const lineas = bloque.split("\n").map(l => l.trim());

  // Título
  if (/^#\s+/.test(lineas[0]) && !/^##/.test(lineas[0])) {
    const titulo = lineas.join(" ").replace(/^#\s+/, "");
    children.push(new Paragraph({
      alignment: AlignmentType.CENTER, spacing: DOBLE,
      children: runs(titulo, { bold: true }),
    }));
    for (const k of ["autor", "institucion", "institución", "curso", "profesor", "fecha"]) {
      if (meta[k]) children.push(new Paragraph({
        alignment: AlignmentType.CENTER, spacing: DOBLE, children: runs(meta[k]),
      }));
    }
    if (Object.keys(meta).length) children.push(new Paragraph({ spacing: DOBLE, children: [] }));
    tituloPuesto = true;
    continue;
  }

  // Encabezado de nivel 2 (se espera solo "Referencias")
  if (/^##\s+/.test(lineas[0])) {
    const texto = lineas.join(" ").replace(/^#+\s+/, "");
    enReferencias = /referencia|bibliograf/i.test(texto);
    children.push(new Paragraph({
      alignment: AlignmentType.CENTER, spacing: DOBLE,
      pageBreakBefore: enReferencias,
      children: runs(texto, { bold: true }),
    }));
    continue;
  }

  // Cita en bloque
  if (lineas.every(l => l.startsWith(">"))) {
    const texto = lineas.map(l => l.replace(/^>\s?/, "")).join(" ").trim();
    children.push(new Paragraph({
      spacing: DOBLE, indent: { left: HALF_INCH },
      children: runs(texto),
    }));
    continue;
  }

  const texto = lineas.join(" ");
  if (enReferencias) {
    // Cada línea no vacía de un bloque de referencias puede ser una referencia distinta
    for (const ref of lineas.map(l => l.replace(/^[-*]\s+/, "")).filter(Boolean)) {
      children.push(new Paragraph({
        spacing: DOBLE, indent: { left: HALF_INCH, hanging: HALF_INCH },
        children: runs(ref),
      }));
    }
  } else {
    children.push(new Paragraph({
      spacing: DOBLE, indent: { firstLine: HALF_INCH },
      children: runs(texto),
    }));
  }
}

if (!tituloPuesto) console.warn("Aviso: el Markdown no tiene título (# Título).");

const doc = new Document({
  styles: {
    default: {
      document: { run: { font: "Times New Roman", size: 24 }, paragraph: { spacing: DOBLE } },
    },
  },
  sections: [{
    properties: {
      page: { size: PAGE, margin: { top: INCH, right: INCH, bottom: INCH, left: INCH } },
    },
    headers: {
      default: new Header({
        children: [new Paragraph({
          alignment: AlignmentType.RIGHT,
          spacing: { before: 0, after: 0 },
          children: [new TextRun({ children: [PageNumber.CURRENT] })],
        })],
      }),
    },
    children,
  }],
});

Packer.toBuffer(doc).then(buf => {
  fs.writeFileSync(salida, buf);
  console.log(`OK: ${salida}`);
});
