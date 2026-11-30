import os
import sys
import threading
import time

import requests

BASE_URL = "https://imagefree.net/api"
GENERATE_URL = f"{BASE_URL}/generate"
STATUS_URL = f"{BASE_URL}/generate/status"

POLL_INTERVAL = 3
MAX_POLL_COUNT = 100
SAVE_DIR = "images"

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

ASPECT_RATIOS = [
    ("1:1", "1024 x 1024"),
    ("3:4", "768  x 1024"),
    ("4:3", "1024 x 768"),
    ("9:16", "576  x 1024"),
    ("16:9", "1024 x 576"),
]

def clear(scrollback=False):
    seq = "\033[H\033[J"
    if scrollback:
        seq = "\033[3J" + seq
    sys.stdout.write(seq)
    sys.stdout.flush()

def draw(*lines):
    clear()
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()

class Spinner:
    def __init__(self, prompt, aspect_ratio):
        self.header = [f"[Prompt] {prompt}", f"[Aspect] {aspect_ratio}"]
        self.status = "starting"
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        i = 0
        while not self._stop.is_set():
            frame = SPINNER_FRAMES[i % len(SPINNER_FRAMES)]
            draw(*self.header, f"[Status] {self.status} {frame}")
            i += 1
            self._stop.wait(0.08)

    def start(self):
        self._thread.start()

    def finish(self, message):
        self._stop.set()
        self._thread.join()
        draw(*self.header, f"[Status] {self.status}", message)

def ask_prompt():
    clear(scrollback=True)
    return input("Prompt: ").strip()

def ask_aspect_ratio(prompt):
    while True:
        lines = [f"Prompt: {prompt}"]
        for i, (ratio, size) in enumerate(ASPECT_RATIOS, 1):
            lines.append(f"{i}. {ratio:<5}({size})")
        draw(*lines)
        choice = input("Aspect_ratio: ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(ASPECT_RATIOS):
            return ASPECT_RATIOS[int(choice) - 1][0]

def generate(spinner, prompt, aspect_ratio):
    payload = {"prompt": prompt, "aspect_ratio": aspect_ratio, "turnstile_token": None}
    res = requests.post(GENERATE_URL, json=payload, timeout=30)
    res.raise_for_status()
    data = res.json()

    task_id = data.get("taskId")
    if not task_id:
        raise RuntimeError(f"Failed to get taskId: {data}")

    for _ in range(MAX_POLL_COUNT):
        time.sleep(POLL_INTERVAL)
        try:
            r = requests.get(STATUS_URL, params={"taskId": task_id}, timeout=30)
            r.raise_for_status()
            status_data = r.json()
        except requests.RequestException:
            spinner.status = "retrying..."
            continue

        spinner.status = status_data.get("status")
        if spinner.status == "completed":
            return task_id, status_data.get("image")
        if spinner.status in ("failed", "error"):
            raise RuntimeError(f"Generation failed: {status_data}")

    raise TimeoutError("Timed out: failed to get the image URL.")

def main():
    prompt = ask_prompt()
    if not prompt:
        print("Prompt is empty. Exiting.")
        return

    aspect_ratio = ask_aspect_ratio(prompt)

    spinner = Spinner(prompt, aspect_ratio)
    spinner.start()

    try:
        task_id, image_url = generate(spinner, prompt, aspect_ratio)
        if not image_url:
            raise RuntimeError("Image URL was empty.")

        os.makedirs(SAVE_DIR, exist_ok=True)
        filename = os.path.basename(image_url.split("?")[0]) or f"{task_id}.png"
        save_path = os.path.join(SAVE_DIR, filename)

        img_res = requests.get(image_url, timeout=60)
        img_res.raise_for_status()
        with open(save_path, "wb") as f:
            f.write(img_res.content)
    except Exception as e:
        spinner.status = "error"
        spinner.finish(f"[Error] {e}")
        return

    spinner.finish(f"[Completed] Generation finished. Saved to: {save_path}")

if __name__ == "__main__":
    main()