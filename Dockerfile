FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLBACKEND=Agg OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
COPY requirements-linux.lock .
RUN pip install --no-cache-dir -r requirements-linux.lock
COPY app ./app
COPY frontend ./frontend
COPY sample_data ./sample_data
RUN useradd --create-home investigator && mkdir -p /app/data && chown -R investigator:investigator /app
USER investigator
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
