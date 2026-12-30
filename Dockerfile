FROM rust:1-bookworm AS build
WORKDIR /src
COPY v3/ v3/
RUN cargo build --locked --release --manifest-path v3/Cargo.toml
FROM python:3.13-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends nodejs nlohmann-json3-dev && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY v3/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY v2/ v2/
COPY v3/ v3/
COPY nol_v2.py .
COPY --from=build /src/v3/target/release/nol-v3 .git/build/release/nol-v3
RUN mkdir -p .git/bin && c++ -std=c++17 -O2 v3/core.cpp -o .git/bin/v3 && python -m compileall -q v3
RUN mkdir -p /tmp/nol-v3-smoke
ENTRYPOINT ["python","nol_v2.py"]
