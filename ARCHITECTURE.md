# Arquitectura NT Language Lab

## Vista del sistema

```mermaid
flowchart TB
    subgraph HOST["Host"]
        LLM["llama.cpp\n:8080\nPhi-3 GGUF"]
    end

    subgraph DOCKER["Contenedor (:7860)"]
        UI["Streamlit\napp.py → app/main.py → app/ui.py"]
        SEARCH["SearchService\napp/search.py"]
        STORE["ChromaVerseStore\napp/store.py"]
        EMB["Embedder\napp/embedder.py"]
        HTTP["LLMClient\napp/llm.py"]
        DB[(ChromaDB 1.5.9)]
    end

    subgraph VOL["Volúmenes"]
        DATA["data/"]
        CHROMA["chroma_db/"]
    end

    User -->|localhost:8501| UI
    UI --> SEARCH
    UI --> HTTP
    SEARCH --> STORE
    SEARCH --> EMB
    STORE --> DB
    HTTP -->|/v1/chat/completions| LLM
    DB <-.-> CHROMA
```

- **Host**: llama.cpp sirve el modelo GGUF (puerto 8080, API OpenAI). No corre en Docker.
- **Contenedor**: Streamlit escucha en el puerto 7860; `docker-compose.yml` lo publica como `8501:7860`. Corre como usuario 1000.
- **Volúmenes**: `data/` (fuentes + nt_verses.json), `chroma_db/` (persistencia, con la marca `ntlab_schema.json`).

---

## Capas

| Capa | Módulos | Regla |
|------|---------|-------|
| UI | `app.py`, `app/main.py`, `app/ui.py` | No importa `chromadb`, `requests` ni `sentence_transformers`. `main.py` solo ensambla; `ui.py` guarda el estado de «Por concepto» en `st.session_state`. |
| Configuración | `app/config.py` | Único lugar que lee el entorno: `load_settings()` devuelve un `Settings` inmutable o lanza `ConfigError`. |
| Búsqueda | `app/search.py`, `app/prompts.py` | No importan `streamlit`. `SearchService` valida, usa el store y el embedder, y lanza errores tipados. |
| Datos | `app/store.py`, `app/embedder.py` | No importan `streamlit` ni `requests`. El store se niega a abrir una carpeta sin marca de migración. |
| LLM | `app/llm.py` | Cliente HTTP; lanza `LLMUnavailable` o `LLMBadResponse` (subtipos de `LLMError`). |
| Contratos | `app/models.py` | `Verse`, `VerseRef`, límites y la jerarquía de errores. |

Los tests recorren los `import` con `ast` para hacer cumplir estas reglas.

---

## Flujo de uso

**Por referencia:** Usuario elige libro/cap/vers → `SearchService.by_reference()` → `get` por ids (y por `where` si no hay) → `Verse` → comparación con IA automática (`build_comparison_prompt` + `LLMClient.generate`).

**Por concepto:** Usuario escribe una frase → `by_concept()` (embedding, 1 `query` y 1 `get`) → la lista queda en `st.session_state` → usuario abre un versículo y pulsa «Generar comparación con IA»; el análisis también queda guardado, así que cambiar otro widget no borra nada. La frase nunca viaja al LLM: solo el prompt fijo y el texto del versículo guardado.

```mermaid
sequenceDiagram
    actor U as Usuario
    participant UI as app/ui.py
    participant S as SearchService
    participant ST as ChromaVerseStore
    participant L as LLMClient
    participant SVC as llama.cpp

    U->>UI: Libro, cap, vers O frase concepto
    alt Por referencia
        UI->>S: by_reference(libro, cap, vers)
        S->>ST: get(ids)
    else Por concepto
        UI->>S: by_concept(frase)
        S->>S: embed(frase)
        S->>ST: query(embedding)
        S->>ST: get(ids de los versículos)
    end
    S-->>UI: Verse (o lista) o error tipado
    UI->>L: generate(build_comparison_prompt(verse))
    L->>SVC: POST /v1/chat/completions
    SVC-->>L: análisis
    UI-->>U: textos + análisis (o st.error)
```

---

## Pipeline de datos (una vez)

```mermaid
flowchart LR
    RVR["es_rvr.json"] --> P["scripts/process_data.py"]
    G["greek_nt/*.txt"] --> P
    P --> J["nt_verses.json"]
    J --> I["scripts/ingest.py"]
    I -->|1 upsert por versículo| DB[(ChromaDB)]
    OLD["chroma_db 0.4.22"] -->|migrate_chroma.py export| X["export/"]
    X -->|migrate_chroma.py import| DB
```

- **process_data.py**: normaliza RVR + griego → `nt_verses.json`; informa los versículos omitidos y sale con 1 si faltan fuentes.
- **ingest.py**: calcula embeddings, escribe cada versículo con un solo `upsert` y la marca `ntlab_schema.json`; sale con 1 si algo falla.
- **migrate_chroma.py**: exporta la base vieja e importa en la nueva verificando ids, documentos, metadatos y embeddings. La app no ejecuta estos scripts.

---

## Stack

| Capa      | Tecnología                    |
|-----------|-------------------------------|
| UI        | Streamlit 1.68                |
| Búsqueda  | ChromaDB 1.5.9 (por id y por similitud) |
| Embeddings| sentence-transformers (ingest + búsqueda por concepto) |
| LLM       | llama.cpp (host, :8080)       |
| Datos     | JSON → nt_verses.json         |
| Lenguaje  | Python 3.14                   |
