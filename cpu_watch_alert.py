#!/usr/bin/env python3
"""
Minimal CPU monitor for Windows that sends short alert messages suitable for a watch.

Default flow:
    PC -> ntfy topic -> Android phone notification -> Gadgetbridge -> watch

This script has no third-party dependencies.
"""

from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
import urllib.error
import urllib.request
from collections import deque
from dataclasses import dataclass
from pathlib import Path


class FileTime(ctypes.Structure):
    _fields_ = [
        ("dwLowDateTime", ctypes.c_uint32),
        ("dwHighDateTime", ctypes.c_uint32),
    ]


def _filetime_to_int(value: FileTime) -> int:
    return (value.dwHighDateTime << 32) | value.dwLowDateTime


def read_total_cpu_percent(sample_seconds: float = 1.0) -> float:
    """
    Read total CPU usage via GetSystemTimes.
    """
    kernel32 = ctypes.windll.kernel32

    idle_1 = FileTime()
    kernel_1 = FileTime()
    user_1 = FileTime()
    idle_2 = FileTime()
    kernel_2 = FileTime()
    user_2 = FileTime()

    if not kernel32.GetSystemTimes(
        ctypes.byref(idle_1), ctypes.byref(kernel_1), ctypes.byref(user_1)
    ):
        raise RuntimeError("GetSystemTimes failed on first sample")

    time.sleep(sample_seconds)

    if not kernel32.GetSystemTimes(
        ctypes.byref(idle_2), ctypes.byref(kernel_2), ctypes.byref(user_2)
    ):
        raise RuntimeError("GetSystemTimes failed on second sample")

    idle_delta = _filetime_to_int(idle_2) - _filetime_to_int(idle_1)
    kernel_delta = _filetime_to_int(kernel_2) - _filetime_to_int(kernel_1)
    user_delta = _filetime_to_int(user_2) - _filetime_to_int(user_1)

    total_delta = kernel_delta + user_delta
    if total_delta <= 0:
        return 0.0

    busy_delta = total_delta - idle_delta
    return max(0.0, min(100.0, (busy_delta * 100.0) / total_delta))


@dataclass
class Config:
    cpu_threshold_percent: float = 90.0
    alert_window_seconds: int = 300
    poll_interval_seconds: int = 15
    sample_seconds: float = 1.0
    ntfy_topic: str | None = None
    ntfy_server: str = "https://ntfy.sh"
    notification_title: str = "CPU Watch"
    host_label: str = "PC"
    state_file: str = "cpu_watch_state.json"
    send_recovery: bool = True


class Notifier:
    def send(self, title: str, message: str, priority: str = "default", tags: str = "") -> None:
        raise NotImplementedError


class ConsoleNotifier(Notifier):
    def send(self, title: str, message: str, priority: str = "default", tags: str = "") -> None:
        print(f"[{priority}] {title}: {message}")


