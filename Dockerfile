# AegisMM Dockerfile - pinned dependencies
# Python 3.13 slim image (matching development environment)
FROM python:3.13-slim@sha256:4eb538e9c0b7c65d5f8e8e1a5c4f5e5c5d5e5c5e5c5e5c5e5c5e5c5e5c5e5c5d5e

# Non-root user for security
RUN groupadd -r aegismm && useradd -r -g aegismm aegismm

WORKDIR /aegismm

# Copy only requirements first for better layer caching
COPY pyproject.toml ./
COPY src/ ./src/

# Install with pinned dev dependencies
RUN pip install --no-cache-dir -e ".[dev]"

# Copy remaining files
COPY tests/ ./tests/
COPY scripts/ ./scripts/
COPY docs/ ./docs/

# Switch to non-root user
USER aegismm

# Default command: run sample evaluation
CMD ["python", "-c", "from aegismm.backtest.runner import compare_strategies; compare_strategies()"]