# Lending a laptop to the AlzGraph cluster

The node agent lets the cluster use this computer **only while you are not using it**:
inside your sleep window AND after 10 minutes without keyboard/mouse input. The moment
you touch it again (or the window ends), the running job is stopped and handed back to
the cloud. It runs at the lowest CPU priority.

1. **Tailscale.** Install Tailscale and sign in to the same tailnet as the Space
   (https://tailscale.com/download). Check: `tailscale ping alzgraph-cloud`.
2. **Python 3.11+** and the package (in a virtual environment):

   ```bash
   python3 -m venv ~/.venvs/alzgraph
   ~/.venvs/alzgraph/bin/pip install "alzgraph[cluster] @ git+https://github.com/AlzGraph-Research/Graph-Based-Multi-Agent-System-for-Alzheimer-s-Desease"
   ```

3. **Linux only:** install `xprintidle` (X11) for the input idle time; GNOME on Wayland and
   systemd-logind work without it. macOS and Windows need nothing.
4. **Try it** in a terminal first:

   ```bash
   CLUSTER_TOKEN=... ~/.venvs/alzgraph/bin/python -m alzgraph.cluster node \
     --orchestrator http://alzgraph-cloud:8700 --sleep "23:30-07:00"
   ```

   It prints the device's speed and whether it is available now.
5. **Run it at log-on:** `alzgraph-node.service` (Linux, systemd user unit),
   `com.alzgraph.node.plist` (macOS LaunchAgent) or `install-windows.ps1` (Windows Task
   Scheduler). Each runs in your own session, which is where the input idle time is.

Options: `--min-idle` (minutes without input before lending, default 10),
`--return-idle` (seconds: input this recent while lending means you are back, default
60), `--slots` (parallel jobs, default 1), `--speed` (default: measured), `--need-input-reader`
(never lend when the idle time cannot be read).

**Data on the laptop.** A job brings the disease's previous data version with it (public
database data; it may include KEGG data, which is for academic use and must not be
redistributed). It lives in a temporary folder and is deleted when the job ends.
