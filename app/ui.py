from typing import Protocol

import streamlit as st

from app.models import (
    NT_BOOKS,
    EmbeddingError,
    LLMError,
    NTLabError,
    StoreError,
    Verse,
)
from app.prompts import build_comparison_prompt
from app.search import SearchService

RESULTS_KEY = "concept_results"
ANALYSES_KEY = "concept_analyses"
MAX_CONCEPT_RESULTS = 10


class Commentator(Protocol):
    chat_url: str

    def generate(self, prompt: str) -> str: ...


def configure_page() -> None:
    st.set_page_config(page_title="NT Language Lab", page_icon="📖", layout="wide")


def _show_llm_error(llm: Commentator, error: LLMError) -> None:
    st.error(
        f"Error al generar respuesta: {error}\n\n"
        "Asegúrate de que:\n"
        "1. El servidor llama.cpp esté corriendo en el host\n"
        f"2. El endpoint {llm.chat_url} sea accesible desde el contenedor\n"
        "3. Las variables LLM_BASE_URL y LLM_MODEL estén configuradas "
        "si usas valores distintos"
    )


def _show_texts(verse: Verse) -> None:
    ref = f"{verse.libro} {verse.capitulo}:{verse.versiculo}"
    st.success(f"✅ {ref}")
    st.header("📝 Textos")
    left, right = st.columns(2)
    suffix = f"{verse.libro}_{verse.capitulo}_{verse.versiculo}"
    with left:
        st.subheader("🇬🇷 Griego Koiné (Original)")
        st.markdown(f"**{ref}**")
        st.text_area(
            "Texto griego",
            value=verse.griego,
            height=150,
            disabled=True,
            key=f"g_{suffix}",
        )
    with right:
        st.subheader("🇪🇸 Reina-Valera 1960")
        st.markdown(f"**{ref}**")
        st.text_area(
            "Texto español",
            value=verse.espanol,
            height=150,
            disabled=True,
            key=f"e_{suffix}",
        )


def _llm_unavailable_notice() -> None:
    st.warning(
        "⚠️ El LLM no está disponible. No se puede generar la comparación lingüística."
    )
    st.info(
        "💡 En la versión local con llama.cpp puedes activar la comparación con IA."
    )


def _show_analysis(text: str) -> None:
    st.markdown("### Análisis")
    st.markdown(text)


def _show_reference_result(verse: Verse, llm: Commentator | None) -> None:
    _show_texts(verse)
    st.header("🔬 Comparación Lingüística")
    if llm is None:
        _llm_unavailable_notice()
        return
    with st.spinner("Generando comparación con IA..."):
        try:
            text = llm.generate(build_comparison_prompt(verse))
        except LLMError as error:
            _show_llm_error(llm, error)
            return
    _show_analysis(text)


def _show_concept_result(verse: Verse, llm: Commentator | None) -> None:
    _show_texts(verse)
    st.header("🔬 Comparación Lingüística")
    if llm is None:
        _llm_unavailable_notice()
        return
    key = f"{verse.libro}_{verse.capitulo}_{verse.versiculo}"
    analyses: dict[str, str] = st.session_state[ANALYSES_KEY]
    if st.button("Generar comparación con IA", key=f"gen_{key}"):
        with st.spinner("Generando comparación..."):
            try:
                analyses[key] = llm.generate(build_comparison_prompt(verse))
            except LLMError as error:
                _show_llm_error(llm, error)
    if key in analyses:
        _show_analysis(analyses[key])


def _reference_tab(search: SearchService, llm: Commentator | None) -> None:
    st.markdown("Busca por **libro, capítulo y versículo**.")
    col1, col2, col3 = st.columns(3)
    with col1:
        libro = st.selectbox("Libro", list(NT_BOOKS), key="ref_libro")
    with col2:
        capitulo = st.number_input(
            "Capítulo", min_value=1, max_value=150, value=1, step=1, key="ref_cap"
        )
    with col3:
        versiculo = st.number_input(
            "Versículo", min_value=1, max_value=200, value=1, step=1, key="ref_vers"
        )
    if not st.button("🔎 Buscar y Comparar", type="primary", key="btn_ref"):
        return
    with st.spinner("Buscando versículo..."):
        try:
            verse = search.by_reference(libro, int(capitulo), int(versiculo))
        except StoreError:
            st.error("❌ Error al consultar la base de datos")
            return
        except NTLabError as error:
            st.error(f"❌ {error}")
            return
    if verse is None:
        st.error(f"❌ No se encontró el versículo {libro} {capitulo}:{versiculo}")
        st.info("💡 Asegúrate de que los datos hayan sido ingeridos correctamente.")
        return
    _show_reference_result(verse, llm)


