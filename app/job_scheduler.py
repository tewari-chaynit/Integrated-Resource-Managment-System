"""Run independent operational jobs at regular intervals."""
import logging
import subprocess
import sys
import threading

from config import Config

LOG = logging.getLogger("irms.scheduler")


def run_job(command):
    try:
        result = subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", command],
                                timeout=240, check=False)
        if result.returncode:
            LOG.error("%s exited with code %s", command, result.returncode)
    except (OSError, subprocess.TimeoutExpired):
        LOG.exception("%s could not complete", command)


def job_loop(command, interval, stop):
    while not stop.is_set():
        run_job(command)
        stop.wait(interval)


def main():
    logging.basicConfig(level=logging.INFO)
    stop = threading.Event()
    jobs = [("release-no-shows", 300)]
    if Config.SMTP_HOST and Config.MAIL_FROM:
        jobs.append(("send-mail", 60))
    else:
        LOG.info("Mail delivery is not configured; skipping send-mail.")
    workers = [threading.Thread(target=job_loop, args=(command, interval, stop), daemon=True)
               for command, interval in jobs]
    for worker in workers:
        worker.start()
    try:
        while not stop.wait(3600):
            pass
    except KeyboardInterrupt:
        stop.set()


if __name__ == "__main__":
    main()
