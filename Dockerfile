FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "langchain-openai>=1.0,<2"
COPY desk desk
RUN useradd --create-home app && mkdir data && chown -R app /srv
USER app
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request as u; u.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "desk.api:app", "--host", "0.0.0.0", "--port", "8000"]
