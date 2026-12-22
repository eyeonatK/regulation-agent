FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 TZ=Asia/Seoul
WORKDIR /app
COPY requirements.txt .
RUN grep -E '^(streamlit|httpx2)==' requirements.txt | sed 's/#.*//' > req-frontend.txt \
 && pip install --no-cache-dir -r req-frontend.txt
COPY frontend ./frontend
COPY .streamlit ./.streamlit
EXPOSE 8501
CMD ["python", "-m", "streamlit", "run", "frontend/app.py", "--server.port", "8501", "--server.address", "0.0.0.0", "--server.headless", "true"]
