# Extracción de texto con paginación

Usa esto solo cuando el documento no esté visible en el contexto y tengas acceso a una terminal. Si el PDF ya se ve en el contexto, lee los números de página directamente del documento.

## Opción 1: pdftotext (poppler)

```bash
pdftotext -layout archivo.pdf salida.txt
# Cada página termina en un salto de página (\f). Para numerarlas:
awk 'BEGIN{RS="\f"} {print "=== PÁGINA PDF " NR " ===\n" $0}' salida.txt > paginado.txt
```

## Opción 2: Python (pypdf o pdfplumber)

```python
from pypdf import PdfReader
r = PdfReader("archivo.pdf")
for i, p in enumerate(r.pages, start=1):
    print(f"=== PÁGINA PDF {i} ===")
    print(p.extract_text() or "[sin texto extraíble]")
```

Si `pip install` requiere flags en el entorno (por ejemplo `--break-system-packages`), úsalos.

## Página del PDF vs. página impresa

La numeración que se cita en APA es la impresa en el documento, no el índice del visor. Para establecer la correspondencia:

1. Busca el número impreso en el encabezado o pie de las primeras páginas extraídas (suele aparecer como una línea con solo un número al inicio o final de la página).
2. Calcula el desfase: página impresa = página PDF + desfase. Verifícalo en dos o tres páginas distintas, porque portadas, páginas en blanco o láminas pueden romperlo.
3. Si el desfase no es consistente o no hay números impresos, adviértelo al usuario y cita con la mejor referencia disponible (párrafo o sección), sin inventar.

## Escaneos sin texto

Si la extracción devuelve páginas vacías, el PDF es probablemente un escaneo. Si hay OCR disponible (por ejemplo `ocrmypdf` o `pytesseract`), úsalo; si no, avísale al usuario qué páginas no pudiste leer y no cites contenido de ellas.
