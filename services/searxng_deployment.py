"""Read-only Docker and local SearXNG deployment metadata for the HTD dashboard."""
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit

from connectors.backlink_live_provider import probe_searxng
from core.backlink_discovery_scope import provider_endpoint
from scripts.offline_guard import network_isolated

CONTAINER_NAME = "htd-searxng-local"
_DOCKER_HOST = "npipe:////./pipe/dockerDesktopLinuxEngine"
_INSPECT = ('{"image":{{json .Config.Image}},"status":{{json .State.Status}},'
            '"health":{{if .State.Health}}{{json .State.Health.Status}}{{else}}null{{end}},'
            '"ports":{{json .NetworkSettings.Ports}},"memory":{{json .HostConfig.Memory}},'
            '"cpus":{{json .HostConfig.NanoCpus}},"pids":{{json .HostConfig.PidsLimit}}}')


def _docker(*args):
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    binary = program_files / "Docker/Docker/resources/bin/docker.exe"
    if not binary.is_file():
        raise ValueError("DOCKER_CLI_UNAVAILABLE")
    allow = {"SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "APPDATA", "LOCALAPPDATA",
             "USERPROFILE", "TEMP", "TMP", "PATH", "PROGRAMFILES"}
    environment = {name: value for name, value in os.environ.items() if name.upper() in allow}
    result = subprocess.run([str(binary), "--host", _DOCKER_HOST, *args], env=environment,
                            capture_output=True, encoding="utf-8", timeout=5,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    if result.returncode:
        raise ValueError("DOCKER_METADATA_UNAVAILABLE")
    return result.stdout.strip()


def deployment_readiness(endpoint):
    provider_endpoint("SEARXNG", endpoint)
    if network_isolated():
        raise ValueError("DOCKER_PROBE_REQUIRES_RUNTIME")
    result = {"docker": "BLOCKED", "container": "BLOCKED", "json_api": "BLOCKED", "provider": "BLOCKED"}
    try:
        version = _docker("version", "--format", "{{.Server.Version}}")
        if not re.fullmatch(r"[0-9][0-9A-Za-z.+-]{1,30}", version):
            return result
        result.update(docker="READY", docker_version=version)
        inspection = json.loads(_docker("inspect", "--type", "container", "--format", _INSPECT, CONTAINER_NAME))
        ports = {key: value for key, value in inspection["ports"].items() if value}
        expected = {"8080/tcp": [{"HostIp": "127.0.0.1", "HostPort": str(urlsplit(endpoint).port)}]}
        image = inspection["image"]
        if (inspection["status"] != "running" or inspection["health"] != "healthy" or ports != expected
                or not re.fullmatch(r"ghcr\.io/searxng/searxng@sha256:[0-9a-f]{64}", image)):
            return result
        result.update(container="READY", container_name=CONTAINER_NAME, image=image,
                      memory_limit_bytes=inspection["memory"], cpu_limit=inspection["cpus"] / 1e9,
                      pids_limit=inspection["pids"])
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return result
    try:
        result.update(probe_searxng(endpoint))
        result.update(json_api="READY", provider="READY")
    except (OSError, ValueError, TypeError):
        return result
    try:
        row = json.loads(_docker("stats", "--no-stream", "--format",
                                 '{"cpu":{{json .CPUPerc}},"memory":{{json .MemUsage}},"pids":{{json .PIDs}}}',
                                 CONTAINER_NAME))
        result.update(cpu_usage=row["cpu"], memory_usage=row["memory"], pids=row["pids"])
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        result["resource_sample"] = "UNAVAILABLE"
    return result
