FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN python scripts/run_benchmark.py --seeds 5 --no-store && python scripts/generate_report.py
EXPOSE 8000
CMD ["uvicorn", "shadowops.api.app:app", "--host", "0.0.0.0", "--port", "8000"]