class NtfyNotifier(Notifier):
    def __init__(self, server: str, topic: str, timeout_seconds: int = 10) -> None:
        self.server = server.rstrip("/")
        self.topic = topic
        self.timeout_seconds = timeout_seconds

    def send(self, title: str, message: str, priority: str = "default", tags: str = "") -> None:
        url = f"{self.server}/{self.topic}"
        request = urllib.request.Request(
            url=url,
            data=message.encode("utf-8"),
            method="POST",
            headers={
                "Title": title,
                "Priority": priority,
                "Tags": tags,
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                response.read()
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Failed to send ntfy notification: {exc}") from exc


def load_config(config_path: Path) -> Config:
    if not config_path.exists():
        return Config()

    raw = json.loads(config_path.read_text(encoding="utf-8"))
    return Config(
        cpu_threshold_percent=raw.get("cpu_threshold_percent", 90.0),
        alert_window_seconds=raw.get("alert_window_seconds", 300),
        poll_interval_seconds=raw.get("poll_interval_seconds", 15),
        sample_seconds=raw.get("sample_seconds", 1.0),
        ntfy_topic=raw.get("ntfy_topic"),
        ntfy_server=raw.get("ntfy_server", "https://ntfy.sh"),
        notification_title=raw.get("notification_title", "CPU Watch"),
        host_label=raw.get("host_label", "PC"),
        state_file=raw.get("state_file", "cpu_watch_state.json"),
        send_recovery=raw.get("send_recovery", True),
    )


def load_state(state_path: Path) -> dict:
    if not state_path.exists():
        return {"alert_active": False}

    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"alert_active": False}


def save_state(state_path: Path, state: dict) -> None:
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def resolve_notifier(config: Config, force_console: bool = False) -> Notifier:
    if force_console or not config.ntfy_topic:
        return ConsoleNotifier()
    return NtfyNotifier(config.ntfy_server, config.ntfy_topic)


def format_alert_message(config: Config, current_cpu: float) -> str:
    return (
        f"WARN: {config.host_label} CPU {current_cpu:.0f}% "
        f"for {config.alert_window_seconds // 60}m"
    )


def format_recovery_message(config: Config, current_cpu: float) -> str:
    return f"OK: {config.host_label} CPU back to {current_cpu:.0f}%"


def monitor(config: Config, notifier: Notifier, run_once: bool = False) -> None:
    samples_needed = max(1, config.alert_window_seconds // config.poll_interval_seconds)
    state_path = Path(config.state_file)
    state = load_state(state_path)
    recent_samples: deque[float] = deque(maxlen=samples_needed)

    while True:
        cpu = read_total_cpu_percent(sample_seconds=config.sample_seconds)
        recent_samples.append(cpu)
        print(f"CPU={cpu:.2f}% samples={len(recent_samples)}/{samples_needed}")

        high_for_window = (
            len(recent_samples) == samples_needed
            and all(sample >= config.cpu_threshold_percent for sample in recent_samples)
        )

        if high_for_window and not state.get("alert_active", False):
            notifier.send(
                title=config.notification_title,
                message=format_alert_message(config, cpu),
                priority="high",
                tags="warning,computer",
            )
            state["alert_active"] = True
            save_state(state_path, state)

        if (
            state.get("alert_active", False)
            and cpu < config.cpu_threshold_percent
            and config.send_recovery
        ):
            notifier.send(
                title=config.notification_title,
                message=format_recovery_message(config, cpu),
                priority="default",
                tags="white_check_mark,computer",
            )
            state["alert_active"] = False
            save_state(state_path, state)
        elif state.get("alert_active", False) and cpu < config.cpu_threshold_percent:
            state["alert_active"] = False
            save_state(state_path, state)

        if run_once:
            return

        time.sleep(config.poll_interval_seconds)


def send_test_alert(config: Config, notifier: Notifier) -> None:
    notifier.send(
        title=config.notification_title,
        message=f"INFO: Test alert from {config.host_label}",
        priority="default",
        tags="test_tube,computer",
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Monitor CPU usage and emit short watch-friendly alerts."
    )
    parser.add_argument(
        "--config",
        default="cpu_watch_config.json",
        help="Path to JSON config file.",
    )
    parser.add_argument(
        "--console",
        action="store_true",
        help="Force console notifications instead of ntfy.",
    )
    parser.add_argument(
        "--run-once",
        action="store_true",
        help="Take one sample cycle and exit.",
    )
    parser.add_argument(
        "--test-alert",
        action="store_true",
        help="Send a test alert immediately and exit.",
    )
    parser.add_argument(
        "--force-warning",
        action="store_true",
        help="Send a warning-style alert immediately and exit.",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        help="Override CPU threshold percent for this run.",
    )
    parser.add_argument(
        "--window-seconds",
        type=int,
        help="Override sustained high-CPU window in seconds for this run.",
    )
    parser.add_argument(
        "--poll-seconds",
        type=int,
        help="Override polling interval in seconds for this run.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    config = load_config(Path(args.config))

    if args.threshold is not None:
        config.cpu_threshold_percent = args.threshold
    if args.window_seconds is not None:
        config.alert_window_seconds = args.window_seconds
    if args.poll_seconds is not None:
        config.poll_interval_seconds = args.poll_seconds

    notifier = resolve_notifier(config, force_console=args.console)

    try:
        if args.test_alert:
            send_test_alert(config, notifier)
            return 0
        if args.force_warning:
            notifier.send(
                title=config.notification_title,
                message=format_alert_message(config, config.cpu_threshold_percent + 4),
                priority="high",
                tags="warning,computer",
            )
            return 0
        monitor(config, notifier, run_once=args.run_once)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
