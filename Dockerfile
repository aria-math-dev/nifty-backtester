# The first target runs the simulator and local monitor without the ML packages.
FROM python:3.13-slim-bookworm AS core
RUN apt-get update && apt-get install -y --no-install-recommends cmake g++ time tzdata \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY CMakeLists.txt ./
COPY include/ include/
COPY src/ src/
COPY bench/ bench/
COPY tests/ tests/
COPY scripts/ scripts/
COPY data/sample.csv data/sample.csv
RUN cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j2 \
    && ctest --test-dir build -R '^(tests|portfolio_tests)$' --output-on-failure
COPY research/ research/
COPY site/ site/
RUN mkdir out && chown -R 10001:10001 out research data
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
CMD ["python", "-m", "unittest", "research.tests.test_monitor"]

FROM core AS research
USER root
COPY requirements-research.txt requirements-quality.txt ./
RUN python -m pip install --no-cache-dir --require-hashes -r requirements-research.txt \
    && python -m pip install --no-cache-dir --no-deps --only-binary=:all: -r requirements-quality.txt
USER 10001:10001
ENV COVERAGE_FILE=/app/out/.coverage RUFF_CACHE_DIR=/tmp/ruff
CMD ["python", "scripts/check_research.py"]
