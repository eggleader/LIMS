FROM python:3.11-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
ENV PYTHONPATH=/srv
ENV LIMS_DATA_DIR=/data/LIMS
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
