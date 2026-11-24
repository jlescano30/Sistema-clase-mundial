# Imagen única: compila la app Angular y la sirve junto con la API FastAPI.
# docker build -t scm:latest .   |   docker compose up -d

# ---- 1) Angular
FROM node:20-alpine AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npx ng build --configuration production --base-href /app/

# ---- 2) API (Python) + ODBC para SQL Server
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ACCEPT_EULA=Y TZ=America/Lima
RUN apt-get update && apt-get install -y --no-install-recommends curl gnupg ca-certificates unixodbc tzdata \
 && curl -fsSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor -o /usr/share/keyrings/ms.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/ms.gpg] https://packages.microsoft.com/debian/12/prod bookworm main" > /etc/apt/sources.list.d/mssql.list \
 && apt-get update && apt-get install -y --no-install-recommends msodbcsql18 \
 && rm -rf /var/lib/apt/lists/*
# SQL Server 2012 (ERPBD\SQLSERVER 11.0, 172.168.60.20) solo negocia TLS 1.0/1.1: OpenSSL 3 de Debian 12 lo rechaza
# («SSL Provider: unsupported protocol» y el tablero queda «Sin conexión»). Se permite solo dentro de este contenedor.
RUN printf 'openssl_conf = openssl_init\n[openssl_init]\nssl_conf = ssl_sect\n[ssl_sect]\nsystem_default = system_default_sect\n[system_default_sect]\nMinProtocol = TLSv1\nCipherString = DEFAULT@SECLEVEL=0\n' > /etc/ssl/openssl_sqlserver2012.cnf
ENV OPENSSL_CONF=/etc/ssl/openssl_sqlserver2012.cnf
WORKDIR /app
COPY pyproject.toml ./
RUN pip install --no-cache-dir "pandas>=2.1,<3" "openpyxl>=3.1" "fastapi>=0.110" "uvicorn[standard]>=0.29" "sqlalchemy>=2" "pyodbc>=5" "msal>=1.28" "requests>=2.31" "anthropic>=1.8" "mcp>=1.2" "PyJWT[crypto]>=2.8"
COPY src/ src/
COPY dashboard/ dashboard/
COPY scripts/ scripts/
COPY config/ config/
COPY sql/ sql/
COPY cerebro/ cerebro/
COPY --from=web /web/dist/scm-web/browser web/dist/scm-web/browser
RUN useradd -m scm && mkdir -p data/gold data/input && chown -R scm /app
USER scm
ENV SCM_SQL_DRIVER="ODBC Driver 18 for SQL Server" PYTHONPATH=/app/src
EXPOSE 8080
HEALTHCHECK CMD curl -fs http://localhost:8080/api/health || exit 1
CMD ["uvicorn", "scm.api:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "2"]