def _run_concept_search(search: SearchService, phrase: str) -> None:
    st.session_state[RESULTS_KEY] = None
    st.session_state[ANALYSES_KEY] = {}
    with st.spinner(
        "Buscando por concepto… La primera vez puede tardar ~1 min "
        "(carga del modelo de búsqueda semántica)."
    ):
        try:
            st.session_state[RESULTS_KEY] = search.by_concept(
                phrase, top_k=MAX_CONCEPT_RESULTS
            )
        except EmbeddingError:
            st.error("❌ No se pudo cargar el modelo de búsqueda")
        except StoreError:
            st.error("❌ Error al consultar la base de datos")
        except NTLabError as error:
            st.error(f"❌ {error}")


def _concept_tab(search: SearchService, llm: Commentator | None) -> None:
    st.markdown(
        "Busca por **concepto o frase** (ej: *amor de Dios al mundo*). La primera vez "
        "puede tardar unos segundos en cargar el modelo."
    )
    phrase = st.text_input(
        "Escribe un concepto o frase",
        placeholder="ej: amor de Dios al mundo",
        key="concept_query",
        max_chars=500,
    )
    if st.button("🔎 Buscar por concepto", type="primary", key="btn_concept"):
        if not phrase.strip():
            st.warning("Escribe una frase o concepto para buscar.")
        else:
            _run_concept_search(search, phrase.strip())
    verses: list[Verse] | None = st.session_state.get(RESULTS_KEY)
    if verses is None:
        return
    if not verses:
        st.error("No se encontraron versículos similares.")
        st.info("Prueba otra frase o asegúrate de que la ingesta se haya ejecutado.")
        return
    st.success(
        f"Se encontraron {len(verses)} versículo(s). Elige uno para ver detalle."
    )
    for verse in verses:
        ref = f"{verse.libro} {verse.capitulo}:{verse.versiculo}"
        preview = (
            verse.espanol[:60] + "..." if len(verse.espanol) > 60 else verse.espanol
        )
        with st.expander(f"**{ref}** — {preview}"):
            _show_concept_result(verse, llm)


def _sidebar(search: SearchService, llm: Commentator | None) -> None:
    with st.sidebar:
        st.header("ℹ️ Información")
        st.markdown("""
    **Dos modos de búsqueda:**
    - **Por referencia:** libro, capítulo y versículo (ej. Juan 3:16).
    - **Por concepto:** escribe una frase (ej. *amor de Dios al mundo*) y verás versículos relacionados.

    En ambos casos se muestra griego koiné y Reina-Valera 1960. La comparación con IA (si está configurada) es opcional en búsqueda por concepto.
    """)
        st.header("🔧 Estado del Sistema")
        if llm is None:
            st.warning("**Comparación con IA:** Inactiva")
            st.caption("Modo solo RAG (LLM no disponible o deshabilitado)")
        else:
            st.success("**Comparación con IA:** Activa")
            st.caption("llama.cpp configurado")
        try:
            st.info(f"📚 Versículos indexados: {search.indexed_count()}")
        except StoreError:
            st.warning("⚠️ ChromaDB no inicializado")


def render(search: SearchService, llm: Commentator | None) -> None:
    st.title("📖 NT Language Lab")
    st.markdown("### Comparador de Traducciones del Nuevo Testamento")
    st.markdown(
        "Comparación lingüística entre el texto original en griego koiné y la "
        "traducción Reina-Valera 1960"
    )
    _sidebar(search, llm)
    st.header("🔍 Buscar Versículo")
    tab_ref, tab_concept = st.tabs(["Por referencia", "Por concepto"])
    with tab_ref:
        _reference_tab(search, llm)
    with tab_concept:
        _concept_tab(search, llm)
    st.markdown("---")
    st.markdown(
        "<div style='text-align: center; color: gray;'>"
        "NT Language Lab - Comparación Lingüística del Nuevo Testamento<br>"
        "Versión HF: ChromaDB + Sentence Transformers (Modo RAG)<br>"
        "Versión Local Completa: llama.cpp (Phi-3 Mini) + ChromaDB + Sentence Transformers"
        "</div>",
        unsafe_allow_html=True,
    )
