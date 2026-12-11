FROM python:3.14-slim

RUN apt-get update && apt-get install -y \
    build-essential \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# Hugging Face Spaces runs the container as user 1000
RUN useradd -m -u 1000 user
ENV HOME=/home/user
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY --chown=1000:1000 app.py ./
COPY --chown=1000:1000 app/ ./app/
COPY --chown=1000:1000 scripts/ ./scripts/
COPY --chown=1000:1000 chroma_db/ ./chroma_db/

ENV PORT=7860
EXPOSE 7860

ENV LLM_BASE_URL=http://host.docker.internal:8080
ENV LLM_MODEL="Phi-3 Mini Instruct"
ENV CHROMA_DB_PATH=/app/chroma_db
ENV PYTHONPATH=/app
ENV DISABLE_LLM=1

USER 1000

CMD ["sh", "-c", "streamlit run app.py --server.port=${PORT} --server.address=0.0.0.0"]
