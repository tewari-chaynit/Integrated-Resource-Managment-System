from app import job_scheduler
from types import SimpleNamespace
import subprocess


def test_job_loop_uses_configured_interval(monkeypatch):
    calls = []
    class StopAfterTwo:
        def is_set(self):
            return len(calls) >= 2
        def wait(self, interval):
            calls.append(interval)
    monkeypatch.setattr(job_scheduler, "run_job", lambda command: calls.append(command))
    job_scheduler.job_loop("release-no-shows", 300, StopAfterTwo())
    assert calls == ["release-no-shows", 300]


def test_job_runner_handles_failed_and_timed_out_commands(monkeypatch):
    calls = []
    def failed(command, **kwargs):
        calls.append((command[-1], kwargs["timeout"]))
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr(job_scheduler.subprocess, "run", failed)
    job_scheduler.run_job("release-no-shows")
    assert calls == [("release-no-shows", 240)]
    def timed_out(*args, **kwargs):
        raise subprocess.TimeoutExpired("send-mail", 240)
    monkeypatch.setattr(job_scheduler.subprocess, "run", timed_out)
    job_scheduler.run_job("send-mail")


def test_scheduler_registers_mail_only_when_configured(monkeypatch):
    registered = []
    class Event:
        def wait(self, seconds):
            return True
        def set(self):
            pass
    class Thread:
        def __init__(self, target, args, daemon):
            registered.append(args[:2])
        def start(self):
            pass
    monkeypatch.setattr(job_scheduler.threading, "Event", Event)
    monkeypatch.setattr(job_scheduler.threading, "Thread", Thread)
    monkeypatch.setattr(job_scheduler.Config, "SMTP_HOST", "mail.example.edu")
    monkeypatch.setattr(job_scheduler.Config, "MAIL_FROM", "campus@example.edu")
    job_scheduler.main()
    assert registered == [("release-no-shows", 300), ("send-mail", 60)]
    registered.clear()
    monkeypatch.setattr(job_scheduler.Config, "SMTP_HOST", "")
    job_scheduler.main()
    assert registered == [("release-no-shows", 300)]
