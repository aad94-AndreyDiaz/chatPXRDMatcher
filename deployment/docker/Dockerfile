FROM python:3.12-slim
WORKDIR /opt/pxrd
COPY backend /opt/pxrd/backend
COPY frontend /opt/pxrd/frontend
RUN python -m pip install --no-cache-dir --disable-pip-version-check ./backend ./frontend \
    && useradd --create-home --uid 10001 pxrd \
    && mkdir /workspace && chown pxrd:pxrd /workspace
ENV PXRD_PROJECT_ROOT=/workspace PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/matplotlib NUMBA_CACHE_DIR=/tmp/numba-cache
USER pxrd
WORKDIR /workspace
EXPOSE 8765
ENTRYPOINT ["pxrd-web", "--container-network", "--no-browser", "--port", "8765"]
