FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RAG_CONTAINER=1 RAG_HOME=/state
WORKDIR /app
COPY pyproject.toml README.md ./
COPY genai_rag/ genai_rag/
RUN python -m pip install --no-cache-dir ".[mcp]" \
    && useradd --create-home --uid 10001 reader \
    && install -d -m 700 -o reader -g reader /state
USER reader
ENTRYPOINT ["genai-rag"]
CMD ["start", "/documents", "--no-browser"]
