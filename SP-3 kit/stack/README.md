# The SP-3 stack

Two parts. Ollama serves the model, and it runs on your own computer: it is the copy you installed for earlier labs, not a container. Open WebUI holds the two Compass builds, and it runs in Docker. You need Docker Desktop on Windows or macOS, or Docker Engine with the Compose plugin on Linux.

| File | What it is |
| --- | --- |
| `docker-compose.yml` | The stack: Open WebUI only, pointed at the Ollama on your computer. Every setting is written out in the file. There is no `.env` file and nothing to configure. |
| `compose.linux.yml` | Linux with Docker Engine only. The command is at the top of the file. |

**1. Check Ollama.** Make sure the Ollama app is running (on Windows and macOS it sits in the system tray or menu bar), then open a terminal anywhere and run:

    ollama pull llama3.2:3b

    ollama pull nomic-embed-text

If you already have a model, its pull finishes at once. If `ollama` is not found, or it says it cannot connect, start the Ollama app and try again.

**2. Start Open WebUI.** Open a terminal in this folder and run:

    docker compose up -d --remove-orphans

On Linux with Docker Engine, run this instead:

    docker compose -f docker-compose.yml -f compose.linux.yml up -d --remove-orphans

Open WebUI is then at http://localhost:3000. It starts empty, so create an account: the first account is the admin.

To stop it, run `docker compose down`. Your account, knowledge base, and builds are kept.

## If you ran the course stack earlier in the term

This file keeps the Week 8 project name, so it takes the place of the Week 8 containers. `--remove-orphans` removes the Week 8 `ollama` and `n8n` containers, which SP-3 does not use. Their data volumes are kept, so the Week 8 stack can be started again later if you need it.

That matters for Ollama: the Week 8 `ollama` container held port 11434, the port the Ollama on your computer needs. If `ollama pull` failed or talked to the wrong copy before you ran step 2, start the Ollama app again and repeat step 1. Models you pulled inside the Week 8 container are not visible to the Ollama on your computer, so pull them again there.

SP-3 uses a new Open WebUI volume, so you start with a new admin account. Your Week 8 Open WebUI account is still in its own volume and is not touched.

## If Open WebUI shows no models

Open WebUI cannot reach Ollama. Check in this order:

1. `ollama list` in a terminal shows `llama3.2:3b`. If not, the Ollama app is not running or the model is not pulled.
2. http://localhost:11434 in a browser says "Ollama is running".
3. On Linux, you started the stack with `compose.linux.yml` as well.

Then reload Open WebUI.
