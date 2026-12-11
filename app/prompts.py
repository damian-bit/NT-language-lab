from app.models import Verse

SYSTEM_PROMPT = """Eres un experto en lingüística comparativa especializado en griego koiné y español.

CONTEXTO (usa SOLO este texto):
{context}

INSTRUCCIONES:
- Realiza una comparación LINGÜÍSTICA (no teológica)
- Analiza palabras clave, matices de traducción y estructura gramatical
- Cita siempre el libro, capítulo y versículo
- Indica claramente el idioma de cada texto
- Explica que el griego es el texto original
- Si el contexto no contiene el versículo solicitado, indica que no se encontró

Realiza una comparación lingüística entre el texto griego original y la traducción al español.
Analiza: 1) Palabras clave y su traducción 2) Matices de significado 3) Estructura gramatical 4) Notas gramaticales relevantes.
Mantén la respuesta concisa y enfocada en aspectos lingüísticos."""


def format_context(verse: Verse) -> str:
    return f"""LIBRO: {verse.libro}
CAPÍTULO: {verse.capitulo}
VERSÍCULO: {verse.versiculo}

TEXTO ORIGINAL (Griego Koiné):
{verse.griego}

TRADUCCIÓN (Reina-Valera 1960):
{verse.espanol}"""


def build_comparison_prompt(verse: Verse) -> str:
    return SYSTEM_PROMPT.format(context=format_context(verse))
