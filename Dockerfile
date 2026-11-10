FROM python:3.12-slim

WORKDIR /app

# Install dependencies
COPY pyproject.toml .
RUN pip install --no-cache-dir -e .

# Copy source code
COPY src/ src/
COPY examples/ examples/
COPY tests/ tests/

# Create data directory
RUN mkdir -p /app/data

# Set Python path
ENV PYTHONPATH=/app/src

# Default entrypoint
ENTRYPOINT ["replay-engine"]
CMD ["--help"]
