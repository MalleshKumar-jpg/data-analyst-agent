FROM python:3.11-slim
RUN pip install --no-cache-dir pandas==3.1.2
RUN useradd --create-home runner
USER runner
WORKDIR /tmp
