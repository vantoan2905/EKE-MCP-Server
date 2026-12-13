FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf /app
ENV EKE_MCP_TRANSPORT=streamable-http \
    EKE_MCP_HOST=0.0.0.0 \
    EKE_MCP_PORT=8100
USER nobody
EXPOSE 8100
CMD ["eke-mcp-server"]
