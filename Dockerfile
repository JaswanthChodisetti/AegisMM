# AegisMM Dockerfile - pinned dependencies
# Pinned tag (matches the development venv: Python 3.13.5)
FROM python:3.13.5-slim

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

# Ensure proper ownership for non-root user
RUN chown -R aegismm:aegismm /aegismm

# Switch to non-root user
USER aegismm

# Default command: reduced multi-seed benchmark (2 scenarios x 3 seeds)
# plus the single-scenario demo. Finishes well under 3 minutes.
CMD ["python", "scripts/demo.py", "--benchmark"]
