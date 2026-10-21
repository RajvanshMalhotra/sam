# Sam on the HPC GPU: what runs, and how to free it and bring it back

Measured 2026-10-21 on the shared H100 NVL (95,830 MiB).

| Service | tmux | Port | GPU | Sam needs it for |
|---|---|---|---|---|
| Evon `gnani/gnani-evon-v3.3-30B-A3B` (vLLM) | sam-evon | 8000 | 71.2 GB (59.2 GiB weights + 6.1 GiB conversation cache + ~2 GiB) | every answer |
| bge-m3 embeddings (vLLM) | sam-embed | 8001 | 2.6 GB | memory: storing and recalling what Sam remembers |
| Laya tool hints | sam-laya | 8002 | 7.9 GB | a hint on which tool fits each request (optional: down → Evon alone, after 0.3 s) |
| Sam's server (no GPU) | sam-server | 8080 | 0 | everything |

Nothing a driver owns lives on the GPU. Memories, cloned voices, the personal wake word and the trip log are on disk
in `server/var` (~85 MB); trips themselves are in memory while Postgres is down (see hpc-operations notes). Evon's GPU
cache holds only the conversation in progress and is rebuilt on the next request, so freeing the GPU loses nothing.

## Commands (on the HPC, from the project root)

    bash infra/hpc/gpu.sh status        # what runs and what it takes
    bash infra/hpc/gpu.sh stop laya     # +7.9 GB, Sam carries on
    bash infra/hpc/gpu.sh stop          # all three: ~82 GB free, Sam can't answer
    bash infra/hpc/gpu.sh start         # the full setup back, exactly as it ran (~3 min for Evon)
    bash infra/hpc/gpu.sh start lean    # Evon at 68% and no Laya: ~22 GB stays free

## How much is free

| Setup | Free (with today's other users, ~3.3 GB) |
|---|---|
| Full (now) | ~10.7 GB |
| Stop Laya | ~18.6 GB |
| Evon at 68% only (Laya kept) | ~14.5 GB |
| Lean: Evon at 68% + no Laya | ~22 GB |
| Everything stopped | ~82 GB |

## Lending the GPU to a friend's training run

`tmux new-session -d -s gpu-lend "bash infra/hpc/gpu-lend.sh"` (running since 2026-10-21) watches for a request and
frees Sam's GPU memory only when one carries the key in `~/.sam-gpu-key`. The friend, as this account or their own HPC
user, runs inside tmux:

    bash /tmp/sam-gpu/borrow-gpu.sh KEY -- python train.py ...         # ~22 GB more free, Sam keeps working (lean)
    bash /tmp/sam-gpu/borrow-gpu.sh KEY --all -- python train.py ...   # ~82 GB more free, Sam off meanwhile
    bash /tmp/sam-gpu/borrow-gpu.sh KEY status | done

When the command ends, Sam gets everything back (full setup), as soon as the GPU has room for it; until then Sam
runs lean if that fits. What happened is in `/tmp/sam-gpu/log`. `DRY=1` makes the watcher only say what it would do.
