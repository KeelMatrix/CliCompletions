FROM mcr.microsoft.com/dotnet/sdk:10.0.405 AS sdk
FROM debian:13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl git libgcc-s1 libicu76 libssl3t64 libstdc++6 python3 python3-pil strace zlib1g \
    && rm -rf /var/lib/apt/lists/*
COPY --from=sdk /usr/share/dotnet /usr/share/dotnet
RUN ln -s /usr/share/dotnet/dotnet /usr/local/bin/dotnet
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 KEELMATRIX_NO_TELEMETRY=1
