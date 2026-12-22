# Offline model finder

A Linux app that searches public Hugging Face model listings and downloads GGUF files for offline use. It does not ask for or send an API key.

## Run

```sh
python3 apps/offline-models/offline_models.py
```

From the menu, models are ranked by what fits this machine's memory. Pick a model, then pick a file to download. Files land in `~/offline-models`.

```sh
python3 apps/offline-models/offline_models.py best
python3 apps/offline-models/offline_models.py search llama
python3 apps/offline-models/offline_models.py files bartowski/Llama-3.2-1B-Instruct-GGUF
python3 apps/offline-models/offline_models.py download bartowski/Llama-3.2-1B-Instruct-GGUF --file Llama-3.2-1B-Instruct-Q4_K_M.gguf
```

The app reads this machine's memory and leaves room for Linux. `--max-gb 4` overrides that limit when choosing a file. Gated or private models are skipped, because those need an account.

The downloaded `.gguf` file still needs a local runner such as llama.cpp. This app only finds and downloads the model.
